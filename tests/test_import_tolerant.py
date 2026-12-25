"""Remplissage automatique de l'outil à partir des modèles Excel, Word et PowerPoint remplis « comme sur le terrain » :
dates en toutes lettres, « 35 ans », « Féminin », « OUI », « Décédé », « POSITIF », symptômes séparés par des virgules…
Rien ne doit être perdu en silence : une valeur illisible est signalée."""
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from config import theme
from core import modele_narratif as MN
from core import pyramide, saisie, storage
from core.models import Case


@pytest.fixture(autouse=True)
def donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPPING_EPI_DONNEES", str(tmp_path / "d"))
    pyramide._SINGLETON = None
    yield


# ------------------------------------------------------------------------------------------- lecteur tolérant
@pytest.mark.parametrize("brut, attendu", [
    ("05/12/2026", date(2026, 12, 5)), ("5/12/26", date(2026, 12, 5)), ("le 02/12/2026", date(2026, 12, 2)),
    ("12 décembre 2026", date(2026, 12, 12)), ("1er déc. 2026", date(2026, 12, 1)), ("2026-12-05", date(2026, 12, 5)),
    ("05-12-2026", date(2026, 12, 5)), ("05.12.2026", date(2026, 12, 5)), ("Lundi 7 décembre 2026", date(2026, 12, 7)),
    ("13/12/2026 à 14h30", date(2026, 12, 13)), ("vers le 10/11/2026", date(2026, 11, 10)),
    (46361, date(2026, 12, 5)), (datetime(2026, 12, 5, 8), date(2026, 12, 5)), ("?", None), ("ND", None), ("", None),
])
def test_dates(brut, attendu):
    assert saisie.date_souple(brut) == attendu


def test_dates_et_heures():
    assert saisie.datetime_souple("13/12/2026 à 14h30") == datetime(2026, 12, 13, 14, 30)
    assert saisie.datetime_souple("13/12/2026 14:30") == datetime(2026, 12, 13, 14, 30)
    assert saisie.datetime_souple("13 décembre 2026 9h") == datetime(2026, 12, 13, 9, 0)
    assert saisie.datetime_souple("2026-12-13T08:15:00") == datetime(2026, 12, 13, 8, 15)
    assert saisie.datetime_souple("13/12/2026") == datetime(2026, 12, 13)
    for faux in ("31/02/2026", "hier", "13/12/2026 à 25h"):
        with pytest.raises(ValueError):
            saisie.datetime_souple(faux)


def test_nombres_et_ages():
    assert saisie.nombre_souple("12 personnes") == 12
    assert saisie.nombre_souple("environ 10") == 10
    assert saisie.nombre_souple("?") is None and saisie.nombre_souple("ND") is None
    assert saisie.nombre_souple("2,6317", entier=False) == 2.6317
    assert saisie.age_souple("35 ans") == (35, None, None)
    assert saisie.age_souple("8 mois") == (0, 8, None)
    assert saisie.age_souple("1 an 6 mois") == (1, 6, None)
    assert saisie.age_souple("5 jours") == (0, None, 5)
    with pytest.raises(ValueError):
        saisie.nombre_souple("beaucoup")


@pytest.mark.parametrize("kind, brut, attendu", [
    ("sexe", "Féminin", "F"), ("sexe", "masculin", "M"), ("sexe", "Homme", "M"), ("oui_non", "OUI", "Oui"),
    ("oui_non", "non", "Non"), ("maladie", "Ebola", "MVE"), ("statut", "confirmée", "Confirmé"),
    ("issue", "Décédé", "Décès"), ("issue", "décédée", "Décès"), ("issue", "guérie", "Guéri"),
    ("contact", "Oui", "Contact connu"), ("contact", "oui, suivi", "Contact connu suivi"), ("contact", "Non", "Non contact"),
    ("lien_source", "famille", "Ménage / famille"), ("lien_source", "nosocomial", "Nosocomial (structure de santé)"),
    ("phase_dds", "sèche", "Phase sèche"), ("risque", "haut", "Élevé"), ("contact_risk", "très élevé", "Très haut"),
    ("event_type", "exposition", "Exposition"), ("event_type", "Consultation", "Soins / consultation"),
    ("event_type", "hospitalisation", "Hospitalisation"), ("event_type", "voyage", "Déplacement"),
    ("transport", "taxi-moto", "Moto"), ("place_type", "maison", "Ménage"), ("sample", "sang", "Sang total"),
    ("result", "POSITIF", "Positif"), ("result", "neg", "Négatif"), ("priority", "urgent", "Urgent"),
    ("action_status", "fait", "Fait"), ("action_status", "en cours", "En cours"), ("ipc", "fait", "Décontaminé"),
    ("expo_reponse", "OUI", "Oui"), ("expo_reponse", "ne sait pas", "Inconnu"), ("besoin", "a verifier", "À vérifier"),
])
def test_listes(kind, brut, attendu):
    from core.excel_model import LISTS
    assert saisie.choix_souple(kind, brut, LISTS[kind]) == attendu


def test_listes_valeur_inconnue_signalee():
    from core.excel_model import LISTS
    with pytest.raises(ValueError, match="non reconnue"):
        saisie.choix_souple("sexe", "xyz", LISTS["sexe"])


def test_symptomes():
    s = saisie.symptomes_souples("Fièvre, vomissement; céphalées • diarrhée\nFatigue / asthénie, maux de tête et toux, "
                                 "douleur thoracique", theme.SYMPTOMS)
    assert s == ["Fièvre", "Vomissements", "Céphalées (maux de tête)", "Diarrhée", "Fatigue / asthénie", "Toux",
                 "Douleur thoracique"]


# ------------------------------------------------------------------------------------------- saisie de terrain
CAS_TERRAIN = {          # libellé du modèle : valeur écrite par l'équipe
    "ID du cas": "RDC-NKV-BEN-26-0042", "Maladie": "Ebola", "Statut": "confirmé", "Sexe": "Féminin",
    "Âge": "35 ans", "Profession": "Cultivatrice", "Agent de santé (PPL)": "non", "Vacciné": "OUI",
    "Date de vaccination": "le 02/12/2026", "Province": "Nord Kivu", "Zone de santé": "beni", "Aire de santé": "",
    "Début symptômes": "10 décembre 2026", "Phase des premiers signes": "seche", "Contact connu ?": "Oui",
    "ID du cas source": "RDC-NKV-BEN-26-0031", "Date du dernier contact avec le cas source": "01/12/26",
    "Type de lien avec le cas source": "famille", "Symptômes (séparés par ;)": "Fièvre, vomissement, céphalées",
    "Date de notification": "12 décembre 2026", "Date confirmation": "13/12/2026 à 14h30", "État": "Décédé",
    "Date décès": "15.12.2026", "Investigateur": "Équipe ZS Beni", "Contacts listés dans DHIS2": "12 personnes",
    "Latitude": "0,4912",
}
ATTENDU = dict(code_cas="RDC-NKV-BEN-26-0042", maladie="MVE", statut="Confirmé", sexe="F", age=35,
               profession="Cultivatrice", agent_sante="Non", vaccine="Oui", date_vaccination=date(2026, 12, 2),
               province="Nord-Kivu", zs="Beni", debut_symptomes=date(2026, 12, 10), phase_dds="Phase sèche",
               contact_connu="Contact connu", id_cas_source="RDC-NKV-BEN-26-0031",
               date_contact_source=date(2026, 12, 1), lien_source="Ménage / famille",
               symptomes=["Fièvre", "Vomissements", "Céphalées (maux de tête)"], date_notification=date(2026, 12, 12),
               date_confirmation=date(2026, 12, 13), issue="Décès", date_deces=date(2026, 12, 15),
               investigateur="Équipe ZS Beni", contacts_dhis2_listes=12, lat=0.4912)

CHRONO = [{"Date début": "le 05/12/2026", "Lieu": "Domicile", "Type": "exposition", "Titre": "Visite du cas source",
           "Contact corps": "X", "Risque (vide = auto)": "haut", "Transport": "à pied"},
          {"Date début": "8 décembre 2026", "Lieu": "CS Ngadi", "Type": "Consultation", "Titre": "Consultation",
           "Sans PCI": "oui", "Trajets (fois)": "2 fois"},
          {"Date début": "11/12/2026", "Lieu": "HGR Beni", "Type": "hospitalisation", "Titre": "Hospitalisation"}]
CONTACTS = [{"Catégorie": "Famille", "Nombre (? si inconnu)": "8 personnes", "Suivis": "6", "Risque": "très élevé",
             "Dernier contact": "le 11/12/2026", "Vaccinés (? si inconnu)": "?"}]
LABO = [{"Échantillon": "sang", "Nom laboratoire": "INRB Beni", "Prélèvement": "12/12/2026 à 9h",
         "Résultat le": "13/12/2026 à 14h30", "Résultat": "POSITIF"}]
ACTIONS = [{"Action": "Décontaminer le domicile", "Priorité": "urgent", "Statut": "fait", "Échéance": "16 déc. 2026"}]
PCI = [{"Site": "Domicile", "Statut": "fait", "Date": "14/12/26"}]
LIEUX = [{"Lieu": "Domicile", "Type de structure": "maison", "Nombre de personnes exposées": "environ 10"}]
EXPOS = {"Funérailles ou toilette mortuaire": {"Réponse": "OUI", "Du": "le 28/11/2026", "Lieu / structure": "Kalunguta",
                                               "Contact avec le corps": "x"},
         "Soins donnés à un malade": {"Réponse": "non"},
         "Déplacement hors de l'aire de santé": {"Réponse": "ne sait pas"}}


def _verifier(c: Case, erreurs):
    assert erreurs == []
    for k, v in ATTENDU.items():
        assert getattr(c, k) == v, (k, getattr(c, k), v)
    assert [e.type for e in c.events] == ["Exposition", "Soins / consultation", "Hospitalisation"]
    assert c.events[0].date_debut == date(2026, 12, 5) and c.events[0].contact_corps is True
    assert c.events[0].risque == "Élevé" and c.events[0].transport == "À pied"
    assert c.events[1].date_debut == date(2026, 12, 8) and c.events[1].sans_pci and c.events[1].nb_trajets == 2
    g = c.contacts[0]
    assert (g.nombre, g.suivis, g.risque, g.dernier_contact, g.vaccines) == (8, 6, "Très haut", date(2026, 12, 11), None)
    lab = c.labs[0]
    assert (lab.type, lab.resultat, lab.prelevement, lab.resultat_le) == (
        "Sang total", "Positif", datetime(2026, 12, 12, 9), datetime(2026, 12, 13, 14, 30))
    a = c.actions[0]
    assert (a.priorite, a.statut, a.echeance) == ("Urgent", "Fait", date(2026, 12, 16))
    assert (c.ipc[0].statut, c.ipc[0].date) == ("Décontaminé", date(2026, 12, 14))
    assert (c.places[0].type, c.places[0].nombre) == ("Ménage", 10)
    ex = {x.cle: x for x in c.expositions}
    assert ex["funerailles"].reponse == "Oui" and ex["funerailles"].date_debut == date(2026, 11, 28)
    assert ex["funerailles"].contact_corps and ex["funerailles"].lieu == "Kalunguta"
    assert ex["soins"].reponse == "Non" and ex["deplacement"].reponse == "Inconnu"


def _remplir_feuille(ws, lignes):
    head = {str(c.value).strip(): c.column for c in ws[3] if c.value}
    for i, ligne in enumerate(lignes):
        for lab, v in ligne.items():
            ws.cell(row=4 + i, column=head[lab], value=v)


def test_excel_rempli_sur_le_terrain(tmp_path):
    p = tmp_path / "modele.xlsx"
    storage.export_excel_template(p)
    wb = load_workbook(p)
    ws = wb["Cas"]
    for row in ws.iter_rows(min_row=1):
        lab = str(row[0].value or "").strip()
        if lab in CAS_TERRAIN:
            row[1].value = CAS_TERRAIN[lab]
    for sheet, lignes in (("Chronologie", CHRONO), ("Contacts", CONTACTS), ("Laboratoire", LABO), ("Actions", ACTIONS),
                          ("PCI", PCI), ("Lieux", LIEUX)):
        _remplir_feuille(wb[sheet], lignes)
    we = wb["Expositions"]
    head = {str(c.value).strip(): c.column for c in we[3] if c.value}
    for r in range(4, we.max_row + 1):
        q = we.cell(row=r, column=1).value
        for lab, v in EXPOS.get(q, {}).items():
            we.cell(row=r, column=head[lab], value=v)
    wb.save(p)
    try:
        c, erreurs = storage.import_excel(p), []
    except storage.ExcelImportError as exc:
        c, erreurs = exc.case, exc.errors
    saisie.pyramide_canonique(c)
    _verifier(c, erreurs)


def test_excel_valeur_illisible_signalee(tmp_path):
    p = tmp_path / "modele.xlsx"
    storage.export_excel_template(p)
    wb = load_workbook(p)
    for row in wb["Cas"].iter_rows(min_row=1):
        if row[0].value == "Début symptômes":
            row[1].value = "hier soir"
        if row[0].value == "Sexe":
            row[1].value = "xyz"
    wb.save(p)
    with pytest.raises(storage.ExcelImportError) as exc:
        storage.import_excel(p)
    texte = " ".join(exc.value.errors)
    assert "Début symptômes" in texte and "hier soir" in texte and "xyz" in texte


def _docx_remplir(path):
    import docx
    d = docx.Document(str(path))
    for t in d.tables:
        head = [c.text.strip() for c in t.rows[0].cells]
        if head[:2] == ["Champ", "Valeur"]:
            for r in t.rows[1:]:
                lab = r.cells[0].text.strip().rstrip(" *")
                if lab in CAS_TERRAIN:
                    r.cells[1].text = CAS_TERRAIN[lab]
            continue
        _table_remplir(head, [r.cells for r in t.rows], lambda cell, v: setattr(cell, "text", v))
    d.save(str(path))


def _table_remplir(head, rows, ecrire):
    lots = {"Date début": CHRONO, "Description": CHRONO, "Lieu": LIEUX, "Catégorie": CONTACTS, "Site": PCI,
            "Échantillon": LABO, "Action": ACTIONS}
    if head[0] == "Question":
        for r in rows[1:]:
            for lab, v in EXPOS.get(r[0].text.strip(), {}).items():
                ecrire(r[head.index(lab)], v)
        return
    cle = head[1] if head[0] == "N°" else head[0]
    for i, ligne in enumerate(lots.get(cle, [])):
        for lab, v in ligne.items():
            if lab in head:
                ecrire(rows[1 + i][head.index(lab)], v)
            if lab in head and head[0] == "N°":
                ecrire(rows[1 + i][0], str(i + 1))


def test_word_rempli_sur_le_terrain(tmp_path):
    p = tmp_path / "modele.docx"
    MN.generer_docx(p)
    _docx_remplir(p)
    lu = MN.lire_modele(p)
    assert lu is not None
    saisie.pyramide_canonique(lu.case)
    _verifier(lu.case, lu.erreurs)


def test_powerpoint_rempli_sur_le_terrain(tmp_path):
    from pptx import Presentation
    p = tmp_path / "modele.pptx"
    MN.generer_pptx(p)
    prs = Presentation(str(p))
    for sl in prs.slides:
        for s in sl.shapes:
            if not getattr(s, "has_table", False) or not s.has_table:
                continue
            rows = [[c for c in r.cells] for r in s.table.rows]
            head = [c.text.strip() for c in rows[0]]
            if head[:2] == ["Champ", "Valeur"]:
                for r in rows[1:]:
                    lab = r[0].text.strip().rstrip(" *")
                    if lab in CAS_TERRAIN:
                        r[1].text = CAS_TERRAIN[lab]
                continue
            _table_remplir(head, rows, lambda cell, v: setattr(cell, "text", v))
    prs.save(str(p))
    lu = MN.lire_modele(p)
    assert lu is not None
    saisie.pyramide_canonique(lu.case)
    _verifier(lu.case, lu.erreurs)


# ------------------------------------------------------------------------------------------- aller-retour
def _cas_exemple():
    from pathlib import Path
    return storage.load_json(Path(__file__).resolve().parent.parent / "sample_data" / "cas_exemple_fictif.json")


def _sans_id(x):
    if isinstance(x, dict):
        return {k: _sans_id(v) for k, v in x.items() if k != "id"}
    if isinstance(x, list):
        return [_sans_id(v) for v in x]
    return x


def _comparable(c: Case):
    d = _sans_id(c.model_dump(mode="json"))
    for k in ("entrainement", "cree_le", "modifie_le", "modifie_par"):
        d.pop(k, None)
    return d


def test_aller_retour_excel(tmp_path):
    c = _cas_exemple()
    p = tmp_path / "fiche.xlsx"
    storage.export_excel(c, p)
    lu = storage.import_excel(p)
    a, b = _comparable(c), _comparable(lu)
    diff = {k: (a[k], b.get(k)) for k in a if a[k] != b.get(k)}
    assert diff == {}


def test_aller_retour_word(tmp_path):
    c = _cas_exemple()
    p = tmp_path / "fiche.docx"
    MN.generer_docx(p, c)
    lu = MN.lire_modele(p)
    assert lu.erreurs == []
    for k, _l in storage._CASE_FIELDS:
        assert getattr(lu.case, k) == getattr(c, k) or k == "note_pied", k
    for attr in ("events", "places", "contacts", "ipc", "labs", "actions", "expositions"):
        assert len(getattr(lu.case, attr)) == len(getattr(c, attr)), attr


# ------------------------------------------------------------------------------------------- site web
def test_import_web_remplit_et_signale(tmp_path):
    import io

    from core.storage import Store
    from tests.test_web import _csrf, _login
    from web.server import create_app
    app = create_app(Store(tmp_path / "d" / "mapping_epi.sqlite"))
    app.testing = True
    c = app.test_client()
    tok = _csrf(c.get("/installation").get_data(as_text=True))
    c.post("/installation", data={"csrf": tok, "nom": "Admin", "username": "admin", "password": "Secret123",
                                  "password2": "Secret123"})
    tok = _login(c, "admin", "Secret123")
    # Excel rempli sur le terrain, avec une valeur illisible
    p = tmp_path / "terrain.xlsx"
    storage.export_excel_template(p)
    wb = load_workbook(p)
    for row in wb["Cas"].iter_rows(min_row=1):
        lab = str(row[0].value or "").strip()
        if lab in CAS_TERRAIN:
            row[1].value = CAS_TERRAIN[lab]
        if lab == "Date de l'alerte":
            row[1].value = "la semaine passée"
    wb.save(p)
    r = c.post("/cas/importer", data={"csrf": tok, "fichier": (io.BytesIO(p.read_bytes()), "terrain.xlsx")},
               content_type="multipart/form-data")
    cid = r.headers["Location"].rsplit("/", 1)[1]
    d = c.get(f"/api/cas/{cid}").get_json()["case"]
    assert (d["sexe"], d["age"], d["issue"], d["province"], d["zs"]) == ("F", 35, "Décès", "Nord-Kivu", "Beni")
    assert d["contact_connu"] == "Contact connu" and d["lien_source"] == "Ménage / famille"
    page = c.get(f"/cas/{cid}").get_data(as_text=True)
    assert "Valeurs du fichier non lues" in page and "la semaine passée" in page
    # Word rempli sur le terrain (autre cas) : rien à signaler
    p = tmp_path / "terrain.docx"
    MN.generer_docx(p)
    CAS_TERRAIN["ID du cas"] = "RDC-NKV-BEN-26-0043"
    try:
        _docx_remplir(p)
    finally:
        CAS_TERRAIN["ID du cas"] = "RDC-NKV-BEN-26-0042"
    r = c.post("/cas/importer", data={"csrf": tok, "fichier": (io.BytesIO(p.read_bytes()), "terrain.docx")},
               content_type="multipart/form-data")
    cid = r.headers["Location"].rsplit("/", 1)[1]
    d = c.get(f"/api/cas/{cid}").get_json()["case"]
    assert (d["sexe"], d["age"], d["vaccine"], d["zs"]) == ("F", 35, "Oui", "Beni")
    assert len(d["events"]) == 3 and d["labs"][0]["resultat"] == "Positif"
    assert "Valeurs du fichier non lues" not in c.get(f"/cas/{cid}").get_data(as_text=True)
