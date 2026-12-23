"""Classeur Excel du menu Laboratoire : tableau au format du MSP (par site et par zone de santé), synthèse des quatre
indicateurs par groupe (vivants : nouveaux, reprélèvements ; swab), comptes par province, zone de santé, aire de
santé et par jour, reprélèvements en CTE ou hors CTE. Aucun nom ni identifiant de patient."""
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


def _tableau_msp(ws, recs, du, au, par=""):
    from render.labo_visuels import periode_lib
    rows, tot, sorte = L.tableau(recs, du, au, par)
    ws.merge_cells("A1:Q1")
    ws["A1"] = (trf("Échantillons testés {p}", p=periode_lib(du, au)) if sorte == "site" else
                trf("Échantillons par province et zone de santé, {p}", p=periode_lib(du, au)))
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
    _fusion(ws, 3, 14, 4, 17, tr("Swab (décès)"), "CDBCE6")
    _fusion(ws, 4, 6, 4, 9, tr("Nouveaux"), "CDEAF8")
    _fusion(ws, 4, 10, 4, 13, tr("Reprélèvements"), "EDD3EE")
    for g, fill in enumerate(("CDEAF8", "EDD3EE", "CDBCE6")):
        for k, lib in enumerate((tr("Négatif"), tr("Positif"), tr("Total"), tr("Positivité (%)"))):
            _ecrire(ws, 5, 6 + 4 * g + k, lib, fill, True, ROUGE if k == 1 else "13243A")
    r = 6
    debut_prov, prov_cour = 6, None

    def ligne(r, x: L.LigneTableau, fill=None, bold=False):
        _ecrire(ws, r, 3, x.recus, fill or "FFF4CF", bold)
        _ecrire(ws, r, 4, x.testes, fill, bold)
        _ecrire(ws, r, 5, x.encours, fill or "FFF4CF", bold)
        for g, k in enumerate(L.GROUPES):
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
    n_, r_, d_ = tot.g["nouv"], tot.g["repr"], tot.g["swab"]
    ws.cell(row=r + 2, column=1, value=trf("Échantillons reçus {r} et analysés {a}", r=tot.recus, a=tot.testes) + (
        " • " + trf("{n} non concluants", n=tot.nc) if tot.nc else "")).font = \
        Font(bold=True, color="1F6FB8", size=12)
    ws.cell(row=r + 3, column=1, value=" ; ".join([
        trf("{p}/{t} nouveaux positifs (positivité {x})", p=n_[1], t=sum(n_), x=f"{L.positivite(n_[1], sum(n_)) or 0:.1f} %"),
        trf("{p}/{t} positifs parmi les reprélèvements (positivité {x})", p=r_[1], t=sum(r_),
            x=f"{L.positivite(r_[1], sum(r_)) or 0:.1f} %"),
        trf("{p}/{t} positifs parmi les swabs (positivité {x})", p=d_[1], t=sum(d_),
            x=f"{L.positivite(d_[1], sum(d_)) or 0:.1f} %")])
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
    from render.labo_visuels import GRP_LIB, IND_LIB
    r = 1
    ws.cell(row=r, column=1, value=tr("Synthèse des quatre indicateurs : vivants et swab")).font = \
        Font(bold=True, size=14, color="1F3A5F")
    r += 2
    cols = ("nouv", "repr", "viv", "swab", "nd", "tot")
    libs = [GRP_LIB()["nouv"], GRP_LIB()["repr"], tr("Total vivants"), tr("Swab (décès)"), tr("Non précisé"), tr("Total")]
    ana = L.bloc(recs, "analyses", du, au)
    for ind in L.INDICATEURS:
        b = L.bloc(recs, ind, du, au)
        ws.cell(row=r, column=1, value=IND_LIB()[ind]).font = Font(bold=True, size=12, color="1F3A5F")
        r += 1
        _entete(ws, r, [""] + libs)
        r += 1
        rangs = [(IND_LIB()[ind], lambda k, b=b: b.total if k == "tot" else b.g(k))]
        if ind in ("analyses", "positifs"):
            rangs = [(tr("Négatifs"), lambda k: ana.res(k, L.NEGATIF)), (tr("Positifs"), lambda k: ana.res(k, L.POSITIF)),
                     (tr("Non concluants"), lambda k: ana.res(k, L.INDET)),
                     (tr("Total analysés"), lambda k: ana.total if k == "tot" else ana.g(k)),
                     (tr("Positivité (%)"), lambda k: L.positivite(ana.res(k, L.POSITIF),
                                                                    ana.res(k, L.POSITIF) + ana.res(k, L.NEGATIF)))]
            if ind == "positifs":
                rangs = [rangs[1], rangs[4]]
        for lib, f in rangs:
            _ecrire(ws, r, 1, lib, None, True)
            for j, k in enumerate(cols):
                v = f(k)
                _ecrire(ws, r, 2 + j, v, "DCE3EF" if k in ("viv", "tot") else None, k == "tot",
                        ROUGE if lib == tr("Positifs") else "13243A", fmt="0.0" if "%" in lib else None)
            r += 1
        r += 1
    ws.column_dimensions["A"].width = 26


def _par_lieu(ws, recs, du, au, niveau):
    cles = {"national": (tr("Province"),), "province": (tr("Province"), tr("Zone de santé")),
            "zone": (tr("Province"), tr("Zone de santé"), tr("Aire de santé"))}[niveau]
    comptes = {}
    vide = lambda: {"recus": 0, "analyses": 0, "encours": 0, **{f"{g}_{x}": 0 for g in L.GROUPES for x in ("neg", "pos")}}
    for rr in recs:
        if not rr.n:
            continue
        k = {"national": (rr.province,), "province": (rr.province, rr.zs),
             "zone": (rr.province, rr.zs, rr.aire)}[niveau]
        k = tuple(x or tr("Non précisé") for x in k)
        for ind in ("recus", "analyses", "encours"):
            if L.dans(rr, ind, du, au):
                comptes.setdefault(k, vide())[ind] += rr.n
        g = L.groupe(rr)
        if g in L.GROUPES and rr.res in (L.NEGATIF, L.POSITIF) and L.dans(rr, "analyses", du, au):
            comptes.setdefault(k, vide())[f"{g}_{'pos' if rr.res == L.POSITIF else 'neg'}"] += rr.n
    libs = []
    for g, lg in zip(L.GROUPES, (tr("Nouveaux"), tr("Reprélèvements"), tr("Swab"))):
        libs += [f"{lg} : " + tr("négatifs"), f"{lg} : " + tr("positifs"), f"{lg} : " + tr("total"), f"{lg} : " + tr("positivité (%)")]
    _entete(ws, 1, list(cles) + [tr("Reçus"), tr("Testés"), tr("En cours")] + libs)
    r = 2
    for k, v in sorted(comptes.items(), key=lambda kv: (-kv[1]["recus"], kv[0])):
        for j, x in enumerate(k):
            _ecrire(ws, r, 1 + j, x, None, True)
        c = len(k) + 1
        for j, ind in enumerate(("recus", "analyses", "encours")):
            _ecrire(ws, r, c + j, v[ind])
        c += 3
        for g in L.GROUPES:
            ne, po = v[f"{g}_neg"], v[f"{g}_pos"]
            _ecrire(ws, r, c, ne)
            _ecrire(ws, r, c + 1, po, None, True, ROUGE)
            _ecrire(ws, r, c + 2, ne + po)
            _ecrire(ws, r, c + 3, L.positivite(po, ne + po), fmt="0.0")
            c += 4
        r += 1
    ws.freeze_panes = ws.cell(row=2, column=len(cles) + 1)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cles) + 3 + len(libs))}{max(1, r - 1)}"


def _par_jour(ws, recs, du, au):
    S = L.serie(recs, du, au)
    libs = [tr("Date"), tr("Reçus"), tr("Reçus : nouveaux"), tr("Reçus : reprélèvements"), tr("Reçus : swab"),
            tr("Testés"), tr("En cours")]
    for lg in (tr("Nouveaux"), tr("Reprélèvements"), tr("Swab")):
        libs += [f"{lg} : " + tr("positifs"), f"{lg} : " + tr("analysés (nég. + pos.)"), f"{lg} : " + tr("positivité (%)")]
    libs += [tr("Positivité globale (%)"), tr("Positivité 7 jours (%)")]
    _entete(ws, 1, libs)
    glob = L.positivite_mobile(S.jours, lambda j: sum(S.pos.get(j, {}).values()), lambda j: sum(S.ana.get(j, {}).values()))
    for r, j in enumerate(S.jours, 2):
        k = j.isoformat()
        rc = S.recus.get(k, {})
        vals = [sum(rc.values()), rc.get("nouv", 0), rc.get("repr", 0), rc.get("swab", 0), S.testes.get(k, 0),
                S.encours.get(k, 0)]
        _ecrire(ws, r, 1, j, fmt="DD/MM/YYYY")
        for c, v in enumerate(vals, 2):
            _ecrire(ws, r, c, v)
        c = 8
        for g in L.GROUPES:
            po, an = S.pos.get(k, {}).get(g, 0), S.ana.get(k, {}).get(g, 0)
            _ecrire(ws, r, c, po, None, True, ROUGE)
            _ecrire(ws, r, c + 1, an)
            _ecrire(ws, r, c + 2, L.positivite(po, an), fmt="0.0")
            c += 3
        _ecrire(ws, r, c, L.positivite(sum(S.pos.get(k, {}).values()), sum(S.ana.get(k, {}).values())), fmt="0.0")
        _ecrire(ws, r, c + 1, round(glob[r - 2], 1) if glob[r - 2] is not None else None, fmt="0.0")
    ws.column_dimensions["A"].width = 14
    ws.freeze_panes = "B2"


def _cte(ws, recs, du, au):
    C = L.bilan_cte(recs, du, au)
    ws.cell(row=1, column=1, value=tr("Reprélèvements chez les vivants : en CTE ou hors CTE")).font = \
        Font(bold=True, size=14, color="1F3A5F")
    if not C.avec_structure:
        ws.cell(row=3, column=1, value=tr("Il faut la liste linéaire du laboratoire avec la structure de prélèvement "
                                          "(colonne PROVENANCE) pour ce volet."))
        return
    libs = {L.CTE: tr("CTE"), L.HORS_CTE: tr("Hors CTE"), L.ND: tr("Non précisé")}
    _entete(ws, 3, ["", tr("Reçus"), tr("Part (%)"), tr("Négatifs"), tr("Positifs"), tr("Positivité (%)")])
    r = 4
    for k in (L.CTE, L.HORS_CTE, L.ND):
        n = C.classes.get(k, 0)
        rr = C.res.get(k, {})
        po, ne = rr.get(L.POSITIF, 0), rr.get(L.NEGATIF, 0)
        for c, v in enumerate([libs[k], n, L.positivite(n, C.total), ne, po, L.positivite(po, po + ne)], 1):
            _ecrire(ws, r, c, v, None, c == 1, ROUGE if c == 5 else "13243A", fmt="0.0" if c in (3, 6) else None)
        r += 1
    for c, v in enumerate([tr("Total"), C.total], 1):
        _ecrire(ws, r, c, v, "DCE3EF", True)
    r += 2
    _entete(ws, r, [tr("Province"), tr("Zone de santé"), tr("CTE"), tr("Hors CTE"), tr("Non précisé"), tr("Total")])
    r += 1
    for (p, z), d in sorted(C.par_zs.items(), key=lambda kv: -sum(kv[1].values())):
        vals = [p if p != "?" else tr("Non précisé"), z if z != "?" else tr("Non précisé")] + \
               [d.get(k, 0) for k in (L.CTE, L.HORS_CTE, L.ND)] + [sum(d.values())]
        for c, v in enumerate(vals, 1):
            _ecrire(ws, r, c, v, None, c <= 2)
        r += 1
    r += 1
    _entete(ws, r, [tr("Structure de prélèvement"), tr("Classement"), tr("Reprélèvements reçus")])
    r += 1
    for (s_, c_), n in sorted(C.structures.items(), key=lambda kv: -kv[1]):
        for c, v in enumerate([s_, libs[c_], n], 1):
            _ecrire(ws, r, c, v, None, c == 1)
        r += 1
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 18


def classeur(recs: List[L.Rec], du: date, au: date, out: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = tr("Tableau MSP")[:31]
    _tableau_msp(ws, recs, du, au)
    _synthese(wb.create_sheet(tr("Synthèse")[:31]), recs, du, au)
    _tableau_msp(wb.create_sheet(tr("Tableau par ZS")[:31]), recs, du, au, "zs")
    _par_lieu(wb.create_sheet(tr("Par province")[:31]), recs, du, au, "national")
    _par_lieu(wb.create_sheet(tr("Par zone de santé")[:31]), recs, du, au, "province")
    _par_lieu(wb.create_sheet(tr("Par aire de santé")[:31]), recs, du, au, "zone")
    _par_jour(wb.create_sheet(tr("Par jour")[:31]), recs, du, au)
    _cte(wb.create_sheet(tr("CTE ou hors CTE")[:31]), recs, du, au)
    note = wb.create_sheet(tr("Notes")[:31])
    for i, t in enumerate([
        tr("Source : données des laboratoires MVE 17 téléversées dans E-Mapping DRC (menu Laboratoire)."),
        tr("Reçus : date de réception dans la période. Analysés et positifs : date du résultat dans la période."),
        tr("En cours : reçus dans la période sans résultat à la fin de la période."),
        tr("Liste linéaire sans date de réception (ex. Beni) : « reçus » datés par la date de prélèvement ; "
           "date absente, postérieure à l'analyse ou plus ancienne de 60 jours : date d'analyse."),
        tr("Vivants : nouveaux prélèvements et reprélèvements (sang). Swab : échantillons des décès."),
        tr("Positivité = positifs / (négatifs + positifs). Non concluants (indéterminé, mauvais prélèvement, "
           "échantillon insuffisant) : comptés dans les testés, pas dans la positivité."),
        tr("Tableau agrégé du MSP : échantillons placés au lieu du site de laboratoire. Liste linéaire : lieu du patient."),
        tr("CTE : structure de prélèvement reconnue comme CTE (config/labo_cte.txt) ; non précisé : provenance vide."),
        tr("Aucun nom, téléphone ni identifiant de patient."),
    ], 1):
        note.cell(row=i, column=1, value=t)
    note.column_dimensions["A"].width = 110
    wb.save(out)
    return out
