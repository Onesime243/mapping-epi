"""Type de lien avec le cas source et section Expositions (21 jours avant les symptômes) : modèle, contrôles,
import / export Excel, indicateurs, formulaire web (non bloquant)."""
import re
from datetime import date

import pytest

from core import indicateurs as IND, pyramide, rules
from core import storage
from core.models import Case
from core.storage import Store
from core.users import Users

PWD = "Secret2026"


@pytest.fixture(autouse=True)
def donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPPING_EPI_DONNEES", str(tmp_path / "d"))
    pyramide._SINGLETON = None
    yield


def _cas(**kw):
    base = dict(code_cas="RDC-NKV-BEN-26-0009", province="Nord-Kivu", zs="Beni", aire_sante="Bundji", sexe="F", age=30,
                debut_symptomes=date(2026, 12, 10), date_confirmation=date(2026, 12, 15), issue="Vivant")
    base.update(kw)
    return Case(**base)


def test_liste_fixe_reponses_normalisees_et_sans_coordonnees():
    c = Case.model_validate({"expositions": [{"cle": "funerailles", "reponse": "OUI", "precision": "tel 0812345678 ok"},
                                             {"cle": "inconnue", "reponse": "Oui"}]})
    assert [x.cle for x in c.expositions] == ["malade", "structure", "soins", "funerailles", "deplacement", "tradi",
                                             "animaux", "professionnel"]
    f = c.expositions[3]
    assert f.reponse == "Oui" and "0812345678" not in f.precision and f.question == "Funérailles ou toilette mortuaire"
    assert len(Case().expositions) == 8 and all(not x.reponse for x in Case().expositions)


def test_controles_et_completude_non_bloquants():
    c = _cas(contact_connu="Contact connu", id_cas_source="RDC-NKV-BEN-26-0001", date_contact_source=date(2026, 12, 1))
    msgs = [i.message for i in rules.check_consistency(c)]
    assert any("type de lien" in m for m in msgs) and any("8 question(s) sans réponse" in m for m in msgs)
    score, manque = rules.completeness(c)
    assert "Type de lien avec le cas source" in manque and any(m.startswith("Expositions") for m in manque)
    c.lien_source = "Ménage / famille"
    for x in c.expositions:
        x.reponse = "Non"
    c.expositions[3].reponse, c.expositions[3].date_debut = "Oui", date(2026, 12, 20)     # après le J0
    msgs = [i.message for i in rules.check_consistency(c)]
    assert not any("sans réponse" in m or "type de lien" in m for m in msgs)
    assert any("postérieure au début des symptômes" in m for m in msgs)
    assert rules.completeness(c)[0] > score
    from core import obligatoires as OBL
    assert not OBL.manquants(_cas())                    # la section vide ne bloque pas l'enregistrement


def test_excel_aller_retour_et_ancien_fichier(tmp_path):
    c = _cas(contact_connu="Contact connu", lien_source="Funérailles / toilette mortuaire")
    c.expositions[3].reponse, c.expositions[3].lieu, c.expositions[3].contact_corps = "Oui", "Mabolio", True
    c.expositions[0].reponse = "Inconnu"
    p = tmp_path / "f.xlsx"
    storage.export_excel(c, p)
    c2 = storage.import_excel(p)
    assert c2.lien_source == "Funérailles / toilette mortuaire"
    assert [(x.cle, x.reponse) for x in c2.expositions if x.reponse] == [("malade", "Inconnu"), ("funerailles", "Oui")]
    assert c2.expositions[3].lieu == "Mabolio" and c2.expositions[3].contact_corps
    # ancien classeur sans feuille Expositions : les réponses de la fiche restent
    from openpyxl import load_workbook
    wb = load_workbook(p)
    del wb["Expositions"]
    wb.save(p)
    c3 = storage.import_excel(p, base=c)
    assert c3.expositions[3].reponse == "Oui"


def test_indicateur_contextes_de_transmission():
    a = _cas(code_cas="A-1", contact_connu="Contact connu", lien_source="Nosocomial (structure de santé)")
    b = _cas(code_cas="A-2", contact_connu="Contact connu suivi")
    c = _cas(code_cas="A-3", contact_connu="Non contact")
    for x in c.expositions:
        x.reponse = "Non"
    c.expositions[1].reponse = "Oui"
    bi = IND.expositions([a, b, c])
    assert bi.n == 3 and bi.completes == 1 and bi.avec_source == 2
    assert dict(bi.liens) == {"Nosocomial (structure de santé)": 1, "À préciser": 1}
    q = dict(bi.questions)
    assert q["Hospitalisation ou consultation dans une structure de santé"]["Oui"] == 1
    assert q["Contact avec une personne malade (hors cas source)"][""] == 2


def test_formulaire_web_et_page_analyse(tmp_path):
    from web.server import create_app
    st = Store(tmp_path / "d" / "db.sqlite")
    Users(st).create("adminone", PWD, "Principal", "admin")
    c = _cas()
    st.save(c, owner="adminone")
    app = create_app(st)
    app.testing = True
    cl = app.test_client()
    tok = re.search(r'name="csrf" value="([^"]+)"', cl.get("/connexion").get_data(as_text=True)).group(1)
    cl.post("/connexion", data={"csrf": tok, "username": "adminone", "password": PWD})
    tok = re.search(r'name="csrf" value="([^"]+)"', cl.get("/cas").get_data(as_text=True)).group(1)
    sch = cl.get("/api/schema").get_json()
    assert len(sch["choices"]["expositions"]) == 8 and "Ménage / famille" in sch["choices"]["lien_source"]
    assert 'data-p="expositions"' in cl.get(f"/cas/{c.id}").get_data(as_text=True)
    d = cl.get(f"/api/cas/{c.id}").get_json()["case"]
    d["contact_connu"], d["id_cas_source"], d["lien_source"] = "Contact connu", "RDC-NKV-BEN-26-0001", "Ménage / famille"
    d["expositions"][4].update(reponse="Oui", lieu="Butembo", date_debut="2026-12-01")
    r = cl.put(f"/api/cas/{c.id}", json=d, headers={"X-CSRF": tok})
    assert r.status_code == 200 and not r.get_json().get("brouillon")
    assert st.load(c.id).expositions[4].lieu == "Butembo"
    html = cl.get("/analyse/zones").get_data(as_text=True)
    assert "Contextes de transmission et expositions" in html and "Ménage / famille" in html
    mp = cl.get(f"/cas/{c.id}/apercu/mapping").get_data(as_text=True)
    assert "MÉNAGE / FAMILLE" in mp and "EXPOSITIONS : DÉPLACEMENT" in mp
