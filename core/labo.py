"""Laboratoire (menu réservé aux super-administrateurs) : lecture des données des laboratoires MVE et analyses.

Deux sortes de fichiers sont acceptées :
- le **tableau agrégé par site** du MSP (« Echantillons testés le JJ mois AAAA ») en PDF, Excel ou CSV :
  une ligne par site, reçus / testés / en cours puis Nouveaux, Reprélèvements et Décès (négatif, positif) ;
- la **liste linéaire** du laboratoire (Excel ou CSV) : une ligne par échantillon. Les colonnes sont reconnues
  par mots-clés et par leurs valeurs (date de réception, date du résultat, province, zone de santé, aire de santé,
  site, type sang / swab, nouveau prélèvement / reprélèvement, vivant / décès, résultat).

Aucun nom, téléphone ni adresse n'est lu ni gardé : seules les colonnes ci-dessus sont retenues, et le fichier
téléversé n'est pas conservé. Tout est ramené à des enregistrements `Rec` (un échantillon, ou n échantillons
identiques pour le tableau agrégé), sur lesquels toutes les analyses sont calculées.

Les données de la liste linéaire remplacent celles du tableau agrégé pour les jours qu'elle couvre.
"""
from __future__ import annotations

import csv
import io
import json
import re
import threading
import unicodedata
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SITES_CSV = ROOT / "config" / "labo_sites.csv"

NOUVEAU, REPREL, ND = "Nouveau", "Reprélèvement", "ND"
VIVANT, DECES = "Vivant", "Décès"
SANG, SWAB, AUTRE = "Sang", "Swab", "Autre"
POSITIF, NEGATIF, INDET, EN_COURS = "Positif", "Négatif", "Indéterminé", "En cours"

INDICATEURS = ("recus", "analyses", "positifs", "encours")
_lock = threading.Lock()


# --------------------------------------------------------------------------- utilitaires
def norm(s) -> str:
    """Majuscules sans accents ni ponctuation (comparaison des en-têtes et des valeurs)."""
    s = unicodedata.normalize("NFKD", str(s if s is not None else "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Za-z0-9+]+", " ", s).upper().split())


MOIS = {"JANVIER": 1, "FEVRIER": 2, "MARS": 3, "AVRIL": 4, "MAI": 5, "JUIN": 6, "JUILLET": 7, "AOUT": 8,
        "SEPTEMBRE": 9, "OCTOBRE": 10, "NOVEMBRE": 11, "DECEMBRE": 12,
        "JANUARY": 1, "FEBRUARY": 2, "MARCH": 3, "APRIL": 4, "MAY": 5, "JUNE": 6, "JULY": 7, "AUGUST": 8,
        "SEPTEMBER": 9, "OCTOBER": 10, "NOVEMBER": 11, "DECEMBER": 12}


def date_dans_texte(texte: str) -> Optional[date]:
    """« le 21 Décembre 2026 », « 21/12/2026 », « 2026-12-21 », « 21122026 » (nom de fichier)."""
    t = norm(texte)
    m = re.search(r"\b(\d{1,2}) (" + "|".join(MOIS) + r") (\d{4})\b", t)
    if m:
        try:
            return date(int(m.group(3)), MOIS[m.group(2)], int(m.group(1)))
        except ValueError:
            pass
    s = str(texte or "")
    for rx, ordre in ((r"(\d{4})[-_/.](\d{1,2})[-_/.](\d{1,2})", "ymd"), (r"(\d{1,2})[-_/.](\d{1,2})[-_/.](\d{4})", "dmy"),
                      (r"(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)", "dmy")):
        m = re.search(rx, s)
        if m:
            a, b, c = (int(x) for x in m.groups())
            try:
                return date(a, b, c) if ordre == "ymd" else date(c, b, a)
            except ValueError:
                continue
    return None


def lire_date(v) -> Optional[date]:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < float(v) < 80000:       # numéro de série Excel
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S"):
        for cand in (s, s[:19], s[:16], s[:10]):
            try:
                return datetime.strptime(cand.strip(), fmt).date()
            except ValueError:
                continue
    return date_dans_texte(s)


# --------------------------------------------------------------------------- enregistrement
@dataclass
class Rec:
    """Un échantillon (liste linéaire) ou n échantillons identiques (tableau agrégé)."""
    recu: str                       # date de réception (ISO)
    resultat_le: str = ""           # date du résultat (ISO) ; vide si en cours
    province: str = ""
    zs: str = ""
    aire: str = ""
    site: str = ""
    cat: str = ND                   # Nouveau / Reprélèvement / ND
    statut: str = ND                # Vivant / Décès / ND
    typ: str = ND                   # Sang / Swab / Autre / ND
    res: str = EN_COURS             # Positif / Négatif / Indéterminé / En cours
    n: int = 1
    source: str = "liste"           # liste / agregat

    @property
    def d_recu(self) -> Optional[date]:
        return date.fromisoformat(self.recu) if self.recu else None

    @property
    def d_res(self) -> Optional[date]:
        return date.fromisoformat(self.resultat_le) if self.resultat_le else None


# --------------------------------------------------------------------------- sites de laboratoire
def sites() -> Dict[str, Tuple[str, str]]:
    """Site de laboratoire → (province, zone de santé) d'après config/labo_sites.csv (ZS vide : province seule)."""
    out = {}
    try:
        for row in csv.DictReader(io.StringIO(SITES_CSV.read_text("utf-8")), delimiter=";"):
            out[norm(row.get("site"))] = ((row.get("province") or "").strip(), (row.get("zone_sante") or "").strip())
    except OSError:
        pass
    return out


def rattacher_site(province: str, site: str) -> Tuple[str, str]:
    """Province et zone de santé de référence d'un site (liste des sites, sinon un nom de site égal à une ZS)."""
    from core import pyramide
    pyr = pyramide.get()
    p = pyr.canonical(province)[0] if province else ""
    connu = sites().get(norm(site))
    if connu:
        p2, z = connu
        return (p2 or p), z
    for k in (site, re.sub(r"^(LPSP|HGR|CS|CSR|ISTM|LABO|LABORATOIRE)\s+", "", site, flags=re.I)):
        pp, zz, _ = pyr.canonical(p, k)
        if zz in pyr.zones(pp):
            return pp, zz
    return p, ""


# --------------------------------------------------------------------------- tableau agrégé (PDF, Excel, CSV)
_NUM = re.compile(r"^-?\d+(?:[.,]\d+)?%?$")


def _nombre(tok) -> Optional[float]:
    if isinstance(tok, (int, float)):
        return float(tok)
    s = str(tok).strip().rstrip("%").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _province_en_tete(prefixe: str) -> Tuple[str, str]:
    """« Haut-Uele(3) Isiro » → (Haut-Uele, Isiro) ; « Nord-Kivu (5) » → (Nord-Kivu, '') ; « LPSP Bunia » → ('', …)."""
    from core import pyramide
    pyr = pyramide.get()
    provs = set(pyr.provinces())
    s = re.sub(r"\(\s*\d+\s*\)", " ", prefixe)
    mots = s.split()
    for k in (3, 2, 1):
        if len(mots) < k:
            continue
        cand = " ".join(mots[:k])
        p = pyr.canonical(cand)[0]
        if p in provs:
            reste = mots[k:]
            if reste and re.fullmatch(r"\d+", reste[0]):        # « Ituri 16 »
                reste = reste[1:]
            return p, " ".join(reste)
    return "", s.strip()


def lignes_agregat(lignes: Iterable[List], jour: date) -> Tuple[List[Rec], dict]:
    """Lignes du tableau (liste de jetons) → enregistrements agrégés du jour.

    Une ligne de site se termine par 15 nombres : reçus, testés, en cours puis, pour Nouveaux, Reprélèvements
    et Décès : négatif, positif, total, positivité. La province est lue en tête de ligne ou sur une ligne seule."""
    recs: List[Rec] = []
    province = ""
    info = {"sites": 0, "total_general": None, "ecarts": []}
    for toks in lignes:
        toks = [t for t in toks if t is not None and str(t).strip() != ""]
        if not toks:
            continue
        nums: List[float] = []
        i = len(toks)
        while i > 0 and _nombre(toks[i - 1]) is not None and (isinstance(toks[i - 1], (int, float))
                                                              or _NUM.match(str(toks[i - 1]).strip())):
            nums.insert(0, _nombre(toks[i - 1]))
            i -= 1
        prefixe = " ".join(str(t).strip() for t in toks[:i])
        if len(nums) < 15:
            if prefixe and not nums or (len(nums) == 1 and prefixe):
                p, _reste = _province_en_tete(prefixe + (" " + str(int(nums[0])) if nums else ""))
                if p:
                    province = p
            continue
        nums = nums[-15:]
        if "TOTAL" in norm(prefixe):
            info["total_general"] = int(nums[0])
            continue
        p, site = _province_en_tete(prefixe)
        if p:
            province = p
        site = site or prefixe
        if not site:
            continue
        recus, testes, encours = (int(round(x)) for x in nums[:3])
        groupes = [(NOUVEAU, VIVANT, nums[3:7]), (REPREL, VIVANT, nums[7:11]), (NOUVEAU, DECES, nums[11:15])]
        prov, zs = rattacher_site(province, site)
        d = jour.isoformat()
        somme = 0
        for cat, statut, g in groupes:
            neg, pos = int(round(g[0])), int(round(g[1]))
            somme += neg + pos
            for res, n in ((NEGATIF, neg), (POSITIF, pos)):
                if n:
                    recs.append(Rec(d, d, prov, zs, "", site, cat, statut, ND, res, n, "agregat"))
        if encours:
            recs.append(Rec(d, "", prov, zs, "", site, ND, ND, ND, EN_COURS, encours, "agregat"))
        if not recus:          # site sans échantillon ce jour : gardé (ligne à zéro du tableau)
            recs.append(Rec(d, d, prov, zs, "", site, NOUVEAU, VIVANT, ND, NEGATIF, 0, "agregat"))
        if somme != testes or testes + encours != recus:
            info["ecarts"].append(site)
            reste = recus - somme - encours
            if reste > 0:     # reçus non ventilés : comptés comme analysés sans précision
                recs.append(Rec(d, d, prov, zs, "", site, ND, ND, ND, INDET, reste, "agregat"))
        info["sites"] += 1
    return recs, info


def texte_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def _tableau_texte(texte: str) -> List[List[str]]:
    return [ln.split() for ln in texte.splitlines()]


# --------------------------------------------------------------------------- liste linéaire
def _cls_typ(v) -> Optional[str]:
    t = norm(v)
    if not t:
        return None
    if re.search(r"\b(SANG|SANGUIN|SERUM|PLASMA|EDTA|TUBE|SG)\b", t):
        return SANG
    if re.search(r"\b(SWAB|ECOUVILLON\w*|ECOUV|BUCCAL|ORAL|NASO\w*|OROPHARYNG\w*|SALIVE)\b", t):
        return SWAB
    if re.search(r"\b(URINE|SPERME|LAIT|LCR|AUTRE|BIOPSIE)\b", t):
        return AUTRE
    return None


def _cls_cat(v) -> Optional[str]:
    t = norm(v)
    if not t:
        return None
    if re.search(r"\bRE ?PREL\w*|\bREPRELEV\w*|\b2E\b|\bCONTROLE\b|\bSUIVI\b|\bSORTIE\b", t):
        return REPREL
    if re.search(r"\bNOUV\w*|\bINITIAL\w*|\b1ER\b|\bPREMIER\w*|\bNP\b", t):
        return NOUVEAU
    return None


def _cls_statut(v) -> Optional[str]:
    t = norm(v)
    if not t:
        return None
    if re.search(r"\bDECE\w*|\bDCD\b|\bMORT\w*|\bCADAVRE\b|\bPOST MORTEM\b", t):
        return DECES
    if re.search(r"\bVIVANT\w*|\bVIV\b|\bALIVE\b", t):
        return VIVANT
    return None


def _cls_res(v) -> Optional[str]:
    t = norm(v)
    if not t:
        return EN_COURS
    if re.search(r"\bNON DETECTE\w*|\bNEG\w*|\bNOT DETECTED\b|^-$", t):
        return NEGATIF
    if re.search(r"\bPOS\w*|\bDETECTE\w*|\bDETECTED\b|^\+$", t):
        return POSITIF
    if re.search(r"\bEN COURS\b|\bATTENTE\b|\bPENDING\b|\bNON ANALYSE\b", t):
        return EN_COURS
    if re.search(r"\bINVALIDE?\b|\bINDETERMIN\w*|\bERREUR\b|\bREJET\w*|\bNON CONCLUANT\b|\bINCONCLU\w*", t):
        return INDET
    return None


# colonnes : (clé, mots exigés dans l'en-tête (un des groupes), mots exclus)
_COLONNES = {
    "recu": ([("DATE", "RECEPTION"), ("DATE", "RECU"), ("RECU", "LE"), ("DATE", "PRELEVEMENT"), ("DATE", "ARRIVEE")], ()),
    "resultat_le": ([("DATE", "RESULTAT"), ("DATE", "ANALYSE"), ("DATE", "TEST"), ("DATE", "RENDU")], ()),
    "province": ([("PROVINCE",), ("DPS",)], ("LABO",)),
    "zs": ([("ZONE", "SANTE"), ("ZS",)], ("AIRE",)),
    "aire": ([("AIRE", "SANTE"), ("AS",)], ()),
    "site": ([("LABORATOIRE",), ("LABO",), ("SITE",)], ("DATE",)),
    "typ": ([("TYPE", "ECHANTILLON"), ("NATURE",), ("SPECIMEN",), ("ECHANTILLON",), ("TYPE", "PRELEVEMENT")], ("DATE", "CODE", "NUMERO", "ID")),
    "cat": ([("REPRELEVEMENT",), ("NOUVEAU",), ("CATEGORIE",), ("TYPE", "PRELEVEMENT"), ("PRELEVEMENT",)], ("DATE",)),
    "statut": ([("STATUT",), ("VIVANT",), ("DECES",), ("ETAT",), ("ISSUE",)], ("DATE",)),
    "res": ([("RESULTAT",), ("PCR",), ("GENEXPERT",), ("INTERPRETATION",), ("CONCLUSION",)], ("DATE",)),
}
_CLASSEURS = {"typ": _cls_typ, "cat": _cls_cat, "statut": _cls_statut, "res": _cls_res}


def _entete_ok(h: str, cle: str) -> bool:
    groupes, exclus = _COLONNES[cle]
    mots = set(h.split())
    if any(x in mots for x in exclus):
        return False
    return any(all(m in mots or (len(m) > 4 and m in h) for m in g) for g in groupes)


def _choisir_colonnes(entetes: List[str], lignes: List[List]) -> Dict[str, int]:
    H = [norm(h) for h in entetes]
    pris: Dict[str, int] = {}
    utilises = set()
    for cle in ("recu", "resultat_le", "province", "zs", "aire", "site"):
        for j, h in enumerate(H):
            if j not in utilises and h and _entete_ok(h, cle):
                pris[cle] = j
                utilises.add(j)
                break
    # colonnes reconnues par leurs valeurs (et l'en-tête en appui)
    echant = lignes[:400]
    for cle in ("res", "statut", "cat", "typ"):
        f = _CLASSEURS[cle]
        meilleur, score = None, 0.0
        for j, h in enumerate(H):
            if j in utilises:
                continue
            vals = [r[j] for r in echant if j < len(r) and r[j] not in (None, "")]
            if not vals:
                continue
            ok = sum(1 for v in vals if f(v) not in (None, EN_COURS) or (cle == "res" and f(v) == EN_COURS))
            part = ok / len(vals)
            bonus = 0.35 if _entete_ok(h, cle) else 0.0
            if part + bonus > score and (part >= 0.6 or (bonus and part >= 0.3)):
                meilleur, score = j, part + bonus
        if meilleur is not None:
            pris[cle] = meilleur
            utilises.add(meilleur)
    return pris


def _rangee_entete(rows: List[List]) -> int:
    best, best_n = -1, 0
    for i, r in enumerate(rows[:20]):
        H = [norm(x) for x in r]
        n = sum(1 for cle in _COLONNES for h in H if h and _entete_ok(h, cle))
        if n > best_n:
            best, best_n = i, n
    return best if best_n >= 3 else -1


def lignes_liste(rows: List[List]) -> Tuple[List[Rec], dict]:
    """Liste linéaire (première ligne d'en-têtes reconnue) → un enregistrement par échantillon."""
    i = _rangee_entete(rows)
    if i < 0:
        return [], {"erreur": "en-têtes non reconnus"}
    entetes, corps = [str(x or "") for x in rows[i]], rows[i + 1:]
    col = _choisir_colonnes(entetes, corps)
    if "res" not in col or ("recu" not in col and "resultat_le" not in col):
        return [], {"erreur": "colonnes du résultat ou des dates introuvables", "colonnes": col}
    from core import pyramide
    pyr = pyramide.get()
    recs, sans_date = [], 0

    def v(r, k):
        j = col.get(k)
        return r[j] if j is not None and j < len(r) else None
    for r in corps:
        if not any(x not in (None, "") for x in r):
            continue
        dr, dres = lire_date(v(r, "recu")), lire_date(v(r, "resultat_le"))
        res = _cls_res(v(r, "res")) or INDET
        if res == EN_COURS:
            dres = None
        elif not dres:
            dres = dr
        dr = dr or dres
        if not dr:
            sans_date += 1
            continue
        p, z, a = pyr.canonical(str(v(r, "province") or "").strip(), str(v(r, "zs") or "").strip(),
                                str(v(r, "aire") or "").strip())
        site = str(v(r, "site") or "").strip()
        if not p and site:
            p, z = rattacher_site("", site)
        recs.append(Rec(dr.isoformat(), dres.isoformat() if dres else "", p, z, a, site,
                        _cls_cat(v(r, "cat")) or ND, _cls_statut(v(r, "statut")) or ND, _cls_typ(v(r, "typ")) or ND,
                        res, 1, "liste"))
    noms = {k: entetes[j] for k, j in col.items()}
    return recs, {"colonnes": noms, "sans_date": sans_date}


# --------------------------------------------------------------------------- lecture d'un fichier téléversé
def _rangees_excel(data: bytes) -> List[Tuple[str, List[List]]]:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        out.append((ws.title, rows))
    wb.close()
    return out


def _rangees_csv(data: bytes) -> List[List]:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            txt = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dial = csv.Sniffer().sniff(txt[:4000], delimiters=";,\t")
    except csv.Error:
        dial = csv.excel
        dial.delimiter = ";" if txt.count(";") > txt.count(",") else ","
    return [list(r) for r in csv.reader(io.StringIO(txt), dial)]


def _est_agregat(rows: List[List]) -> bool:
    t = " ".join(norm(x) for r in rows[:15] for x in r if x not in (None, ""))
    return ("RECUS" in t or "RECU" in t) and "TESTES" in t and "POSITIF" in t


def lire_fichier(nom: str, data: bytes, jour: Optional[date] = None) -> dict:
    """Reconnaît et lit un fichier. Retour : {sorte: 'agregat'|'liste', recs, jour, info} ; ValueError si illisible."""
    ext = Path(nom).suffix.lower()
    if ext == ".pdf":
        texte = texte_pdf(data)
        j = date_dans_texte(texte) or date_dans_texte(nom) or jour
        if not j:
            raise ValueError("Date du tableau introuvable : indiquez-la dans le champ « Date ».")
        recs, info = lignes_agregat(_tableau_texte(texte), j)
        if not recs and not info["sites"]:
            raise ValueError("Aucune ligne de site reconnue dans le PDF (tableau « Echantillons testés »).")
        return {"sorte": "agregat", "recs": recs, "jour": j, "info": info}
    if ext in (".xlsx", ".xlsm"):
        feuilles = _rangees_excel(data)
    elif ext in (".csv", ".txt"):
        feuilles = [("csv", _rangees_csv(data))]
    else:
        raise ValueError("Format non pris en charge : PDF, Excel (.xlsx) ou CSV.")
    agr = [(t, r) for t, r in feuilles if _est_agregat(r)]
    if agr:
        texte = " ".join(str(x) for _t, r in agr for row in r[:6] for x in row if x not in (None, ""))
        j = date_dans_texte(texte) or date_dans_texte(nom) or jour
        if not j:
            raise ValueError("Date du tableau introuvable : indiquez-la dans le champ « Date ».")
        recs, info = [], {"sites": 0, "total_general": None, "ecarts": []}
        for _t, rows in agr:
            r_, i_ = lignes_agregat(rows, j)
            recs += r_
            info["sites"] += i_["sites"]
            info["ecarts"] += i_["ecarts"]
            info["total_general"] = i_["total_general"] if i_["total_general"] is not None else info["total_general"]
        return {"sorte": "agregat", "recs": recs, "jour": j, "info": info}
    meilleur = None
    for t, rows in feuilles:
        recs, info = lignes_liste(rows)
        if recs and (not meilleur or len(recs) > len(meilleur["recs"])):
            meilleur = {"sorte": "liste", "recs": recs, "jour": None, "info": info, "feuille": t}
    if not meilleur:
        raise ValueError("Fichier non reconnu : ni tableau « Echantillons testés » ni liste linéaire "
                         "(colonnes attendues : date de réception, résultat, province, zone de santé…).")
    return meilleur


# --------------------------------------------------------------------------- stockage
def dossier() -> Path:
    from core.paths import data_dir
    d = data_dir() / "laboratoire"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ecrire(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), "utf-8")
    tmp.replace(path)


def _lire(path: Path, defaut):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return defaut


def enregistrer(lu: dict, nom_fichier: str, auteur: str) -> dict:
    """Garde le résultat de la lecture (jamais le fichier) et note le dépôt dans le journal."""
    d = dossier()
    with _lock:
        if lu["sorte"] == "liste":
            _ecrire(d / "liste.json", [asdict(r) for r in lu["recs"]])
            jours = sorted({r.recu for r in lu["recs"]})
            resume = {"lignes": len(lu["recs"]), "du": jours[0] if jours else "", "au": jours[-1] if jours else ""}
        else:
            agr = _lire(d / "agregats.json", {})
            agr[lu["jour"].isoformat()] = [asdict(r) for r in lu["recs"]]
            _ecrire(d / "agregats.json", agr)
            resume = {"jour": lu["jour"].isoformat(), "sites": lu["info"].get("sites", 0),
                      "echantillons": sum(r.n for r in lu["recs"])}
        jr = _lire(d / "journal.json", [])
        jr.append({"quand": datetime.now().strftime("%Y-%m-%d %H:%M"), "qui": auteur, "fichier": Path(nom_fichier).name[:120],
                   "sorte": lu["sorte"], **resume})
        _ecrire(d / "journal.json", jr[-200:])
    return resume


def journal() -> List[dict]:
    return list(reversed(_lire(dossier() / "journal.json", [])))


def supprimer_jour(jour: str) -> bool:
    d = dossier()
    with _lock:
        agr = _lire(d / "agregats.json", {})
        if jour in agr:
            del agr[jour]
            _ecrire(d / "agregats.json", agr)
            return True
    return False


def tous() -> List[Rec]:
    """Liste linéaire + tableaux agrégés des jours qu'elle ne couvre pas."""
    d = dossier()
    liste = [Rec(**x) for x in _lire(d / "liste.json", [])]
    jours_liste = {r.recu for r in liste}
    du, au = (min(jours_liste), max(jours_liste)) if jours_liste else ("", "")
    out = list(liste)
    for j, recs in sorted(_lire(d / "agregats.json", {}).items()):
        if du and du <= j <= au:
            continue
        out += [Rec(**x) for x in recs]
    return out


def jours_agregats() -> List[str]:
    return sorted(_lire(dossier() / "agregats.json", {}))


# --------------------------------------------------------------------------- analyses
def bornes(recs: List[Rec]) -> Tuple[Optional[date], Optional[date]]:
    ds = [r.d_recu for r in recs if r.recu] + [r.d_res for r in recs if r.resultat_le]
    return (min(ds), max(ds)) if ds else (None, None)


def dans(r: Rec, ind: str, du: date, au: date) -> bool:
    """L'échantillon compte-t-il pour l'indicateur sur la période ?"""
    dr, dres = r.d_recu, r.d_res
    if ind == "recus":
        return bool(dr and du <= dr <= au)
    if ind == "encours":
        return bool(dr and du <= dr <= au and (r.res == EN_COURS or (dres and dres > au)))
    d = dres or dr
    if not d or not (du <= d <= au) or r.res == EN_COURS:
        return False
    return ind == "analyses" or (ind == "positifs" and r.res == POSITIF)


def filtrer(recs: List[Rec], province: str = "", zs: str = "") -> List[Rec]:
    from core.lieux import cle
    out = recs
    if province:
        out = [r for r in out if cle(r.province) == cle(province)]
    if zs:
        out = [r for r in out if cle(r.zs) == cle(zs)]
    return out


@dataclass
class Bloc:
    """Un indicateur sur la période : total, matrice catégorie × type, décès, par jour, par province."""
    ind: str
    total: int = 0
    matrice: Dict[str, Dict[str, int]] = field(default_factory=dict)     # cat → typ → n
    deces: int = 0
    par_jour: Dict[str, Dict[str, int]] = field(default_factory=dict)    # jour → cat → n
    par_province: Dict[str, Dict[str, int]] = field(default_factory=dict)  # province → cat → n

    def cats(self) -> List[str]:
        return [c for c in (NOUVEAU, REPREL, ND) if any(self.matrice.get(c, {}).values())]

    def typs(self) -> List[str]:
        return [t for t in (SANG, SWAB, AUTRE, ND) if any(self.matrice.get(c, {}).get(t, 0) for c in self.matrice)]


def bloc(recs: List[Rec], ind: str, du: date, au: date) -> Bloc:
    b = Bloc(ind)
    for r in recs:
        if not dans(r, ind, du, au):
            continue
        b.total += r.n
        b.matrice.setdefault(r.cat, {}).setdefault(r.typ, 0)
        b.matrice[r.cat][r.typ] += r.n
        if r.statut == DECES:
            b.deces += r.n
        j = r.recu if ind in ("recus", "encours") else (r.resultat_le or r.recu)
        b.par_jour.setdefault(j, {}).setdefault(r.cat, 0)
        b.par_jour[j][r.cat] += r.n
        p = r.province or "?"
        b.par_province.setdefault(p, {}).setdefault(r.cat, 0)
        b.par_province[p][r.cat] += r.n
    return b


def positivite(pos: int, ana: int) -> Optional[float]:
    return round(100.0 * pos / ana, 1) if ana else None


@dataclass
class LigneTableau:
    province: str
    site: str
    recus: int = 0
    testes: int = 0
    encours: int = 0
    g: Dict[str, List[int]] = field(default_factory=lambda: {"nouv": [0, 0], "repr": [0, 0], "dcd": [0, 0]})  # [nég, pos]


def _groupe(r: Rec) -> Optional[str]:
    if r.statut == DECES:
        return "dcd"
    if r.cat == REPREL:
        return "repr"
    if r.cat == NOUVEAU:
        return "nouv"
    return None


def tableau(recs: List[Rec], du: date, au: date) -> Tuple[List[LigneTableau], LigneTableau, str]:
    """Tableau au format du MSP : une ligne par site (ou par zone de santé si la liste n'a pas de site)."""
    avec_site = any(r.site for r in recs)
    lignes: Dict[Tuple[str, str], LigneTableau] = {}

    def L(r: Rec) -> LigneTableau:
        k = (r.province or "?", (r.site if avec_site else r.zs) or "?")
        if k not in lignes:
            lignes[k] = LigneTableau(*k)
        return lignes[k]
    for r in recs:
        if dans(r, "recus", du, au):
            L(r).recus += r.n
        if dans(r, "encours", du, au):
            L(r).encours += r.n
        if dans(r, "analyses", du, au):
            x = L(r)
            x.testes += r.n
            g = _groupe(r)
            if g and r.res in (NEGATIF, POSITIF):
                x.g[g][1 if r.res == POSITIF else 0] += r.n
    tot = LigneTableau("", "TOTAL GÉNÉRAL")
    for x in lignes.values():
        tot.recus += x.recus
        tot.testes += x.testes
        tot.encours += x.encours
        for k in tot.g:
            tot.g[k][0] += x.g[k][0]
            tot.g[k][1] += x.g[k][1]
    ordre = _ordre_sites()
    rows = sorted(lignes.values(), key=lambda x: (ordre.get(norm(x.province), (99,))[0], x.province,
                                                  ordre.get(norm(x.site), (99, 999))[1], x.site))
    return rows, tot, ("site" if avec_site else "zs")


def _ordre_sites() -> Dict[str, Tuple[int, int]]:
    """Ordre du tableau du MSP (provinces puis sites, comme dans config/labo_sites.csv)."""
    out, provs = {}, []
    for i, (k, (p, _z)) in enumerate(sites().items()):
        if norm(p) not in provs:
            provs.append(norm(p))
        out[k] = (provs.index(norm(p)), i)
        out.setdefault(norm(p), (provs.index(norm(p)), 0))
    return out


def par_lieu(recs: List[Rec], ind: str, du: date, au: date, niveau: str) -> Dict[Tuple[str, ...], int]:
    """Comptes par province (« national »), par (province, ZS) ou par (ZS, aire)."""
    from core.lieux import cle
    out: Dict[Tuple[str, ...], int] = defaultdict(int)
    for r in recs:
        if not dans(r, ind, du, au):
            continue
        if niveau == "national":
            k = (cle(r.province),)
        elif niveau == "province":
            k = (cle(r.zs),)
        else:
            k = (cle(r.zs), cle(r.aire))
        if all(k):
            out[k] += r.n
    return dict(out)


def non_localises(recs: List[Rec], ind: str, du: date, au: date, niveau: str) -> int:
    n = 0
    for r in recs:
        if dans(r, ind, du, au):
            if (niveau == "national" and not r.province) or (niveau == "province" and not r.zs) or \
               (niveau == "zone" and not r.aire):
                n += r.n
    return n
