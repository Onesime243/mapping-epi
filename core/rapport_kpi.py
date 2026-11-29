"""Rapport d'évaluation des KPI (PowerPoint) : tous les indicateurs par pilier, la complétude par zone de santé et par
aire de santé, généré à la demande pour une période choisie dans le calendrier.

Calcul en direct sur les fiches du périmètre du compte (mêmes règles que les tableaux de bord) : une donnée inconnue
reste « ND », jamais 0 ; aucun nom ni identifiant de cas n'apparaît dans le rapport (seulement des agrégats).
Les cibles se règlent dans config/cibles_kpi.json.
"""
from __future__ import annotations

import io
import json
import re
import statistics as st
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core import rules
from core import tableaux as TBX
from core.langue import tr, trf
from core.models import Case
from core.piliers import Graphique, pilier_action

ROOT = Path(__file__).resolve().parent.parent

# couleurs (mêmes que le tableau de bord)
ACC = "1F5FA8"
ENCRE = "1B2430"
GRIS = "5F6B7A"
LIGNE = "DDE3EA"
DOUX = "F4F7FA"
STATUTS = {"ok": ("Atteint", "1E8E3E", "E6F4EA"), "warn": ("À surveiller", "8A5A00", "FDF3D7"),
           "ko": ("Non atteint", "C62828", "FBE9E9"), "nd": ("ND", "5F6B7A", "EEF1F5"), "info": ("Suivi", "5F6B7A", "FFFFFF")}

PILIERS = [("surveillance", "Surveillance et investigation"), ("contacts", "Contacts et vaccination"),
           ("labo", "Laboratoire et prise en charge"), ("pci", "Prévention et contrôle des infections (PCI)"),
           ("actions", "Actions et coordination"), ("completude", "Complétude des fiches")]

RECOMMANDATIONS = {
    "d_notif": "Raccourcir le délai de notification : alerte immédiate par les relais communautaires et les structures.",
    "d_iso": "Accélérer l'isolement : renforcer le transport des cas suspects et la disponibilité des lits.",
    "d_conf": "Accélérer la confirmation : acheminement des échantillons et rendu des résultats.",
    "lien_connu": "Compléter l'investigation du lien épidémiologique pour chaque cas confirmé.",
    "contact_connu": "Renforcer le listage et le suivi des contacts : trop de cas n'étaient pas connus comme contacts.",
    "source_id": "Identifier le cas source (ID) lors de l'investigation des cas connus comme contacts.",
    "cas_avec_ct": "Lister les contacts de chaque cas dès l'investigation.",
    "ct_suivis": "Rattraper les contacts non suivis (recherche active, relais communautaires).",
    "ct_vaccines": "Étendre la vaccination en anneau aux contacts éligibles.",
    "dhis2": "Harmoniser les numéros EPID avec la liste linéaire DHIS2.",
    "d_lab": "Réduire le délai prélèvement → résultat (acheminement, capacité du laboratoire).",
    "prel_date": "Renseigner systématiquement la date de prélèvement.",
    "isoles": "Renseigner et assurer l'isolement de chaque cas confirmé.",
    "deces_comm": "Réduire les décès communautaires : détection plus précoce et référence rapide.",
    "eds": "Garantir un enterrement digne et sécurisé pour chaque décès.",
    "pci_ok": "Achever la décontamination des sites identifiés.",
    "cas_avec_pci": "Renseigner les sites à décontaminer pour chaque cas.",
    "actions_faites": "Assurer le suivi des actions planifiées jusqu'à leur réalisation.",
    "actions_retard": "Relancer les responsables des actions dont l'échéance est dépassée.",
    "compl_moy": "Compléter les fiches : cibler les champs les plus souvent manquants.",
    "fiches_90": "Accompagner les zones dont les fiches sont peu complètes (supervision, formation).",
}


def cibles() -> dict:
    try:
        c = json.loads((ROOT / "config" / "cibles_kpi.json").read_text(encoding="utf-8"))
        return {k: v for k, v in c.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------------------
# calcul
# ---------------------------------------------------------------------------
@dataclass
class KPI:
    cle: str
    pilier: str
    libelle: str
    valeur: Optional[float]
    unite: str = ""            # "%", "j", "h" ou ""
    precedent: Optional[float] = None
    detail: str = ""           # numérateur / dénominateur
    cible: Optional[dict] = None

    @property
    def statut(self) -> str:
        if not self.cible:
            return "info"
        if self.valeur is None:
            return "nd"
        c, a, s = self.cible["cible"], self.cible["alerte"], self.cible.get("sens", "min")
        if s == "max":
            return "ok" if self.valeur <= c else ("warn" if self.valeur <= a else "ko")
        return "ok" if self.valeur >= c else ("warn" if self.valeur >= a else "ko")

    def cible_txt(self) -> str:
        if not self.cible:
            return "-"
        signe = "≤" if self.cible.get("sens") == "max" else "≥"
        return f"{signe} {fmt(self.cible['cible'], self.unite)}"


def fmt(v: Optional[float], unite: str = "") -> str:
    if v is None:
        return "ND"
    t = f"{v:.0f}" if abs(v - round(v)) < 0.05 else f"{v:.1f}".replace(".", ",")
    return t + {"%": " %", "j": " j", "h": " h"}.get(unite, "")


def _pct(a, b) -> Optional[float]:
    return round(100 * a / b, 1) if b else None


def jour(c: Case) -> Optional[date]:
    return c.date_confirmation or c.date_notification or c.debut_symptomes


def selection(cases: List[Case], debut: date, fin: date) -> List[Case]:
    """Même règle que les tableaux de bord : date de confirmation, à défaut de notification, puis de début des signes."""
    return [c for c in cases if not c.exemple() and (not jour(c) or debut <= jour(c) <= fin)]


def _norm_manquant(m: str) -> str:
    return re.sub(r"\d+", "n", m)


def _lignes(cases: List[Case], ref: date) -> List[dict]:
    out = []
    for c in cases:
        l = TBX._ligne(c, ref)
        sc, manq = rules.completeness(c)
        l["compl"], l["manq"] = sc, [_norm_manquant(m) for m in manq]
        acts = [a for a in c.actions if a.texte.strip()]
        l["a_tot"] = len(acts)
        l["a_fait"] = sum(1 for a in acts if a.statut == "Fait")
        l["a_retard"] = sum(1 for a in acts if a.statut != "Fait" and a.echeance and a.echeance < ref)
        l["a_pil"] = Counter(pilier_action(a) for a in acts)
        l["a_pil_fait"] = Counter(pilier_action(a) for a in acts if a.statut == "Fait")
        out.append(l)
    return out


def _med(v) -> Optional[float]:
    v = [x for x in v if x is not None]
    return round(st.median(v), 1) if v else None


def _kpis(L: List[dict]) -> Dict[str, Tuple[Optional[float], str]]:
    """Valeur et détail (numérateur / dénominateur) de chaque KPI à cible, sur un ensemble de lignes."""
    n = len(L)
    v = lambda k: [l[k] for l in L if l[k] is not None]   # noqa: E731
    K: Dict[str, Tuple[Optional[float], str]] = {}
    for k in ("d_notif", "d_iso", "d_conf"):
        K[k] = (_med(l[k] for l in L), trf("médiane sur {n} fiches datées", n=len(v(k))))
    K["d_lab"] = (_med(l["d_lab"] for l in L), trf("médiane sur {n} prélèvements", n=len(v("d_lab"))))
    connu = sum(1 for l in L if l["lien"] != "Inconnu")
    K["lien_connu"] = (_pct(connu, n), f"{connu} / {n}")
    cc = sum(1 for l in L if l["lien"].startswith("Contact connu"))
    K["contact_connu"] = (_pct(cc, connu), f"{cc} / {connu}")
    src = sum(1 for l in L if l["lien"].startswith("Contact connu") and l["src"])
    K["source_id"] = (_pct(src, cc), f"{src} / {cc}")
    fc = len(v("cl"))
    K["cas_avec_ct"] = (_pct(fc, n), f"{fc} / {n}")
    both = [l for l in L if l["cl"] is not None and l["cs"] is not None]
    cl, cs = sum(l["cl"] for l in both), sum(l["cs"] for l in both)
    K["ct_suivis"] = (_pct(cs, cl), f"{int(cs)} / {int(cl)}")
    bv = [l for l in L if l["cl"] is not None and l["cv"] is not None]
    clv, cv = sum(l["cl"] for l in bv), sum(l["cv"] for l in bv)
    K["ct_vaccines"] = (_pct(cv, clv), f"{int(cv)} / {int(clv)}")
    dh = [l for l in L if l["dh_ok"] is not None]
    dok = sum(1 for l in dh if l["dh_ok"])
    K["dhis2"] = (_pct(dok, len(dh)), f"{dok} / {len(dh)}")
    pr = sum(1 for l in L if l["prel"])
    K["prel_date"] = (_pct(pr, n), f"{pr} / {n}")
    iso = sum(1 for l in L if l["iso"])
    K["isoles"] = (_pct(iso, n), f"{iso} / {n}")
    dc = [l for l in L if l["issue"] == "Décès"]
    com = sum(1 for l in dc if l["comm"])
    K["deces_comm"] = (_pct(com, len(dc)), f"{com} / {len(dc)}")
    ek = [l for l in dc if l["eds"] is not None]
    eok = sum(1 for l in ek if l["eds"])
    K["eds"] = (_pct(eok, len(ek)), f"{eok} / {len(ek)}")
    sites, ok = sum(l["pci"] for l in L), sum(l["pci_ok"] for l in L)
    K["pci_ok"] = (_pct(ok, sites), f"{ok} / {sites}")
    cp = sum(1 for l in L if l["pci"])
    K["cas_avec_pci"] = (_pct(cp, n), f"{cp} / {n}")
    at, af = sum(l["a_tot"] for l in L), sum(l["a_fait"] for l in L)
    K["actions_faites"] = (_pct(af, at), f"{af} / {at}")
    ar = sum(l["a_retard"] for l in L)
    K["actions_retard"] = (float(ar) if at else None, trf("sur {n} actions", n=at))
    K["compl_moy"] = (round(st.mean(l["compl"] for l in L), 1) if n else None, trf("{n} fiches", n=n))
    f90 = sum(1 for l in L if l["compl"] >= 90)
    K["fiches_90"] = (_pct(f90, n), f"{f90} / {n}")
    return K


DEFS = [  # clé, pilier, libellé, unité
    ("d_notif", "surveillance", "Délai début des signes → notification", "j"),
    ("d_iso", "surveillance", "Délai début des signes → isolement", "j"),
    ("d_conf", "surveillance", "Délai début des signes → confirmation", "j"),
    ("lien_connu", "surveillance", "Cas dont le lien épidémiologique est renseigné", "%"),
    ("contact_connu", "surveillance", "Cas connus comme contacts avant confirmation", "%"),
    ("source_id", "surveillance", "Cas contacts dont le cas source est identifié", "%"),
    ("cas_avec_ct", "contacts", "Cas avec contacts listés", "%"),
    ("ct_suivis", "contacts", "Contacts suivis", "%"),
    ("ct_vaccines", "contacts", "Contacts vaccinés", "%"),
    ("dhis2", "contacts", "Cas retrouvés dans DHIS2 (concordance)", "%"),
    ("d_lab", "labo", "Délai prélèvement → résultat", "h"),
    ("prel_date", "labo", "Cas avec date de prélèvement", "%"),
    ("isoles", "labo", "Cas avec isolement renseigné", "%"),
    ("deces_comm", "labo", "Décès survenus dans la communauté", "%"),
    ("eds", "labo", "Décès avec enterrement digne et sécurisé", "%"),
    ("pci_ok", "pci", "Sites décontaminés", "%"),
    ("cas_avec_pci", "pci", "Cas avec sites PCI renseignés", "%"),
    ("actions_faites", "actions", "Actions réalisées", "%"),
    ("actions_retard", "actions", "Actions en retard (échéance dépassée)", ""),
    ("compl_moy", "completude", "Complétude moyenne des fiches", "%"),
    ("fiches_90", "completude", "Fiches complètes à 90 % ou plus", "%"),
]


def _groupes(L: List[dict], cle) -> List[dict]:
    g = defaultdict(list)
    for l in L:
        g[cle(l)].append(l)
    out = []
    for k, ls in g.items():
        manq = Counter(m for l in ls for m in l["manq"])
        top = manq.most_common(1)
        out.append({"cle": k, "n": len(ls), "moy": round(st.mean(l["compl"] for l in ls), 1),
                    "p90": _pct(sum(1 for l in ls if l["compl"] >= 90), len(ls)),
                    "manque": (f"{tr(top[0][0])} ({_pct(top[0][1], len(ls)):.0f} %)" if top else "-"),
                    "d_iso": _med(l["d_iso"] for l in ls),
                    "suivis": _pct(sum(l["cs"] for l in ls if l["cl"] is not None and l["cs"] is not None),
                                   sum(l["cl"] for l in ls if l["cl"] is not None and l["cs"] is not None)),
                    "lignes": ls})
    out.sort(key=lambda x: (-x["moy"], -x["n"], str(x["cle"])))
    return out


CHAMPS = [("ID", lambda l: l["id"]), ("Notification", lambda l: bool(l["notif"])), ("Isolement", lambda l: bool(l["iso"])),
          ("Prélèvement", lambda l: bool(l["prel"])), ("Contacts listés", lambda l: l["cl"] is not None),
          ("Contacts suivis", lambda l: l["cs"] is not None),
          ("Phase des signes", lambda l: l["phase"] in ("Phase sèche", "Phase humide", "Phase critique")),
          ("Lien épidémio.", lambda l: l["lien"] != "Inconnu"), ("Sites PCI", lambda l: bool(l["pci"]))]


@dataclass
class Rapport:
    debut: date
    fin: date
    perimetre: str
    province: str
    zs: str
    n: int
    n_prec: int
    kpis: List[KPI]
    situation: List[Tuple[str, str, str]]          # libellé, valeur, commentaire
    semaines: List[str] = field(default_factory=list)
    cas_sem: List[int] = field(default_factory=list)
    dc_sem: List[int] = field(default_factory=list)
    champs: List[Tuple[str, Optional[float]]] = field(default_factory=list)
    compl_dist: List[int] = field(default_factory=list)
    zs_compl: List[dict] = field(default_factory=list)
    as_compl: List[dict] = field(default_factory=list)
    zs_champs: List[Tuple[str, List[Optional[float]]]] = field(default_factory=list)
    zs_situation: List[dict] = field(default_factory=list)
    actions_pil: List[Tuple[str, int, int]] = field(default_factory=list)
    anomalies: List[Tuple[str, int]] = field(default_factory=list)
    genere: datetime = field(default_factory=datetime.now)


def construire(cases_perimetre: List[Case], debut: date, fin: date, perimetre: str = "", province: str = "",
               zs: str = "") -> Rapport:
    if fin < debut:
        debut, fin = fin, debut
    ref = min(fin, date.today())
    cas = selection(cases_perimetre, debut, fin)
    duree = (fin - debut).days + 1
    prec = [c for c in selection(cases_perimetre, debut - timedelta(days=duree), debut - timedelta(days=1)) if jour(c)]
    L, Lp = _lignes(cas, ref), _lignes(prec, debut - timedelta(days=1))
    K, Kp = _kpis(L), (_kpis(Lp) if Lp else {})
    cib = cibles()
    kpis = [KPI(k, p, tr(lib), K[k][0], u, (Kp.get(k) or (None,))[0], K[k][1], cib.get(k)) for k, p, lib, u in DEFS]
    n = len(L)
    dc = [l for l in L if l["issue"] == "Décès"]
    d7 = sum(1 for l in L if l["conf"] and l["conf"] > ref - timedelta(days=7))
    d7p = sum(1 for l in L if l["conf"] and ref - timedelta(days=14) < l["conf"] <= ref - timedelta(days=7))
    evol = (("▼ " if d7 < d7p else "▲ ") + f"{abs(round(100 * (d7 - d7p) / d7p))} %") if d7p else ("nouveau" if d7 else "stable")
    situation = [
        (tr("Cas confirmés (fiches)"), str(n), trf("période précédente : {n}", n=len(Lp)) if Lp else tr("période précédente : ND")),
        (tr("Décès"), str(len(dc)), trf("létalité {p}", p=fmt(_pct(len(dc), n), "%"))),
        (tr("Cas des 7 derniers jours"), str(d7), trf("{e} par rapport aux 7 jours précédents ({n})", e=evol, n=d7p)),
        (tr("Zones de santé touchées"), str(len({(l["prov"], l["zs"]) for l in L if l["zs"] != "?"})), ""),
        (tr("Aires de santé touchées"), str(len({(l["zs"], l["as"]) for l in L if l["as"] != "?"})), ""),
        (tr("Personnels de santé infectés"), str(sum(1 for l in L if l["ppl"])), ""),
    ]
    R = Rapport(debut, fin, perimetre, province, zs, n, len(Lp), kpis, situation)
    if not n:
        return R
    # courbe hebdomadaire : semaines ISO de la période (au plus les 16 dernières)
    lundi0 = debut - timedelta(days=debut.weekday())
    lundis = []
    s = lundi0
    while s <= fin:
        lundis.append(s)
        s += timedelta(weeks=1)
    lundis = lundis[-16:]
    dans = lambda d, s: d and s <= d < s + timedelta(days=7)   # noqa: E731
    R.semaines = [f"S{s.isocalendar()[1]}" for s in lundis]
    R.cas_sem = [sum(1 for l in L if dans(l["conf"] or l["notif"], s)) for s in lundis]
    R.dc_sem = [sum(1 for l in dc if dans(l["deces"], s)) for s in lundis]
    R.champs = [(tr(lab), _pct(sum(1 for l in L if f(l)), n)) for lab, f in CHAMPS]
    R.compl_dist = [sum(1 for l in L if lo <= l["compl"] < hi) for lo, hi in ((0, 50), (50, 70), (70, 90), (90, 101))]
    R.zs_compl = _groupes(L, lambda l: (l["zs"], l["prov"]))
    R.as_compl = _groupes(L, lambda l: (l["as"], l["zs"]))
    R.zs_champs = [(g["cle"][0], [_pct(sum(1 for l in g["lignes"] if f(l)), g["n"]) for _lab, f in CHAMPS]) for g in R.zs_compl]
    for g in sorted(R.zs_compl, key=lambda g: -g["n"]):
        ls = g["lignes"]
        der = max([l["conf"] for l in ls if l["conf"]], default=None)
        sites = sum(l["pci"] for l in ls)
        R.zs_situation.append({"zs": g["cle"][0], "prov": g["cle"][1], "n": g["n"],
                               "dc": sum(1 for l in ls if l["issue"] == "Décès"),
                               "n7": sum(1 for l in ls if l["conf"] and l["conf"] > ref - timedelta(days=7)),
                               "jours": (ref - der).days if der else None, "d_iso": g["d_iso"], "suivis": g["suivis"],
                               "pci": _pct(sum(l["pci_ok"] for l in ls), sites), "compl": g["moy"]})
    tp, tf = Counter(), Counter()
    for l in L:
        tp.update(l["a_pil"])
        tf.update(l["a_pil_fait"])
    R.actions_pil = sorted([(p, tp[p], tf[p]) for p in tp], key=lambda x: -x[1])
    R.anomalies = [(tr("Fiches sans ID de cas"), sum(1 for l in L if not l["id"])),
                   (tr("Nombres impossibles (contacts, lieux)"), sum(1 for l in L if l["aberrant"])),
                   (tr("Délais hors limites (< 0 ou > 60 jours)"), sum(1 for l in L if l["delai_hors"])),
                   (tr("Dates de début des signes aberrantes"), sum(1 for l in L if l["j0_hors"])),
                   (tr("État du cas non harmonisé"), sum(1 for l in L if l["issue_libre"])),
                   (tr("Lien épidémiologique non harmonisé"), sum(1 for l in L if l["lien_libre"]))]
    return R


# ---------------------------------------------------------------------------
# PowerPoint
# ---------------------------------------------------------------------------
def _png_graph(g: Graphique, w=1600, h=760) -> io.BytesIO:
    from core.rapport_rendu import graphique_png
    return io.BytesIO(graphique_png(g, w, h))


def rapport_pptx(r: Rapport, path) -> None:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    vide = prs.slide_layouts[6]
    rgb = lambda h: RGBColor.from_string(h)   # noqa: E731
    periode = trf("du {debut} au {fin}", debut=f"{r.debut:%d/%m/%Y}", fin=f"{r.fin:%d/%m/%Y}")
    lieu = " · ".join(x for x in (r.province, r.zs) if x) or r.perimetre
    num = [0]

    def texte(sl, x, y, w, h, txt, size=14, bold=False, color=ENCRE, align=None, anchor=None, espace=4):
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.04)
        if anchor:
            tf.vertical_anchor = anchor
        for i, l in enumerate(txt if isinstance(txt, list) else [txt]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = l
            p.font.size, p.font.bold, p.font.name = Pt(size), bold, "Calibri"
            p.font.color.rgb = rgb(color)
            p.space_after = Pt(espace)
            if align is not None:
                p.alignment = align
        return tb

    def rect(sl, x, y, w, h, fond, ligne=None, forme=MSO_SHAPE.RECTANGLE):
        s = sl.shapes.add_shape(forme, Inches(x), Inches(y), Inches(w), Inches(h))
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fond)
        if ligne:
            s.line.color.rgb = rgb(ligne)
            s.line.width = Pt(0.75)
        else:
            s.line.fill.background()
        s.shadow.inherit = False
        return s

    def diapo(titre, sous=""):
        num[0] += 1
        sl = prs.slides.add_slide(vide)
        rect(sl, 0.5, 0.42, 0.08, 0.62, ACC)
        texte(sl, 0.7, 0.32, 11.8, 0.55, titre, 24, True, ENCRE)
        if sous:
            texte(sl, 0.7, 0.82, 11.8, 0.35, sous, 12, False, GRIS)
        ln = sl.shapes.add_connector(1, Inches(0.5), Inches(7.0), Inches(12.83), Inches(7.0))
        ln.line.color.rgb = rgb(LIGNE)
        texte(sl, 0.5, 7.05, 10.5, 0.3, f"E-Mapping DRC · {tr('Rapport d’évaluation des KPI')} · {periode} · {lieu}", 9, False, GRIS)
        texte(sl, 11.8, 7.05, 1.03, 0.3, str(num[0] + 1), 9, False, GRIS, PP_ALIGN.RIGHT)
        return sl

    def tableau(sl, x, y, w, entetes, lignes, larg, h_ligne=0.36, taille=11, styles=None):
        """styles[i][j] = (couleur texte, fond, gras) facultatif."""
        nl = len(lignes) + 1
        gf = sl.shapes.add_table(nl, len(entetes), Inches(x), Inches(y), Inches(w), Inches(h_ligne * nl))
        t = gf.table
        tot = sum(larg)
        for j, lw in enumerate(larg):
            t.columns[j].width = Inches(w * lw / tot)
        for i in range(nl):
            t.rows[i].height = Inches(h_ligne)
            for j in range(len(entetes)):
                c = t.cell(i, j)
                val = entetes[j] if i == 0 else lignes[i - 1][j]
                c.text = str(val)
                c.margin_left = c.margin_right = Inches(0.06)
                c.margin_top = c.margin_bottom = Inches(0.02)
                c.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = c.text_frame.paragraphs[0]
                p.font.size, p.font.name = Pt(taille if i else taille - 0.5), "Calibri"
                p.alignment = PP_ALIGN.LEFT if j == 0 or (i and isinstance(val, str) and len(val) > 18) else PP_ALIGN.CENTER
                c.fill.solid()
                if i == 0:
                    c.fill.fore_color.rgb = rgb("EEF2F7")
                    p.font.bold, p.font.color.rgb = True, rgb(GRIS)
                else:
                    c.fill.fore_color.rgb = rgb("FFFFFF" if i % 2 else "FAFBFD")
                    p.font.color.rgb = rgb(ENCRE)
                    st_ = styles[i - 1][j] if styles and styles[i - 1] and j < len(styles[i - 1]) else None
                    if st_:
                        col, fond, gras = st_
                        p.font.color.rgb = rgb(col)
                        p.font.bold = gras
                        if fond:
                            c.fill.fore_color.rgb = rgb(fond)
        # tableau sobre : on retire le style par défaut (bandes bleues)
        tbl = gf._element.graphic.graphicData.tbl
        pr = tbl.tblPr
        pr.set("bandRow", "0")
        pr.set("firstRow", "0")
        return t

    def st_cell(statut):
        lab, col, fond = STATUTS[statut]
        return (col, fond, True)

    def ev(k: KPI) -> str:
        if k.precedent is None or k.valeur is None:
            return "ND"
        d = k.valeur - k.precedent
        if abs(d) < 0.05:
            return "="
        return ("▲ " if d > 0 else "▼ ") + fmt(abs(d), "" if k.unite == "%" else k.unite) + (" pt" if k.unite == "%" else "")

    def puce(sl, x, y, statut):
        lab, col, fond = STATUTS[statut]
        rect(sl, x, y, 0.16, 0.16, col, forme=MSO_SHAPE.OVAL)

    # 1. page de garde : toute blanche
    num[0] = 0
    sl = prs.slides.add_slide(vide)
    texte(sl, 0.5, 2.75, 12.33, 1.0, "E-Mapping DRC", 54, True, ACC, PP_ALIGN.CENTER)
    texte(sl, 0.5, 3.85, 12.33, 0.7, tr("Rapport d’évaluation des KPI"), 28, False, ENCRE, PP_ALIGN.CENTER)

    # 2. synthèse
    sl = diapo(tr("Synthèse de l’évaluation"),
               trf("Période {p} · {lieu} · {n} fiches de cas analysées · généré le {g}", p=periode, lieu=lieu, n=r.n,
                   g=f"{r.genere:%d/%m/%Y à %H:%M}"))
    lignes, styles = [], []
    tot = Counter()
    for pk, plib in PILIERS:
        ks = [k for k in r.kpis if k.pilier == pk]
        c = Counter(k.statut for k in ks)
        tot.update(c)
        lignes.append([tr(plib), len(ks), c["ok"], c["warn"], c["ko"], c["nd"]])
        styles.append([None, None, st_cell("ok") if c["ok"] else None, st_cell("warn") if c["warn"] else None,
                       st_cell("ko") if c["ko"] else None, None])
    lignes.append([tr("Total"), len(r.kpis), tot["ok"], tot["warn"], tot["ko"], tot["nd"]])
    styles.append([(ENCRE, "EEF2F7", True)] * 6)
    tableau(sl, 0.5, 1.45, 7.2, [tr("Pilier"), tr("KPI"), tr("Atteints"), tr("À surveiller"), tr("Non atteints"), "ND"],
            lignes, [3.4, 0.8, 1, 1.2, 1.2, 0.7], 0.42, 12, styles)
    texte(sl, 8.1, 1.45, 4.7, 0.4, tr("Priorités (KPI non atteints)"), 15, True, ENCRE)
    ko = [k for k in r.kpis if k.statut == "ko"]
    if ko:
        msgs = [f"{k.libelle} : {fmt(k.valeur, k.unite)} (cible {k.cible_txt()})" for k in ko[:7]]
    else:
        msgs = [tr("Aucun KPI non atteint sur la période.")]
    texte(sl, 8.1, 1.9, 4.7, 4.9, [f"•  {m}" for m in msgs], 12, espace=8)
    if tot["nd"]:
        texte(sl, 0.5, 6.45, 7.2, 0.4, trf("ND : {n} KPI non évaluables faute de données renseignées sur la période.",
                                           n=tot["nd"]), 10, False, GRIS)

    # 3. situation épidémiologique
    sl = diapo(tr("Situation épidémiologique"), trf("Période {p} · {lieu}", p=periode, lieu=lieu))
    for i, (lab, val, com) in enumerate(r.situation):
        x, y = 0.5 + (i % 3) * 2.05, 1.45 + (i // 3) * 1.55
        rect(sl, x, y, 1.9, 1.38, "FFFFFF", LIGNE)
        rect(sl, x, y, 0.06, 1.38, ACC)
        texte(sl, x + 0.15, y + 0.08, 1.7, 0.45, lab, 10.5, False, GRIS)
        texte(sl, x + 0.15, y + 0.45, 1.7, 0.5, val, 24, True, ENCRE)
        if com:
            texte(sl, x + 0.15, y + 0.95, 1.72, 0.4, com, 8.5, False, GRIS)
    if r.semaines:
        g = Graphique(tr("Cas et décès par semaine"), r.semaines, {tr("Cas"): r.cas_sem, tr("Décès"): r.dc_sem})
        sl.shapes.add_picture(_png_graph(g, 1500, 900), Inches(6.85), Inches(1.4), Inches(6.0))
    texte(sl, 0.5, 4.7, 6.1, 2.1, [tr("Lecture"), *[
        f"•  {m}" for m in (
            trf("{n} cas confirmés notifiés {p}.", n=r.n, p=periode),
            r.situation[2][0] + " : " + r.situation[2][1] + " (" + r.situation[2][2] + ").",
            r.situation[1][2].capitalize() + ".")]], 12, espace=6)

    # 4 à 8. un pilier par diapositive
    for pk, plib in PILIERS:
        ks = [k for k in r.kpis if k.pilier == pk]
        sl = diapo(tr(plib), tr("Valeur sur la période, évolution par rapport à la période précédente de même durée, cible et statut"))
        lignes = [[k.libelle, fmt(k.valeur, k.unite), k.detail, ev(k), k.cible_txt(), STATUTS[k.statut][0]] for k in ks]
        styles = [[None, (ENCRE, None, True), (GRIS, None, False), None, None, st_cell(k.statut)] for k in ks]
        tableau(sl, 0.5, 1.45, 12.33, [tr("Indicateur"), tr("Valeur"), tr("Détail"), tr("Évolution"), tr("Cible"), tr("Statut")],
                lignes, [4.2, 1.2, 2.3, 1.3, 1.1, 1.5], 0.46, 12, styles)
        y = 1.45 + 0.46 * (len(ks) + 1) + 0.35
        att = [k for k in ks if k.statut in ("ko", "warn")]
        if pk == "actions" and r.actions_pil:
            g = Graphique(tr("Actions par pilier"), [p for p, _t, _f in r.actions_pil[:7]],
                          {tr("Fait"): [f for _p, _t, f in r.actions_pil[:7]],
                           tr("À faire"): [t - f for _p, t, f in r.actions_pil[:7]]}, horizontal=True, empile=True)
            sl.shapes.add_picture(_png_graph(g, 1500, 640), Inches(6.9), Inches(y), height=Inches(min(2.6, 6.9 - y)))
        elif pk == "completude" and r.champs:
            g = Graphique(tr("Champs clés renseignés (%)"), [c for c, _v in r.champs], {"%": [v or 0 for _c, v in r.champs]},
                          unite="%", horizontal=True)
            sl.shapes.add_picture(_png_graph(g, 1500, 760), Inches(6.9), Inches(y - 0.1), height=Inches(min(3.0, 6.95 - y)))
        texte(sl, 0.5, y, 6.2, 0.4, tr("Recommandations"), 14, True, ENCRE)
        recs = [RECOMMANDATIONS[k.cle] for k in att if k.cle in RECOMMANDATIONS] or [tr("Tous les KPI évaluables de ce pilier sont atteints : maintenir les acquis.")]
        nd = [k.libelle for k in ks if k.statut == "nd"]
        if nd:
            recs.append(trf("Données à renseigner pour évaluer : {l}.", l=", ".join(x[0].lower() + x[1:] for x in nd)))
        texte(sl, 0.5, y + 0.42, 6.2, 6.9 - y - 0.42, [f"•  {tr(m)}" for m in recs[:5]], 12, espace=6)

    if r.n:
        # complétude : répartition et anomalies
        sl = diapo(tr("Complétude et qualité des données"), tr("Répartition des fiches par niveau de complétude et anomalies détectées"))
        lab_d = ["< 50 %", "50 à 69 %", "70 à 89 %", "≥ 90 %"]
        g = Graphique(tr("Fiches par niveau de complétude"), lab_d, {tr("Fiches"): r.compl_dist})
        sl.shapes.add_picture(_png_graph(g, 1400, 800), Inches(0.5), Inches(1.45), Inches(6.2))
        tableau(sl, 7.1, 1.5, 5.73, [tr("Anomalie"), tr("Fiches")], [[a, n] for a, n in r.anomalies], [4.3, 1], 0.42, 12,
                [[None, (("C62828" if n else "1E8E3E"), None, True)] for _a, n in r.anomalies])
        texte(sl, 7.1, 1.5 + 0.42 * 7 + 0.3, 5.73, 1.2,
              tr("La complétude d’une fiche est la part des champs critiques renseignés (identité, dates, phase, état, "
                 "contacts, lieux, PCI, laboratoire, chronologie)."), 10.5, False, GRIS)

        # complétude par zone de santé (classement)
        def st_compl(v):
            return "ok" if v >= 90 else ("warn" if v >= 70 else "ko")
        par_page = 11
        zsl = r.zs_compl
        pages = [zsl[i:i + par_page] for i in range(0, len(zsl), par_page)][:4]
        for ip, page in enumerate(pages):
            sl = diapo(tr("Complétude par zone de santé") + (f" ({ip + 1}/{len(pages)})" if len(pages) > 1 else ""),
                       tr("Classement de la meilleure à la moins bonne complétude moyenne ; statut : ≥ 90 % atteint, 70 à 89 % à surveiller"))
            lignes, styles = [], []
            for i, gz in enumerate(page):
                rang = ip * par_page + i + 1
                lignes.append([f"{rang}. {gz['cle'][0]}", gz["cle"][1], gz["n"], fmt(gz["moy"], "%"), fmt(gz["p90"], "%"),
                               gz["manque"], STATUTS[st_compl(gz["moy"])][0]])
                styles.append([(ENCRE, None, rang <= 3), (GRIS, None, False), None, (ENCRE, None, True), None, (GRIS, None, False),
                               st_cell(st_compl(gz["moy"]))])
            tableau(sl, 0.5, 1.45, 12.33, [tr("Zone de santé"), tr("Province"), tr("Fiches"), tr("Complétude moy."),
                                           tr("Fiches ≥ 90 %"), tr("Champ le plus manquant"), tr("Statut")],
                    lignes, [2.4, 1.6, 0.8, 1.4, 1.2, 3.6, 1.3], 0.44, 11.5, styles)
        if len(zsl) > par_page * 4:
            texte(sl, 0.5, 6.6, 12.3, 0.3, trf("{n} autres zones non affichées.", n=len(zsl) - par_page * 4), 10, False, GRIS)

        # champs clés par zone de santé (carte de chaleur)
        if r.zs_champs:
            sl = diapo(tr("Champs clés renseignés par zone de santé"),
                       tr("Part des fiches où le champ est renseigné (%) ; vert ≥ 90, jaune 70 à 89, rouge < 70"))
            rows = r.zs_champs[:13]
            lignes, styles = [], []
            for z, vals in rows:
                lignes.append([z] + [fmt(v) for v in vals])
                styles.append([None] + [(STATUTS["nd"] if v is None else STATUTS[st_compl(v)])[1:] + (False,) for v in vals])
            tableau(sl, 0.5, 1.45, 12.33, [tr("Zone de santé")] + [tr(c) for c, _f in CHAMPS], lignes,
                    [2.2] + [1.1] * len(CHAMPS), 0.38, 10.5, styles)

        # complétude par aire de santé (classement)
        asl = r.as_compl
        par_page = 13
        pages = [asl[i:i + par_page] for i in range(0, len(asl), par_page)][:3]
        for ip, page in enumerate(pages):
            sl = diapo(tr("Complétude par aire de santé") + (f" ({ip + 1}/{len(pages)})" if len(pages) > 1 else ""),
                       tr("Classement de la meilleure à la moins bonne complétude moyenne"))
            lignes, styles = [], []
            for i, ga in enumerate(page):
                rang = ip * par_page + i + 1
                lignes.append([f"{rang}. {ga['cle'][0]}", ga["cle"][1], ga["n"], fmt(ga["moy"], "%"), fmt(ga["p90"], "%"),
                               ga["manque"], STATUTS[st_compl(ga["moy"])][0]])
                styles.append([(ENCRE, None, rang <= 3), (GRIS, None, False), None, (ENCRE, None, True), None, (GRIS, None, False),
                               st_cell(st_compl(ga["moy"]))])
            tableau(sl, 0.5, 1.45, 12.33, [tr("Aire de santé"), tr("Zone de santé"), tr("Fiches"), tr("Complétude moy."),
                                           tr("Fiches ≥ 90 %"), tr("Champ le plus manquant"), tr("Statut")],
                    lignes, [2.4, 1.8, 0.8, 1.4, 1.2, 3.4, 1.3], 0.38, 11, styles)
        if len(asl) > 13 * 3:
            texte(sl, 0.5, 6.65, 12.3, 0.3, trf("{n} autres aires non affichées (voir les zones de santé).",
                                                n=len(asl) - 39), 10, False, GRIS)

        # ceux qui font bien
        sl = diapo(tr("Zones et aires de santé qui font bien"),
                   tr("Meilleures performances de la période (au moins 2 fiches pour les aires, 3 pour les zones)"))
        def bloc(x, y, w, titre, items, h=2.6):
            rect(sl, x, y, w, h, "FFFFFF", LIGNE)
            rect(sl, x, y, w, 0.06, "1E8E3E")
            texte(sl, x + 0.15, y + 0.15, w - 0.3, 0.4, titre, 13, True, ENCRE)
            if not items:
                items = [tr("Pas assez de fiches pour un classement.")]
            texte(sl, x + 0.15, y + 0.6, w - 0.3, h - 0.7, items, 11.5, espace=5)
        zs3 = [g for g in r.zs_compl if g["n"] >= 3]
        as2 = [g for g in r.as_compl if g["n"] >= 2]
        bloc(0.5, 1.45, 6.05, tr("Meilleure complétude : zones de santé"),
             [f"{i + 1}. {g['cle'][0]} : {fmt(g['moy'], '%')} ({g['n']} fiches)" for i, g in enumerate(zs3[:5])])
        bloc(6.78, 1.45, 6.05, tr("Meilleure complétude : aires de santé"),
             [f"{i + 1}. {g['cle'][0]} ({g['cle'][1]}) : {fmt(g['moy'], '%')} ({g['n']} fiches)" for i, g in enumerate(as2[:5])])
        iso = sorted([g for g in zs3 if g["d_iso"] is not None], key=lambda g: (g["d_iso"], -g["n"]))
        sui = sorted([g for g in zs3 if g["suivis"] is not None], key=lambda g: (-g["suivis"], -g["n"]))
        bloc(0.5, 4.25, 6.05, tr("Isolement le plus rapide : zones de santé"),
             [f"{i + 1}. {g['cle'][0]} : {fmt(g['d_iso'], 'j')} (médiane)" for i, g in enumerate(iso[:5])])
        bloc(6.78, 4.25, 6.05, tr("Meilleur suivi des contacts : zones de santé"),
             [f"{i + 1}. {g['cle'][0]} : {fmt(g['suivis'], '%')} suivis" for i, g in enumerate(sui[:5])])

        # tableau de situation par zone de santé
        rows = r.zs_situation[:14]
        sl = diapo(tr("Situation par zone de santé"), tr("Zones classées par nombre de cas sur la période"))
        lignes = [[z["zs"], z["prov"], z["n"], z["dc"], z["n7"], "ND" if z["jours"] is None else z["jours"], fmt(z["d_iso"], "j"),
                   fmt(z["suivis"], "%"), fmt(z["pci"], "%"), fmt(z["compl"], "%")] for z in rows]
        tableau(sl, 0.5, 1.45, 12.33, [tr("Zone de santé"), tr("Province"), tr("Cas"), tr("Décès"), tr("Cas 7 j"),
                                       tr("Jours depuis dernier cas"), tr("Délai isolement"), tr("Contacts suivis"),
                                       tr("Sites décontaminés"), tr("Complétude")],
                lignes, [2.2, 1.6, 0.7, 0.8, 0.8, 1.4, 1.2, 1.2, 1.3, 1.1], 0.36, 10.5)
        if len(r.zs_situation) > 14:
            texte(sl, 0.5, 6.65, 12.3, 0.3, trf("{n} autres zones non affichées.", n=len(r.zs_situation) - 14), 10, False, GRIS)

    # recommandations générales
    sl = diapo(tr("Points d’attention et recommandations"), tr("Déduits automatiquement des KPI non atteints ou à surveiller ; à valider en réunion"))
    att = sorted([k for k in r.kpis if k.statut in ("ko", "warn")], key=lambda k: k.statut != "ko")
    lignes = [[k.libelle, fmt(k.valeur, k.unite), k.cible_txt(), tr(RECOMMANDATIONS.get(k.cle, ""))] for k in att[:11]]
    if lignes:
        tableau(sl, 0.5, 1.45, 12.33, [tr("KPI"), tr("Valeur"), tr("Cible"), tr("Recommandation")], lignes, [3.4, 1, 1, 6.9], 0.42, 11,
                [[(STATUTS[k.statut][1], None, True), None, None, None] for k in att[:11]])
    else:
        texte(sl, 0.5, 1.6, 12.3, 0.5, tr("Tous les KPI évaluables sont atteints sur la période : maintenir les acquis."), 15)

    # méthode
    sl = diapo(tr("Méthode et définitions"))
    texte(sl, 0.5, 1.4, 12.3, 5.5, [f"•  {m}" for m in (
        trf("Source : fiches de cas enregistrées dans E-Mapping DRC (cas fictifs et fiches d’exemple exclus), périmètre {p}.", p=r.perimetre or lieu),
        tr("Période : cas dont la date de confirmation (à défaut de notification, puis de début des signes) tombe entre les deux dates choisies."),
        tr("Évolution : comparaison avec la période précédente de même durée."),
        tr("Délais : médianes en jours depuis le début des signes ; délais négatifs ou supérieurs à 60 jours écartés."),
        tr("Statut : Atteint si la cible est respectée, À surveiller entre la cible et le seuil d’alerte, Non atteint au-delà."),
        tr("ND : donnée non renseignée ; une donnée manquante n’est jamais comptée comme zéro."),
        tr("Complétude : part des champs critiques renseignés sur chaque fiche, moyenne par zone et aire de santé."),
        tr("Cibles réglables dans config/cibles_kpi.json."),
        tr("Le rapport ne contient aucun nom ni identifiant de cas : uniquement des agrégats."))], 13, espace=8)
    prs.save(str(path))
