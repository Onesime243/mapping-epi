"""Visuels du menu Laboratoire : diapositives SVG 1280 × 720 (page web, PNG, PDF, PowerPoint).

Structure du tableau du MSP partout : Vivants (nouveaux prélèvements, reprélèvements) et Swab (décès), chacun en
négatifs, positifs, total et positivité.

- tableau_svgs : le tableau au format du MSP (« Échantillons testés le … »), par site ou par zone de santé ;
- ensemble_svg : les quatre indicateurs et la positivité par groupe ;
- lieux_svgs : reçus, testés et en cours par province et par zone de santé ;
- tendances_svgs : courbes journalières (ensemble, provinces, zones de santé) ;
- bloc_svg : un indicateur (reçus, analysés, positifs, en cours) par groupe, par province et par zone de santé ;
- cte_svg : reprélèvements chez les vivants faits en CTE ou hors CTE ;
- carte_svg : carte choroplèthe d'un indicateur (provinces, zones de santé d'une province, aires d'une zone) ;
  carte_multiples : les quatre indicateurs côte à côte.
"""
from __future__ import annotations

import html
import math
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from config import theme
from core import geo
from core import labo as L
from core.langue import actuelle, tr, trf
from core.lieux import cle

W, H = 1280, 720
FONT = theme.FONT_STACK
e = html.escape

# identité visuelle (comme le tableau du MSP)
BANDE = "#3B7CC4"
DRAPEAU = ("#1F7AE0", "#E2232A", "#F7C81E")
NAVY = "#1F3A5F"
ENCRE = "#13243A"
GRIS = "#5F6B7A"
TRAIT = "#D5DCE4"
FOND = "#F6F8FB"
ROUGE = "#C62828"

# groupes du tableau du MSP (teintes fixes, toujours dans cet ordre ; luminosités bien séparées)
GRP_COUL = {"nouv": "#2F6DB5", "repr": "#E08A2E", "swab": "#5B3A8C", "nd": "#A3ADB8"}
GRP_ORDRE = ("nouv", "repr", "swab", "nd")
CTE_COUL = {L.CTE: "#1F7A5C", L.HORS_CTE: "#E3B53B", L.ND: "#B8C0CA"}
CTE_ORDRE = (L.CTE, L.HORS_CTE, L.ND)
# rampe séquentielle de chaque indicateur (clair → foncé)
RAMPES = {
    "recus": ["#DCEAF7", "#A9CBEA", "#6EA6D8", "#3A7DBF", "#1D5591"],
    "analyses": ["#D8F0EC", "#A1D7CE", "#62B6A9", "#2E8C83", "#17605A"],
    "positifs": ["#FBE0DC", "#F3AFA5", "#E2766A", "#C2433A", "#8C1D1A"],
    "encours": ["#FCEFD6", "#F6D39A", "#EDAE55", "#D2862A", "#9C5A12"],
}
IND_COUL = {"recus": "#3A7DBF", "analyses": "#2E8C83", "positifs": "#C2433A", "encours": "#D2862A"}


def IND_LIB() -> Dict[str, str]:
    return {"recus": tr("Échantillons reçus"), "analyses": tr("Échantillons analysés"),
            "positifs": tr("Échantillons positifs"), "encours": tr("Échantillons en cours")}


def GRP_LIB() -> Dict[str, str]:
    return {"nouv": tr("Nouveaux prélèvements"), "repr": tr("Reprélèvements"), "swab": tr("Swab"),
            "nd": tr("Non précisé"), "viv": tr("Total vivants")}


def CTE_LIB() -> Dict[str, str]:
    return {L.CTE: tr("CTE"), L.HORS_CTE: tr("Hors CTE"), L.ND: tr("Non précisé")}


# --------------------------------------------------------------------------- formats
def nb(n) -> str:
    if n is None:
        return "ND"
    s = f"{int(n):,}"
    return s.replace(",", " " if actuelle() != "en" else ",")


def pct(v: Optional[float]) -> str:
    if v is None:
        return "ND"
    s = f"{v:.1f}"
    return (s.replace(".", ",") if actuelle() != "en" else s) + " %"


MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"]
MOIS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"]


def jour_long(d: date) -> str:
    if actuelle() != "en":
        return f"{d.day} {MOIS_FR[d.month - 1]} {d.year}"
    return f"{d.day} {MOIS_EN[d.month - 1]} {d.year}"


def periode_lib(du: date, au: date) -> str:
    if du == au:
        return trf("le {d}", d=jour_long(au))
    return trf("du {a} au {b}", a=jour_long(du), b=jour_long(au))


def court(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}"


# --------------------------------------------------------------------------- cadre commun
def _ouvrir(titre: str, sous: str = "", w: int = W, h: int = H) -> List[str]:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" '
           f'style="font-family:{e(FONT)}; background:#fff" role="img" aria-label="{e(titre)}">',
           f'<rect width="{w}" height="{h}" fill="#FFFFFF"/>']
    t = w / 3
    for i, c in enumerate(DRAPEAU):
        out.append(f'<rect x="{i * t:.1f}" y="0" width="{t + .5:.1f}" height="6" fill="{c}"/>')
    out.append(f'<rect x="0" y="6" width="{w}" height="54" fill="{BANDE}"/>')
    out.append(f'<text x="{w / 2:.0f}" y="{42 if not sous else 34}" font-size="{26 if len(titre) < 60 else 22}" '
               f'font-weight="700" fill="#FFFFFF" text-anchor="middle">{e(titre)}</text>')
    if sous:
        out.append(f'<text x="{w / 2:.0f}" y="53" font-size="12.5" fill="#EAF2FB" text-anchor="middle">{e(sous)}</text>')
    return out


def _fermer(out: List[str], source: str = "", w: int = W, h: int = H) -> str:
    src = source or tr("Source : laboratoires MVE 17 (données téléversées) • E-Mapping DRC")
    out.append(f'<line x1="20" y1="{h - 26}" x2="{w - 20}" y2="{h - 26}" stroke="{TRAIT}"/>')
    out.append(f'<text x="20" y="{h - 9}" font-size="11" fill="{GRIS}">{e(src)}</text>')
    out.append(f'<text x="{w - 20}" y="{h - 9}" font-size="11" fill="{GRIS}" text-anchor="end">'
               f'{e(tr("Ministère de la Santé publique, Hygiène et Prévoyance sociale"))}</text>')
    out.append("</svg>")
    return "".join(out)


def _carte_fond(x, y, w, h, titre: str = "", r: int = 10) -> str:
    s = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="#FFFFFF" stroke="{TRAIT}"/>')
    if titre:
        s += (f'<text x="{x + 16}" y="{y + 24}" font-size="13" font-weight="800" fill="{NAVY}" '
              f'letter-spacing=".4">{e(titre.upper())}</text>')
    return s


def _vide(x, y, w, h, msg: str) -> str:
    return (f'<text x="{x + w / 2:.0f}" y="{y + h / 2:.0f}" font-size="13" fill="{GRIS}" text-anchor="middle">'
            f'{e(msg)}</text>')


def _pas(vmax: float) -> float:
    """Pas « rond » de l'axe pour environ 4 graduations."""
    if vmax <= 0:
        return 1
    brut = vmax / 4
    p = 10 ** math.floor(math.log10(brut))
    for m in (1, 2, 2.5, 5, 10):
        if brut <= m * p:
            return max(1, m * p) if vmax >= 4 else 1
    return 10 * p


# --------------------------------------------------------------------------- graphiques
def barres_horizontales(x, y, w, h, lignes: List[Tuple[str, Dict[str, int]]], ordre: Sequence[str],
                        couleurs: Dict[str, str], libelles: Dict[str, str], note: Callable = None) -> str:
    """Barres empilées horizontales (une par ligne), valeur totale au bout. note(lib, d) → texte ajouté."""
    if not lignes:
        return _vide(x, y, w, h, tr("Aucune donnée sur la période."))
    lab_w = min(170, max(70, 7.2 * max(len(l) for l, _ in lignes)))
    n = len(lignes)
    pas = min(30, h / n)
    ep = max(8, min(18, pas * .62))
    vmax = max(sum(d.values()) for _l, d in lignes) or 1
    bw = w - lab_w - 90
    out = []
    for i, (lib, d) in enumerate(lignes):
        cy = y + i * pas + pas / 2
        out.append(f'<text x="{x + lab_w - 8:.1f}" y="{cy + 4:.1f}" font-size="12" font-weight="600" fill="{ENCRE}" '
                   f'text-anchor="end">{e(lib if len(lib) <= 24 else lib[:23] + "…")}</text>')
        out.append(f'<rect x="{x + lab_w:.1f}" y="{cy - ep / 2:.1f}" width="{bw:.1f}" height="{ep:.1f}" rx="3" fill="#F1F4F8"/>')
        cx = x + lab_w
        tot = sum(d.values())
        for k in ordre:
            v = d.get(k, 0)
            if not v:
                continue
            ww = bw * v / vmax
            out.append(f'<rect x="{cx:.1f}" y="{cy - ep / 2:.1f}" width="{max(ww - 1.5, 1):.1f}" height="{ep:.1f}" rx="2" '
                       f'fill="{couleurs[k]}"><title>{e(lib)} : {e(libelles[k])} {nb(v)}</title></rect>')
            cx += ww
        t = nb(tot) + ((" " + note(lib, d)) if note else "")
        out.append(f'<text x="{cx + 6:.1f}" y="{cy + 4:.1f}" font-size="12" font-weight="800" fill="{ENCRE}">{e(t)}</text>')
    return "".join(out)


def legende(x, y, items: List[Tuple[str, str]], taille: float = 11.5) -> str:
    out, cx = [], x
    for c, t in items:
        out.append(f'<rect x="{cx}" y="{y - 10}" width="12" height="12" rx="3" fill="{c}"/>'
                   f'<text x="{cx + 17}" y="{y}" font-size="{taille}" fill="{ENCRE}">{e(t)}</text>')
        cx += 30 + 6.3 * len(t)
    return "".join(out)


# --------------------------------------------------------------------------- 1. tableau du MSP
COLS = [150, 140, 62, 62, 62] + [63] * 12          # 1232 px
EN_TETES_G = [("nouv", "#CDEAF8"), ("repr", "#EDD3EE"), ("swab", "#E2D7F0")]


def tableau_svgs(recs: List[L.Rec], du: date, au: date, par_page: int = 16, par: str = "") -> List[str]:
    rows, tot, sorte = L.tableau(recs, du, au, par)
    titre = (trf("Échantillons testés {p}", p=periode_lib(du, au)) if sorte == "site" else
             trf("Échantillons par province et zone de santé, {p}", p=periode_lib(du, au)))
    if not rows:
        out = _ouvrir(titre)
        out.append(_vide(0, 60, W, 600, tr("Aucune donnée de laboratoire sur la période choisie.")))
        return [_fermer(out)]
    # pages : une province n'est coupée que si elle a plus de sites qu'une page
    pages: List[List[L.LigneTableau]] = [[]]
    groupes_p: List[List[L.LigneTableau]] = []
    for r in rows:
        if groupes_p and groupes_p[-1][0].province == r.province:
            groupes_p[-1].append(r)
        else:
            groupes_p.append([r])
    for gp in groupes_p:
        while gp:
            place = par_page - len(pages[-1])
            if len(gp) > place and (pages[-1] and len(gp) <= par_page):
                pages.append([])
                continue
            pages[-1] += gp[:place]
            gp = gp[place:]
            if gp:
                pages.append([])
    pages = [p for p in pages if p]
    svgs = []
    for ip, page in enumerate(pages):
        derniere = ip == len(pages) - 1
        out = _ouvrir(titre + (f" ({ip + 1}/{len(pages)})" if len(pages) > 1 else ""))
        x0, y0 = 24, 76
        xs = [x0]
        for c in COLS:
            xs.append(xs[-1] + c)
        h1, h2, h3 = 26, 24, 40
        yt = y0 + h1 + h2 + h3

        def cell(i, j, y, h, txt, fill, bold=False, coul=ENCRE, taille=13):
            s_ = (f'<rect x="{xs[i]}" y="{y}" width="{xs[j] - xs[i]}" height="{h}" fill="{fill}" stroke="#7F8B97" '
                  f'stroke-width=".6"/>')
            if txt == "":
                return s_
            morceaux = txt.split("\n")
            y1 = y + h / 2 + 4.5 - (len(morceaux) - 1) * taille * .6
            for m_, t_ in enumerate(morceaux):
                s_ += (f'<text x="{(xs[i] + xs[j]) / 2:.1f}" y="{y1 + m_ * taille * 1.2:.1f}" font-size="{taille}" '
                       f'font-weight="{800 if bold else 600}" fill="{coul}" text-anchor="middle">{e(t_)}</text>')
            return s_
        lib1 = tr("Provinces")
        lib2 = tr("Sites") if sorte == "site" else tr("Zones de santé")
        out.append(cell(0, 1, y0, h1 + h2 + h3, lib1, "#BFC5CC", True))
        out.append(cell(1, 2, y0, h1 + h2 + h3, lib2, "#BFC5CC", True))
        out.append(cell(2, 5, y0, h1, tr("Échantillons"), "#86C5EA", True))
        for k, lib in enumerate((tr("Reçus"), tr("Testés"), tr("En cours"))):
            out.append(cell(2 + k, 3 + k, y0 + h1, h2 + h3, lib, "#86C5EA", True))
        out.append(cell(5, 13, y0, h1, tr("Vivants"), "#B5E3A6", True))
        out.append(cell(13, 17, y0, h1 + h2, tr("Swab (décès)"), "#CDBCE6", True))
        for g, (lib, fill) in enumerate(((tr("Nouveaux"), "#CDEAF8"), (tr("Reprélèvements"), "#EDD3EE"))):
            out.append(cell(5 + 4 * g, 9 + 4 * g, y0 + h1, h2, lib, fill, True))
        for g, (_k, fill) in enumerate(EN_TETES_G):
            for k, lib in enumerate((tr("Négatif"), tr("Positif"), tr("Total"), tr("Positivité") + "\n(%)")):
                i = 5 + 4 * g + k
                out.append(cell(i, i + 1, y0 + h1 + h2, h3, lib, fill, True, ROUGE if k == 1 else ENCRE, 12.5))
        rh = min(27, ((588 if derniere else 664) - yt) / (len(page) + (1 if derniere else 0)))
        y = yt
        # cellules fusionnées des provinces
        groupes: List[Tuple[str, int, int]] = []
        for i, r in enumerate(page):
            if groupes and groupes[-1][0] == r.province:
                groupes[-1] = (r.province, groupes[-1][1], i)
            else:
                groupes.append((r.province, i, i))
        n_sites = {}
        for r in rows:
            n_sites[r.province] = n_sites.get(r.province, 0) + 1
        for p, a, b in groupes:
            out.append(cell(0, 1, y + a * rh, (b - a + 1) * rh, "", "#FFFFFF"))
            lib = f"{p} ({n_sites.get(p, 0)})" if p not in ("", "?") else tr("Province non précisée")
            out.append(f'<text x="{(xs[0] + xs[1]) / 2:.1f}" y="{y + (a + b + 1) * rh / 2 + 4.5:.1f}" font-size="13" '
                       f'font-weight="700" fill="{ENCRE}" text-anchor="middle">{e(lib)}</text>')

        def valeurs(r: L.LigneTableau) -> List[Tuple[str, str, bool, str]]:
            v = [(nb(r.recus), "#FFF4CF", False, ENCRE), (nb(r.testes), "#FFFFFF", False, ENCRE),
                 (nb(r.encours), "#FFF4CF", False, ENCRE)]
            for g, (k, _f) in enumerate(EN_TETES_G):
                neg, pos = r.g[k]
                fond = ("#EEF7FC", "#F8EFF8", "#F3EEF9")[g]
                v += [(nb(neg), fond, False, ENCRE), (nb(pos), fond, True, ROUGE), (nb(neg + pos), "#FFFFFF", False, ENCRE),
                      (pct(L.positivite(pos, neg + pos) or 0.0).replace(" %", ""), "#F3F5F7", False, ENCRE)]
            return v
        for i, r in enumerate(page):
            yy = y + i * rh
            out.append(cell(1, 2, yy, rh, r.site if r.site not in ("", "?") else tr("Non précisé"), "#FFFFFF", True))
            for k, (txt, fill, bold, coul) in enumerate(valeurs(r)):
                out.append(cell(2 + k, 3 + k, yy, rh, txt, fill, bold, coul))
        if derniere:
            yy = y + len(page) * rh
            out.append(cell(0, 2, yy, rh, tr("TOTAL GÉNÉRAL"), "#DCE3EF", True))
            for k, (txt, _fill, _b, coul) in enumerate(valeurs(tot)):
                out.append(cell(2 + k, 3 + k, yy, rh, txt, "#DCE3EF", True, coul))
            # synthèse (comme le bas du tableau du MSP)
            sy = yy + rh + 12
            if sy < 620:
                n_, r_, d_ = tot.g["nouv"], tot.g["repr"], tot.g["swab"]
                l1 = trf("Échantillons reçus {r} et analysés {a}", r=nb(tot.recus), a=nb(tot.testes)) + (
                    " • " + trf("{n} en cours", n=nb(tot.encours)) if tot.encours else "") + (
                    " • " + trf("{n} non concluants", n=nb(tot.nc)) if tot.nc else "")
                l2 = " ; ".join([
                    trf("{p}/{t} nouveaux positifs (positivité {x})", p=nb(n_[1]), t=nb(sum(n_)), x=pct(L.positivite(n_[1], sum(n_)))),
                    trf("{p}/{t} positifs parmi les reprélèvements (positivité {x})", p=nb(r_[1]), t=nb(sum(r_)),
                        x=pct(L.positivite(r_[1], sum(r_)))),
                    trf("{p}/{t} positifs parmi les swabs (positivité {x})", p=nb(d_[1]), t=nb(sum(d_)),
                        x=pct(L.positivite(d_[1], sum(d_))))])
                hh = min(70, 686 - sy)
                out.append(f'<rect x="{x0}" y="{sy}" width="{sum(COLS)}" height="{hh}" fill="#FFFFFF" stroke="#7F8B97" stroke-width=".8"/>')
                out.append(f'<text x="{x0 + 14}" y="{sy + 24}" font-size="17" fill="#1F6FB8" font-weight="600">{e(l1)}</text>')
                t2 = 15 if len(l2) < 150 else 13
                out.append(f'<text x="{x0 + 14}" y="{sy + 52}" font-size="{t2}" fill="{ROUGE}" font-weight="600">{e(l2)}</text>')
        svgs.append(_fermer(out))
    return svgs


# --------------------------------------------------------------------------- graphiques de séries journalières
def _axe_dates(out, gx, gy, gw, gh, jours: List[date], pas: float):
    n = len(jours)
    tous = max(1, math.ceil(n / 12))
    for i, j in enumerate(jours):
        if i % tous == 0 or i == n - 1:
            if i == n - 1 and i % tous and (i % tous) < tous * .6:
                continue
            out.append(f'<text x="{gx + (i + .5) * pas:.1f}" y="{gy + gh + 15:.1f}" font-size="10.5" fill="{GRIS}" '
                       f'text-anchor="middle">{court(j)}</text>')
    out.append(f'<line x1="{gx}" y1="{gy + gh}" x2="{gx + gw}" y2="{gy + gh}" stroke="#9AA6B2"/>')


def graphe_jours(x, y, w, h, jours: List[date], piles: Dict[str, Dict[str, int]] = None,
                 ordre: Sequence[str] = (), couleurs: Dict[str, str] = None, libelles: Dict[str, str] = None,
                 lignes: Sequence[Tuple[List[Optional[float]], str, str, bool]] = (), pourcent: bool = False,
                 valeurs_max: bool = True) -> str:
    """Barres empilées par jour (piles : jour → clé → n) et lignes (valeurs par jour, couleur, libellé, pointillé)
    sur un même axe. pourcent : axe en % (lignes seules)."""
    if not jours:
        return _vide(x, y, w, h, tr("Aucune donnée sur la période."))
    piles = piles or {}
    tot = [sum(piles.get(j.isoformat(), {}).values()) for j in jours]
    vl = [v for l_, *_r in lignes for v in l_ if v is not None]
    vmax = max(tot + vl + [0])
    if not vmax:
        return _vide(x, y, w, h, tr("Aucune donnée sur la période."))
    if pourcent:
        top = min(100, max(10, math.ceil(vmax / 10) * 10))
        pas_v = 10 if top <= 50 else 20
    else:
        pas_v = _pas(vmax)
        top = math.ceil(vmax / pas_v) * pas_v
    gx, gy, gw, gh = x + 42, y + 8, w - 50, h - 32
    out = []
    v = 0
    while v <= top + 1e-9:
        yy = gy + gh - gh * v / top
        out.append(f'<line x1="{gx}" y1="{yy:.1f}" x2="{gx + gw}" y2="{yy:.1f}" stroke="#E9EDF2"/>')
        out.append(f'<text x="{gx - 6}" y="{yy + 4:.1f}" font-size="10.5" fill="{GRIS}" text-anchor="end">'
                   f'{(str(int(v)) + " %") if pourcent else nb(v)}</text>')
        v += pas_v
    n = len(jours)
    pas = gw / n
    bw = pas + .3          # barres collées (léger recouvrement pour éviter les liserés)
    imax = max(range(n), key=lambda i: tot[i]) if piles else -1
    for i, j in enumerate(jours):
        d = piles.get(j.isoformat(), {})
        cx = gx + i * pas + (pas - bw) / 2
        yy = gy + gh
        for k in ordre:
            val = d.get(k, 0)
            if not val:
                continue
            hh = gh * val / top
            yy -= hh
            out.append(f'<rect x="{cx:.1f}" y="{yy:.1f}" width="{bw:.1f}" height="{max(hh - (.8 if bw > 4 else 0), .6):.1f}" '
                       f'fill="{couleurs[k]}"><title>{court(j)} : {e(libelles[k])} {nb(val)}'
                       f'</title></rect>')
        if valeurs_max and tot[i] and (n <= 16 or i == imax):
            out.append(f'<text x="{cx + bw / 2:.1f}" y="{yy - 4:.1f}" font-size="10.5" font-weight="700" fill="{ENCRE}" '
                       f'text-anchor="middle">{nb(tot[i])}</text>')
    for vals, coul, lib, pointille in lignes:
        pts = [(gx + (i + .5) * pas, gy + gh - gh * min(v_, top) / top, i) for i, v_ in enumerate(vals) if v_ is not None]
        if not pts:
            continue
        segs, cour = [], []
        for a, b, i in pts:                       # une coupure là où la série manque
            if cour and i != cour[-1][2] + 1:
                segs.append(cour)
                cour = []
            cour.append((a, b, i))
        segs.append(cour)
        for sg in segs:
            if len(sg) > 1:
                out.append(f'<polyline fill="none" stroke="#FFFFFF" stroke-width="4.5" stroke-linejoin="round" points="' +
                           " ".join(f"{a:.1f},{b:.1f}" for a, b, _ in sg) + '"/>')
                tiret = 'stroke-dasharray="5 3" ' if pointille else ""
                out.append(f'<polyline fill="none" stroke="{coul}" stroke-width="2.2" stroke-linejoin="round" '
                           f'{tiret}points="' +
                           " ".join(f"{a:.1f},{b:.1f}" for a, b, _ in sg) + f'"><title>{e(lib)}</title></polyline>')
            else:
                a, b, _ = sg[0]
                out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="2.5" fill="{coul}"/>')
        a, b, i = pts[-1]
        val = vals[i]
        out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="3.5" fill="{coul}" stroke="#fff" stroke-width="1.5">'
                   f'<title>{e(lib)} {court(jours[i])} : {pct(val) if pourcent else nb(round(val))}</title></circle>')
    _axe_dates(out, gx, gy, gw, gh, jours, pas)
    return "".join(out)


def barres_groupees(x, y, w, h, lignes: List[Tuple[str, Dict[str, int]]], ordre: Sequence[str],
                    couleurs: Dict[str, str], libelles: Dict[str, str]) -> str:
    """Pour chaque ligne, une barre fine par clé (côte à côte verticalement), valeur au bout."""
    if not lignes:
        return _vide(x, y, w, h, tr("Aucune donnée sur la période."))
    lab_w = min(150, max(70, 7.2 * max(len(l) for l, _ in lignes)))
    n = len(lignes)
    pas = h / n
    ep = max(3.5, min(9, (pas - 6) / len(ordre)))
    vmax = max(max(d.get(k, 0) for k in ordre) for _l, d in lignes) or 1
    bw = w - lab_w - 56
    out = []
    for i, (lib, d) in enumerate(lignes):
        y0 = y + i * pas + (pas - ep * len(ordre)) / 2
        out.append(f'<text x="{x + lab_w - 8:.1f}" y="{y0 + ep * len(ordre) / 2 + 4:.1f}" font-size="12" font-weight="600" '
                   f'fill="{ENCRE}" text-anchor="end">{e(lib if len(lib) <= 22 else lib[:21] + "…")}</text>')
        for m, k in enumerate(ordre):
            v = d.get(k, 0)
            yy = y0 + m * ep
            ww = bw * v / vmax
            out.append(f'<rect x="{x + lab_w:.1f}" y="{yy:.1f}" width="{max(ww, .8):.1f}" height="{ep - .8:.1f}" rx="1.5" '
                       f'fill="{couleurs[k]}"><title>{e(lib)} : {e(libelles[k])} {nb(v)}</title></rect>')
            out.append(f'<text x="{x + lab_w + ww + 5:.1f}" y="{yy + ep - 1.6:.1f}" font-size="{min(10.5, ep + 2.5):.1f}" '
                       f'font-weight="700" fill="{ENCRE}">{nb(v)}</text>')
    return "".join(out)


def _part(x, y, w, d: Dict[str, int], ordre, couleurs, libelles, haut: int = 16) -> str:
    """Barre 100 % de la répartition (étiquette % dans les segments assez larges)."""
    tot = sum(d.get(k, 0) for k in ordre)
    if not tot:
        return f'<rect x="{x}" y="{y}" width="{w}" height="{haut}" rx="4" fill="#EEF1F5"/>'
    out, cx = [], x
    for k in ordre:
        v = d.get(k, 0)
        if not v:
            continue
        ww = w * v / tot
        out.append(f'<rect x="{cx:.1f}" y="{y}" width="{max(ww - 2, 1):.1f}" height="{haut}" rx="3" fill="{couleurs[k]}">'
                   f'<title>{e(libelles[k])} : {nb(v)} ({pct(100 * v / tot)})</title></rect>')
        if ww > 46:
            out.append(f'<text x="{cx + ww / 2:.1f}" y="{y + haut / 2 + 4:.1f}" font-size="11" font-weight="700" '
                       f'fill="#FFFFFF" text-anchor="middle">{pct(100 * v / tot).replace(" %", "")} %</text>')
        cx += ww
    return "".join(out)


# --------------------------------------------------------------------------- 2. vue d'ensemble
def _tuile(x, y, w, h, ind: str, b: L.Bloc, extra: str = "") -> str:
    c = IND_COUL[ind]
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="#FFFFFF" stroke="{TRAIT}"/>',
           f'<rect x="{x}" y="{y}" width="6" height="{h}" rx="3" fill="{c}"/>',
           f'<text x="{x + 20}" y="{y + 26}" font-size="13" font-weight="700" fill="{GRIS}">{e(IND_LIB()[ind].upper())}</text>',
           f'<text x="{x + 20}" y="{y + 70}" font-size="42" font-weight="800" fill="{ENCRE}">{nb(b.total)}</text>']
    if extra:
        out.append(f'<text x="{x + w - 18}" y="{y + 68}" font-size="20" font-weight="800" fill="{c}" text-anchor="end">'
                   f'{e(extra)}</text>')
    out.append(_part(x + 20, y + 86, w - 40, b.groupes, GRP_ORDRE, GRP_COUL, GRP_LIB(), 10))
    l1 = f"{tr('Nouveaux')} {nb(b.g('nouv'))} • {tr('Reprél.')} {nb(b.g('repr'))} • {tr('Swab')} {nb(b.g('swab'))}"
    l2 = f"{tr('Vivants')} {nb(b.g('viv'))}" + (f" • {tr('non précisé')} {nb(b.g('nd'))}" if b.g("nd") else "")
    out.append(f'<text x="{x + 20}" y="{y + 118}" font-size="12" fill="{ENCRE}">{e(l1)}</text>')
    out.append(f'<text x="{x + 20}" y="{y + 136}" font-size="12" fill="{GRIS}">{e(l2)}</text>')
    return "".join(out)


def abr(p: str) -> str:
    """Nord-Kivu → NK, Haut-Uele → HU, Ituri → Itu."""
    mots = [m for m in p.replace("-", " ").split() if m]
    return "".join(m[0].upper() for m in mots) if len(mots) > 1 else p[:3]


def _zs_lib(p: str, z: str, multi: bool) -> str:
    return (z if z != "?" else tr("ZS non précisée")) + (f" ({abr(p)})" if multi and p not in ("?", "") else "")


def _leg_groupes(x, y, avec_nd: bool = False) -> str:
    return legende(x, y, [(GRP_COUL[k], GRP_LIB()[k]) for k in GRP_ORDRE if k != "nd" or avec_nd])


def ensemble_svg(recs: List[L.Rec], du: date, au: date, portee: str = "") -> str:
    B = {k: L.bloc(recs, k, du, au) for k in L.INDICATEURS}
    titre = tr("Laboratoire MVE : vue d'ensemble")
    out = _ouvrir(titre, (portee + " • " if portee else "") + periode_lib(du, au))
    rows, tot, _s = L.tableau(recs, du, au)
    pos = L.positivite(sum(tot.g[k][1] for k in L.GROUPES), sum(sum(tot.g[k]) for k in L.GROUPES))
    x, w, gap = 24, 300, 10.6
    for i, k in enumerate(L.INDICATEURS):
        out.append(_tuile(x + i * (w + gap), 76, w, 148, k, B[k], (tr("positivité") + " " + pct(pos)) if k == "positifs" else ""))
    pn_coul = {"pos": ROUGE, "neg": "#8FB3D4"}
    pn_lib = {"pos": tr("positifs"), "neg": tr("négatifs")}
    note_pos = lambda _l, d: f"({pct(L.positivite(d['pos'], d['pos'] + d['neg']))})"
    # positivité par groupe (structure du tableau du MSP)
    out.append(_carte_fond(24, 238, 620, 230, tr("Négatifs et positifs par groupe")))
    out.append(legende(40, 280, [(ROUGE, tr("Positifs")), ("#8FB3D4", tr("Négatifs"))]))
    v = tot.viv()
    grp = [(tr("Nouveaux"), tot.g["nouv"]), (tr("Reprélèvements"), tot.g["repr"]), (tr("Total vivants"), v),
           (tr("Swab"), tot.g["swab"])]
    out.append(barres_horizontales(40, 292, 590, 170, [(l_, {"pos": g_[1], "neg": g_[0]}) for l_, g_ in grp],
                                   ("pos", "neg"), pn_coul, pn_lib, note=note_pos))
    # tendance (plusieurs jours) ou analysés par site (un jour)
    S = L.serie(recs, du, au)
    if len(S.jours) >= 2:
        out.append(_carte_fond(24, 478, 620, 194, tr("Échantillons reçus par jour")))
        out.append(_leg_groupes(40, 518))
        out.append(graphe_jours(36, 526, 600, 142, S.jours, S.recus, GRP_ORDRE, GRP_COUL, GRP_LIB()))
    else:
        par_site: Dict[str, Dict[str, int]] = {}
        for r in recs:
            if L.dans(r, "analyses", du, au) and r.n:
                d = par_site.setdefault(r.site or r.zs or tr("Non précisé"), {"pos": 0, "neg": 0})
                d["pos" if r.res == L.POSITIF else "neg"] += r.n
        top = sorted(par_site.items(), key=lambda kv: (-kv[1]["pos"], -sum(kv[1].values())))[:6]
        out.append(_carte_fond(24, 478, 620, 194, tr("Analysés par site, dont positifs")))
        out.append(barres_horizontales(40, 506, 590, 160, top, ("pos", "neg"), pn_coul, pn_lib, note=note_pos))
    # par province : reçus, testés, en cours
    lignes = []
    for p, _d in sorted(B["recus"].par_province.items(), key=lambda kv: -sum(kv[1].values()))[:8]:
        lignes.append((p if p != "?" else tr("Non précisé"),
                       {k: sum(B[k].par_province.get(p, {}).values()) for k in ("recus", "analyses", "encours")}))
    out.append(_carte_fond(656, 238, 600, 434, tr("Par province : reçus, testés, en cours")))
    out.append(legende(672, 280, [(IND_COUL[k], l_) for k, l_ in (("recus", tr("Reçus")), ("analyses", tr("Testés")),
                                                                  ("encours", tr("En cours")))]))
    out.append(barres_groupees(672, 294, 570, 370, lignes, ("recus", "analyses", "encours"), IND_COUL,
                               {"recus": tr("Reçus"), "analyses": tr("Testés"), "encours": tr("En cours")}))
    return _fermer(out)


# --------------------------------------------------------------------------- 3. par province et zone de santé
def lieux_svgs(recs: List[L.Rec], du: date, au: date, portee: str = "") -> List[str]:
    """Reçus, testés et en cours par province et par zone de santé, puis le tableau du MSP par zone de santé."""
    B = {k: L.bloc(recs, k, du, au) for k in ("recus", "analyses", "encours")}
    out = _ouvrir(tr("Échantillons reçus, testés et en cours par province et zone de santé"),
                  (portee + " • " if portee else "") + periode_lib(du, au))
    libs = {"recus": tr("Reçus"), "analyses": tr("Testés"), "encours": tr("En cours")}
    leg = [(IND_COUL[k], libs[k]) for k in libs]
    provs = sorted(B["recus"].par_province, key=lambda p: -sum(B["recus"].par_province[p].values()))
    lp = [(p if p != "?" else tr("Non précisé"), {k: sum(B[k].par_province.get(p, {}).values()) for k in libs})
          for p in provs[:8]]
    out.append(_carte_fond(24, 76, 470, 596, tr("Par province")))
    out.append(legende(40, 118, leg))
    out.append(barres_groupees(40, 132, 440, 530, lp, tuple(libs), IND_COUL, libs))
    zs = sorted(B["recus"].par_zs, key=lambda z: -sum(B["recus"].par_zs[z].values()))
    multi = len({p for p, _z in zs}) > 1
    lz = [(_zs_lib(p, z, multi), {k: sum(B[k].par_zs.get((p, z), {}).values()) for k in libs}) for p, z in zs[:16]]
    out.append(_carte_fond(506, 76, 750, 596, tr("Par zone de santé") + (f" ({len(zs)})" if len(zs) > 16 else "")))
    out.append(legende(522, 118, leg))
    out.append(barres_groupees(522, 132, 720, 530, lz, tuple(libs), IND_COUL, libs))
    if len(zs) > 16:
        out.append(f'<text x="1240" y="664" font-size="11" fill="{GRIS}" text-anchor="end">'
                   f'{e(trf("Les {n} zones de santé les plus concernées ; toutes figurent dans le tableau et l’Excel.", n=16))}</text>')
    return [_fermer(out)] + tableau_svgs(recs, du, au, par="zs")


# --------------------------------------------------------------------------- 4. tendances journalières
def _mm(S: L.Serie, f: Callable[[str], float]) -> List[Optional[float]]:
    return L.moyenne_mobile(S.jours, f, 7) if len(S.jours) >= 7 else [f(j.isoformat()) for j in S.jours]


def _petits_multiples(titre: str, sous: str, panneaux: List[Tuple[str, List[L.Rec]]], du: date, au: date,
                      cols: int, rangs: int) -> str:
    out = _ouvrir(titre, sous)
    out.append(legende(30, 92, [("#9CC0E4", tr("Reçus par jour")), (ROUGE, tr("Positifs par jour")),
                                (NAVY, tr("Reçus, moyenne 7 jours"))], 11.5))
    out.append(f'<text x="1250" y="92" font-size="11" fill="{GRIS}" text-anchor="end">'
               f'{e(tr("Échelle propre à chaque graphique"))}</text>')
    pw, ph = (1232 - (cols - 1) * 10) / cols, (560 - (rangs - 1) * 10) / rangs
    for i, (nom, rr) in enumerate(panneaux):
        x = 24 + (i % cols) * (pw + 10)
        y = 104 + (i // cols) * (ph + 10)
        S = L.serie(rr, du, au)
        rec = sum(sum(d.values()) for d in S.recus.values())
        pos = sum(sum(d.values()) for d in S.pos.values())
        ana = sum(sum(d.values()) for d in S.ana.values())
        out.append(_carte_fond(x, y, pw, ph))
        out.append(f'<text x="{x + 12}" y="{y + 20}" font-size="13" font-weight="800" fill="{NAVY}">{e(nom)}</text>')
        out.append(f'<text x="{x + pw - 12}" y="{y + 20}" font-size="11.5" fill="{GRIS}" text-anchor="end">'
                   f'{e(trf("{r} reçus • {p} positifs ({x})", r=nb(rec), p=nb(pos), x=pct(L.positivite(pos, ana))))}</text>')
        piles = {j: {"rec": sum(d.values())} for j, d in S.recus.items()}
        posj = [sum(S.pos.get(j.isoformat(), {}).values()) or None for j in S.jours]
        out.append(graphe_jours(x + 2, y + 28, pw - 8, ph - 32, S.jours, piles, ("rec",), {"rec": "#9CC0E4"},
                                {"rec": tr("Reçus")}, [(_mm(S, lambda j: sum(S.recus.get(j, {}).values())), NAVY,
                                                        tr("Reçus, moyenne 7 jours"), False),
                                                       (posj, ROUGE, tr("Positifs"), False)], valeurs_max=False))
    return _fermer(out)


def tendances_svgs(recs: List[L.Rec], du: date, au: date, portee: str = "", province: str = "") -> List[str]:
    sous = (portee + " • " if portee else "") + periode_lib(du, au)
    S = L.serie(recs, du, au)
    if len(S.jours) < 2:
        out = _ouvrir(tr("Tendances journalières"), sous)
        out.append(_vide(0, 60, W, 600, tr("Choisissez une période de plusieurs jours (7 jours, 30 jours ou Tout) "
                                           "pour voir les courbes.")))
        return [_fermer(out)]
    J = S.jours
    svgs = []
    # A. échantillons
    out = _ouvrir(tr("Tendance journalière des échantillons"), sous)
    out.append(_carte_fond(24, 76, 1232, 300, tr("Échantillons reçus par jour, par groupe")))
    out.append(_leg_groupes(430, 100, any(d.get("nd") for d in S.recus.values())))
    out.append(legende(1000, 100, [(NAVY, tr("Moyenne 7 jours"))]))
    out.append(graphe_jours(36, 110, 1210, 260, J, S.recus, GRP_ORDRE, GRP_COUL, GRP_LIB(),
                            [(_mm(S, lambda j: sum(S.recus.get(j, {}).values())), NAVY, tr("Moyenne 7 jours"), False)]))
    out.append(_carte_fond(24, 386, 610, 286, tr("Testés et en cours par jour")))
    out.append(legende(40, 426, [(IND_COUL["analyses"], tr("Testés")), (IND_COUL["encours"], tr("En cours"))]))
    piles = {j.isoformat(): {"t": S.testes.get(j.isoformat(), 0), "c": S.encours.get(j.isoformat(), 0)} for j in J}
    out.append(graphe_jours(36, 436, 590, 230, J, piles, ("t", "c"), {"t": IND_COUL["analyses"], "c": IND_COUL["encours"]},
                            {"t": tr("Testés"), "c": tr("En cours")}))
    out.append(_carte_fond(646, 386, 610, 286, tr("Vivants et swab reçus, moyenne 7 jours")))
    out.append(legende(662, 426, [("#2F6DB5", tr("Vivants")), (GRP_COUL["swab"], tr("Swab"))]))
    out.append(graphe_jours(658, 436, 590, 230, J, None, (), None, None,
                            [(_mm(S, lambda j: sum(S.recus.get(j, {}).get(k, 0) for k in L.VIVANTS)), "#2F6DB5",
                              tr("Vivants"), False),
                             (_mm(S, lambda j: S.recus.get(j, {}).get("swab", 0)), GRP_COUL["swab"], tr("Swab"), False)]))
    svgs.append(_fermer(out))
    # B. positifs et positivité
    out = _ouvrir(tr("Tendance journalière des positifs et de la positivité"), sous)
    out.append(_carte_fond(24, 76, 1232, 300, tr("Échantillons positifs par jour, par groupe")))
    out.append(_leg_groupes(470, 100))
    out.append(legende(1000, 100, [(ROUGE, tr("Moyenne 7 jours"))]))
    out.append(graphe_jours(36, 110, 1210, 260, J, S.pos, GRP_ORDRE, GRP_COUL, GRP_LIB(),
                            [(_mm(S, lambda j: sum(S.pos.get(j, {}).values())), ROUGE, tr("Moyenne 7 jours"), False)]))
    out.append(_carte_fond(24, 386, 610, 286, tr("Positivité par groupe, 7 jours glissants")))
    out.append(_leg_groupes(40, 426))
    lig = []
    for k in L.GROUPES:
        lig.append((L.positivite_mobile(J, lambda j, k=k: S.pos.get(j, {}).get(k, 0),
                                        lambda j, k=k: S.ana.get(j, {}).get(k, 0)), GRP_COUL[k], GRP_LIB()[k], False))
    out.append(graphe_jours(36, 436, 590, 230, J, None, (), None, None, lig, pourcent=True))
    out.append(_carte_fond(646, 386, 610, 286, tr("Positivité globale, 7 jours glissants")))
    glob = L.positivite_mobile(J, lambda j: sum(S.pos.get(j, {}).values()), lambda j: sum(S.ana.get(j, {}).values()))
    quot = [L.positivite(sum(S.pos.get(j.isoformat(), {}).values()), sum(S.ana.get(j.isoformat(), {}).values()))
            for j in J]
    out.append(legende(662, 426, [(ROUGE, tr("7 jours glissants")), ("#E9A9A3", tr("Jour par jour"))]))
    out.append(graphe_jours(658, 436, 590, 230, J, None, (), None, None,
                            [(quot, "#E9A9A3", tr("Jour par jour"), True), (glob, ROUGE, tr("7 jours glissants"), False)],
                            pourcent=True))
    out.append(f'<text x="24" y="{H - 34}" font-size="11" fill="{GRIS}">'
               f'{e(tr("Positivité = positifs / (négatifs + positifs), calculée seulement si au moins 5 échantillons analysés sur 7 jours."))}</text>')
    svgs.append(_fermer(out))
    # C. par province (ensemble) ou par zone de santé (province choisie)
    if not province:
        provs = sorted({r.province for r in recs if r.province and r.n and L.dans(r, "recus", du, au)},
                       key=lambda p: -sum(r.n for r in recs if r.province == p and L.dans(r, "recus", du, au)))
        for i in range(0, min(len(provs), 12), 6):
            pan = [(p, [r for r in recs if r.province == p]) for p in provs[i:i + 6]]
            svgs.append(_petits_multiples(tr("Tendance journalière par province"), sous, pan, du, au, 3, 2))
    cpt: Dict[Tuple[str, str], int] = {}
    for r in recs:
        if r.zs and r.n and L.dans(r, "recus", du, au):
            cpt[(r.province, r.zs)] = cpt.get((r.province, r.zs), 0) + r.n
    zs = sorted(cpt, key=lambda k: -cpt[k])[:9]
    if zs:
        pan = [(z + ("" if province else f" ({p})"), [r for r in recs if r.province == p and r.zs == z]) for p, z in zs]
        svgs.append(_petits_multiples(tr("Tendance journalière par zone de santé") +
                                      (f" ({tr('les 9 plus concernées')})" if len(cpt) > 9 else ""), sous, pan, du, au, 3, 3))
    return svgs


# --------------------------------------------------------------------------- 5. un indicateur en détail
NUMEROS = {"recus": 1, "analyses": 2, "positifs": 3, "encours": 4}
COLS_G = ("nouv", "repr", "viv", "swab", "tot")


def _table_groupes(out, x, y, w, ind: str, b: L.Bloc, ana: Optional[L.Bloc]) -> float:
    """Tableau Vivants (nouveaux, reprélèvements, total) | Swab | Total, lignes selon l'indicateur. Rend le bas."""
    lw = 150
    cw = (w - lw) / len(COLS_G)
    # en-têtes : Vivants sur trois colonnes, Swab, Total
    out.append(f'<rect x="{x + lw}" y="{y}" width="{3 * cw - 4:.1f}" height="24" rx="6" fill="#E3F1DC"/>'
               f'<text x="{x + lw + 1.5 * cw:.1f}" y="{y + 16}" font-size="12.5" font-weight="800" fill="#2F6B22" '
               f'text-anchor="middle">{e(tr("VIVANTS"))}</text>')
    out.append(f'<rect x="{x + lw + 3 * cw:.1f}" y="{y}" width="{cw - 4:.1f}" height="24" rx="6" fill="#E9E1F4"/>'
               f'<text x="{x + lw + 3.5 * cw:.1f}" y="{y + 16}" font-size="12.5" font-weight="800" fill="{GRP_COUL["swab"]}" '
               f'text-anchor="middle">{e(tr("SWAB"))}</text>')
    y += 30
    libs = {"nouv": tr("Nouveaux"), "repr": tr("Reprél."), "viv": tr("Total"), "swab": tr("(décès)"), "tot": tr("TOTAL")}
    for j, k in enumerate(COLS_G):
        col = GRP_COUL.get(k, NAVY)
        out.append(f'<text x="{x + lw + (j + .5) * cw:.1f}" y="{y + 12}" font-size="12.5" font-weight="800" fill="{col}" '
                   f'text-anchor="middle">{e(libs[k])}</text>')
    y += 22

    def val_res(k, res):
        return b.res("tot", res) if k == "tot" else b.res(k, res)

    def val(k):
        return b.total if k == "tot" else b.g(k)
    if ind in ("recus", "encours"):
        rangs = [(IND_LIB()[ind].replace(tr("Échantillons") + " ", "").capitalize(), val, "fort")]
    elif ind == "analyses":
        rangs = [(tr("Négatifs"), lambda k: val_res(k, L.NEGATIF), ""),
                 (tr("Positifs"), lambda k: val_res(k, L.POSITIF), "rouge")]
        if b.res("tot", L.INDET):
            rangs.append((tr("Non concluants"), lambda k: val_res(k, L.INDET), "gris"))
        rangs += [(tr("Total analysés"), val, "fort"),
                  (tr("Positivité"), lambda k: L.positivite(val_res(k, L.POSITIF),
                                                            val_res(k, L.POSITIF) + val_res(k, L.NEGATIF)), "pct")]
    else:
        def a_np(k):
            return (ana.res("tot" if k == "tot" else k, L.POSITIF) + ana.res("tot" if k == "tot" else k, L.NEGATIF))
        rangs = [(tr("Positifs"), val, "fort"), (tr("Analysés (nég. + pos.)"), a_np, ""),
                 (tr("Positivité"), lambda k: L.positivite(val(k), a_np(k)), "pct")]
    rh = min(64, 300 / len(rangs))
    vmax = max([val(k) for k in ("nouv", "repr", "swab")] + [1])
    for i, (lib, f, style) in enumerate(rangs):
        yy = y + i * rh
        out.append(f'<text x="{x + 4}" y="{yy + rh / 2 + 5:.1f}" font-size="13.5" font-weight="700" fill="{ENCRE}">'
                   f'{e(lib)}</text>')
        for j, k in enumerate(COLS_G):
            v = f(k)
            cx = x + lw + j * cw
            fill, ink, taille = "#F6F8FB", ENCRE, 18
            if style == "fort":
                taille = 24
                if k in ("nouv", "repr", "swab"):
                    a = v / vmax if vmax else 0
                    fill = RAMPES[ind][min(4, int(a * 4.999))] if v else "#F6F8FB"
                    ink = "#FFFFFF" if v and a > .55 else ENCRE
                else:
                    fill = "#E7ECF3"
            elif style == "rouge":
                ink = ROUGE
            elif style == "gris":
                ink = GRIS
            if k == "tot" and style != "pct":
                fill = "#E7ECF3"
            txt = pct(v) if style == "pct" else nb(v)
            out.append(f'<rect x="{cx + 3:.1f}" y="{yy + 3:.1f}" width="{cw - 6:.1f}" height="{rh - 6:.1f}" rx="7" '
                       f'fill="{fill}"><title>{e(lib)} • {e(GRP_LIB().get(k, tr("Total")))} : {e(txt)}</title></rect>')
            out.append(f'<text x="{cx + cw / 2:.1f}" y="{yy + rh / 2 + taille * .36:.1f}" font-size="{taille}" '
                       f'font-weight="800" fill="{ink}" text-anchor="middle">{e(txt)}</text>')
    return y + len(rangs) * rh


def bloc_svg(recs: List[L.Rec], ind: str, du: date, au: date, portee: str = "") -> str:
    b = L.bloc(recs, ind, du, au)
    ana = L.bloc(recs, "analyses", du, au) if ind == "positifs" else None
    titre = f"{NUMEROS[ind]}. {IND_LIB()[ind]}"
    out = _ouvrir(titre, (portee + " • " if portee else "") + periode_lib(du, au))
    out.append(_carte_fond(24, 76, 600, 596, tr("Vivants (nouveaux, reprélèvements) et swab")))
    yb = _table_groupes(out, 40, 112, 570, ind, b, ana)
    # part de chaque groupe
    yb += 20
    out.append(f'<text x="40" y="{yb}" font-size="12.5" font-weight="800" fill="{NAVY}">'
               f'{e(tr("PART DE CHAQUE GROUPE"))}</text>')
    out.append(_part(40, yb + 10, 570, b.groupes, GRP_ORDRE, GRP_COUL, GRP_LIB(), 20))
    out.append(_leg_groupes(40, yb + 52, bool(b.g("nd"))))
    yb += 72
    if b.g("nd"):
        out.append(f'<text x="40" y="{yb}" font-size="11.5" fill="{GRIS}">'
                   f'{e(trf("Non précisé : {n} (tableau agrégé sans détail, ou catégorie absente).", n=nb(b.g("nd"))))}</text>')
        yb += 18
    # reprélèvements : CTE / hors CTE (liste linéaire)
    if ind in ("recus", "analyses", "positifs") and yb < 600:
        C = L.bilan_cte(recs, du, au)
        if C.avec_structure:
            out.append(f'<text x="40" y="{yb + 14}" font-size="12.5" font-weight="800" fill="{NAVY}">'
                       f'{e(tr("REPRÉLÈVEMENTS CHEZ LES VIVANTS (REÇUS) : CTE OU HORS CTE"))}</text>')
            out.append(_part(40, yb + 24, 570, C.classes, CTE_ORDRE, CTE_COUL, CTE_LIB(), 18))
            out.append(legende(40, yb + 62, [(CTE_COUL[k], f"{CTE_LIB()[k]} {nb(C.classes.get(k, 0))}") for k in CTE_ORDRE]))
    # à droite : par province, par zone de santé
    lignes = sorted(((p if p != "?" else tr("Non précisé"), d) for p, d in b.par_province.items()),
                    key=lambda kv: -sum(kv[1].values()))
    np_ = min(6, len(lignes))
    hp = 60 + max(2, np_) * 30
    out.append(_carte_fond(636, 76, 620, hp, tr("Par province")))
    out.append(_leg_groupes(652, 116, any(d.get("nd") for _p, d in lignes)))
    out.append(barres_horizontales(652, 128, 590, hp - 60, lignes[:6], GRP_ORDRE, GRP_COUL, GRP_LIB()))
    zs = sorted(b.par_zs.items(), key=lambda kv: -sum(kv[1].values()))
    multi = len({p for (p, _z), _d in zs}) > 1
    lz = [(_zs_lib(p, z, multi), d) for (p, z), d in zs]
    yz = 76 + hp + 10
    nz = max(1, min(14, int((672 - yz - 50) / 26)))
    out.append(_carte_fond(636, yz, 620, 672 - yz, tr("Par zone de santé") +
                           (f" ({tr('les plus concernées')})" if len(lz) > nz else "")))
    out.append(barres_horizontales(652, yz + 38, 590, 672 - yz - 46, lz[:nz], GRP_ORDRE, GRP_COUL, GRP_LIB()))
    return _fermer(out)


# --------------------------------------------------------------------------- 6. reprélèvements : CTE ou hors CTE
def cte_svg(recs: List[L.Rec], du: date, au: date, portee: str = "") -> str:
    C = L.bilan_cte(recs, du, au)
    out = _ouvrir(tr("Reprélèvements chez les vivants : en CTE ou hors CTE"),
                  (portee + " • " if portee else "") + periode_lib(du, au))
    if not C.avec_structure:
        out.append(_vide(0, 60, W, 600, tr("Il faut la liste linéaire du laboratoire avec la structure de prélèvement "
                                           "(colonne PROVENANCE) pour ce volet.")))
        return _fermer(out)
    x, w, gap = 24, 400, 16
    for i, k in enumerate(CTE_ORDRE):
        n = C.classes.get(k, 0)
        rr = C.res.get(k, {})
        po, ne = rr.get(L.POSITIF, 0), rr.get(L.NEGATIF, 0)
        xx = x + i * (w + gap)
        out.append(f'<rect x="{xx}" y="76" width="{w}" height="118" rx="12" fill="#FFFFFF" stroke="{TRAIT}"/>'
                   f'<rect x="{xx}" y="76" width="6" height="118" rx="3" fill="{CTE_COUL[k]}"/>'
                   f'<text x="{xx + 20}" y="102" font-size="13" font-weight="700" fill="{GRIS}">'
                   f'{e(CTE_LIB()[k].upper())}</text>'
                   f'<text x="{xx + 20}" y="146" font-size="40" font-weight="800" fill="{ENCRE}">{nb(n)}</text>'
                   f'<text x="{xx + w - 18}" y="144" font-size="20" font-weight="800" fill="{CTE_COUL[k] if k != L.ND else GRIS}" '
                   f'text-anchor="end">{pct(100 * n / C.total if C.total else None)}</text>'
                   f'<text x="{xx + 20}" y="176" font-size="12.5" fill="{ENCRE}">'
                   f'{e(trf("{p} positifs sur {a} analysés : positivité {x}", p=nb(po), a=nb(po + ne), x=pct(L.positivite(po, po + ne))))}'
                   f'</text>')
    # par jour
    jours = [du + timedelta(days=i) for i in range((au - du).days + 1)]
    out.append(_carte_fond(24, 206, 820, 230, tr("Reprélèvements chez les vivants reçus par jour")))
    out.append(legende(40, 248, [(CTE_COUL[k], CTE_LIB()[k]) for k in CTE_ORDRE]))
    out.append(graphe_jours(36, 256, 800, 176, jours, C.par_jour, CTE_ORDRE, CTE_COUL, CTE_LIB()))
    # structures les plus fréquentes
    top = sorted(C.structures.items(), key=lambda kv: -kv[1])[:9]
    out.append(_carte_fond(856, 206, 400, 466, tr("Structures les plus fréquentes")))
    for i, ((s_, c_), n) in enumerate(top):
        yy = 252 + i * 44
        vm = top[0][1] or 1
        out.append(f'<text x="872" y="{yy}" font-size="12" font-weight="700" fill="{ENCRE}">'
                   f'{e(s_ if len(s_) <= 30 else s_[:29] + "…")}</text>'
                   f'<rect x="872" y="{yy + 8}" width="{300 * n / vm:.1f}" height="12" rx="3" fill="{CTE_COUL[c_]}">'
                   f'<title>{e(s_)} : {nb(n)} ({e(CTE_LIB()[c_])})</title></rect>'
                   f'<text x="{878 + 300 * n / vm:.1f}" y="{yy + 19}" font-size="11.5" font-weight="800" fill="{ENCRE}">'
                   f'{nb(n)}</text>')
    # par zone de santé
    zs = sorted(C.par_zs.items(), key=lambda kv: -sum(kv[1].values()))[:7]
    multi = len({p for (p, _z), _d in zs}) > 1
    lz = [(_zs_lib(p, z, multi), d) for (p, z), d in zs]
    out.append(_carte_fond(24, 446, 820, 226, tr("Par zone de santé")))
    out.append(barres_horizontales(40, 476, 790, 190, lz, CTE_ORDRE, CTE_COUL, CTE_LIB()))
    mots = ", ".join(L.mots_cte())
    out.append(f'<text x="24" y="{H - 34}" font-size="11" fill="{GRIS}">'
               f'{e(trf("CTE : structure de prélèvement contenant {m}. Non précisé : provenance vide, ou reprélèvement d’un tableau agrégé du MSP.", m=mots))}</text>')
    return _fermer(out)


# --------------------------------------------------------------------------- 7. cartes
def classes(valeurs: List[int]) -> List[Tuple[int, int]]:
    """Jusqu'à 5 classes par seuils naturels (Jenks) pour les valeurs > 0 ; bornes incluses."""
    v = sorted(x for x in valeurs if x > 0)
    if not v:
        return []
    u = sorted(set(v))
    k = min(5, len(u))
    if k == len(u):
        return [(x, x) for x in u]
    n = len(v)
    # Fisher-Jenks : variance intra-classe minimale
    INF = float("inf")
    cum, cum2 = [0.0], [0.0]
    for x in v:
        cum.append(cum[-1] + x)
        cum2.append(cum2[-1] + x * x)

    def ssd(i, j):            # v[i:j]
        m = j - i
        s1 = cum[j] - cum[i]
        return (cum2[j] - cum2[i]) - s1 * s1 / m
    cout = [[INF] * (n + 1) for _ in range(k + 1)]
    coupe = [[0] * (n + 1) for _ in range(k + 1)]
    cout[0][0] = 0.0
    for c in range(1, k + 1):
        for j in range(c, n + 1):
            for i in range(c - 1, j):
                if cout[c - 1][i] < INF:
                    val = cout[c - 1][i] + ssd(i, j)
                    if val < cout[c][j]:
                        cout[c][j], coupe[c][j] = val, i
    bornes, j = [], n
    for c in range(k, 0, -1):
        i = coupe[c][j]
        bornes.append((v[i], v[j - 1]))
        j = i
    bornes.reverse()
    out, bas = [], 1
    for lo, hi in bornes:            # classes jointives et sans chevauchement (valeurs entières)
        if hi >= bas:
            out.append((max(bas, lo if not out else bas), hi))
            bas = hi + 1
    if out:
        out[0] = (1, out[0][1])
    return out


def _couleur(v: int, cls: List[Tuple[int, int]], ind: str) -> str:
    if not v:
        return "#FFFFFF"
    r = RAMPES[ind]
    for i, (a, b) in enumerate(cls):
        if a <= v <= b:
            k = i if len(cls) >= 5 else (round(1 + i * 3 / (len(cls) - 1)) if len(cls) > 1 else 3)
            return r[min(4, k)]
    return r[4]


def _formes(niveau: str, province: str, zs: str):
    N = geo.niveaux()
    cp, cz = cle(province), cle(zs)
    if niveau == "zone":
        aires = [a for a in geo.aires_province(province) if cle(a["z"]) == cz]
        formes = [{"nom": a["a"], "anneaux": [r for poly in a["polys"] for r in poly], "c": a["c"], "bb": a["bb"],
                   "cle": (cle(a["z"]), cle(a["a"]))} for a in aires]
        z = geo.trouver_zone(province, zs)
        return formes, ([z["r"]] if z else [])
    if niveau == "province":
        zones = [z for z in N["zones"] if cle(z["p"]) == cp]
        formes = [{"nom": z["z"], "anneaux": z["r"], "c": z["c"], "bb": z["bb"], "cle": (cle(z["z"]),)} for z in zones]
        return formes, [x["r"] for x in N["provinces"] if cle(x["p"]) == cp]
    formes = [{"nom": x["p"], "anneaux": x["r"], "c": x["c"], "bb": x["bb"], "cle": (cle(x["p"]),)} for x in N["provinces"]]
    return formes, []


def _valeurs(recs, ind, du, au, niveau, province, zs) -> Dict[Tuple[str, ...], int]:
    out: Dict[Tuple[str, ...], int] = {}
    for r in recs:
        if not r.n or not L.dans(r, ind, du, au):
            continue
        if niveau == "national":
            k = (cle(r.province),)
        elif niveau == "province":
            if cle(r.province) != cle(province):
                continue
            k = (cle(r.zs),)
        else:
            if cle(r.zs) != cle(zs) or (province and cle(r.province) != cle(province)):
                continue
            k = (cle(r.zs), cle(r.aire))
        if all(k):
            out[k] = out.get(k, 0) + r.n
    return out


def _valeurs_groupes(recs, ind, du, au, niveau, province, zs) -> Dict[Tuple[str, ...], Dict[str, int]]:
    """Comme _valeurs, mais par groupe : viv (nouveaux + reprélèvements), swab, nd."""
    out: Dict[Tuple[str, ...], Dict[str, int]] = {}
    for r in recs:
        if not r.n or not L.dans(r, ind, du, au):
            continue
        if niveau == "national":
            k = (cle(r.province),)
        elif niveau == "province":
            if cle(r.province) != cle(province):
                continue
            k = (cle(r.zs),)
        else:
            if cle(r.zs) != cle(zs) or (province and cle(r.province) != cle(province)):
                continue
            k = (cle(r.zs), cle(r.aire))
        if all(k):
            g = L.groupe(r)
            g = "viv" if g in L.VIVANTS else g
            d = out.setdefault(k, {})
            d[g] = d.get(g, 0) + r.n
    return out


def _etiquettes_groupes(out, formes, vals, grp, P, x_col, col_w, haut, zh, petit: bool, mid: str) -> set:
    """Étiquettes reliées par une flèche : nom, total, vivants et swab (une par forme, rangées du nord au sud)."""
    bh = 40 if petit else 54
    gap = 5 if petit else 8
    nmax = max(1, int((zh + gap) // (bh + gap)))
    nmax = min(nmax, 6 if petit else 8)
    choisies = sorted([f for f in formes if vals.get(f["cle"], 0)], key=lambda f: -vals[f["cle"]])[:nmax]
    if not choisies:
        return set()
    pts = {id(f): P(*f["c"]) for f in choisies}
    choisies.sort(key=lambda f: pts[id(f)][1])
    ys = []
    for f in choisies:
        y = min(max(pts[id(f)][1] - bh / 2, haut), haut + zh - bh)
        if ys and y < ys[-1] + bh + gap:
            y = ys[-1] + bh + gap
        ys.append(y)
    for i in range(len(ys) - 1, -1, -1):          # remonter ce qui dépasse en bas
        lim = haut + zh - bh if i == len(ys) - 1 else ys[i + 1] - bh - gap
        ys[i] = min(ys[i], lim)
    out.append(f'<defs><marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
               f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{NAVY}"/></marker></defs>')
    fs1, fs2 = (11.5, 10) if petit else (14, 12)
    for f, y in zip(choisies, ys):
        cx, cy = pts[id(f)]
        d = grp.get(f["cle"], {})
        viv, swab, nd = d.get("viv", 0), d.get("swab", 0), d.get("nd", 0)
        tot = vals[f["cle"]]
        out.append(f'<path d="M{x_col:.1f} {y + bh / 2:.1f} L{cx + 3:.1f} {cy:.1f}" fill="none" stroke="{NAVY}" '
                   f'stroke-width="1.3" marker-end="url(#{mid})" opacity=".85"/>')
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="{NAVY}"/>')
        out.append(f'<rect x="{x_col:.1f}" y="{y:.1f}" width="{col_w:.1f}" height="{bh}" rx="7" fill="#FFFFFF" '
                   f'stroke="{TRAIT}"/><rect x="{x_col:.1f}" y="{y:.1f}" width="4" height="{bh}" rx="2" fill="{ROUGE}"/>')
        nom = f["nom"] if len(f["nom"]) <= (14 if petit else 18) else f["nom"][:(13 if petit else 17)] + "…"
        out.append(f'<text x="{x_col + 10:.1f}" y="{y + fs1 + 3:.1f}" font-size="{fs1}" font-weight="800" fill="{ENCRE}">'
                   f'{e(nom)}</text><text x="{x_col + col_w - 8:.1f}" y="{y + fs1 + 3:.1f}" font-size="{fs1}" '
                   f'font-weight="800" fill="{ROUGE}" text-anchor="end">{nb(tot)}</text>')
        y2 = y + fs1 + fs2 + 7
        txt = f'<tspan fill="{GRP_COUL["nouv"]}" font-weight="800">{e(tr("Vivants"))} {nb(viv)}</tspan>  ' \
              f'<tspan fill="{GRP_COUL["swab"]}" font-weight="800">{e(tr("Swab"))} {nb(swab)}</tspan>' + \
              (f'  <tspan fill="{GRIS}">ND {nb(nd)}</tspan>' if nd else "")
        out.append(f'<text x="{x_col + 10:.1f}" y="{y2:.1f}" font-size="{fs2}">{txt}</text>')
        if not petit or bh >= 40:
            bw = col_w - 20
            by = y + bh - (8 if petit else 11)
            t_ = (viv + swab + nd) or 1
            out.append(f'<rect x="{x_col + 10:.1f}" y="{by:.1f}" width="{bw * viv / t_:.1f}" height="4" fill="{GRP_COUL["nouv"]}"/>'
                       f'<rect x="{x_col + 10 + bw * viv / t_:.1f}" y="{by:.1f}" width="{bw * swab / t_:.1f}" height="4" '
                       f'fill="{GRP_COUL["swab"]}"/>')
    return {f["cle"] for f in choisies}


def _proche(f, g) -> bool:
    a, b = f["bb"], g["bb"]
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def carte_svg(recs: List[L.Rec], ind: str, du: date, au: date, niveau: str = "national", province: str = "",
              zs: str = "", lien: Optional[Callable] = None, w: int = W, h: int = H, cadre: bool = True,
              titre: str = "", fleches: Optional[bool] = None) -> str:
    """Carte choroplèthe d'un indicateur. Au niveau national, cadrage sur les provinces qui ont des échantillons.

    fleches : étiquettes « vivants / swab » reliées à chaque lieu (par défaut pour les positifs)."""
    fleches = (ind == "positifs") if fleches is None else fleches
    if niveau == "zone" and not zs:
        niveau = "province"
    if niveau == "province" and not province:
        niveau = "national"
    formes, contour = _formes(niveau, province, zs)
    lieu = {"national": tr("par province"), "province": trf("par zone de santé, province {p}", p=province),
            "zone": trf("par aire de santé, zone de santé {z}", z=zs)}[niveau]
    titre = titre or f"{IND_LIB()[ind]} {lieu}"
    vals = _valeurs(recs, ind, du, au, niveau, province, zs)
    hors = L.non_localises([r for r in recs if (niveau == "national" or cle(r.province) == cle(province))
                            and (niveau != "zone" or cle(r.zs) == cle(zs))], ind, du, au, niveau)
    out = _ouvrir(titre, periode_lib(du, au), w, h) if cadre else [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" style="font-family:{e(FONT)}">',
        f'<rect width="{w}" height="{h}" rx="10" fill="{FOND}"/>',
        f'<text x="14" y="24" font-size="15" font-weight="800" fill="{NAVY}">{e(titre)}</text>']
    haut = 70 if cadre else 34
    bas = 70 if cadre else 44
    if not formes:
        out.append(_vide(0, haut, w, h - haut - bas, tr("Contours introuvables pour ce niveau.")))
        return _fermer(out, w=w, h=h) if cadre else "".join(out) + "</svg>"
    avec = [f for f in formes if vals.get(f["cle"], 0)]
    cles_recus = set(_valeurs(recs, "recus", du, au, niveau, province, zs))
    ref = [f for f in formes if f["cle"] in cles_recus] or formes
    if niveau != "national" and len(ref) < len(formes):        # garder un peu de contexte autour
        ref = ref + [f for f in formes if any(_proche(f, g) for g in ref)]
    x0 = min(f["bb"][0] for f in ref); y0 = min(f["bb"][1] for f in ref)
    x1 = max(f["bb"][2] for f in ref); y1 = max(f["bb"][3] for f in ref)
    m = 0.06 * max(x1 - x0, y1 - y0)
    x0, y0, x1, y1 = x0 - m, y0 - m, x1 + m, y1 + m
    k = math.cos(math.radians((y0 + y1) / 2))
    lg = 250 if cadre else 0                    # légende à droite (diapositive)
    zw, zh = w - lg - 24, h - haut - bas
    col_w = (224 if cadre else 182) if fleches and avec else 0
    zw -= col_w + (14 if col_w else 0)
    s = min(zw / ((x1 - x0) * k), zh / (y1 - y0))
    ox = 12 + (zw - s * (x1 - x0) * k) / 2
    oy = haut + (zh - s * (y1 - y0)) / 2

    def P(lon, lat):
        return ox + (lon - x0) * k * s, oy + (y1 - lat) * s

    def chemin(anneaux):
        return "".join("M" + "L".join(f"{P(x, y)[0]:.1f} {P(x, y)[1]:.1f}" for x, y in r) + "Z" for r in anneaux)
    cid = f"clip{abs(hash((ind, niveau, province, zs, w))) % 10 ** 6}"
    out.append(f'<defs><clipPath id="{cid}"><rect x="8" y="{haut}" width="{zw + 8}" height="{zh}"/></clipPath></defs>')
    out.append(f'<g clip-path="url(#{cid})">')
    cls = classes(list(vals.values()))
    for f in formes:
        v = vals.get(f["cle"], 0)
        fill = _couleur(v, cls, ind)
        info = f"{f['nom']} : " + (nb(v) if v else tr("aucun échantillon"))
        url = None
        if lien and niveau == "national":
            url = lien("province", f["nom"], "")
        elif lien and niveau == "province":
            url = lien("zone", province, f["nom"])
        forme = (f'<path d="{chemin(f["anneaux"])}" fill="{fill}" stroke="#7C8896" stroke-width=".7" '
                 f'stroke-linejoin="round" fill-rule="evenodd"><title>{e(info)}</title></path>')
        out.append(f'<a href="{e(url)}">{forme}</a>' if url else forme)
    for r in contour:
        out.append(f'<path d="{chemin(r)}" fill="none" stroke="{NAVY}" stroke-width="2.2" fill-rule="evenodd" '
                   'style="pointer-events:none"/>')
    # étiquettes : valeur et nom des formes avec des échantillons (les plus grandes valeurs d'abord)
    pris = []
    appeles = set()
    if col_w:
        grp = _valeurs_groupes(recs, ind, du, au, niveau, province, zs)
        fl: List[str] = []
        appeles = _etiquettes_groupes(fl, formes, vals, grp, P, 12 + zw + 14, col_w, haut, zh, not cadre, cid + "f")
    for f in sorted(avec, key=lambda f: -vals[f["cle"]]):
        if f["cle"] in appeles:
            continue
        x, y = P(*f["c"])
        v = vals[f["cle"]]
        nom = f["nom"]
        lw = max(len(nom) * 6.2, len(nb(v)) * 9)
        b = (x - lw / 2, y - 16, x + lw / 2, y + 16)
        if any(not (b[2] < q[0] or b[0] > q[2] or b[3] < q[1] or b[1] > q[3]) for q in pris):
            bv = (x - 10, y - 8, x + 10, y + 8)
            if any(not (bv[2] < q[0] or bv[0] > q[2] or bv[3] < q[1] or bv[1] > q[3]) for q in pris):
                continue
            pris.append(bv)
            out.append(f'<text x="{x:.1f}" y="{y + 5:.1f}" font-size="12" font-weight="800" fill="{ENCRE}" '
                       f'text-anchor="middle" paint-order="stroke" stroke="#fff" stroke-width="3" '
                       f'style="pointer-events:none">{nb(v)}</text>')
            continue
        pris.append(b)
        out.append(f'<text x="{x:.1f}" y="{y - 2:.1f}" font-size="{11 if niveau != "national" else 12}" font-weight="700" '
                   f'fill="{ENCRE}" text-anchor="middle" paint-order="stroke" stroke="#fff" stroke-width="3" '
                   f'style="pointer-events:none">{e(nom)}</text>')
        out.append(f'<text x="{x:.1f}" y="{y + 14:.1f}" font-size="{15 if cadre else 13}" font-weight="800" fill="{ENCRE}" '
                   f'text-anchor="middle" paint-order="stroke" stroke="#fff" stroke-width="3.4" '
                   f'style="pointer-events:none">{nb(v)}</text>')
    out.append("</g>")
    if col_w:
        out += fl
    # légende
    items = []
    for a, b_ in cls:                     # libellés : plus petite et plus grande valeur réelles de la classe
        dans_cl = [v for v in vals.values() if a <= v <= b_]
        lo, hi = (min(dans_cl), max(dans_cl)) if dans_cl else (a, b_)
        items.append((_couleur(a, cls, ind), nb(lo) if lo == hi else f"{nb(lo)} – {nb(hi)}"))
    items.append(("#FFFFFF", tr("aucun")))
    total = sum(vals.values())
    if cadre:
        lx, ly = w - lg + 4, haut + 10
        out.append(f'<text x="{lx}" y="{ly + 10}" font-size="13" font-weight="800" fill="{NAVY}">'
                   f'{e(tr("Nombre d’échantillons"))}</text>')
        for i, (c_, t) in enumerate(items):
            yy = ly + 30 + i * 26
            out.append(f'<rect x="{lx}" y="{yy}" width="22" height="16" rx="3" fill="{c_}" stroke="#7C8896" stroke-width=".7"/>'
                       f'<text x="{lx + 30}" y="{yy + 13}" font-size="13" fill="{ENCRE}">{e(t)}</text>')
        yy = ly + 40 + len(items) * 26
        out.append(f'<text x="{lx}" y="{yy + 10}" font-size="13" font-weight="700" fill="{ENCRE}">'
                   f'{e(trf("Total placé : {n}", n=nb(total)))}</text>')
        if hors:
            yy += 20
            out.append(f'<text x="{lx}" y="{yy + 10}" font-size="12" fill="{GRIS}">'
                       f'{e(trf("Sans lieu à ce niveau : {n}", n=nb(hors)))}</text>')
        noms = {f["cle"]: f["nom"] for f in formes}
        rang = sorted(((noms.get(k_, k_[-1]), v_) for k_, v_ in vals.items()), key=lambda t: -t[1])
        if rang:
            yy += 40
            out.append(f'<text x="{lx}" y="{yy}" font-size="13" font-weight="800" fill="{NAVY}">{e(tr("Classement"))}</text>')
            vm = rang[0][1] or 1
            nmax = max(1, min(12, int((h - bas - yy - 70) / 21)))
            for i, (nom, v_) in enumerate(rang[:nmax]):
                y_ = yy + 22 + i * 21
                out.append(f'<text x="{lx}" y="{y_}" font-size="11.5" fill="{ENCRE}">{e(nom if len(nom) <= 17 else nom[:16] + "…")}</text>'
                           f'<rect x="{lx + 118}" y="{y_ - 10}" width="{70 * v_ / vm:.1f}" height="11" rx="2" '
                           f'fill="{_couleur(v_, cls, ind)}" stroke="#7C8896" stroke-width=".5"/>'
                           f'<text x="{lx + 194 + 0 * v_:.0f}" y="{y_}" font-size="11.5" font-weight="800" fill="{ENCRE}">{nb(v_)}</text>')
            yy += 22 + min(len(rang), nmax) * 21
        if any(r.source == "agregat" for r in recs):
            for i, t in enumerate((tr("Tableau agrégé : échantillons"), tr("placés au lieu du site de"),
                                   tr("laboratoire, pas du patient."))):
                out.append(f'<text x="{lx}" y="{yy + 14 + i * 16}" font-size="11" fill="{GRIS}">{e(t)}</text>')
        if lien and niveau != "zone":
            out.append(f'<text x="{lx}" y="{h - bas - 4}" font-size="11.5" fill="{GRIS}">'
                       f'{e(tr("Cliquez une zone pour le détail."))}</text>')
        return _fermer(out, tr("Contours : GRID3 / CIESIN, simplifiés • Source : laboratoires MVE 17 • E-Mapping DRC"), w, h)
    out.append(legende(14, h - 16, items[:6], 10.5))
    out.append(f'<text x="{w - 14}" y="{h - 16}" font-size="11" font-weight="700" fill="{ENCRE}" text-anchor="end">'
               f'{e(trf("Total : {n}", n=nb(total)))}</text>')
    out.append("</svg>")
    return "".join(out)


def carte_multiples(recs: List[L.Rec], du: date, au: date, niveau: str = "national", province: str = "",
                    zs: str = "") -> str:
    """Les quatre indicateurs côte à côte (2 × 2), même cadrage."""
    lieu = {"national": tr("par province"), "province": trf("par zone de santé, province {p}", p=province),
            "zone": trf("par aire de santé, zone de santé {z}", z=zs)}.get(niveau, "")
    out = _ouvrir(trf("Cartes du laboratoire {l}", l=lieu), periode_lib(du, au))
    cw, ch = 610, 296
    for i, ind in enumerate(L.INDICATEURS):
        x = 24 + (i % 2) * (cw + 12)
        y = 72 + (i // 2) * (ch + 8)
        s = carte_svg(recs, ind, du, au, niveau, province, zs, w=cw, h=ch, cadre=False, titre=IND_LIB()[ind])
        out.append(f'<svg x="{x}" y="{y}" width="{cw}" height="{ch}" viewBox="0 0 {cw} {ch}">' +
                   s.split(">", 1)[1])
    return _fermer(out, tr("Contours : GRID3 / CIESIN, simplifiés • Source : laboratoires MVE 17 • E-Mapping DRC"))


# --------------------------------------------------------------------------- 8. présentation « Opérations »
def histogramme_groupe(x, y, w, h, cats: List[Tuple[str, Dict[str, int]]], ordre: Sequence[str],
                       couleurs: Dict[str, str], libelles: Dict[str, str], sous: Dict[str, str] = None) -> str:
    """Histogramme groupé vertical : un groupe de barres par catégorie (province ou ZS), valeur sur chaque barre.
    Un trait sous les deux premières barres rappelle qu'elles forment les vivants."""
    if not cats:
        return _vide(x, y, w, h, tr("Aucune donnée sur la période."))
    vmax = max(max(d.get(k, 0) for k in ordre) for _l, d in cats) or 1
    pas_v = _pas(vmax)
    top = math.ceil(vmax * 1.08 / pas_v) * pas_v
    gx, gy, gw, gh = x + 46, y + 8, w - 54, h - (66 if sous else 48)
    out = []
    v = 0
    while v <= top + 1e-9:
        yy = gy + gh - gh * v / top
        out.append(f'<line x1="{gx}" y1="{yy:.1f}" x2="{gx + gw}" y2="{yy:.1f}" stroke="#E9EDF2"/>'
                   f'<text x="{gx - 6}" y="{yy + 4:.1f}" font-size="11" fill="{GRIS}" text-anchor="end">{nb(v)}</text>')
        v += pas_v
    n = len(cats)
    pas = gw / n
    nb_b = len(ordre)
    bw = min(46, (pas * .78) / nb_b)
    for i, (lib, d) in enumerate(cats):
        x0 = gx + i * pas + (pas - bw * nb_b) / 2
        for m, k in enumerate(ordre):
            val = d.get(k, 0)
            hh = gh * val / top
            bx = x0 + m * bw
            if k == "nd" and not val:          # « non précisé » : rien à montrer quand il est nul
                continue
            out.append(f'<rect x="{bx + 1:.1f}" y="{gy + gh - hh:.1f}" width="{bw - 2:.1f}" height="{max(hh, .8):.1f}" '
                       f'rx="3" fill="{couleurs[k]}"><title>{e(lib)} : {e(libelles[k])} {nb(val)}</title></rect>')
            fs = 12 if bw > 24 else 10
            out.append(f'<text x="{bx + bw / 2:.1f}" y="{gy + gh - hh - 5:.1f}" font-size="{fs}" font-weight="800" '
                       f'fill="{ENCRE}" text-anchor="middle">{nb(val)}</text>')
        if nb_b >= 3:     # accolade des vivants (deux premières barres)
            yb = gy + gh + 6
            out.append(f'<path d="M{x0 + 2:.1f} {yb} v4 H{x0 + 2 * bw - 2:.1f} v-4" fill="none" stroke="{GRP_COUL["nouv"]}" '
                       f'stroke-width="1.4"/>')
        lab = lib if len(lib) <= int(pas / 6.6) else lib[:max(4, int(pas / 6.6) - 1)] + "…"
        out.append(f'<text x="{gx + (i + .5) * pas:.1f}" y="{gy + gh + 28:.1f}" font-size="13" font-weight="700" '
                   f'fill="{ENCRE}" text-anchor="middle">{e(lab)}</text>')
        if sous and sous.get(lib):
            out.append(f'<text x="{gx + (i + .5) * pas:.1f}" y="{gy + gh + 46:.1f}" font-size="11" fill="{ROUGE}" '
                       f'font-weight="700" text-anchor="middle">{e(sous[lib])}</text>')
    out.append(f'<line x1="{gx}" y1="{gy + gh}" x2="{gx + gw}" y2="{gy + gh}" stroke="#9AA6B2"/>')
    return "".join(out)


def _chip(x, y, w, h, coul, titre, valeur, detail, part: Optional[float]) -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="#FFFFFF" stroke="{TRAIT}"/>'
            f'<rect x="{x}" y="{y}" width="6" height="{h}" rx="3" fill="{coul}"/>'
            f'<text x="{x + 18}" y="{y + 24}" font-size="12.5" font-weight="800" fill="{coul}">{e(titre.upper())}</text>'
            f'<text x="{x + 18}" y="{y + 66}" font-size="36" font-weight="800" fill="{ENCRE}">{nb(valeur)}</text>'
            + (f'<text x="{x + w - 16}" y="{y + 64}" font-size="20" font-weight="800" fill="{coul}" text-anchor="end">'
               f'{pct(part)}</text>' if part is not None else "")
            + f'<text x="{x + 18}" y="{y + h - 14}" font-size="12" fill="{GRIS}">{e(detail)}</text>')


def operation_svg(recs: List[L.Rec], ind: str, du: date, au: date, portee: str = "", province: str = "",
                  titre: str = "") -> str:
    """Un indicateur pour les opérations : total, nouveaux prélèvements, reprélèvements (vivants) et swab, puis
    histogramme groupé par province (par zone de santé si une province est choisie) et part vivants / swab."""
    b = L.bloc(recs, ind, du, au)
    ana = L.bloc(recs, "analyses", du, au) if ind == "positifs" else None
    out = _ouvrir(titre or f"{NUMEROS[ind]}. {IND_LIB()[ind]}", (portee + " • " if portee else "") + periode_lib(du, au))
    tot = b.total or 0
    ligne_total = trf("Vivants {v} • Swab {s}", v=nb(b.g("viv")), s=nb(b.g("swab"))) + (
        f" • ND {nb(b.g('nd'))}" if b.g("nd") else "")

    def posit(k):
        if not ana:
            return None
        po, ne = ana.res(k, L.POSITIF), ana.res(k, L.NEGATIF)
        return L.positivite(po, po + ne)
    # bandeau de chiffres
    c = IND_COUL[ind]
    out.append(f'<rect x="24" y="76" width="292" height="122" rx="12" fill="{c}"/>'
               f'<text x="42" y="102" font-size="13" font-weight="800" fill="#FFFFFF" opacity=".9">'
               f'{e(tr("TOTAL DES PRÉLÈVEMENTS"))}</text>'
               f'<text x="42" y="156" font-size="50" font-weight="800" fill="#FFFFFF">{nb(tot)}</text>'
               f'<text x="42" y="184" font-size="12.5" fill="#FFFFFF" opacity=".92">'
               f'{e(ligne_total)}</text>')
    chips = [("nouv", tr("Nouveaux prélèvements"), tr("vivants")), ("repr", tr("Reprélèvements"), tr("vivants")),
             ("swab", tr("Swab"), tr("décès"))]
    for i, (k, lib, qui) in enumerate(chips):
        v = b.g(k)
        det = qui + (" • " + trf("positivité {x}", x=pct(posit(k))) if ana else "")
        out.append(_chip(330 + i * 313, 76, 301, 122, GRP_COUL[k], lib, v, det, 100 * v / tot if tot else None))
    # histogramme groupé par lieu
    if province:
        lieux = sorted(((z if z != "?" else tr("ZS non précisée"), d) for (p_, z), d in b.par_zs.items()),
                       key=lambda kv: -sum(kv[1].values()))[:10]
        titre_h = tr("Par zone de santé")
    else:
        lieux = sorted(((p_ if p_ != "?" else tr("Non précisé"), d) for p_, d in b.par_province.items()),
                       key=lambda kv: -sum(kv[1].values()))[:8]
        titre_h = tr("Par province")
    ordre = ("nouv", "repr", "swab") + (("nd",) if any(d.get("nd") for _l, d in lieux) else ())
    sous = None
    if ana:
        sous = {}
        for lib, _d in lieux:
            src = ana.par_zs if province else ana.par_province
            for k_, d_ in src.items():
                nom = (k_[1] if province else k_)
                nom = nom if nom != "?" else (tr("ZS non précisée") if province else tr("Non précisé"))
                if nom == lib:
                    pos = sum(b.par_zs.get(k_, {}).values()) if province else sum(b.par_province.get(k_, {}).values())
                    an_ = sum(d_.values())
                    sous[lib] = pct(L.positivite(pos, an_))
    out.append(_carte_fond(24, 210, 860, 462, titre_h + " : " + tr("nouveaux prélèvements, reprélèvements et swab")))
    out.append(legende(40, 254, [(GRP_COUL[k], GRP_LIB()[k]) for k in ordre], 12))
    out.append(f'<text x="868" y="254" font-size="11.5" fill="{GRP_COUL["nouv"]}" text-anchor="end">'
               f'{e(tr("Trait bleu : vivants (nouveaux + reprélèvements)"))}</text>')
    if sous:
        out.append(f'<text x="868" y="238" font-size="11.5" fill="{ROUGE}" font-weight="700" text-anchor="end">'
                   f'{e(tr("En rouge sous chaque lieu : positivité"))}</text>')
    out.append(histogramme_groupe(40, 270, 836, 396, lieux, ordre, GRP_COUL, GRP_LIB(), sous))
    # part vivants / swab par lieu
    out.append(_carte_fond(896, 210, 360, 462, tr("Vivants et swab")))
    out.append(legende(912, 254, [(GRP_COUL["nouv"], tr("Vivants")), (GRP_COUL["swab"], tr("Swab"))], 12))
    coul2 = {"viv": GRP_COUL["nouv"], "swab": GRP_COUL["swab"], "nd": GRP_COUL["nd"]}
    lib2 = {"viv": tr("Vivants"), "swab": tr("Swab"), "nd": tr("Non précisé")}
    yy = 276
    hl = min(46, 380 / max(1, len(lieux)))
    for lib, d in lieux:
        dd = {"viv": d.get("nouv", 0) + d.get("repr", 0), "swab": d.get("swab", 0), "nd": d.get("nd", 0)}
        out.append(f'<text x="912" y="{yy + 12:.1f}" font-size="12" font-weight="700" fill="{ENCRE}">'
                   f'{e(lib if len(lib) <= 26 else lib[:25] + "…")}</text>'
                   f'<text x="1240" y="{yy + 12:.1f}" font-size="12" font-weight="800" fill="{ENCRE}" text-anchor="end">'
                   f'{nb(sum(dd.values()))}</text>')
        out.append(_part(912, yy + 18, 328, dd, ("viv", "swab", "nd"), coul2, lib2, 16))
        yy += hl
    return _fermer(out)


def _tendances_principales(recs, du, au, portee="", province=""):
    """Les deux courbes principales : échantillons, puis positifs et positivité. Sur un seul jour, les courbes
    couvrent tout l'historique disponible jusqu'à ce jour."""
    if du >= au:
        d0 = L.bornes(recs)[0]
        if not d0 or d0 >= au:
            return []
        du = d0
    return tendances_svgs(recs, du, au, portee, province)[:2]


def operations_diapos(recs: List[L.Rec], du: date, au: date, portee: str = "", province: str = "") -> List[str]:
    """Présentation courte pour les opérations : les quatre indicateurs, les deux tendances, puis les quatre cartes."""
    out = [operation_svg(recs, k, du, au, portee, province) for k in L.INDICATEURS]
    out += _tendances_principales(recs, du, au, portee, province)
    out.append(carte_multiples(recs, du, au, "province" if province else "national", province))
    return out




VUES_DIAPOS = ("operations", "tableau", "ensemble", "lieux", "tendances", "recus", "analyses", "positifs", "encours", "cte", "cartes")


def toutes_les_diapos(recs: List[L.Rec], du: date, au: date, portee: str = "", province: str = "") -> List[Tuple[str, str]]:
    """(clé, svg) de la présentation complète, sans tableau : positifs (vivants et swab) par province,
    les deux tendances journalières, les 4 cartes par province, puis les 4 cartes par zone de santé
    de chaque province touchée."""
    lieu = tr("par zone de santé") if province else tr("par province")
    out = [("positifs", operation_svg(recs, "positifs", du, au, portee, province,
                                      trf("Échantillons positifs {l} : vivants et swab", l=lieu)))]
    out += [(f"tendances{i + 1}", s) for i, s in enumerate(_tendances_principales(recs, du, au, portee, province))]
    out.append(("cartes", carte_multiples(recs, du, au, "province" if province else "national", province)))
    if not province:          # une page de zones de santé par province touchée
        provs = sorted({r.province for r in recs if r.province and L.dans(r, "recus", du, au) and r.n})
        for p in provs:
            out.append((f"cartes-{cle(p)}", carte_multiples(recs, du, au, "province", p)))
    return out
