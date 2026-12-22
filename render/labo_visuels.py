"""Visuels du menu Laboratoire : diapositives SVG 1280 × 720 (page web, PNG, PDF, PowerPoint).

- tableau_svgs : le tableau au format du MSP (« Échantillons testés le … »), 16 sites par page ;
- ensemble_svg : les quatre indicateurs, l'évolution quotidienne et la positivité ;
- bloc_svg : un indicateur (reçus, analysés, positifs, en cours) en détail : nouveau prélèvement / reprélèvement
  × sang / swab, par province, par jour ou par site ;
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

# catégories de prélèvement (teintes fixes, toujours dans cet ordre)
CAT_COUL = {L.NOUVEAU: "#2F6DB5", L.REPREL: "#D9822B", L.ND: "#A3ADB8"}
TYP_COUL = {L.SANG: "#9E2A2B", L.SWAB: "#2E8C83", L.AUTRE: "#7B629B", L.ND: "#A3ADB8"}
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


def CAT_LIB() -> Dict[str, str]:
    return {L.NOUVEAU: tr("Nouveau prélèvement"), L.REPREL: tr("Reprélèvement"), L.ND: tr("Non précisé")}


def TYP_LIB() -> Dict[str, str]:
    return {L.SANG: tr("Sang"), L.SWAB: tr("Swab"), L.AUTRE: tr("Autre"), L.ND: tr("Non précisé")}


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


def barres_jours(x, y, w, h, par_jour: Dict[str, Dict[str, int]], ordre: Sequence[str], couleurs: Dict[str, str],
                 libelles: Dict[str, str]) -> str:
    """Barres empilées par jour (axe des dates continu, jours sans donnée à zéro)."""
    if not par_jour:
        return _vide(x, y, w, h, tr("Aucune donnée sur la période."))
    ds = sorted(date.fromisoformat(j) for j in par_jour)
    jours = [ds[0] + timedelta(days=i) for i in range((ds[-1] - ds[0]).days + 1)]
    vmax = max(sum(par_jour.get(j.isoformat(), {}).values()) for j in jours) or 1
    pas_v = _pas(vmax)
    top = math.ceil(vmax / pas_v) * pas_v
    gx, gy, gw, gh = x + 38, y + 6, w - 46, h - 30
    out = []
    v = 0
    while v <= top + 1e-9:
        yy = gy + gh - gh * v / top
        out.append(f'<line x1="{gx}" y1="{yy:.1f}" x2="{gx + gw}" y2="{yy:.1f}" stroke="#E9EDF2"/>')
        out.append(f'<text x="{gx - 6}" y="{yy + 4:.1f}" font-size="10.5" fill="{GRIS}" text-anchor="end">{nb(v)}</text>')
        v += pas_v
    n = len(jours)
    pas = gw / n
    bw = max(2, min(34, pas * .72))
    etiquette_tous = max(1, math.ceil(n / 12))
    for i, j in enumerate(jours):
        d = par_jour.get(j.isoformat(), {})
        cx = gx + i * pas + (pas - bw) / 2
        yy = gy + gh
        tot = sum(d.values())
        for k in ordre:
            val = d.get(k, 0)
            if not val:
                continue
            hh = gh * val / top
            yy -= hh
            out.append(f'<rect x="{cx:.1f}" y="{yy:.1f}" width="{bw:.1f}" height="{max(hh - 1, .8):.1f}" rx="2" '
                       f'fill="{couleurs[k]}"><title>{court(j)} : {e(libelles[k])} {nb(val)}</title></rect>')
        if tot and (n <= 16 or tot == max(sum(par_jour.get(z.isoformat(), {}).values()) for z in jours)):
            out.append(f'<text x="{cx + bw / 2:.1f}" y="{yy - 4:.1f}" font-size="10.5" font-weight="700" '
                       f'fill="{ENCRE}" text-anchor="middle">{nb(tot)}</text>')
        if i % etiquette_tous == 0 or i == n - 1:
            out.append(f'<text x="{cx + bw / 2:.1f}" y="{gy + gh + 15:.1f}" font-size="10.5" fill="{GRIS}" '
                       f'text-anchor="middle">{court(j)}</text>')
    out.append(f'<line x1="{gx}" y1="{gy + gh}" x2="{gx + gw}" y2="{gy + gh}" stroke="#9AA6B2"/>')
    return "".join(out)


def courbe_positivite(x, y, w, h, pos: Dict[str, int], ana: Dict[str, int]) -> str:
    """Positivité quotidienne (%) : ligne et points ; un point par jour avec au moins un échantillon analysé."""
    jours = sorted(date.fromisoformat(j) for j in ana if ana[j])
    if not jours:
        return _vide(x, y, w, h, tr("Aucun échantillon analysé sur la période."))
    tous = [jours[0] + timedelta(days=i) for i in range((jours[-1] - jours[0]).days + 1)]
    vals = {j: 100 * pos.get(j.isoformat(), 0) / ana[j.isoformat()] for j in jours}
    top = min(100, max(20, math.ceil(max(vals.values()) / 10) * 10 + 10))
    gx, gy, gw, gh = x + 38, y + 6, w - 50, h - 30
    out = []
    for v in range(0, int(top) + 1, 10 if top <= 50 else 20):
        yy = gy + gh - gh * v / top
        out.append(f'<line x1="{gx}" y1="{yy:.1f}" x2="{gx + gw}" y2="{yy:.1f}" stroke="#E9EDF2"/>')
        out.append(f'<text x="{gx - 6}" y="{yy + 4:.1f}" font-size="10.5" fill="{GRIS}" text-anchor="end">{v} %</text>')
    n = len(tous)
    pas = gw / max(n, 1)

    def X(j):
        return gx + (tous.index(j) + .5) * pas
    pts = [(X(j), gy + gh - gh * vals[j] / top, j) for j in jours]
    if len(pts) > 1:
        out.append('<polyline fill="none" stroke="#C2433A" stroke-width="2" points="' +
                   " ".join(f"{a:.1f},{b:.1f}" for a, b, _ in pts) + '"/>')
    for a, b, j in pts:
        k = j.isoformat()
        out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="4.5" fill="#C2433A" stroke="#fff" stroke-width="2">'
                   f'<title>{court(j)} : {pct(vals[j])} ({nb(pos.get(k, 0))}/{nb(ana[k])})</title></circle>')
        if n <= 16:
            out.append(f'<text x="{a:.1f}" y="{b - 9:.1f}" font-size="10.5" font-weight="700" fill="{ENCRE}" '
                       f'text-anchor="middle">{pct(vals[j]).replace(" %", "")}</text>')
    etiquette_tous = max(1, math.ceil(n / 12))
    for i, j in enumerate(tous):
        if i % etiquette_tous == 0 or i == n - 1:
            out.append(f'<text x="{gx + (i + .5) * pas:.1f}" y="{gy + gh + 15:.1f}" font-size="10.5" fill="{GRIS}" '
                       f'text-anchor="middle">{court(j)}</text>')
    out.append(f'<line x1="{gx}" y1="{gy + gh}" x2="{gx + gw}" y2="{gy + gh}" stroke="#9AA6B2"/>')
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
EN_TETES_G = [("nouv", "#CDEAF8"), ("repr", "#EDD3EE"), ("dcd", "#F8CDB6")]


def tableau_svgs(recs: List[L.Rec], du: date, au: date, par_page: int = 16) -> List[str]:
    rows, tot, sorte = L.tableau(recs, du, au)
    titre = trf("Échantillons testés {p}", p=periode_lib(du, au))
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
        out.append(cell(13, 17, y0, h1 + h2, tr("Décès"), "#F6C4AA", True))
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
                fond = ("#EEF7FC", "#F8EFF8", "#FDF0EA")[g]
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
                n_, r_, d_ = tot.g["nouv"], tot.g["repr"], tot.g["dcd"]
                l1 = trf("Échantillons reçus {r} et analysés {a}", r=nb(tot.recus), a=nb(tot.testes)) + (
                    " • " + trf("{n} en cours", n=nb(tot.encours)) if tot.encours else "")
                l2 = " ; ".join([
                    trf("{p}/{t} nouveaux positifs (positivité {x})", p=nb(n_[1]), t=nb(sum(n_)), x=pct(L.positivite(n_[1], sum(n_)))),
                    trf("{p}/{t} positifs parmi les reprélèvements (positivité {x})", p=nb(r_[1]), t=nb(sum(r_)),
                        x=pct(L.positivite(r_[1], sum(r_)))),
                    trf("{p}/{t} décès positifs (positivité {x})", p=nb(d_[1]), t=nb(sum(d_)), x=pct(L.positivite(d_[1], sum(d_))))])
                hh = min(70, 686 - sy)
                out.append(f'<rect x="{x0}" y="{sy}" width="{sum(COLS)}" height="{hh}" fill="#FFFFFF" stroke="#7F8B97" stroke-width=".8"/>')
                out.append(f'<text x="{x0 + 14}" y="{sy + 24}" font-size="17" fill="#1F6FB8" font-weight="600">{e(l1)}</text>')
                t2 = 15 if len(l2) < 150 else 13
                out.append(f'<text x="{x0 + 14}" y="{sy + 52}" font-size="{t2}" fill="{ROUGE}" font-weight="600">{e(l2)}</text>')
        svgs.append(_fermer(out))
    return svgs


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
    # barre de répartition par catégorie
    bx, by, bw = x + 20, y + 86, w - 40
    tot = b.total or 1
    cx = bx
    for k in (L.NOUVEAU, L.REPREL, L.ND):
        v = sum(b.matrice.get(k, {}).values())
        if v:
            ww = bw * v / tot
            out.append(f'<rect x="{cx:.1f}" y="{by}" width="{max(ww - 2, 1):.1f}" height="10" rx="3" fill="{CAT_COUL[k]}">'
                       f'<title>{e(CAT_LIB()[k])} : {nb(v)}</title></rect>')
            cx += ww
    if not b.total:
        out.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="10" rx="3" fill="#EEF1F5"/>')
    nouv = sum(b.matrice.get(L.NOUVEAU, {}).values())
    rep = sum(b.matrice.get(L.REPREL, {}).values())
    sang = sum(m.get(L.SANG, 0) for m in b.matrice.values())
    swab = sum(m.get(L.SWAB, 0) for m in b.matrice.values())
    l1 = f"{tr('Nouveaux')} {nb(nouv)} • {tr('Reprél.')} {nb(rep)} • {tr('dont décès')} {nb(b.deces)}"
    l2 = (f"{tr('Sang')} {nb(sang)} • {tr('Swab')} {nb(swab)}" if (sang or swab) else
          tr("Sang / swab : ND (non précisé dans le fichier)"))
    out.append(f'<text x="{x + 20}" y="{y + 118}" font-size="12" fill="{ENCRE}">{e(l1)}</text>')
    out.append(f'<text x="{x + 20}" y="{y + 136}" font-size="12" fill="{GRIS}">{e(l2)}</text>')
    return "".join(out)


def ensemble_svg(recs: List[L.Rec], du: date, au: date, portee: str = "") -> str:
    B = {k: L.bloc(recs, k, du, au) for k in L.INDICATEURS}
    titre = tr("Laboratoire MVE : vue d'ensemble")
    out = _ouvrir(titre, (portee + " • " if portee else "") + periode_lib(du, au))
    pos = L.positivite(B["positifs"].total, B["analyses"].total)
    x, w, gap = 24, 300, 10.6
    for i, k in enumerate(L.INDICATEURS):
        out.append(_tuile(x + i * (w + gap), 76, w, 148, k, B[k], (tr("positivité") + " " + pct(pos)) if k == "positifs" else ""))
    # évolution quotidienne (plusieurs jours) ou détail par site et par groupe (un seul jour)
    ana = {j: sum(d.values()) for j, d in B["analyses"].par_jour.items()}
    pj = {j: sum(d.values()) for j, d in B["positifs"].par_jour.items()}
    pn = {j: {"pos": pj.get(j, 0), "neg": ana[j] - pj.get(j, 0)} for j in ana}
    pn_coul = {"pos": ROUGE, "neg": "#8FB3D4"}
    pn_lib = {"pos": tr("positifs"), "neg": tr("négatifs")}
    note_pos = lambda _l, d: f"({pct(L.positivite(d['pos'], d['pos'] + d['neg']))})"
    if len(ana) >= 2:
        out.append(_carte_fond(24, 238, 620, 434, tr("Échantillons analysés par jour")))
        out.append(legende(40, 280, [(ROUGE, tr("Positifs")), ("#8FB3D4", tr("Négatifs ou indéterminés"))]))
        out.append(barres_jours(40, 292, 590, 370, pn, ("pos", "neg"), pn_coul, pn_lib))
        out.append(_carte_fond(656, 238, 600, 200, tr("Positivité quotidienne")))
        out.append(courbe_positivite(668, 276, 580, 156, pj, ana))
    else:
        par_site: Dict[str, Dict[str, int]] = {}
        for r in recs:
            if L.dans(r, "analyses", du, au) and r.n:
                d = par_site.setdefault(r.site or r.zs or tr("Non précisé"), {"pos": 0, "neg": 0})
                d["pos" if r.res == L.POSITIF else "neg"] += r.n
        top = sorted(par_site.items(), key=lambda kv: (-kv[1]["pos"], -sum(kv[1].values())))[:13]
        out.append(_carte_fond(24, 238, 620, 434, tr("Analysés par site, dont positifs")))
        out.append(legende(40, 280, [(ROUGE, tr("Positifs")), ("#8FB3D4", tr("Négatifs ou indéterminés"))]))
        out.append(barres_horizontales(40, 292, 590, 372, top, ("pos", "neg"), pn_coul, pn_lib, note=note_pos))
        rows, tot, _s = L.tableau(recs, du, au)
        grp = [(tr("Nouveaux (vivants)"), tot.g["nouv"]), (tr("Reprélèvements"), tot.g["repr"]), (tr("Décès"), tot.g["dcd"])]
        out.append(_carte_fond(656, 238, 600, 200, tr("Positivité par groupe")))
        out.append(barres_horizontales(668, 262, 580, 170, [(l, {"pos": g[1], "neg": g[0]}) for l, g in grp],
                                       ("pos", "neg"), pn_coul, pn_lib, note=note_pos))
    # par province : analysés, dont positifs
    lignes = []
    for p, d in sorted(B["analyses"].par_province.items(), key=lambda kv: -sum(kv[1].values())):
        a = sum(d.values())
        pp = sum(B["positifs"].par_province.get(p, {}).values())
        lignes.append((p if p != "?" else tr("Non précisé"), {"pos": pp, "neg": a - pp}))
    out.append(_carte_fond(656, 448, 600, 224, tr("Analysés par province, dont positifs")))
    out.append(barres_horizontales(668, 478, 580, 186, lignes[:7], ("pos", "neg"), pn_coul, pn_lib, note=note_pos))
    return _fermer(out)


# --------------------------------------------------------------------------- 3. un indicateur en détail
NUMEROS = {"recus": 1, "analyses": 2, "positifs": 3, "encours": 4}


def bloc_svg(recs: List[L.Rec], ind: str, du: date, au: date, portee: str = "") -> str:
    b = L.bloc(recs, ind, du, au)
    ana = L.bloc(recs, "analyses", du, au) if ind == "positifs" else None
    titre = f"{NUMEROS[ind]}. {IND_LIB()[ind]}"
    out = _ouvrir(titre, (portee + " • " if portee else "") + periode_lib(du, au))
    c = IND_COUL[ind]
    # matrice catégorie × type
    out.append(_carte_fond(24, 76, 560, 596, tr("Nouveau prélèvement et reprélèvement, sang et swab")))
    cats = b.cats() or [L.NOUVEAU, L.REPREL]
    for k in (L.NOUVEAU, L.REPREL):
        if k not in cats:
            cats.insert(0 if k == L.NOUVEAU else 1, k)
    typs = [t for t in (L.SANG, L.SWAB) if True] + [t for t in b.typs() if t not in (L.SANG, L.SWAB)]
    nc = len(typs) + 1
    mx, my = 44, 128
    lw = 178
    type_connu = any(t in (L.SANG, L.SWAB, L.AUTRE) for m in b.matrice.values() for t, v in m.items() if v) or \
        any(r.typ != L.ND for r in recs if r.n)
    cw = (520 - lw) / nc
    rh = min(92, 330 / len(cats))
    vmax = max([b.matrice.get(k, {}).get(t, 0) for k in cats for t in typs] + [1])
    for j, t in enumerate(typs + ["tot"]):
        lib = TYP_LIB()[t] if t != "tot" else tr("Total")
        col = TYP_COUL.get(t, NAVY) if t != "tot" else NAVY
        cx = mx + lw + j * cw + cw / 2
        out.append(f'<text x="{cx:.1f}" y="{my}" font-size="13" font-weight="800" fill="{col}" text-anchor="middle">'
                   f'{e(lib)}</text>')
    for i, k in enumerate(cats):
        y = my + 14 + i * rh
        out.append(f'<rect x="{mx}" y="{y + 6}" width="5" height="{rh - 12:.1f}" rx="2" fill="{CAT_COUL[k]}"/>')
        out.append(f'<text x="{mx + 14}" y="{y + rh / 2 + 5:.1f}" font-size="13.5" font-weight="700" fill="{ENCRE}">'
                   f'{e(CAT_LIB()[k])}</text>')
        row = b.matrice.get(k, {})
        for j, t in enumerate(typs + ["tot"]):
            v = sum(row.values()) if t == "tot" else row.get(t, 0)
            x = mx + lw + j * cw
            if t == "tot":
                fill = "#EEF2F7"
            else:
                a = v / vmax if vmax else 0
                fill = RAMPES[ind][min(4, int(a * 4.999))] if v else "#F6F8FB"
            ink = "#FFFFFF" if (t != "tot" and v and v / vmax > .55) else ENCRE
            if t in (L.SANG, L.SWAB) and not type_connu:
                fill, ink = "#F6F8FB", "#9AA5B1"
            out.append(f'<rect x="{x + 3:.1f}" y="{y + 3:.1f}" width="{cw - 6:.1f}" height="{rh - 6:.1f}" rx="8" fill="{fill}">'
                       f'<title>{e(CAT_LIB()[k])} • {e(TYP_LIB().get(t, tr("Total")))} : {nb(v)}</title></rect>')
            inconnu = t in (L.SANG, L.SWAB) and not type_connu
            out.append(f'<text x="{x + cw / 2:.1f}" y="{y + rh / 2 + (2 if ana and not inconnu else 9):.1f}" '
                       f'font-size="{26 if rh > 60 else 20}" font-weight="800" fill="{ink}" text-anchor="middle">'
                       f'{"ND" if inconnu else nb(v)}</text>')
            if ana is not None and not inconnu:
                arow = ana.matrice.get(k, {})
                av = sum(arow.values()) if t == "tot" else arow.get(t, 0)
                out.append(f'<text x="{x + cw / 2:.1f}" y="{y + rh / 2 + 22:.1f}" font-size="12" fill="{ink}" '
                           f'text-anchor="middle">{e(pct(L.positivite(v, av)))} {tr("de")} {nb(av)}</text>')
    # ligne Total
    y = my + 14 + len(cats) * rh + 4
    out.append(f'<line x1="{mx}" y1="{y}" x2="{mx + 520}" y2="{y}" stroke="{TRAIT}"/>')
    out.append(f'<text x="{mx + 14}" y="{y + 30}" font-size="14" font-weight="800" fill="{ENCRE}">{e(tr("Total"))}</text>')
    for j, t in enumerate(typs + ["tot"]):
        v = b.total if t == "tot" else sum(m.get(t, 0) for m in b.matrice.values())
        txt = "ND" if (t in (L.SANG, L.SWAB) and not type_connu) else nb(v)
        out.append(f'<text x="{mx + lw + j * cw + cw / 2:.1f}" y="{y + 31}" font-size="{24 if t == "tot" else 18}" '
                   f'font-weight="800" fill="{c if t == "tot" else ENCRE}" text-anchor="middle">{txt}</text>')
    yb = y + 64
    notes = [trf("dont décès : {n}", n=nb(b.deces))]
    if ana is not None:
        notes.append(trf("positivité globale : {x}", x=pct(L.positivite(b.total, ana.total))))
    if not any(sum(m.get(t, 0) for m in b.matrice.values()) for t in (L.SANG, L.SWAB)) and b.total:
        notes.append(tr("Sang / swab non précisé dans le fichier (tableau agrégé) : ND"))
    for i, t in enumerate(notes):
        out.append(f'<text x="{mx}" y="{yb + i * 22}" font-size="13" font-weight="{700 if i == 0 else 500}" '
                   f'fill="{ENCRE if i < 2 else GRIS}">{e(t)}</text>')
    # vivants et décès, par type d'échantillon
    ys = yb + len(notes) * 22 + 18
    if b.total and 660 - ys > 90:
        par_statut: Dict[str, Dict[str, int]] = {}
        for r in recs:
            if r.n and L.dans(r, ind, du, au):
                k = {L.VIVANT: tr("Vivants"), L.DECES: tr("Décès")}.get(r.statut, tr("Non précisé"))
                par_statut.setdefault(k, {}).setdefault(r.typ, 0)
                par_statut[k][r.typ] += r.n
        out.append(f'<line x1="{mx}" y1="{ys - 6}" x2="{mx + 520}" y2="{ys - 6}" stroke="{TRAIT}"/>')
        out.append(f'<text x="{mx}" y="{ys + 14}" font-size="12.5" font-weight="800" fill="{NAVY}">'
                   f'{e(tr("VIVANTS ET DÉCÈS, PAR TYPE D’ÉCHANTILLON"))}</text>')
        typs_ord = (L.SANG, L.SWAB, L.AUTRE, L.ND)
        out.append(legende(mx, ys + 36, [(TYP_COUL[t], TYP_LIB()[t]) for t in typs_ord
                                          if any(d.get(t) for d in par_statut.values())], 11))
        lignes_s = [(k, par_statut[k]) for k in (tr("Vivants"), tr("Décès"), tr("Non précisé")) if k in par_statut]
        out.append(barres_horizontales(mx, ys + 46, 520, min(120, 660 - ys - 50), lignes_s, typs_ord, TYP_COUL, TYP_LIB()))
    # à droite : par province puis par jour (ou par site si un seul jour)
    cats_ord = (L.NOUVEAU, L.REPREL, L.ND)
    out.append(_carte_fond(596, 76, 660, 288, tr("Par province")))
    out.append(legende(612, 116, [(CAT_COUL[k], CAT_LIB()[k]) for k in cats_ord]))
    lignes = sorted(((p if p != "?" else tr("Non précisé"), d) for p, d in b.par_province.items()),
                    key=lambda kv: -sum(kv[1].values()))
    out.append(barres_horizontales(612, 128, 630, 228, lignes[:8], cats_ord, CAT_COUL, CAT_LIB()))
    if len(b.par_jour) >= 2:
        out.append(_carte_fond(596, 374, 660, 298, tr("Par jour")))
        out.append(barres_jours(612, 404, 630, 260, b.par_jour, cats_ord, CAT_COUL, CAT_LIB()))
    else:
        par_site: Dict[str, Dict[str, int]] = {}
        for r in recs:
            if L.dans(r, ind, du, au) and r.n:
                k = r.site or r.zs or "?"
                par_site.setdefault(k, {}).setdefault(r.cat, 0)
                par_site[k][r.cat] += r.n
        out.append(_carte_fond(596, 374, 660, 298, tr("Sites les plus concernés")))
        out.append(barres_horizontales(612, 404, 630, 262,
                                       sorted(par_site.items(), key=lambda kv: -sum(kv[1].values()))[:9],
                                       cats_ord, CAT_COUL, CAT_LIB()))
    return _fermer(out)


# --------------------------------------------------------------------------- 4. cartes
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


def _proche(f, g) -> bool:
    a, b = f["bb"], g["bb"]
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def carte_svg(recs: List[L.Rec], ind: str, du: date, au: date, niveau: str = "national", province: str = "",
              zs: str = "", lien: Optional[Callable] = None, w: int = W, h: int = H, cadre: bool = True,
              titre: str = "") -> str:
    """Carte choroplèthe d'un indicateur. Au niveau national, cadrage sur les provinces qui ont des échantillons."""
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
    for f in sorted(avec, key=lambda f: -vals[f["cle"]]):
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


def toutes_les_diapos(recs: List[L.Rec], du: date, au: date, portee: str = "", province: str = "") -> List[Tuple[str, str]]:
    """(clé, svg) de toutes les diapositives, dans l'ordre de la présentation."""
    out = [(f"tableau{i + 1}", s) for i, s in enumerate(tableau_svgs(recs, du, au))]
    out.append(("ensemble", ensemble_svg(recs, du, au, portee)))
    for k in L.INDICATEURS:
        out.append((k, bloc_svg(recs, k, du, au, portee)))
    out.append(("cartes", carte_multiples(recs, du, au, "province" if province else "national", province)))
    for k in L.INDICATEURS:
        out.append((f"carte-{k}", carte_svg(recs, k, du, au, "province" if province else "national", province)))
    if not province:          # une page de zones de santé par province touchée
        provs = sorted({r.province for r in recs if r.province and L.dans(r, "recus", du, au) and r.n})
        for p in provs:
            out.append((f"cartes-{cle(p)}", carte_multiples(recs, du, au, "province", p)))
    return out
