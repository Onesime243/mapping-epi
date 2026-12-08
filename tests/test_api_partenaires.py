"""API partenaires : création par le super-admin seulement, feuilles et variables contrôlées, clé, journal."""
import re
from datetime import date, timedelta

from core import api_partenaires as API
from core import storage
from tests.test_liste_fermee import _admin
from tests.test_web import _csrf, _login, app  # noqa: F401  (fixture)

EXP = (date.today() + timedelta(days=30)).isoformat()


def _cas_complet(app):  # noqa: F811
    c = storage.load_json("sample_data/cas_exemple_fictif.json")
    c.code_cas, c.entrainement = "RDC-BUE-GAN-26-001", False
    c.province, c.zs, c.aire_sante = "Bas-Uele", "Ganga", "Dingila"
    app.store.save(c, owner="admin")
    return c


def _creer(c, tok, **extra):
    data = {"csrf": tok, "nom": "Tableau OMS", "contact": "OMS", "province": "", "expire_le": EXP,
            "f__modelisation": "1", "v__modelisation": ["zone_sante", "sexe", "age_ans"],
            "v__liste-des-cas": ["N° EPID"]}                       # feuille non cochée : ignorée
    data.update(extra)
    html = c.post("/donnees/api/nouveau", data=data).get_data(as_text=True)
    m = re.search(r"mapi_[A-Za-z0-9_\-]+", html)
    return m.group(0) if m else None


def test_seul_le_super_admin(app):  # noqa: F811
    c, tok = _admin(app)
    c.post("/utilisateurs", data={"csrf": tok, "action": "create", "username": "adm.p", "nom": "P", "role": "admin",
                                  "password": "Admin2026xx", "niveau": "national"})
    c2 = app.test_client()
    _login(c2, "adm.p", "Admin2026xx")
    assert c2.get("/donnees/api").status_code == 403
    assert c2.get("/donnees/api/nouveau").status_code == 403
    assert c.get("/donnees/api").status_code == 200


def test_feuilles_et_variables_controlees(app):  # noqa: F811
    c, tok = _admin(app)
    _cas_complet(app)
    cle = _creer(c, tok)
    assert cle and API.liste(app.store)[0]["droits"] == {"modelisation": ["zone_sante", "sexe", "age_ans"]}
    api = app.test_client()
    h = {"Authorization": f"Bearer {cle}"}
    assert api.get("/api/v1/feuilles").status_code == 401                       # sans clé
    assert api.get("/api/v1/feuilles", headers={"Authorization": "Bearer mapi_faux"}).status_code == 401
    j = api.get("/api/v1/feuilles", headers=h).get_json()
    assert [f["id"] for f in j["feuilles"]] == ["modelisation"]
    j = api.get("/api/v1/feuilles/modelisation", headers=h).get_json()
    assert j["variables"] == ["zone_sante", "sexe", "age_ans"] and j["n"] == 1
    assert j["lignes"][0] == {"zone_sante": "Ganga", "sexe": "F", "age_ans": 41}
    assert api.get("/api/v1/feuilles/liste-des-cas", headers=h).status_code == 403      # non partagée
    assert api.get("/api/v1/feuilles/inconnue", headers=h).status_code == 404
    csv = api.get("/api/v1/feuilles/modelisation?format=csv", headers=h).get_data(as_text=True)
    assert csv.lstrip("﻿").splitlines()[0] == "zone_sante,sexe,age_ans"
    assert api.post("/api/v1/feuilles/modelisation", headers=h).status_code in (400, 405)   # lecture seule
    statuts = [x["statut"] for x in API.journal(app.store)]
    assert 200 in statuts and 403 in statuts and 401 in statuts


def test_province_suspension_revocation_expiration(app):  # noqa: F811
    c, tok = _admin(app)
    _cas_complet(app)
    cle = _creer(c, tok, province="Ituri")
    api, h = app.test_client(), {"Authorization": f"Bearer {cle}"}
    assert api.get("/api/v1/feuilles/modelisation", headers=h).get_json()["n"] == 0    # hors périmètre
    aid = API.liste(app.store)[0]["id"]
    c.post(f"/donnees/api/{aid}/etat", data={"csrf": tok, "etat": "suspendu"})
    assert api.get("/api/v1/feuilles", headers=h).status_code == 403
    c.post(f"/donnees/api/{aid}/etat", data={"csrf": tok, "etat": "actif"})
    assert api.get("/api/v1/feuilles", headers=h).status_code == 200
    app.store.db.execute("UPDATE api_acces SET expire_le=? WHERE id=?", ((date.today() - timedelta(days=1)).isoformat(), aid))
    app.store.db.commit()
    assert api.get("/api/v1/feuilles", headers=h).status_code == 403
    c.post(f"/donnees/api/{aid}/etat", data={"csrf": tok, "etat": "revoque"})
    assert API.un(app.store, aid)["etat"] == "revoque"
    c.post(f"/donnees/api/{aid}/etat", data={"csrf": tok, "etat": "actif"})              # définitif
    assert API.un(app.store, aid)["etat"] == "revoque"


def test_modification_limite_et_refus(app, monkeypatch):  # noqa: F811
    c, tok = _admin(app)
    assert _creer(c, tok, f__modelisation="", expire_le=EXP) is None                     # rien de coché
    assert _creer(c, tok, expire_le="2020-01-01") is None                               # expiration passée
    cle = _creer(c, tok)
    aid = API.liste(app.store)[0]["id"]
    c.post(f"/donnees/api/{aid}", data={"csrf": tok, "province": "", "expire_le": EXP, "f__variables": "1",
                                        "v__variables": ["Variable", "Inventée"]})
    assert API.un(app.store, aid)["droits"] == {"variables": ["Variable"]}               # la clé ne change pas
    api, h = app.test_client(), {"Authorization": f"Bearer {cle}"}
    assert api.get("/api/v1/feuilles/variables", headers=h).status_code == 200
    monkeypatch.setattr(API, "LIMITE_HEURE", 2)
    api.get("/api/v1/feuilles", headers=h)
    assert api.get("/api/v1/feuilles", headers=h).status_code == 429
