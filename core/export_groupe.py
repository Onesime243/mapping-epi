"""Téléchargement groupé (« Télécharger tout ») : tous les mappings d'un périmètre dans un seul ZIP.

Un dossier par produit : mappings (PNG), réseaux de contacts (PNG), chaînes de transmission (PNG, une par
zone de santé et une d'ensemble), narratifs (Word), plus un index Excel. Les fiches retenues sont celles que
le compte a le droit de voir (agent : les siennes et celles partagées avec lui ; zone, province, national,
super-administrateur : tout leur périmètre). Les fichiers sont nommés par ID, jamais par nom de patient.

Le travail tourne en arrière-plan (beaucoup d'images) : l'état est gardé dans la table `exports_groupes`,
l'avancement dans un fichier de progression, le ZIP est gardé 24 h puis supprimé.
"""
from __future__ import annotations

import json
import re
import shutil
import secrets
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional

from core.models import Case

# clé : (dossier, libellé, suffixe du fichier, coché par défaut)
CONTENUS: Dict[str, tuple] = {
    "mapping": ("01_Mappings", "Mappings (images)", "mapping", True),
    "network": ("02_Reseaux_de_contacts", "Réseaux de contacts (images)", "reseau", True),
    "chains": ("03_Chaines_de_transmission", "Chaînes de transmission (une image par zone de santé)", "chaines", True),
    "narratif": ("04_Narratifs", "Narratifs (Word)", "narratif", True),
    "route": ("05_Cartes_du_parcours", "Cartes du parcours (images)", "parcours", False),
    "gantt": ("06_Frises_temporelles", "Frises temporelles (images)", "frise", False),
    "chrono": ("07_Chronologies", "Chronologies simplifiées (images)", "chronologie", False),
    "clin": ("08_Parcours_cliniques", "Parcours cliniques (images)", "parcours_clinique", False),
}
PAR_CAS = ("mapping", "network", "route", "gantt", "chrono", "clin")     # une image par fiche
STATUTS = ("Confirmé", "Probable", "Suspect")
DUREE_H = 24


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


def slug(s: str, defaut: str = "ND") -> str:
    s = re.sub(r"[^\w\-]+", "_", (s or "").strip(), flags=re.UNICODE).strip("_")
    return s or defaut


def ident(c: Case) -> str:
    """Nom de fichier d'une fiche : son ID (N° EPID), sinon le début de l'identifiant interne."""
    return slug(c.code_cas, "") or f"fiche_{(c.id or '')[:8]}"


def date_ref(c: Case) -> Optional[date]:
    return c.debut_symptomes or c.date_confirmation


# ------------------------------------------------------------------ base de données
_COLS = ("id", "username", "cree_le", "etat", "total", "fait", "n_cas", "nom", "options", "message", "fini_le")


def init(store) -> None:
    store.db.execute("""CREATE TABLE IF NOT EXISTS exports_groupes(
        id TEXT PRIMARY KEY, username TEXT NOT NULL, cree_le TEXT, etat TEXT, total INTEGER, fait INTEGER,
        n_cas INTEGER, nom TEXT, options TEXT, message TEXT, fini_le TEXT)""")
    store.db.execute("CREATE INDEX IF NOT EXISTS idx_exports_groupes_user ON exports_groupes(username)")
    store.db.commit()


def _maj(store, jid: str, **champs) -> None:
    if not champs:
        return
    with store.lock:
        store.db.execute(f"UPDATE exports_groupes SET {', '.join(k + '=?' for k in champs)} WHERE id=?",
                         (*champs.values(), jid))
        store.db.commit()


def un(store, jid: str) -> Optional[dict]:
    init(store)
    r = store.db.execute(f"SELECT {', '.join(_COLS)} FROM exports_groupes WHERE id=?", (jid,)).fetchone()
    return dict(zip(_COLS, r)) if r else None


def liste(store, username: str, n: int = 10) -> List[dict]:
    init(store)
    return [dict(zip(_COLS, r)) for r in store.db.execute(
        f"SELECT {', '.join(_COLS)} FROM exports_groupes WHERE username=? ORDER BY cree_le DESC LIMIT ?",
        (username, n))]


def en_cours(store, username: str) -> Optional[dict]:
    return next((e for e in liste(store, username, 20) if e["etat"] == "en_cours"), None)


def dossier(base: Path, jid: str) -> Path:
    return Path(base) / "groupes" / re.sub(r"[^a-f0-9]", "", jid)


def fichier_zip(base: Path, jid: str) -> Path:
    return dossier(base, jid) / "export.zip"


def avancement(store, base: Path, jid: str) -> dict:
    """État d'un export, avec le nombre de fichiers déjà produits (images lues dans le fichier de progression)."""
    e = un(store, jid)
    if not e:
        return {}
    fait = e["fait"] or 0
    if e["etat"] == "en_cours":
        prog = dossier(base, jid) / "progression.txt"
        try:
            fait += sum(1 for _ in prog.open(encoding="utf-8"))
        except OSError:
            pass
    e["fait_total"] = min(fait, e["total"] or fait)
    e["pct"] = round(100 * e["fait_total"] / e["total"]) if e["total"] else (100 if e["etat"] == "pret" else 0)
    return e


def reprendre_au_demarrage(store) -> None:
    """Après un redémarrage du serveur, les exports qui tournaient sont marqués « interrompu »."""
    init(store)
    with store.lock:
        store.db.execute("UPDATE exports_groupes SET etat='interrompu', message=? WHERE etat='en_cours'",
                         ("Le serveur a redémarré pendant la préparation. Relancez l'export.",))
        store.db.commit()


def purger(store, base: Path, heures: int = DUREE_H) -> int:
    """Supprime les ZIP de plus de `heures` heures (et les dossiers de travail orphelins)."""
    init(store)
    limite = (datetime.now() - timedelta(hours=heures)).isoformat(timespec="seconds")
    n = 0
    for (jid,) in store.db.execute("SELECT id FROM exports_groupes WHERE etat!='en_cours' AND etat!='expire' "
                                   "AND cree_le < ?", (limite,)).fetchall():
        shutil.rmtree(dossier(base, jid), ignore_errors=True)
        _maj(store, jid, etat="expire")
        n += 1
    return n


# ------------------------------------------------------------------ sélection
def filtrer(cases: List[Case], province: str = "", zs: str = "", aire: str = "", statut: str = "",
            du: Optional[date] = None, au: Optional[date] = None) -> List[Case]:
    from core.pyramide import norm
    out = []
    for c in cases:
        if province and norm(c.province or "?") != norm(province):
            continue
        if zs and norm(c.zs or "?") != norm(zs):
            continue
        if aire and norm(c.aire_sante or "?") != norm(aire):
            continue
        if statut and (c.statut or "") != statut:
            continue
        d = date_ref(c)
        if (du or au) and d is None:
            continue
        if du and d < du:
            continue
        if au and d > au:
            continue
        out.append(c)
    return sorted(out, key=_ordre)


def _ordre(c: Case) -> tuple:
    return (c.province or "", c.zs or "", c.aire_sante or "", ident(c))


def nom_zip(perimetre: str, f: dict, jour: Optional[date] = None) -> str:
    morceaux = [f.get("province"), f.get("zs"), f.get("aire")] if any(f.get(k) for k in ("province", "zs", "aire")) \
        else [perimetre]
    return "E-Mapping_" + "_".join(slug(m) for m in morceaux if m) + f"_{(jour or date.today()):%Y-%m-%d}"


def planifier(cases: List[Case], contenus: List[str], racine: Path) -> dict:
    """Liste des images à produire, des narratifs à écrire et des chemins prévus pour chaque fiche."""
    images, narratifs, index = [], [], []
    vus: Dict[str, int] = {}
    cases = sorted(cases, key=_ordre)
    for c in cases:
        base = ident(c)
        vus[base] = vus.get(base, 0) + 1
        if vus[base] > 1:                      # deux fiches avec le même ID : pas d'écrasement
            base = f"{base}_{vus[base]}"
        sous = Path(slug(c.province)) / slug(c.zs)
        ligne = {"case": c, "fichiers": {}}
        for k in contenus:
            if k not in CONTENUS or k == "chains":
                continue
            dos, _lib, suf, _d = CONTENUS[k]
            if k == "narratif":
                p = racine / dos / sous / f"{base}_{suf}.docx"
                narratifs.append((c, p))
            else:
                p = racine / dos / sous / f"{base}_{suf}.png"
                images.append({"case": c.model_dump(mode="json"), "visual": k, "out": str(p)})
            ligne["fichiers"][k] = p
        index.append(ligne)
    if "chains" in contenus and cases:
        dos = CONTENUS["chains"][0]
        groupes: Dict[tuple, List[Case]] = {}
        for c in cases:
            groupes.setdefault((c.province or "", c.zs or ""), []).append(c)
        for (prov, zs), lot in sorted(groupes.items()):
            images.append(_chaine(lot, f"Province {prov or 'ND'} – ZS {zs or 'ND'}",
                                  racine / dos / f"{slug(prov)}_{slug(zs)}_chaines.png"))
        if len(groupes) > 1:
            images.append(_chaine(cases, "Ensemble du périmètre", racine / dos / "00_Ensemble_chaines.png"))
    return {"images": images, "narratifs": narratifs, "index": index}


def _chaine(lot: List[Case], zone: str, out: Path) -> dict:
    return {"case": lot[0].model_dump(mode="json"), "visual": "chains", "out": str(out),
            "others": [c.model_dump(mode="json") for c in lot], "zone": zone, "focus": False}


# ------------------------------------------------------------------ index et lisez-moi
def ecrire_index(plan: dict, racine: Path, perimetre: str, echecs: set) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Index"
    cles = [k for k in CONTENUS if any(k in l["fichiers"] for l in plan["index"])]
    ws.append(["ID", "Province", "ZS", "AS", "Statut", "J0", "Date de confirmation",
               *[CONTENUS[k][1].split(" (")[0] for k in cles]])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
    for l in plan["index"]:
        c = l["case"]
        ws.append([c.code_cas or "ND", c.province or "ND", c.zs or "ND", c.aire_sante or "ND", c.statut or "ND",
                   c.debut_symptomes.strftime("%d/%m/%Y") if c.debut_symptomes else "ND",
                   c.date_confirmation.strftime("%d/%m/%Y") if c.date_confirmation else "ND",
                   *[("Échec" if str(l["fichiers"][k]) in echecs else
                      str(l["fichiers"][k].relative_to(racine))) if k in l["fichiers"] else "" for k in cles]])
    for col, w in zip("ABCDEFG", (24, 16, 18, 18, 11, 12, 14)):
        ws.column_dimensions[col].width = w
    for i in range(len(cles)):
        ws.column_dimensions[chr(ord("H") + i)].width = 48
    ws.freeze_panes = "A2"
    ws2 = wb.create_sheet("Contexte")
    for r in (("Périmètre", perimetre), ("Préparé le", datetime.now().strftime("%d/%m/%Y %H:%M")),
              ("Fiches", len(plan["index"])), ("Source", "E-Mapping DRC · SGI MVE 17")):
        ws2.append(list(r))
    out = racine / "Index.xlsx"
    wb.save(out)
    return out


def lisez_moi(racine: Path, perimetre: str, n: int, contenus: List[str], echecs: int) -> None:
    lignes = ["E-Mapping DRC · Téléchargement groupé", "",
              f"Périmètre : {perimetre}", f"Préparé le : {datetime.now():%d/%m/%Y %H:%M}", f"Fiches : {n}", "",
              "Contenu :"]
    lignes += [f"  {CONTENUS[k][0]} : {CONTENUS[k][1]}" for k in CONTENUS if k in contenus]
    lignes += ["  Index.xlsx : une ligne par fiche, avec le chemin de chaque fichier", "",
               "Les fichiers sont rangés par province puis par zone de santé et nommés par ID (N° EPID).",
               "Document à usage de la riposte : ne pas diffuser hors des équipes habilitées."]
    if echecs:
        lignes += ["", f"Attention : {echecs} fichier(s) n'ont pas pu être produits (voir « Échec » dans Index.xlsx)."]
    (racine / "LISEZMOI.txt").write_text("\n".join(lignes) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ lancement et exécution
def creer(store, username: str, cases: List[Case], contenus: List[str], nom: str, options: dict) -> str:
    init(store)
    plan_total = sum(1 for _ in cases) * len([k for k in contenus if k != "chains"])
    jid = secrets.token_hex(8)
    with store.lock:
        store.db.execute("INSERT INTO exports_groupes(id, username, cree_le, etat, total, fait, n_cas, nom, options) "
                         "VALUES(?,?,?,?,?,?,?,?,?)", (jid, username, _maintenant(), "en_cours", plan_total, 0,
                                                        len(cases), nom, json.dumps(options, ensure_ascii=False)))
        store.db.commit()
    return jid


def executer(store, base: Path, jid: str, cases: List[Case], contenus: List[str], perimetre: str, langue: str,
             rendre: Callable[[List[dict], Path], tuple], prevenir: Optional[Callable[[dict], None]] = None) -> None:
    """Produit le ZIP (appelé dans un fil d'exécution à part). `rendre(items, progression)` fait les images."""
    from core import langue as LG
    from core import modele_narratif
    LG.definir(langue)
    travail = dossier(base, jid)
    e = un(store, jid) or {}
    racine = travail / (e.get("nom") or "E-Mapping")
    try:
        shutil.rmtree(travail, ignore_errors=True)
        racine.mkdir(parents=True, exist_ok=True)
        plan = planifier(cases, contenus, racine)
        _maj(store, jid, total=len(plan["images"]) + len(plan["narratifs"]))
        echecs: set = set()
        for i, (c, p) in enumerate(plan["narratifs"], 1):
            p.parent.mkdir(parents=True, exist_ok=True)
            try:
                modele_narratif.generer_docx(p, c)
            except Exception:
                echecs.add(str(p))
            if i % 10 == 0:
                _maj(store, jid, fait=i)
        _maj(store, jid, fait=len(plan["narratifs"]))
        prog = travail / "progression.txt"
        if plan["images"]:
            for it in plan["images"]:
                Path(it["out"]).parent.mkdir(parents=True, exist_ok=True)
            rendre(plan["images"], prog)
            for it in plan["images"]:
                p = Path(it["out"])
                if not (p.exists() and p.stat().st_size > 0):
                    echecs.add(str(p))
        ecrire_index(plan, racine, perimetre, echecs)
        lisez_moi(racine, perimetre, len(cases), contenus, len(echecs))
        total = len(plan["images"]) + len(plan["narratifs"])
        if echecs and len(echecs) >= total:
            raise RuntimeError("Aucun fichier n'a pu être produit (moteur d'images indisponible sur ce serveur ?).")
        out = fichier_zip(base, jid)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(racine.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(travail).as_posix())
        shutil.rmtree(racine, ignore_errors=True)
        try:
            prog.unlink()
        except OSError:
            pass
        msg = (f"{len(echecs)} fichier(s) n'ont pas pu être produits (voir Index.xlsx)." if echecs else "")
        _maj(store, jid, etat="pret", fait=total, message=msg, fini_le=_maintenant())
    except Exception as exc:
        shutil.rmtree(racine, ignore_errors=True)
        _maj(store, jid, etat="echec", message=str(exc)[:300], fini_le=_maintenant())
    if prevenir:
        try:
            prevenir(un(store, jid) or {})
        except Exception:
            pass
