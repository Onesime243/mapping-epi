"""Âge en ans + mois (bébés de moins d'un an), cas probable sans date de confirmation."""
import json
from datetime import date

from core import obligatoires as OBL
from core.models import Case
from tests.test_liste_fermee import _admin
from tests.test_web import app  # noqa: F401  (fixture)


def test_age_ans_et_mois():
    assert (Case(age=18, age_unite="mois").age, Case(age=18, age_unite="mois").age_mois) == (1, 6)   # ancienne fiche
    bebe = Case(age_mois=8)
    assert (bebe.age, bebe.age_texte(), bebe.age_annees()) == (0, "8 mois", 0.67)
    assert Case(age=1, age_mois=6).age_texte() == "1 an 6 mois"
    assert Case(age=25).age_texte() == "25 ans" and Case().age_texte() == "?"
    assert Case(age=2, age_mois=14).age_texte() == "3 ans 2 mois"


def test_probable_sans_confirmation():
    base = dict(code_cas="P-1", province="Bas-Uele", zs="Ganga", aire_sante="Dingila", sexe="F", age=0, age_mois=8,
                debut_symptomes=date(2026, 11, 20), issue="Décès")
    assert OBL.manquants(Case(statut="Probable", **base)) == []
    assert "Date de confirmation" in OBL.manquants(Case(statut="Confirmé", **base))


def test_api_enregistre_cas_probable(app):  # noqa: F811
    c, tok = _admin(app)
    cid = c.post("/cas/demo", data={"csrf": tok}).headers["Location"].rsplit("/", 1)[1]
    hdr = {"X-CSRF": tok, "Content-Type": "application/json"}
    case = c.get(f"/api/cas/{cid}").get_json()["case"]
    case.update(province="Bas-Uele", zs="Ganga", aire_sante="Dingila", statut="Probable", date_confirmation=None,
                age=None, age_mois=8)
    j = c.put(f"/api/cas/{cid}?echo=1", data=json.dumps(case), headers=hdr).get_json()
    assert j["brouillon"] is False and (j["case"]["age"], j["case"]["age_mois"]) == (0, 8)
