"""Classeur Excel du menu Laboratoire : tableau au format du MSP, synthèse des quatre indicateurs, comptes par
province, zone de santé, aire de santé et par jour. Aucun nom ni identifiant de patient."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core import labo as L
from core.langue import tr, trf

FINE = Side(style="thin", color="7F8B97")
BORD = Border(left=FINE, right=FINE, top=FINE, bottom=FINE)
CENTRE = Alignment(horizontal="center", vertical="center", wrap_text=True)
ROUGE = "C62828"


def _f(c):
    return PatternFill("solid", fgColor=c)


def _ecrire(ws, r, c, v, fill=None, bold=False, coul="13243A", fmt=None):
    cell = ws.cell(row=r, column=c, value=v)
    cell.border = BORD
    cell.alignment = CENTRE
    cell.font = Font(bold=bold, color=coul, name="Calibri", size=11)
    if fill:
        cell.fill = _f(fill)
    if fmt:
        cell.number_format = fmt
    return cell


def _fusion(ws, r1, c1, r2, c2, v, fill, bold=True):
    ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            _ecrire(ws, r, c, None, fill)
    _ecrire(ws, r1, c1, v, fill, bold)


def _tableau_msp(ws, recs, du, au):
    from render.labo_visuels import periode_lib
    rows, tot, sorte = L.tableau(recs, du, au)
    ws.merge_cells("A1:Q1")
    ws["A1"] = trf("Échantillons testés {p}", p=periode_lib(du, au))
    ws["A1"].font = Font(bold=True, size=16, color="FFFFFF")
    ws["A1"].fill = _f("3B7CC4")
    ws["A1"].alignment = CENTRE
    ws.row_dimensions[1].height = 30
    _fusion(ws, 3, 1, 5, 1, tr("Provinces"), "BFC5CC")
    _fusion(ws, 3, 2, 5, 2, tr("Sites") if sorte == "site" else tr("Zones de santé"), "BFC5CC")
    _fusion(ws, 3, 3, 3, 5, tr("Échantillons"), "86C5EA")
    for k, lib in enumerate((tr("Reçus"), tr("Testés"), tr("En cours"))):
        _fusion(ws, 4, 3 + k, 5, 3 + k, lib, "86C5EA")
    _fusion(ws, 3, 6, 3, 13, tr("Vivants"), "B5E3A6")
    _fusion(ws, 3, 14, 4, 17, tr("Décès"), "F6C4AA")
    _fusion(ws, 4, 6, 4, 9, tr("Nouveaux"), "CDEAF8")
    _fusion(ws, 4, 10, 4, 13, tr("Reprélèvements"), "EDD3EE")
    for g, fill in enumerate(("CDEAF8", "EDD3EE", "F6C4AA")):
        for k, lib in enumerate((tr("Négatif"), tr("Positif"), tr("Total"), tr("Positivité (%)"))):
            _ecrire(ws, 5, 6 + 4 * g + k, lib, fill, True, ROUGE if k == 1 else "13243A")
    r = 6
    debut_prov, prov_cour = 6, None

    def ligne(r, x: L.LigneTableau, fill=None, bold=False):
        _ecrire(ws, r, 3, x.recus, fill or "FFF4CF", bold)
        _ecrire(ws, r, 4, x.testes, fill, bold)
        _ecrire(ws, r, 5, x.encours, fill or "FFF4CF", bold)
        for g, k in enumerate(("nouv", "repr", "dcd")):
            neg, pos = x.g[k]
            c = 6 + 4 * g
            _ecrire(ws, r, c, neg, fill, bold)
            _ecrire(ws, r, c + 1, pos, fill, True, ROUGE)
            _ecrire(ws, r, c + 2, neg + pos, fill, bold)
            _ecrire(ws, r, c + 3, (L.positivite(pos, neg + pos) or 0.0), fill, bold, fmt="0.0")
    n_sites = {}
    for x in rows:
        n_sites[x.province] = n_sites.get(x.province, 0) + 1
    for x in rows + [None]:
        if x is None or x.province != prov_cour:
            if prov_cour is not None:
                lib = f"{prov_cour} ({n_sites[prov_cour]})" if prov_cour not in ("", "?") else tr("Province non précisée")
                if r - 1 > debut_prov:
                    ws.merge_cells(start_row=debut_prov, start_column=1, end_row=r - 1, end_column=1)
                _ecrire(ws, debut_prov, 1, lib, None, True)
            if x is None:
                break
            prov_cour, debut_prov = x.province, r
        _ecrire(ws, r, 1, None)
        _ecrire(ws, r, 2, x.site if x.site not in ("", "?") else tr("Non précisé"), None, True)
        ligne(r, x)
        r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
    _ecrire(ws, r, 1, tr("TOTAL GÉNÉRAL"), "DCE3EF", True)
    _ecrire(ws, r, 2, None, "DCE3EF")
    ligne(r, tot, "DCE3EF", True)
    n_, r_, d_ = tot.g["nouv"], tot.g["repr"], tot.g["dcd"]
    ws.cell(row=r + 2, column=1, value=trf("Échantillons reçus {r} et analysés {a}", r=tot.recus, a=tot.testes)).font = \
        Font(bold=True, color="1F6FB8", size=12)
    ws.cell(row=r + 3, column=1, value=" ; ".join([
        trf("{p}/{t} nouveaux positifs (positivité {x})", p=n_[1], t=sum(n_), x=f"{L.positivite(n_[1], sum(n_)) or 0:.1f} %"),
        trf("{p}/{t} positifs parmi les reprélèvements (positivité {x})", p=r_[1], t=sum(r_),
            x=f"{L.positivite(r_[1], sum(r_)) or 0:.1f} %"),
        trf("{p}/{t} décès positifs (positivité {x})", p=d_[1], t=sum(d_), x=f"{L.positivite(d_[1], sum(d_)) or 0:.1f} %")])
    ).font = Font(bold=True, color=ROUGE, size=12)
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 18
    for c in range(3, 18):
        ws.column_dimensions[get_column_letter(c)].width = 11
    ws.row_dimensions[5].height = 32
    ws.freeze_panes = "C6"


def _entete(ws, r, libs, fill="1F3A5F"):
    for c, lib in enumerate(libs, 1):
        cell = _ecrire(ws, r, c, lib, fill, True, "FFFFFF")
        ws.column_dimensions[get_column_letter(c)].width = max(ws.column_dimensions[get_column_letter(c)].width or 0,
                                                               min(34, 6 + len(str(lib))))


def _synthese(ws, recs, du, au):
    from render.labo_visuels import CAT_LIB, IND_LIB, TYP_LIB
    r = 1
    ws.cell(row=r, column=1, value=tr("Synthèse des quatre indicateurs")).font = Font(bold=True, size=14, color="1F3A5F")
    r += 2
    ana = L.bloc(recs, "analyses", du, au)
    for ind in L.INDICATEURS:
        b = L.bloc(recs, ind, du, au)
        ws.cell(row=r, column=1, value=IND_LIB()[ind]).font = Font(bold=True, size=12, color="1F3A5F")
        r += 1
        typs = [L.SANG, L.SWAB, L.AUTRE, L.ND]
        _entete(ws, r, [tr("Catégorie")] + [TYP_LIB()[t] for t in typs] + [tr("Total")] +
                ([tr("Positivité (%)")] if ind == "positifs" else []))
        r += 1
        for k in (L.NOUVEAU, L.REPREL, L.ND):
            row = b.matrice.get(k, {})
            vals = [row.get(t, 0) for t in typs]
            _ecrire(ws, r, 1, CAT_LIB()[k], None, True)
            for j, v in enumerate(vals + [sum(vals)]):
                _ecrire(ws, r, 2 + j, v)
            if ind == "positifs":
                _ecrire(ws, r, 2 + len(vals) + 1, L.positivite(sum(vals), sum(ana.matrice.get(k, {}).values())), fmt="0.0")
            r += 1
        _ecrire(ws, r, 1, tr("Total"), "DCE3EF", True)
        for j, t in enumerate(typs):
            _ecrire(ws, r, 2 + j, sum(m.get(t, 0) for m in b.matrice.values()), "DCE3EF", True)
        _ecrire(ws, r, 2 + len(typs), b.total, "DCE3EF", True)
        if ind == "positifs":
            _ecrire(ws, r, 3 + len(typs), L.positivite(b.total, ana.total), "DCE3EF", True, fmt="0.0")
        r += 1
        ws.cell(row=r, column=1, value=trf("dont décès : {n}", n=b.deces))
        r += 2
    ws.column_dimensions["A"].width = 24


def _par_lieu(ws, recs, du, au, niveau):
    cles = {"national": (tr("Province"),), "province": (tr("Province"), tr("Zone de santé")),
            "zone": (tr("Province"), tr("Zone de santé"), tr("Aire de santé"))}[niveau]
    comptes = {}
    for ind in L.INDICATEURS:
        for rr in recs:
            if not rr.n or not L.dans(rr, ind, du, au):
                continue
            k = {"national": (rr.province,), "province": (rr.province, rr.zs),
                 "zone": (rr.province, rr.zs, rr.aire)}[niveau]
            k = tuple(x or tr("Non précisé") for x in k)
            comptes.setdefault(k, {i: 0 for i in L.INDICATEURS})[ind] += rr.n
    _entete(ws, 1, list(cles) + [tr("Reçus"), tr("Analysés"), tr("Positifs"), tr("En cours"), tr("Positivité (%)")])
    r = 2
    for k, v in sorted(comptes.items(), key=lambda kv: (-kv[1]["recus"], kv[0])):
        for j, x in enumerate(k):
            _ecrire(ws, r, 1 + j, x, None, True)
        c = len(k) + 1
        for j, ind in enumerate(L.INDICATEURS):
            _ecrire(ws, r, c + j, v[ind], None, False, ROUGE if ind == "positifs" else "13243A")
        _ecrire(ws, r, c + 4, L.positivite(v["positifs"], v["analyses"]), fmt="0.0")
        r += 1
    ws.freeze_panes = ws.cell(row=2, column=1)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cles) + 5)}{max(1, r - 1)}"


def _par_jour(ws, recs, du, au):
    B = {k: L.bloc(recs, k, du, au) for k in L.INDICATEURS}
    jours = sorted(set().union(*(b.par_jour for b in B.values())))
    _entete(ws, 1, [tr("Date"), tr("Reçus"), tr("Analysés"), tr("Positifs"), tr("En cours"), tr("Positivité (%)")])
    for r, j in enumerate(jours, 2):
        _ecrire(ws, r, 1, date.fromisoformat(j), fmt="DD/MM/YYYY")
        v = {k: sum(B[k].par_jour.get(j, {}).values()) for k in L.INDICATEURS}
        for c, k in enumerate(L.INDICATEURS, 2):
            _ecrire(ws, r, c, v[k], None, False, ROUGE if k == "positifs" else "13243A")
        _ecrire(ws, r, 6, L.positivite(v["positifs"], v["analyses"]), fmt="0.0")
    ws.column_dimensions["A"].width = 14


def classeur(recs: List[L.Rec], du: date, au: date, out: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = tr("Tableau MSP")[:31]
    _tableau_msp(ws, recs, du, au)
    _synthese(wb.create_sheet(tr("Synthèse")[:31]), recs, du, au)
    _par_lieu(wb.create_sheet(tr("Par province")[:31]), recs, du, au, "national")
    _par_lieu(wb.create_sheet(tr("Par zone de santé")[:31]), recs, du, au, "province")
    _par_lieu(wb.create_sheet(tr("Par aire de santé")[:31]), recs, du, au, "zone")
    _par_jour(wb.create_sheet(tr("Par jour")[:31]), recs, du, au)
    note = wb.create_sheet(tr("Notes")[:31])
    for i, t in enumerate([
        tr("Source : données des laboratoires MVE 17 téléversées dans E-Mapping DRC (menu Laboratoire)."),
        tr("Reçus : date de réception dans la période. Analysés et positifs : date du résultat dans la période."),
        tr("En cours : reçus dans la période sans résultat à la fin de la période."),
        tr("Tableau agrégé du MSP : sang / swab non précisé ; échantillons placés au lieu du site de laboratoire."),
        tr("Aucun nom, téléphone ni identifiant de patient."),
    ], 1):
        note.cell(row=i, column=1, value=t)
    note.column_dimensions["A"].width = 110
    wb.save(out)
    return out
