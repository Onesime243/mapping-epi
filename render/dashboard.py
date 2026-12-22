"""Tableau de bord multi-cas : relie les cas qui partagent un lieu ou un événement
(même église, mêmes funérailles, même structure de soins) pour faire apparaître
les chaînes de transmission possibles."""
from __future__ import annotations

import math
from datetime import date, timedelta
from collections import defaultdict
from typing import Dict, List, Set

from config import theme
from core import rules
from core.lieux import VAGUES, _noms_du_cas as _noms, cle, frequentes
from core.models import Case
from render import svgkit as K
from render.html_renderer import render_svg_page
from render.libelles import cas, titre_zone, tr, trf, val


def _norm(s: str) -> str:
    return " ".join((s or "").lower().replace("/", " ").split())


_DISPLAY: Dict[str, str] = {}


def case_places(c: Case) -> Set[str]:
    names = [p.nom for p in c.places] + [loc for e in c.events for loc in (e.lieu, e.lieu_arrivee)]
    out = set()
    for name in names:
        if name.strip():
            key = _norm(name)
            _DISPLAY.setdefault(key, name.strip())
            out.add(key)
    return out


def display(key: str) -> str:
    return _DISPLAY.get(key, key)


def shared_places(cases: List[Case]) -> Dict[str, List[int]]:
    where: Dict[str, List[int]] = defaultdict(list)
    for i, c in enumerate(cases):
        for p in case_places(c):
            where[p].append(i)
    return {p: ids for p, ids in where.items() if len(ids) > 1}


def _labels_cas(cs: List[Case]) -> str:
    cnt: Dict[str, int] = defaultdict(int)
    for c in cs:
        cnt[cas(c)] += 1
    return ", ".join(f"{k} ×{v}" if v > 1 else k for k, v in cnt.items())


# couleur du point selon le statut du cas
STATUT_COUL = {"Confirmé": theme.RED, "Probable": theme.ORANGE, "Suspect": "#FFFFFF"}    # suspect : rond vide
# moyens de transport : trop généraux pour relier des cas (« Moto », « Motos », « Véhicule »…)
_TRANSPORTS = {"moto", "motos", "taxi moto", "taxi motos", "moto taxi", "vehicule", "vehicules", "voiture", "voitures",
               "taxi", "bus", "camion", "camions", "transport", "transport en commun", "velo", "pirogue", "ambulance"}
_SOINS_MOTS = ("hgr", "hg", "cs", "csr", "ch", "chu", "cte", "ct", "cti", "cta", "ps", "cm", "hopital", "clinique",
               "centre de sante", "poste de sante", "dispensaire", "polyclinique", "centre medical", "centre hospitalier")
_SOINS_TYPES = {"Centre de santé", "Hôpital", "Laboratoire"}
ECART_MAX = 21          # deux cas d'un même lieu sont « groupés » si leurs J0 sont à 21 jours ou moins


def est_transport(L) -> bool:
    return L.cle in _TRANSPORTS or (L.types and L.types.most_common(1)[0][0] == "Transport")


def est_soins(L) -> bool:
    return bool(set(L.types) & _SOINS_TYPES) or any(L.cle == m or L.cle.startswith(m + " ") for m in _SOINS_MOTS)


def _statut_coul(c: Case) -> str:
    return STATUT_COUL.get(c.statut, theme.GREY)


def _point(x, y, c: Case, r=4.6, bord="#fff", ep=1.4, bulle="") -> str:
    """Point d'un cas ; un suspect est un rond vide cerclé de gris (lisible aussi en noir et blanc)."""
    if c.statut == "Suspect" and bord == "#fff":
        bord, ep = theme.GREY, 1.6
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{_statut_coul(c)}" stroke="{bord}" stroke-width="{ep}">'
            f'<title>{K.esc(bulle or _bulle(c))}</title></circle>')


def _bulle(c: Case) -> str:
    j0 = f"{tr('J0')} {c.debut_symptomes:%d/%m/%Y}" if c.debut_symptomes else f"{tr('J0')} ?"
    return f"{cas(c)} • {val(c.statut)} • {tr('AS')} {c.aire_sante or '?'} • {j0}"


def _legende(x, y) -> str:
    out = []
    for lab, col in [(tr("Confirmé"), theme.RED), (tr("Probable"), theme.ORANGE), (tr("Suspect"), "#FFFFFF")]:
        bord = f' stroke="{theme.GREY}" stroke-width="1.6"' if col == "#FFFFFF" else ""
        out.append(f'<circle cx="{x + 5}" cy="{y - 3.5}" r="4.5" fill="{col}"{bord}/>'
                   f'<text x="{x + 13}" y="{y}" font-size="9.5" fill="{theme.INK}">{K.esc(lab)}</text>')
        x += 22 + K.text_width(lab, 9.5)
    return "".join(out), x


# ---------------------------------------------------------------------------
# 1. Frise par lieu : une ligne par lieu, un point par cas à sa date de début (J0)
# ---------------------------------------------------------------------------
def _frise(lieux, x0, y0, w, h) -> List[str]:
    out = [K.card(x0, y0, w, h), K.pill(x0 + 12, y0 + 12, tr("Frise par lieu"))]
    leg, lx = _legende(x0 + w - 395, y0 + 26)
    out.append(leg)
    out.append(f'<rect x="{lx + 2}" y="{y0 + 18}" width="18" height="10" rx="5" fill="{theme.NAVY}" fill-opacity=".12"/>'
               f'<text x="{lx + 25}" y="{y0 + 26}" font-size="9.5" fill="{theme.INK}">'
               f'{K.esc(trf("J0 à {n} jours ou moins d\'écart", n=ECART_MAX))}</text>')
    if not lieux:
        out.append(f'<text x="{x0 + w / 2}" y="{y0 + h / 2}" text-anchor="middle" font-size="12" fill="{theme.MUTED}">'
                   f'{K.esc(tr("Aucun lieu commun entre les cas."))}</text>')
        return out
    dates = [c.debut_symptomes for L in lieux for c in L.cas if c.debut_symptomes]
    lab_w, px0, px1 = 168, x0 + 190, x0 + w - 44
    top, bas = y0 + 46, y0 + h - 22
    if not dates:
        out.append(f'<text x="{x0 + w / 2}" y="{y0 + h / 2}" text-anchor="middle" font-size="12" fill="{theme.MUTED}">'
                   f'{K.esc(tr("Aucune date de début des symptômes saisie."))}</text>')
        return out
    d0, d1 = min(dates), max(dates)
    span = max((d1 - d0).days, 1)
    d0 -= timedelta(days=max(1, span // 30))
    span = max((d1 - d0).days + max(1, span // 30), 1)
    sx = lambda d: px0 + (px1 - px0) * (d - d0).days / span
    pas = 7 * max(1, math.ceil(span / 7 / 8))
    d = d0 + timedelta(days=(7 - d0.weekday()) % 7)          # graduations le lundi
    while d <= d0 + timedelta(days=span):
        x = sx(d)
        out.append(f'<line x1="{x:.1f}" y1="{top - 6}" x2="{x:.1f}" y2="{bas}" stroke="#E7E7E7"/>'
                   f'<text x="{x:.1f}" y="{bas + 13}" text-anchor="middle" font-size="9" fill="{theme.INK}">{d:%d/%m}</text>')
        d += timedelta(days=pas)
    pas_y = (bas - top) / len(lieux)
    for i, L in enumerate(lieux):
        y = top + pas_y * (i + .5)
        out.append(f'<text x="{x0 + 14}" y="{y + 3.5:.1f}" font-size="10.5" font-weight="700" fill="{theme.INK}">'
                   f'{K.esc(K.ellipsize(L.nom, lab_w - 30, 10.5, 700))}</text>'
                   f'<text x="{x0 + lab_w + 8}" y="{y + 3.5:.1f}" text-anchor="end" font-size="10" fill="{theme.MUTED}">{L.n_cas}</text>'
                   f'<line x1="{px0}" y1="{y:.1f}" x2="{px1}" y2="{y:.1f}" stroke="#D1D1D1"/>')
        dat = sorted((c for c in L.cas if c.debut_symptomes), key=lambda c: c.debut_symptomes)
        # bandes : suites de cas dont les J0 se suivent à 21 jours ou moins
        grp = []
        for c in dat:
            if grp and (c.debut_symptomes - grp[-1][-1].debut_symptomes).days <= ECART_MAX:
                grp[-1].append(c)
            else:
                grp.append([c])
        for g in grp:
            if len(g) > 1:
                a, b = sx(g[0].debut_symptomes), sx(g[-1].debut_symptomes)
                out.append(f'<rect x="{a - 8:.1f}" y="{y - 8:.1f}" width="{b - a + 16:.1f}" height="16" rx="8" '
                           f'fill="{theme.NAVY}" fill-opacity=".12"><title>{K.esc(trf("{n} cas en {j} jours", n=len(g), j=(g[-1].debut_symptomes - g[0].debut_symptomes).days))}</title></rect>')
        vus: Dict[date, int] = defaultdict(int)
        for c in dat:
            k = vus[c.debut_symptomes]
            vus[c.debut_symptomes] += 1
            dy = 0 if k == 0 else (-1) ** k * 6.5 * ((k + 1) // 2)
            out.append(_point(sx(c.debut_symptomes), y + dy, c))
        sans = L.n_cas - len(dat)
        if sans:
            out.append(f'<text x="{px1 + 6}" y="{y + 3.5:.1f}" font-size="9" fill="{theme.MUTED}">'
                       f'<title>{K.esc(trf("{n} cas sans J0", n=sans))}</title>+{sans}</text>')
    return out


# ---------------------------------------------------------------------------
# 2. Réseau lieux-cas : les lieux sont des nœuds, chaque cas est relié aux lieux qu'il a fréquentés
# ---------------------------------------------------------------------------
def _rayon(L) -> float:
    return 9 + 2.6 * math.sqrt(L.n_cas)


def _couronne(L) -> float:
    return _rayon(L) + 8 + 6.2 * math.sqrt(L.n_cas)


def _placer_lieux(lieux, partage, box):
    """Placement déterministe des lieux : attraction selon les cas partagés, répulsion entre couronnes."""
    x0, y0, x1, y1 = box
    n = len(lieux)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2 - 60, (y1 - y0) / 2 - 40
    pos = [[cx + rx * math.cos(2 * math.pi * i / n + .3), cy + ry * math.sin(2 * math.pi * i / n + .3)] for i in range(n)] if n > 1 else [[cx, cy]]
    R = [_couronne(L) for L in lieux]
    for it in range(400):
        f = [[0.0, 0.0] for _ in range(n)]
        for a in range(n):
            for b in range(a + 1, n):
                dx, dy = pos[b][0] - pos[a][0], (pos[b][1] - pos[a][1]) * 1.6
                d = math.hypot(dx, dy) or .01
                ux, uy = dx / d, dy / d
                mini = R[a] + R[b] + 22
                rep = 9000 / (d * d) + (mini - d) * .6 if d < mini else 9000 / (d * d)
                att = .004 * partage.get((a, b), 0) * d
                g = att - rep
                f[a][0] += g * ux; f[a][1] += g * uy
                f[b][0] -= g * ux; f[b][1] -= g * uy
        pas = 1.0 - it / 450
        for i in range(n):
            f[i][0] += (cx - pos[i][0]) * .004
            f[i][1] += (cy - pos[i][1]) * .01
            pos[i][0] = min(max(pos[i][0] + max(-12, min(12, f[i][0])) * pas, x0 + R[i]), x1 - R[i])
            pos[i][1] = min(max(pos[i][1] + max(-12, min(12, f[i][1])) * pas, y0 + R[i] * .8), y1 - R[i] * .8)
    return pos


def _reseau(lieux, cases, x0, y0, w, h) -> List[str]:
    out = [K.card(x0, y0, w, h), K.pill(x0 + 12, y0 + 12, tr("Réseau lieux-cas"))]
    lx = x0 + w - 330
    for lab, col, rond in [(tr("Structure de soins"), theme.PURPLE, False), (tr("Autre lieu"), theme.GREY, False),
                           (tr("Cas relié à plusieurs lieux"), theme.NAVY, True)]:
        sym = (f'<circle cx="{lx + 5}" cy="{y0 + 22.5}" r="4.5" fill="#fff" stroke="{col}" stroke-width="2"/>' if rond
               else f'<rect x="{lx}" y="{y0 + 18}" width="10" height="10" rx="2" fill="{col}"/>')
        out.append(sym + f'<text x="{lx + 14}" y="{y0 + 26}" font-size="9.5" fill="{theme.INK}">{K.esc(lab)}</text>')
        lx += 26 + K.text_width(lab, 9.5)
    if not lieux:
        out.append(f'<text x="{x0 + w / 2}" y="{y0 + h / 2}" text-anchor="middle" font-size="12" fill="{theme.MUTED}">'
                   f'{K.esc(tr("Aucun lieu commun entre les cas."))}</text>')
        return out
    idx = {id(c): i for i, c in enumerate(cases)}
    membres: Dict[int, List[int]] = defaultdict(list)          # cas → lieux (indices)
    for j, L in enumerate(lieux):
        for c in L.cas:
            membres[idx[id(c)]].append(j)
    partage: Dict[tuple, int] = defaultdict(int)
    for js in membres.values():
        for a in range(len(js)):
            for b in range(a + 1, len(js)):
                partage[(js[a], js[b])] += 1
    box = (x0 + 16, y0 + 44, x0 + w - 16, y0 + h - 10)
    pos = _placer_lieux(lieux, partage, box)
    seuls: Dict[int, List[int]] = defaultdict(list)
    ponts: Dict[tuple, List[int]] = defaultdict(list)
    for ci, js in sorted(membres.items(), key=lambda t: (cases[t[0]].debut_symptomes or date.max)):
        (seuls[js[0]] if len(js) == 1 else ponts[tuple(js)]).append(ci)
    pts = []                                                 # (x, y, cas, lieux, pont)
    for j, cis in seuls.items():
        r0 = _rayon(lieux[j]) + 8
        for k, ci in enumerate(cis):
            a, rr = k * 2.39996, r0 + 6.2 * math.sqrt(k + .5)
            pts.append((pos[j][0] + rr * math.cos(a), pos[j][1] + rr * math.sin(a), ci, [j], False))
    for js, cis in ponts.items():
        mx = sum(pos[j][0] for j in js) / len(js)
        my = sum(pos[j][1] for j in js) / len(js)
        for k, ci in enumerate(cis):
            a, rr = k * 2.39996, 0 if k == 0 else 6 * math.sqrt(k + .5)
            pts.append((mx + rr * math.cos(a), my + rr * math.sin(a), ci, list(js), True))
    for x, y, ci, js, pont in pts:
        for j in js:
            out.append(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{pos[j][0]:.1f}" y2="{pos[j][1]:.1f}" '
                       f'stroke="{theme.NAVY if pont else "#B3B3B3"}" stroke-opacity="{.55 if pont else .7}" '
                       f'stroke-width="{1.3 if pont else .7}"/>')
    placer = K.LabelPlacer((x0 + 8, y0 + 36, x0 + w - 8, y0 + h - 4))
    for j, L in enumerate(lieux):
        placer.circle(pos[j][0], pos[j][1], _rayon(L))
    for x, y, ci, js, pont in pts:
        c = cases[ci]
        placer.circle(x, y, 4.5)
        out.append(_point(x, y, c, 5 if pont else 4, theme.NAVY if pont else "#fff", 1.8 if pont else 1.2,
                          _bulle(c) + " • " + ", ".join(lieux[j].nom for j in js)))
    for j, L in enumerate(lieux):
        x, y = pos[j]
        r = _rayon(L)
        col = theme.PURPLE if est_soins(L) else theme.GREY
        out.append(f'<g><title>{K.esc(L.nom)} : {K.esc(trf("{n} cas", n=L.n_cas))}</title>'
                   f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{col}" stroke="#fff" stroke-width="2"/>'
                   f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" font-size="{11 if r > 15 else 9.5}" '
                   f'font-weight="800" fill="#fff">{L.n_cas}</text></g>')
    etiq = ['<g class="halo">']
    for j, L in enumerate(lieux):
        x, y = pos[j]
        etiq.append(placer.place(x, y, _couronne(L) - 4, [(K.ellipsize(L.nom, 150, 10, 800), 10, 800, theme.INK)],
                                 prefer=["above", "below", "right", "left"], gap=2))
    nb_ponts = sum(len(v) for v in ponts.values())
    if 0 < nb_ponts <= 14:
        for x, y, ci, js, pont in pts:
            if pont:
                etiq.append(placer.place(x, y, 5, [(cas(cases[ci]), 8.5, 600, theme.NAVY)],
                                         prefer=["right", "left", "below", "above"], gap=2))
    out += etiq + ["</g>"]
    return out


def render_svg(cases: List[Case], zone: str = "", titre: str = "") -> str:
    cases = sorted(cases, key=lambda c: (c.debut_symptomes or date.max, c.rang or 999))
    titre = titre_zone(titre) or (tr("TABLEAU DE BORD MULTI-CAS") + ((f" | {tr('ZS')} " + zone.upper()) if zone else ""))
    out = [K.svg_open(), K.header(titre, tr("Lieux fréquentés par au moins 2 cas • un point = un cas, couleur = statut • "
                                            "moyens de transport non reliés"))]
    out.append('<style>.halo text{paint-order:stroke;stroke:#fff;stroke-width:3.5px;stroke-linejoin:round}</style>')
    n = len(cases)
    if n == 0:
        out.append(K.card(16, 66, 860, 616))
        out.append(f'<text x="446" y="380" text-anchor="middle" font-size="14" fill="{theme.MUTED}">{K.esc(tr("Aucun cas enregistré."))}</text></svg>')
        return "".join(out)
    tous = frequentes(cases, min_cas=2)
    transports = [L for L in tous if est_transport(L)]
    lieux = [L for L in tous if not est_transport(L)]
    out += _frise(lieux[:8], 16, 66, 860, 282)
    out += _reseau(lieux[:10], cases, 16, 356, 860, 326)
    # panneau : lieux les plus fréquentés
    x0 = 888
    out.append(K.card(x0, 66, 376, 616))
    out.append(K.pill(x0 + 12, 78, tr("Lieux les plus fréquentés")))
    y = 122
    if not lieux:
        out.append(f'<text x="{x0 + 16}" y="{y}" font-size="11" fill="{theme.MUTED}">{K.esc(tr("Aucun lieu commun entre les cas."))}</text>')
    shown = 0
    lim = 610 if transports else 640
    for L in lieux:
        if y > lim:
            break
        col = theme.risk_color(L.risque)
        out.append(f'<rect x="{x0 + 16}" y="{y - 12}" width="38" height="18" rx="4" fill="{theme.soft(col)}"/>'
                   f'<text x="{x0 + 35}" y="{y + 1}" text-anchor="middle" font-size="10" font-weight="800" '
                   f'fill="{theme.ink_on(theme.soft(col))}">{K.esc(trf("{n} cas", n=L.n_cas))}</text>')
        out.append(f'<text x="{x0 + 62}" y="{y + 1}" font-size="11" font-weight="800" fill="{theme.INK}">'
                   f'{K.esc(K.ellipsize(L.nom, 296, 11, 800))}</text>')
        out.append(f'<text x="{x0 + 62}" y="{y + 16}" font-size="9.5" fill="#000000">'
                   f'{K.esc(K.ellipsize(_labels_cas(L.cas), 296, 9.5))}</text>')
        y += 38
        shown += 1
    if len(lieux) > shown:
        out.append(f'<text x="{x0 + 62}" y="{y - 6}" font-size="9.5" fill="{theme.MUTED}">… {K.esc(trf("{n} autre(s) lieu(x)", n=len(lieux) - shown))}</text>')
        y += 12
    if transports:
        noms = ", ".join(f"{L.nom} ({L.n_cas})" for L in transports)
        out.append(f'<text x="{x0 + 16}" y="{y + 6}" font-size="9.5" font-weight="700" fill="{theme.GREY}">'
                   f'{K.esc(tr("Transport, non relié :"))}</text>'
                   f'<text x="{x0 + 16}" y="{y + 20}" font-size="9.5" fill="{theme.GREY}">{K.esc(K.ellipsize(noms, 344, 9.5))}</text>')
    total = sum(rules.contact_summary(c).total_connu for c in cases)
    out.append(K.footer(trf("{n} cas • {total} contacts dénombrés • {l} lieu(x) fréquenté(s) par au moins 2 cas. ", n=n, total=total, l=len(lieux))
                        + tr("Un lieu commun n'établit pas un lien de transmission : il oriente l'investigation.")))
    out.append("</svg>")
    return "".join(out)


def render_html(cases: List[Case], zone: str = "", titre: str = "") -> str:
    return render_svg_page(render_svg(cases, zone, titre), "Tableau de bord multi-cas")
