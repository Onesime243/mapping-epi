"""Province / zone de santé / aire de santé : listes fermées (pyramide sanitaire), ajout d'aire par le super-admin."""
import json

from tests.test_web import _csrf, _login, app  # noqa: F401  (fixture)


def _admin(app):  # noqa: F811
    c = app.test_client()
    tok = _csrf(c.get("/installation").get_data(as_text=True))
    c.post("/installation", data={"csrf": tok, "nom": "Admin", "username": "admin", "password": "Secret123", "password2": "Secret123"})
    return c, _login(c, "admin", "Secret123")


def test_fiche_refuse_aire_tapee(app):  # noqa: F811
    c, tok = _admin(app)
    cid = c.post("/cas/demo", data={"csrf": tok}).headers["Location"].rsplit("/", 1)[1]
    hdr = {"X-CSRF": tok, "Content-Type": "application/json"}
    case = c.get(f"/api/cas/{cid}").get_json()["case"]
    # lieu fictif déjà dans la fiche : la fiche reste modifiable
    case["profession"] = "Commerçante"
    assert c.put(f"/api/cas/{cid}", data=json.dumps(case), headers=hdr).status_code == 200
    # nom tapé à la main : refusé
    case.update(province="Bas-Uele", zs="Ganga", aire_sante="Dingilla mal saisie")
    r = c.put(f"/api/cas/{cid}", data=json.dumps(case), headers=hdr)
    assert r.status_code == 400 and "dans la liste" in r.get_json()["error"]
    # nom de la liste, même casse différente : accepté et harmonisé
    case["aire_sante"] = "dingila"
    assert c.put(f"/api/cas/{cid}?echo=1", data=json.dumps(case), headers=hdr).get_json()["case"]["aire_sante"] == "Dingila"


def test_comptes_et_ajout_aire(app):  # noqa: F811
    c, tok = _admin(app)
    base = {"csrf": tok, "action": "create", "username": "agent.x", "nom": "X", "role": "agent", "password": "Agent2026x",
            "niveau": "aire", "province": "Bas-Uele", "zs": "Ganga"}
    html = c.post("/utilisateurs", data=dict(base, aire="Aire inventée")).get_data(as_text=True)
    assert "dans la liste" in html and app.users.get("agent.x") is None
    c.post("/donnees/pyramide", data={"csrf": tok, "province": "Bas-Uele", "zs": "Ganga", "aire": "Aire inventée"})
    assert "Aire inventée" in c.get("/donnees/pyramide").get_data(as_text=True)
    c.post("/utilisateurs", data=dict(base, aire="Aire inventée"))
    assert app.users.get("agent.x").aire == "Aire inventée"


def test_page_pyramide_reservee_super(app):  # noqa: F811
    c, tok = _admin(app)
    c.post("/utilisateurs", data={"csrf": tok, "action": "create", "username": "agent.y", "nom": "Y", "role": "agent",
                                  "password": "Agent2026x", "niveau": "national"})
    c2 = app.test_client()
    _login(c2, "agent.y", "Agent2026x")
    assert c2.get("/donnees/pyramide").status_code == 403
