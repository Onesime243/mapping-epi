"""Identité des cas reprise de la liste linéaire MVE de DHIS2, pour pré-remplir un nouveau mapping à partir de l'ID.

La synchronisation DHIS2 (core/dhis2.py, toutes les 6 heures sur le serveur) lit, en plus de l'EPID et de la
classification, les seules colonnes demandées dans la fiche : sexe, âge, lieu, dates, statut, vaccination, agent de
santé, prise en charge, investigateur. Elles sont gardées dans une petite base locale (dhis2_identite.sqlite) :
la recherche par ID est instantanée et n'interroge jamais DHIS2 pendant la saisie.

Jamais lus ni gardés : nom du cas, téléphone, adresse complète, noms des malades potentiels (personnes en contact).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from functools import lru_cache
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from core.paths import data_dir

# clé interne → (élément de donnée DHIS2 pour l'API, mots-clés de l'en-tête des exports CSV / Excel)
COLONNES = {
    "sexe": ("a4OXn5u2eJy", ["MVE N SEXE"]),
    "age_ans": ("ANjgCylgyBb", ["MVE AGE ANS"]),
    "age_mois": ("g8Rqc96GGGi", ["MVE AGE MOIS"]),
    "moins_1an": ("wXQRE3JJ51y", ["AGE 1 AN"]),
    "dds": ("uZZDLTjD15t", ["DDS DATE DE DEBUT DES SYMPTOMES"]),
    "date_investigation": ("njs9IDEFVtC.F0gpBf9R11P", ["DATE HEURE D INVESTIGATION"]),
    "investigateur": ("njs9IDEFVtC.UQQ5ekCHzM2", ["EQUIPE INVESTIGATEUR"]),
    "date_notification": ("brwGQexOEy6", ["DATE ET HEURE DE NOTIFICATION DE L ALERTE"]),
    "vaccin": ("fqrtWpCo7za.t4RcYSXmYgW", ["STATUT VACCINAL DU MALADE"]),
    "personnel_sante": ("fqrtWpCo7za.FnuHdAvrArH", ["PERSONNEL SANTE POSITION"]),
    "date_analyse": ("r7nrCHTBI5P.BTMKxJvLTer", ["LAB DATE D ANALYSE"]),
    "classif": ("r7nrCHTBI5P.D6kduc7OZnS", ["CLASSIFICATION FINALE"]),
    "as_residence": ("fqrtWpCo7za.VozWzpB74tH", ["RESIDENCE PERMANENTE AIRE DE SANTE"]),
    "village": ("fqrtWpCo7za.fNbQXURODHU", ["RESIDENCE PERMANENTE VILLAGE QUARTIER"]),
    "date_admission": ("rMvKKqab4bW.KGsTJ4jV7Fb", ["PEC DATE D ADMISSION"]),
    "date_sortie": ("rMvKKqab4bW.Xy5J5MGpaZ7", ["PEC DATE DE SORTIE"]),
    # S4 expositions : contact avec un malade (O / N / Inc) et 1er malade potentiel (cas Ebola ? et ID, jamais le nom).
    # UID de l'API à renseigner (« étape.élément ») : vide = lu seulement dans les exports CSV / Excel.
    "expo_malade": ("", ["S4 1 IL Y A T IL EU CONTACTS AVEC UN MALADE"]),
    "ma1_ebola": ("", ["S4 MA 1 CAS EBOLA"]),
    "ma1_id": ("", ["S4 MA 1 SI CAS EBOLA NUMERO D IDENTIFICATION"]),
}
EPID = ("otfO0yxrBj5", ["IDENTIFICATION DE L ALERTE"])
HIERARCHIE = ["ORGANISATION UNIT NAME HIERARCHY", "HIERARCHIE"]
# en-têtes nominatifs : jamais lus, même si un mot-clé ci-dessus y figurait par hasard
INTERDITS = ("NOM POST NOM", "PRENOM", "TELEPHONE", "ADRESSE", "MALADE POTENTIEL")

RANG = {"": 0, "NC": 1, "CS": 2, "CP": 3, "CC": 4}
STATUT = {"CC": "Confirmé", "CP": "Probable", "CS": "Suspect"}


def norm(s) -> str:
    s = re.sub(r"[\u2018\u2019\u02bc`]", "'", str(s or ""))              # apostrophes typographiques
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


def interdit(entete: str) -> bool:
    n = norm(entete)
    return any(m in n for m in INTERDITS)


def cle_colonne(entete: str) -> Optional[str]:
    """Colonne d'un export DHIS2 → clé interne (None : colonne ignorée)."""
    n = norm(entete)
    if interdit(entete):
        return None
    if n in HIERARCHIE:
        return "hierarchie"
    if EPID[1][0] in n:
        return "epid"
    for k, (_uid, mots) in COLONNES.items():
        if any(m in n for m in mots):
            return k
    return None


# ------------------------------------------------------------------------------------------------ stockage
def _base() -> Path:
    return data_dir() / "dhis2_identite.sqlite"


def _connexion(f: Optional[Path] = None) -> sqlite3.Connection:
    f = f or _base()
    f.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(f), timeout=30)
    con.execute("CREATE TABLE IF NOT EXISTS cas(cle TEXT PRIMARY KEY, epid TEXT, province TEXT, zs TEXT, aire TEXT, "
                "brut TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    return con


def _remplissage(r: dict) -> int:
    return sum(1 for k, v in r.items() if k in COLONNES and str(v or "").strip())


def enregistrer(lignes: Iterable[dict], source: str) -> int:
    """Remplace la copie locale par ces lignes (une par EPID : la mieux classée, puis la plus remplie)."""
    from core.dhis2 import cle_epid
    meilleures: Dict[str, dict] = {}
    for r in lignes:
        k = cle_epid(r.get("epid"))
        if not k:
            continue
        r = {c: (str(v).strip() if v is not None else "") for c, v in r.items() if c in COLONNES or c in ("epid", "hierarchie")}
        a = meilleures.get(k)
        if a is None or (RANG.get(r.get("classif", "").upper(), 0), _remplissage(r)) >= \
                (RANG.get(a.get("classif", "").upper(), 0), _remplissage(a)):
            meilleures[k] = r
    # nouvelle base écrite à côté puis mise en place d'un coup : les recherches en cours ne voient jamais un état partiel
    tmp = _base().with_suffix(f".{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    con = _connexion(tmp)
    try:
        with con:
            con.executemany("INSERT INTO cas VALUES(?,?,?,?,?,?)",
                            [(k, r.get("epid", ""), *lieu_hierarchie(r.get("hierarchie", "")),
                              json.dumps({c: v for c, v in r.items() if v and c in COLONNES}, ensure_ascii=False,
                                         separators=(",", ":")))
                             for k, r in meilleures.items()])
            con.executemany("INSERT OR REPLACE INTO meta VALUES(?, ?)",
                            [("maj", datetime.now().isoformat(timespec="minutes")), ("source", source),
                             ("n", str(len(meilleures)))])
    finally:
        con.close()
    os.replace(tmp, _base())
    return len(meilleures)


def info() -> dict:
    if not _base().exists():
        return {}
    con = _connexion()
    try:
        return {k: v for k, v in con.execute("SELECT k, v FROM meta")}
    finally:
        con.close()


def brut(code: str) -> Optional[dict]:
    from core.dhis2 import cle_epid
    k = cle_epid(code)
    if not k or not _base().exists():
        return None
    con = _connexion()
    try:
        r = con.execute("SELECT epid, province, zs, aire, brut FROM cas WHERE cle=?", (k,)).fetchone()
    finally:
        con.close()
    if not r:
        return None
    d = json.loads(r[4])
    d.update(epid=r[0], lieu=(r[1], r[2], r[3]))
    return d


def suggestions(debut: str, garder: Callable[[str, str, str], bool], n: int = 12) -> List[dict]:
    """IDs commençant par `debut` (même écriture que cle_epid), filtrés par le périmètre du compte."""
    from core.dhis2 import cle_epid
    t = re.sub(r"\s+", "", str(debut or "")).upper().replace("_", "-")
    if len(t) < 6 or not _base().exists():
        return []
    con = _connexion()
    try:
        lignes = con.execute("SELECT cle, epid, province, zs, aire FROM cas WHERE cle >= ? AND cle < ? ORDER BY cle "
                             "LIMIT 400", (t, t + "￿")).fetchall()
        if not lignes:                       # numéro tapé avec des zéros en tête : RDC-ITU-RWA-26-00105
            k = cle_epid(t)
            lignes = con.execute("SELECT cle, epid, province, zs, aire FROM cas WHERE cle >= ? AND cle < ? "
                                 "ORDER BY cle LIMIT 400", (k, k + "￿")).fetchall() if k else []
    finally:
        con.close()
    out = []
    for _k, epid, p, z, a in lignes:
        if garder(p, z, a):
            out.append({"id": epid, "lieu": " / ".join(x for x in (z, a) if x)})
            if len(out) >= n:
                break
    return out


# ------------------------------------------------------------------------------------------------ conversion
def _nom_unite(s: str, suffixe: str) -> str:
    s = re.sub(r"^[a-z]{2}\s+", "", (s or "").strip())               # préfixe DHIS2 « it », « nk »…
    return re.sub(r"\s+" + suffixe + r"\s*$", "", s, flags=re.I).strip()


@lru_cache(maxsize=20000)
def lieu_hierarchie(h: str) -> tuple:
    """« République … / it Ituri Province / it Rwampara Zone de Santé / it Hoho Aire de Santé / … » →
    (province, ZS, AS) aux noms officiels de la liste de référence ; vide si non reconnu."""
    from core import pyramide
    parts = [x.strip() for x in str(h or "").split("/")]
    p = _nom_unite(parts[1], "Province") if len(parts) > 1 else ""
    z = _nom_unite(parts[2], "Zone de Sant[ée]") if len(parts) > 2 else ""
    a = _nom_unite(parts[3], "Aire de Sant[ée]") if len(parts) > 3 else ""
    if not p and not z:
        return "", "", ""
    pyr = pyramide.get()
    cp, cz, ca = pyr.canonical(p, z, a)
    ok_p = cp in pyr.provinces()
    ok_z = ok_p and cz in pyr.zones(cp)
    ok_a = ok_z and ca in pyr.aires(cp, cz)
    return (cp if ok_p else "", cz if ok_z else "", ca if ok_a else "")


def _date(v) -> Optional[str]:
    """Date ISO, seulement si plausible (de l'année minimale des fiches à aujourd'hui)."""
    from datetime import date
    from config import theme
    t = str(v or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", t) or re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if not m:
        return None
    y, mo, d = (m.group(1), m.group(2), m.group(3)) if "-" in t[:5] else (m.group(3), m.group(2), m.group(1))
    try:
        j = date(int(y), int(mo), int(d))
    except ValueError:
        return None
    return j.isoformat() if date(theme.ANNEE_MIN, 1, 1) <= j <= date.today() else None


def _entier(v) -> Optional[int]:
    try:
        n = int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def convertir(r: dict) -> Dict[str, object]:
    """Ligne de la liste linéaire DHIS2 → champs de la fiche mapping (seulement ce qui est renseigné)."""
    from core import pyramide
    f: Dict[str, object] = {}
    sx = norm(r.get("sexe"))
    if sx in ("M", "MASCULIN", "HOMME"):
        f["sexe"] = "M"
    elif sx in ("F", "FEMININ", "FEMME"):
        f["sexe"] = "F"
    ans, mois = _entier(r.get("age_ans")), _entier(r.get("age_mois"))
    if ans is not None and ans <= 120:
        f["age"] = ans
    elif norm(r.get("moins_1an")) in ("1", "OUI", "O", "TRUE"):
        f["age"] = 0
    if mois is not None and mois <= 11 and (f.get("age") in (None, 0) or ans is not None):
        if "age" not in f:
            f["age"] = 0
        if mois:
            f["age_mois"] = mois
    p, z, a = r["lieu"] if r.get("lieu") else lieu_hierarchie(r.get("hierarchie", ""))
    if p:
        f["province"] = p
    if z:
        f["zs"] = z
        res = (r.get("as_residence") or "").strip()
        if res:                                  # AS de résidence si elle existe dans la ZS de notification
            pyr = pyramide.get()
            _cp, _cz, ca = pyr.canonical(p, z, res)
            if ca in pyr.aires(p, z):
                a = ca
        if a:
            f["aire_sante"] = a
    if (r.get("village") or "").strip():
        f["village"] = r["village"].strip()[:120]
    for cle, champ in (("dds", "debut_symptomes"), ("date_notification", "date_notification"),
                       ("date_investigation", "date_investigation"), ("date_admission", "date_admission_cte"),
                       ("date_sortie", "date_sortie")):
        d = _date(r.get(cle))
        if d:
            f[champ] = d
    cl = norm(r.get("classif"))
    if cl in STATUT:
        f["statut"] = STATUT[cl]
        if cl == "CC" and _date(r.get("date_analyse")):
            f["date_confirmation"] = _date(r.get("date_analyse"))
    vac = norm(r.get("vaccin"))
    if vac in ("O", "OUI"):
        f["vaccine"] = "Oui"
    elif vac in ("N", "NO", "NON"):
        f["vaccine"] = "Non"
    pos = (r.get("personnel_sante") or "").strip()
    if pos:
        f["agent_sante"] = "Oui"
        f["agent_sante_structure"] = pos[:120]
    inv = (r.get("investigateur") or "").strip()
    if inv:
        f["investigateur"] = inv[:120]
    # S4 : le malade fréquenté est-il un cas Ebola (C confirmé, P probable) ? alors c'est le cas source (ID seul)
    ma1 = norm(r.get("ma1_ebola"))
    ma1_id = re.sub(r"\s+", "", str(r.get("ma1_id") or ""))
    if ma1 in ("C", "P") and re.fullmatch(r"[A-Z0-9][A-Z0-9-]{5,39}", ma1_id.upper()):
        f["id_cas_source"] = ma1_id.upper()
    q = norm(r.get("expo_malade"))
    if q in ("N", "NO", "NON"):
        f["expo_malade"] = "Non"
    elif q in ("INC", "UNKNOWN", "INCONNU"):
        f["expo_malade"] = "Inconnu"
    elif q in ("O", "OUI") and ma1 == "N":     # un malade non-Ebola : exposition hors cas source
        f["expo_malade"] = "Oui"
    return f


def fiche(code: str) -> Optional[dict]:
    """Champs à pré-remplir pour cet ID, avec la date de la copie locale ; None si l'ID n'est pas dans DHIS2."""
    r = brut(code)
    if r is None:
        return None
    return {"epid": r.get("epid", ""), "classif": STATUT.get(norm(r.get("classif")), ""),
            "champs": convertir(r), "maj": info().get("maj", "")}


# ------------------------------------------------------------------------------------------------ lecture
def dimensions() -> List[str]:
    return [EPID[0]] + [uid for uid, _m in COLONNES.values() if uid]


def lignes_api(rows: List[list], entetes: List[str], hierarchie: Dict[str, str]) -> Iterable[dict]:
    """Lignes de l'API analytics (en-têtes = UID) → dictionnaires à clés internes."""
    par_uid = {uid: k for k, (uid, _m) in COLONNES.items() if uid}
    par_uid[EPID[0]] = "epid"
    idx = [(i, "hierarchie" if h == "ou" else par_uid.get(h)) for i, h in enumerate(entetes)]
    for row in rows:
        d = {}
        for i, k in idx:
            if k and i < len(row):
                d[k] = hierarchie.get(row[i], row[i]) if k == "hierarchie" else row[i]
        yield d


def lignes_fichier(entetes: List[str], rows: Iterable[list]) -> Iterable[dict]:
    idx = [(i, cle_colonne(h)) for i, h in enumerate(entetes)]
    idx = [(i, k) for i, k in idx if k]
    for row in rows:
        yield {k: (row[i] if i < len(row) else "") for i, k in idx}
