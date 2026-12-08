"""API partenaires : partage contrôlé des 7 feuilles de la « Liste des cas » avec une autre application.

- Seul un super-administrateur crée, modifie, suspend ou révoque un accès (page Données → API partenaires).
- Un accès = une application, un périmètre (toute la RDC ou une province), les feuilles autorisées et, pour
  chacune, les variables autorisées. Rien n'est partagé par défaut : seul ce qui est coché sort.
- La clé (« mapi_… ») n'est montrée qu'une fois ; seule son empreinte SHA-256 est gardée.
- Lecture seule, date d'expiration obligatoire, limite de demandes par heure, journal de chaque appel.
- Les données sont celles du classeur Excel (core/echanges.liste_cas_classeur), toujours en français,
  calculées sur les fiches enregistrées (ni brouillons ni exemples fictifs).
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

PREFIXE = "mapi_"
LIMITE_HEURE = 120                 # demandes par heure et par accès
DUREE_DEFAUT = 90                  # jours de validité proposés à la création
DUREE_MAX = 366

# (identifiant dans l'adresse, nom de la feuille dans le classeur)
FEUILLES: List[Tuple[str, str]] = [
    ("liste-des-cas", "Liste des cas"),
    ("modelisation", "Modélisation"),
    ("variables", "Variables"),
    ("symptomes-par-phase", "Symptômes par phase"),
    ("symptomes-par-date", "Symptômes par date"),
    ("symptomes-detail", "Symptômes (détail)"),
    ("frequence-par-phase", "Fréquence par phase"),
]
NOMS = dict(FEUILLES)
DESCRIPTIONS = {
    "liste-des-cas": "Une ligne par cas : lieu, âge, sexe, dates clés, état, contacts, risque.",
    "modelisation": "Une ligne par cas : variables codées pour l'analyse et la modélisation.",
    "variables": "Dictionnaire : nom et description de chaque variable de la modélisation.",
    "symptomes-par-phase": "Une ligne par cas : 1 / 0 pour chaque symptôme dans chaque phase.",
    "symptomes-par-date": "Une ligne par cas : date, symptômes, jour et phase de chaque étape.",
    "symptomes-detail": "Une ligne par symptôme cité : phase, date et source.",
    "frequence-par-phase": "Symptômes les plus fréquents par phase (nombre et pourcentage de cas).",
}
# variables qui identifient un cas ou un agent : signalées dans la page, jamais cochées d'office
SENSIBLES = {"N° EPID", "ID du cas source", "Modifiée par", "id_cas", "id_cas_source"}
_RANG = re.compile(r"_(\d+)$")


def _empreinte(cle: str) -> str:
    return hashlib.sha256(cle.strip().encode("utf-8")).hexdigest()


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


def init(store) -> None:
    store.db.execute("""CREATE TABLE IF NOT EXISTS api_acces(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT NOT NULL, contact TEXT, province TEXT,
        droits TEXT NOT NULL, empreinte TEXT UNIQUE NOT NULL, cree_le TEXT, cree_par TEXT,
        expire_le TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'actif', dernier_usage TEXT, modifie_le TEXT)""")
    store.db.execute("""CREATE TABLE IF NOT EXISTS api_journal(
        id INTEGER PRIMARY KEY AUTOINCREMENT, acces_id INTEGER, quand TEXT, ip TEXT, feuille TEXT,
        lignes INTEGER, statut INTEGER, motif TEXT)""")
    store.db.commit()


# ------------------------------------------------------------------ catalogue des feuilles et variables
def variable_generique(nom: str) -> str:
    """« date_3 » → « date_N » : les colonnes répétées (une par étape) s'autorisent ensemble."""
    return _RANG.sub("_N", nom)


def tableaux(cases) -> Dict[str, Tuple[List[str], List[list]]]:
    """Les 7 feuilles en tableaux {identifiant: (variables, lignes)}, en français, valeurs JSON."""
    from core import echanges as ECH
    from core import symptomes as SY
    from core.langue import tr, trf, utiliser
    out: Dict[str, Tuple[List[str], List[list]]] = {}
    with utiliser("fr"):
        wb = ECH.liste_cas_classeur(cases)
        for slug, nom in FEUILLES:
            if slug == "frequence-par-phase":
                continue
            rows = [list(r) for r in wb[nom].iter_rows(values_only=True)]
            if slug == "liste-des-cas":
                rows = rows[1:]                       # ligne 1 : titre du classeur
            entete = [str(x) for x in rows[0]] if rows else []
            out[slug] = (entete, [_json(r) for r in rows[1:]])
        # tableau long (le classeur présente des blocs par phase, faits pour la lecture)
        freq = SY.frequences(cases)
        lignes = []
        for p, lib in SY.PHASES:
            for nom_s, n, b in freq[p]:
                lignes.append([tr(lib), tr(nom_s), n, b, round(100 * n / b, 1) if b else None])
        out["frequence-par-phase"] = (["phase", "symptome", "nombre_cas", "cas_documentes", "pourcentage"], lignes)
    return out


def _json(r: list) -> list:
    return [v.isoformat() if isinstance(v, (date, datetime)) else v for v in r]


_CATALOGUE: Optional[Dict[str, List[str]]] = None


def catalogue() -> Dict[str, List[str]]:
    """Variables proposées au super-administrateur, par feuille (colonnes répétées regroupées en « _N »)."""
    global _CATALOGUE
    if _CATALOGUE is None:
        _CATALOGUE = _catalogue()
    return {k: list(v) for k, v in _CATALOGUE.items()}


def _catalogue() -> Dict[str, List[str]]:
    vides = tableaux([])
    cat: Dict[str, List[str]] = {}
    for slug, _nom in FEUILLES:
        cols = []
        for v in vides[slug][0]:
            g = variable_generique(v) if slug == "symptomes-par-date" else v
            if g not in cols:
                cols.append(g)
        if slug == "symptomes-par-date":
            cols += [v for v in ("date_N", "symptomes_N", "jour_N", "phase_N", "etape_N") if v not in cols]
        cat[slug] = cols
    return cat


def nettoyer_droits(droits: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Ne garde que les feuilles et variables qui existent (rien d'inventé depuis le formulaire)."""
    cat = catalogue()
    out = {}
    for slug, vs in (droits or {}).items():
        if slug in cat:
            ok = [v for v in cat[slug] if v in set(vs or [])]
            if ok:
                out[slug] = ok
    return out


# ------------------------------------------------------------------ gestion des accès (super-administrateur)
def creer(store, nom: str, contact: str, province: str, droits: Dict[str, List[str]], expire_le: date,
          cree_par: str) -> Tuple[int, str]:
    init(store)
    nom = (nom or "").strip()[:80]
    if not nom:
        raise ValueError("Nom de l'application obligatoire.")
    droits = nettoyer_droits(droits)
    if not droits:
        raise ValueError("Cochez au moins une feuille et une variable à partager.")
    _verifier_expiration(expire_le)
    cle = PREFIXE + secrets.token_urlsafe(32)
    with store.lock:
        store.db.execute(
            "INSERT INTO api_acces(nom, contact, province, droits, empreinte, cree_le, cree_par, expire_le) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (nom, (contact or "").strip()[:120], (province or "").strip(), json.dumps(droits, ensure_ascii=False),
             _empreinte(cle), _maintenant(), cree_par, expire_le.isoformat()))
        store.db.commit()
        aid = store.db.execute("SELECT id FROM api_acces WHERE empreinte=?", (_empreinte(cle),)).fetchone()[0]
    return aid, cle


def _verifier_expiration(expire_le: Optional[date]) -> None:
    if not expire_le:
        raise ValueError("Date d'expiration obligatoire.")
    if expire_le <= date.today():
        raise ValueError("La date d'expiration doit être dans le futur.")
    if expire_le > date.today() + timedelta(days=DUREE_MAX):
        raise ValueError(f"Expiration trop lointaine : au plus {DUREE_MAX} jours.")


def modifier(store, aid: int, droits: Dict[str, List[str]], province: str, expire_le: date) -> None:
    init(store)
    droits = nettoyer_droits(droits)
    if not droits:
        raise ValueError("Cochez au moins une feuille et une variable à partager.")
    _verifier_expiration(expire_le)
    with store.lock:
        store.db.execute("UPDATE api_acces SET droits=?, province=?, expire_le=?, modifie_le=? WHERE id=? AND etat!='revoque'",
                         (json.dumps(droits, ensure_ascii=False), (province or "").strip(), expire_le.isoformat(),
                          _maintenant(), int(aid)))
        store.db.commit()


def changer_etat(store, aid: int, etat: str) -> None:
    """actif / suspendu / revoque (la révocation est définitive)."""
    if etat not in ("actif", "suspendu", "revoque"):
        raise ValueError("état inconnu")
    init(store)
    with store.lock:
        store.db.execute("UPDATE api_acces SET etat=?, modifie_le=? WHERE id=? AND etat!='revoque'",
                         (etat, _maintenant(), int(aid)))
        store.db.commit()


_COLS = ("id", "nom", "contact", "province", "droits", "cree_le", "cree_par", "expire_le", "etat", "dernier_usage")


def _acces(r) -> dict:
    a = dict(zip(_COLS, r))
    a["droits"] = json.loads(a["droits"] or "{}")
    a["expire"] = a["expire_le"] < date.today().isoformat()
    return a


def liste(store) -> List[dict]:
    init(store)
    return [_acces(r) for r in store.db.execute(f"SELECT {', '.join(_COLS)} FROM api_acces ORDER BY etat='revoque', id DESC")]


def un(store, aid: int) -> Optional[dict]:
    init(store)
    r = store.db.execute(f"SELECT {', '.join(_COLS)} FROM api_acces WHERE id=?", (int(aid),)).fetchone()
    return _acces(r) if r else None


def journal(store, aid: Optional[int] = None, n: int = 50) -> List[dict]:
    init(store)
    cols = ("quand", "ip", "feuille", "lignes", "statut", "motif", "acces_id")
    sql = f"SELECT {', '.join(cols)} FROM api_journal"
    args: tuple = ()
    if aid is not None:
        sql += " WHERE acces_id=?"
        args = (int(aid),)
    return [dict(zip(cols, r)) for r in store.db.execute(sql + " ORDER BY id DESC LIMIT ?", args + (n,))]


def noter(store, aid: Optional[int], ip: str, feuille: str, lignes: int, statut: int, motif: str = "") -> None:
    init(store)
    with store.lock:
        store.db.execute("INSERT INTO api_journal(acces_id, quand, ip, feuille, lignes, statut, motif) VALUES(?,?,?,?,?,?,?)",
                         (aid, _maintenant(), (ip or "")[:64], feuille[:60], lignes, statut, motif[:120]))
        if aid is not None and statut == 200:
            store.db.execute("UPDATE api_acces SET dernier_usage=? WHERE id=?", (_maintenant(), aid))
        store.db.commit()


# ------------------------------------------------------------------ côté application partenaire
class Refus(Exception):
    def __init__(self, statut: int, message: str, aid: Optional[int] = None):
        super().__init__(message)
        self.statut, self.message, self.aid = statut, message, aid


def authentifier(store, cle: str) -> dict:
    """Accès de la clé, ou Refus (401 clé inconnue, 403 suspendu / révoqué / expiré, 429 trop de demandes)."""
    init(store)
    cle = (cle or "").strip()
    if not cle.startswith(PREFIXE):
        raise Refus(401, "Clé API absente ou invalide (en-tête Authorization: Bearer mapi_…).")
    r = store.db.execute(f"SELECT {', '.join(_COLS)} FROM api_acces WHERE empreinte=?", (_empreinte(cle),)).fetchone()
    if not r:
        raise Refus(401, "Clé API absente ou invalide (en-tête Authorization: Bearer mapi_…).")
    a = _acces(r)
    if a["etat"] == "revoque":
        raise Refus(403, "Accès révoqué.", a["id"])
    if a["etat"] == "suspendu":
        raise Refus(403, "Accès suspendu par le super-administrateur.", a["id"])
    if a["expire"]:
        raise Refus(403, f"Accès expiré le {a['expire_le']}.", a["id"])
    depuis = (datetime.now() - timedelta(hours=1)).isoformat(timespec="seconds")
    n = store.db.execute("SELECT COUNT(*) FROM api_journal WHERE acces_id=? AND quand>=? AND statut!=429",
                         (a["id"], depuis)).fetchone()[0]
    if n >= LIMITE_HEURE:
        raise Refus(429, f"Trop de demandes : au plus {LIMITE_HEURE} par heure.", a["id"])
    return a


def feuille(acces: dict, slug: str, cases) -> Tuple[List[str], List[list]]:
    """Lignes de la feuille réduites aux variables autorisées ; Refus 403 si la feuille n'est pas partagée."""
    if slug not in NOMS:
        raise Refus(404, "Feuille inconnue.", acces["id"])
    autorisees = set(acces["droits"].get(slug) or [])
    if not autorisees:
        raise Refus(403, "Feuille non partagée avec cette application.", acces["id"])
    from core import pyramide
    if acces.get("province"):
        cases = [c for c in cases if pyramide.norm(c.province) == pyramide.norm(acces["province"])]
    cols, lignes = tableaux(cases)[slug]
    garde = [i for i, v in enumerate(cols) if v in autorisees or variable_generique(v) in autorisees]
    return [cols[i] for i in garde], [[r[i] if i < len(r) else None for i in garde] for r in lignes]
