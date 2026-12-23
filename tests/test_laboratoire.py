"""Menu Laboratoire : lecture du tableau agrégé (format du MSP) et de la liste linéaire, analyses, visuels, accès."""
import io
import re
from datetime import date

import pytest
from openpyxl import Workbook

from core import labo as L
from core import pyramide
from core.storage import Store

# lignes du tableau « Echantillons testés » telles que pypdf les extrait (données fictives)
TEXTE_PDF = """Echantillons Testés le 21 Décembre 2026
Provinces Sites
Reçus Testés En cours
Nord-Kivu (2)
Beni 10 10 0 2 3 5 60,0 1 1 2 50,0 2 1 3 33,3
Butembo 6 5 1 3 0 3 0,0 1 0 1 0,0 1 0 1 0,0
Haut-Uele(1) Isiro 0 0 0 0 0 0 0,0 0 0 0 0,0 0 0 0 0,0
Ituri 2
LPSP Bunia 4 4 0 1 1 2 50,0 1 0 1 0,0 1 0 1 0,0
CME 2 2 0 0 0 0 0,0 1 1 2 50,0 0 0 0 0,0
TOTAL GENERAL 22 21 1 6 4 10 40,0 4 2 6 33,3 4 1 5 20,0
"""


@pytest.fixture(autouse=True)
def donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPPING_EPI_DONNEES", str(tmp_path / "donnees"))
    pyramide._SINGLETON = None
    yield


def _agregat():
    recs, info = L.lignes_agregat(L._tableau_texte(TEXTE_PDF), date(2026, 12, 21))
    return recs, info


def test_tableau_agrege_lu_comme_le_msp():
    recs, info = _agregat()
    assert info["sites"] == 5 and info["total_general"] == 22 and info["ecarts"] == []
    assert L.date_dans_texte(TEXTE_PDF) == date(2026, 12, 21)
    j = date(2026, 12, 21)
    rows, tot, sorte = L.tableau(recs, j, j)
    assert sorte == "site"
    assert (tot.recus, tot.testes, tot.encours) == (22, 21, 1)
    assert tot.g == {"nouv": [6, 4], "repr": [4, 2], "swab": [4, 1]}       # décès du MSP = swab
    sites = {(r.province, r.site) for r in rows}
    assert ("Haut-Uele", "Isiro") in sites            # site à zéro gardé, province lue en tête de ligne
    assert ("Ituri", "LPSP Bunia") in sites and ("Nord-Kivu", "Beni") in sites
    bunia = [r for r in recs if r.site == "LPSP Bunia"][0]
    assert (bunia.province, bunia.zs) == ("Ituri", "Bunia")      # site rattaché à sa zone de santé
    b = L.bloc(recs, "positifs", j, j)
    assert b.total == 7 and b.g("swab") == 1 and b.g("viv") == 6
    assert L.bloc(recs, "encours", j, j).total == 1


def _liste_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["Base laboratoire (fictive)"])
    ws.append(["N° échantillon", "Nom du patient", "Téléphone", "Date de réception", "Date du résultat", "Province",
               "Zone de santé", "Aire de santé", "Laboratoire", "Type d'échantillon", "Type de prélèvement",
               "Statut patient", "Résultat PCR"])
    lignes = [
        ("E1", "NOM FICTIF A", "0990000001", "20/12/2026", "20/12/2026", "Ituri", "Bunia", "Lumumba", "LPSP Bunia",
         "Sang total", "Nouveau", "Vivant", "Positif"),
        ("E2", "NOM FICTIF B", "0990000002", "20/12/2026", "21/12/2026", "Ituri", "Bunia", "Lumumba", "LPSP Bunia",
         "Ecouvillon buccal", "Nouveau", "Décédé", "Négatif"),
        ("E3", "NOM FICTIF C", "0990000003", "21/12/2026", "", "Ituri", "Mambasa", "", "Mambasa",
         "Sang EDTA", "Reprélèvement", "Vivant", ""),
        ("E4", "NOM FICTIF D", "0990000004", "21/12/2026", "21/12/2026", "Nord-Kivu", "Beni", "", "Beni",
         "Swab", "Reprélèvement", "Vivant", "POS"),
    ]
    for r in lignes:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_liste_lineaire_reconnue_sans_nom_ni_telephone():
    lu = L.lire_fichier("liste_labo.xlsx", _liste_xlsx())
    assert lu["sorte"] == "liste" and len(lu["recs"]) == 4
    col = lu["info"]["colonnes"]
    assert col["typ"] == "Type d'échantillon" and col["cat"] == "Type de prélèvement"
    assert col["statut"] == "Statut patient" and col["res"] == "Résultat PCR"
    assert "Nom du patient" not in col.values() and "Téléphone" not in col.values()
    texte = repr([r.__dict__ for r in lu["recs"]])
    assert "FICTIF" not in texte and "0990000" not in texte and "E1" not in texte
    r1, r2, r3, r4 = lu["recs"]
    assert (r1.typ, r1.cat, r1.statut, r1.res) == (L.SANG, L.NOUVEAU, L.VIVANT, L.POSITIF)
    assert (r2.typ, r2.statut, r2.res, r2.resultat_le) == (L.SWAB, L.DECES, L.NEGATIF, "2026-12-21")
    assert (r3.cat, r3.res, r3.resultat_le) == (L.REPREL, L.EN_COURS, "")
    assert r4.res == L.POSITIF
    du, au = date(2026, 12, 20), date(2026, 12, 21)
    b = L.bloc(lu["recs"], "positifs", du, au)
    assert b.groupes == {"nouv": 1, "repr": 1}
    assert L.bloc(lu["recs"], "encours", du, au).total == 1
    # le premier jour seul : E3 n'est pas encore reçu, E2 reçu mais résultat le lendemain → en cours ce jour-là
    assert L.bloc(lu["recs"], "encours", du, du).total == 1


def test_stockage_liste_prime_sur_le_tableau_des_memes_jours():
    recs, info = _agregat()
    L.enregistrer({"sorte": "agregat", "recs": recs, "jour": date(2026, 12, 21), "info": info}, "t.pdf", "adminone")
    assert sum(r.n for r in L.tous()) == 22
    L.enregistrer(L.lire_fichier("l.xlsx", _liste_xlsx()), "l.xlsx", "adminone")
    assert sum(r.n for r in L.tous()) == 4                 # 20-21/12 couverts par la liste linéaire
    assert L.journal()[0]["sorte"] == "liste"
    assert L.supprimer_jour("2026-12-21") and L.jours_agregats() == []


def test_liste_d_un_laboratoire_ne_remplace_que_sa_ligne():
    recs, info = _agregat()
    L.enregistrer({"sorte": "agregat", "recs": recs, "jour": date(2026, 12, 21), "info": info}, "t.pdf", "adminone")
    lu = L.lire_fichier("Beni_resultats_21-12-2026.xlsx", _liste_xlsx())
    assert lu["labo"] == "Beni"                             # reconnu dans le nom du fichier
    L.enregistrer(lu, "Beni_resultats.xlsx", "adminone")
    assert sum(r.n for r in L.tous()) == 22 - 10 + 4        # la ligne Beni du tableau est remplacée par la liste
    assert L.listes_resume()[0][:2] == ("Beni", 4)
    assert L.supprimer_liste("Beni") and sum(r.n for r in L.tous()) == 22


def test_visuels_et_classeur(tmp_path):
    from core import labo_excel as LX
    from render import labo_visuels as LV
    recs, _ = _agregat()
    j = date(2026, 12, 21)
    t = LV.tableau_svgs(recs, j, j)
    assert len(t) == 1 and "TOTAL GÉNÉRAL" in t[0] and "Échantillons testés le 21 décembre 2026" in t[0]
    assert "4/10 nouveaux positifs (positivité 40,0 %)" in t[0]
    assert "1/5 positifs parmi les swabs (positivité 20,0 %)" in t[0] and "Swab (décès)" in t[0]
    b = LV.bloc_svg(recs, "analyses", j, j)
    assert "VIVANTS" in b and "SWAB" in b and "Total analysés" in b
    assert "Les {n}" not in LV.lieux_svgs(recs, j, j)[0]
    assert "plusieurs jours" in LV.tendances_svgs(recs, j, j)[0]          # un seul jour : pas de courbe
    cartes = LV.carte_multiples(recs, j, j)
    assert cartes.count("<svg") == 5
    assert LV.classes([1, 4, 8, 8, 13, 237, 304])[-1][1] == 304
    out = LX.classeur(recs, j, j, tmp_path / "labo.xlsx")
    from openpyxl import load_workbook
    wb = load_workbook(out)
    ws = wb["Tableau MSP"]
    assert ws["B6"].value == "Beni" and ws["G6"].value == 3 and ws["N3"].value == "Swab (décès)"
    assert {"Tableau par ZS", "Par jour", "CTE ou hors CTE"} <= set(wb.sheetnames)


def _liste_beni() -> bytes:
    """Liste au format du laboratoire de Beni (en-têtes en ligne 5, PROVENANCE, résultats non concluants)."""
    wb = Workbook()
    ws = wb.active
    for t in ("REPUBLIQUE DEMOCRATIQUE DU CONGO", "Ministère de la Santé Publique", "INRB", ""):
        ws.append([t])
    ws.append(["N°", "ID labo \n(NUMERO DE L' ECHANTILLON)", "\n(NUMERO EPIDEMIOLOGIQUE)",
               "Nouveau prelevement ou reprelevement?", "Date de Notification \n(DD/MM/YYYY)",
               "Statut du patient au moment collecte échantillon \n(DCD, VIVANT)", "NOMS", "Age \n(nombre)",
               "Sexe \n(Homme,Femme)", "Province", "Zone de Santé Debut maladie", "AIRE DE SANTE", "PROVENANCE",
               "Type d'Echantillon", "Date de Prelevement (DD/MM/YYYY)", "Date d'Analyse (DD/MM/YYYY)", "RESULTAT FINAL"])
    lignes = [
        (1, "FHV-NK-BEN-26-001", "", "Nouveau Prélèvement", "2026-12-01", "Vivant", "NOM FICTIF A", 30, "Homme", "Nord-Kivu",
         "BENI", "MALEPE", "CS. MALEPE", "Sang total", "01/12/2026", "02/12/2026", "POSITIF"),
        (2, "FHV-NK-BEN-26-002", "RDC-NKV-OIC-0001", "Ré-Prélèvement", "2026-12-01", "Vivant", "NOM FICTIF B", 25, "Femme",
         "NORD KIVU", "OICHA", "", "CTE OICHA", "Sang total", "02/12/2026", "03/12/2026", "NEGATIF"),
        (3, "FHV-NK-BEN-26-003", "", "Ré-Prélèvement", "2026-12-02", "Vivant", "NOM FICTIF C", 40, "Homme", "Nord-Kivu",
         "BENI", "", "MSF-H", "Sang total", "03/12/2026", "03/12/2026", "POSITIF"),
        (4, "FHV-NK-BEN-26-004", "", "Re-prelevement", "2026-12-03", "Vivant", "NOM FICTIF D", 22, "Femme", "Nord-Kivu",
         "BENI", "", "", "Sang", "2028-07-28", "04/12/2026", "REPRELEVEMENT"),
        (5, "FHV-NK-BEN-26-005", "", "Nouveau Prélèvement", "2026-12-03", "Décédé", "NOM FICTIF E", 60, "Homme", "Nord-Kivu",
         "MANDIMA", "", "HGR BENI", "Ecouvillon Bucal(Oral,Salive)", "03/12/2026", "04/12/2026", "POSITIF"),
    ]
    for r in lignes:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_liste_au_format_de_beni_cte_et_tendances():
    lu = L.lire_fichier("Beni_MVE17_Partage_Resultats_04-12-2026.xlsx", _liste_beni())
    assert lu["labo"] == "Beni" and len(lu["recs"]) == 5
    col = lu["info"]["colonnes"]
    assert col["structure"] == "PROVENANCE" and "site" not in col          # l'ID labo n'est pas pris pour un site
    texte = repr([r.__dict__ for r in lu["recs"]])
    assert "FICTIF" not in texte and "FHV-NK" not in texte and "RDC-NKV" not in texte
    r1, r2, r3, r4, r5 = lu["recs"]
    assert [L.groupe(r) for r in lu["recs"]] == ["nouv", "repr", "repr", "repr", "swab"]
    assert r2.province == "Nord-Kivu" and r1.site == "Beni"
    assert (r4.res, r4.recu) == (L.INDET, "2026-12-04")      # « reprélèvement » demandé = non concluant ; date 2028 écartée
    assert r5.province == "Ituri" and r5.zs == "Mandima"     # ZS d'une autre province : province corrigée
    assert [L.classe_cte(r.structure) for r in (r1, r2, r3, r4)] == [L.HORS_CTE, L.CTE, L.CTE, L.ND]
    du, au = date(2026, 12, 1), date(2026, 12, 4)
    C = L.bilan_cte(lu["recs"], du, au)
    assert C.classes == {L.CTE: 2, L.ND: 1} and C.avec_structure
    rows, tot, _s = L.tableau(lu["recs"], du, au, "zs")
    assert tot.nc == 1 and tot.g["repr"] == [1, 1] and tot.g["swab"] == [0, 1]
    S = L.serie(lu["recs"], du, au)
    assert len(S.jours) == 4 and S.pos["2026-12-03"] == {"repr": 1}
    from render import labo_visuels as LV
    svgs = LV.tendances_svgs(lu["recs"], du, au)
    assert len(svgs) >= 3 and "POSITIVITÉ PAR GROUPE" in svgs[1]
    c = LV.cte_svg(lu["recs"], du, au)
    assert "CTE OICHA" in c and "MSF H" in c


def test_presentation_operations_et_fleches_vivants_swab():
    from render import labo_visuels as LV
    recs, _ = _agregat()
    j = date(2026, 12, 21)
    d = LV.operations_diapos(recs, j, j)
    assert len(d) == 5
    assert "1. Échantillons reçus" in d[0] and "TOTAL DES PRÉLÈVEMENTS" in d[0] and "NOUVEAUX PRÉLÈVEMENTS" in d[0]
    assert "positivité" in d[2] and "Cartes du laboratoire" in d[4]
    # carte des positifs : une étiquette par province, reliée par une flèche, avec vivants et swab
    m = LV.carte_svg(recs, "positifs", j, j)
    assert "marker-end" in m and "Vivants 4" in m and "Swab 1" in m           # Nord-Kivu : 3 + 1 vivants, 1 swab
    assert "marker-end" not in LV.carte_svg(recs, "recus", j, j)
    assert d[4].count("marker-end") >= 2


def test_presentation_complete_sans_tableau():
    from render import labo_visuels as LV
    recs, _ = _agregat()
    j = date(2026, 12, 21)
    cles = [k for k, _s in LV.toutes_les_diapos(recs, j, date(2026, 12, 22))]
    assert cles[:4] == ["positifs", "tendances1", "tendances2", "cartes"]
    assert all(k.startswith("cartes-") for k in cles[4:]) and len(cles) > 4
    assert not any(k.startswith(("tableau", "lieux", "ensemble", "carte-", "cte")) for k in cles)
    # un seul jour : les tendances couvrent tout l'historique ; Opérations : 4 indicateurs + 2 tendances + cartes
    assert [k for k, _s in LV.toutes_les_diapos(recs, date(2026, 12, 22), date(2026, 12, 22))][:4] == \
        ["positifs", "tendances1", "tendances2", "cartes"]
    assert len(LV.operations_diapos(recs, j, date(2026, 12, 22))) == 7


def _csrf(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


@pytest.fixture
def client(tmp_path):
    from web.server import create_app
    app = create_app(Store(tmp_path / "donnees" / "mapping_epi.sqlite"))
    app.testing = True
    c = app.test_client()
    tok = _csrf(c.get("/installation").get_data(as_text=True))
    c.post("/installation", data={"csrf": tok, "nom": "Admin One", "username": "adminone", "password": "Secret123",
                                  "password2": "Secret123"})
    return c


def _login(c, u, p):
    tok = _csrf(c.get("/connexion").get_data(as_text=True))
    c.post("/connexion", data={"csrf": tok, "username": u, "password": p})
    return _csrf(c.get("/cas").get_data(as_text=True))


def test_menu_reserve_aux_super_administrateurs(client):
    tok = _login(client, "adminone", "Secret123")
    assert "/laboratoire" in client.get("/").get_data(as_text=True)
    client.post("/utilisateurs", data={"csrf": tok, "action": "create", "username": "admin.nat", "nom": "Admin National",
                                       "role": "admin", "niveau": "national", "password": "Admin2026x"})
    st = client.application.store
    st.db.execute("UPDATE users SET mdp_provisoire='' WHERE username='admin.nat'")
    st.db.commit()
    client.get("/deconnexion")
    _login(client, "admin.nat", "Admin2026x")
    assert 'href="/laboratoire"' not in client.get("/").get_data(as_text=True)
    assert client.get("/laboratoire").status_code == 403
    assert client.get("/laboratoire/export/tableau.xlsx").status_code == 403


def test_televersement_et_export_excel(client):
    tok = _login(client, "adminone", "Secret123")
    assert "Aucune donnée de laboratoire" in client.get("/laboratoire").get_data(as_text=True)
    r = client.post("/laboratoire/televerser", data={"csrf": tok, "fichiers": (io.BytesIO(_liste_xlsx()), "liste.xlsx")},
                    content_type="multipart/form-data", follow_redirects=True)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "liste linéaire lue (4 échantillons" in html
    for vue in ("operations", "tableau", "ensemble", "lieux", "tendances", "recus", "analyses", "positifs", "encours", "cte", "cartes"):
        assert client.get(f"/laboratoire?vue={vue}&periode=tout").status_code == 200, vue
    assert client.get("/laboratoire?vue=tendances&province=Ituri&zone=Bunia").status_code == 200
    assert client.get("/laboratoire?vue=cartes&ind=positifs&niveau=zone&pc=Ituri&zs=Bunia&periode=tout").status_code == 200
    x = client.get("/laboratoire/export/tableau.xlsx?periode=tout")
    assert x.status_code == 200 and x.data[:2] == b"PK"
    r = client.post("/laboratoire/televerser", data={"csrf": tok, "fichiers": (io.BytesIO(b"a;b\n1;2\n"), "x.csv")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert "Fichier non reconnu" in r.get_data(as_text=True)
