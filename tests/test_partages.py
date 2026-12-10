"""Partage d'un mapping, passation (transfert du malade), messagerie."""
import json

from core import partages as PART
from tests.test_liste_fermee import _admin
from tests.test_web import _csrf, _login, app  # noqa: F401  (fixture)


def _compte(c, tok, u, zs, aire, province="Bas-Uele", niveau="aire"):
    c.post("/utilisateurs", data={"csrf": tok, "action": "create", "username": u, "nom": u.upper(), "role": "agent",
                                  "password": "Agent2026xx", "niveau": niveau, "province": province, "zs": zs, "aire": aire})


def _client(app, u):  # noqa: F811
    c = app.test_client()
    return c, _login(c, u, "Agent2026xx")


def _fiche(app, c, tok):  # noqa: F811
    cid = c.post("/cas/nouveau", data={"csrf": tok}).headers["Location"].rsplit("/", 1)[1]
    hdr = {"X-CSRF": tok, "Content-Type": "application/json"}
    case = c.get(f"/api/cas/{cid}").get_json()["case"]
    case.update(code_cas="RDC-BUE-GAN-26-007", province="Bas-Uele", zs="Ganga", aire_sante="Dingila", sexe="F",
                age_jours=6, debut_symptomes="2026-11-20", date_confirmation="2026-11-24", issue="En traitement")
    assert c.put(f"/api/cas/{cid}", data=json.dumps(case), headers=hdr).get_json()["brouillon"] is False
    return cid, case


def test_partage_puis_passation(app):  # noqa: F811
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    _compte(adm, tok, "agent.b", "Ganga", "Ganga")
    _compte(adm, tok, "agent.y", "Bondo", "Baye")                # autre zone de santé : là où le malade est transféré
    a, ta = _client(app, "agent.a")
    b, tb = _client(app, "agent.b")
    y, ty = _client(app, "agent.y")
    cid, case = _fiche(app, a, ta)
    assert b.get(f"/cas/{cid}").status_code == 403                 # pas encore partagée
    assert any(d["u"] == "agent.y" for d in a.get("/api/destinataires").get_json())
    # 1. partage : B peut compléter, A reste responsable, B reçoit un message
    a.post(f"/cas/{cid}/partager", data={"csrf": ta, "mode": "partage", "destinataires": ["agent.b"],
                                          "motif": "Renfort pour compléter le narratif", "message": "Merci"})
    assert PART.non_lus(app.store, "agent.b") == 1
    m = PART.messages(app.store, "agent.b")[0]
    assert m["titre"] == "Un mapping vous a été partagé" and "RDC-BUE-GAN-26-007" in m["texte"]
    assert b.get(f"/messages/{m['id']}").headers["Location"].endswith(f"/cas/{cid}")
    assert PART.non_lus(app.store, "agent.b") == 0
    hdr = {"X-CSRF": tb, "Content-Type": "application/json"}
    case_b = b.get(f"/api/cas/{cid}").get_json()
    assert case_b["readonly"] is False
    case_b["case"]["profession"] = "Ménagère"
    assert b.put(f"/api/cas/{cid}", data=json.dumps(case_b["case"]), headers=hdr).status_code == 200
    assert app.store.owner_of(cid) == "agent.a"
    assert PART.messages(app.store, "agent.a")[0]["titre"] == "Le mapping partagé a été complété"
    assert b.post(f"/cas/{cid}/partager", data={"csrf": tb, "mode": "passation", "destinataires": ["agent.y"]}).status_code == 302
    assert app.store.owner_of(cid) == "agent.a"                    # un simple destinataire ne passe pas la main
    # 2. passation vers la zone qui reçoit le malade : Y devient responsable, A garde la lecture
    a.post(f"/cas/{cid}/partager", data={"csrf": ta, "mode": "passation", "destinataires": ["agent.y"],
                                          "motif": "Transfert du malade vers une autre structure", "etape": "1"})
    assert app.store.owner_of(cid) == "agent.y"
    assert any(e.titre.startswith("Transfert vers") for e in app.store.load(cid).events)
    assert y.get(f"/api/cas/{cid}").get_json()["readonly"] is False
    assert a.get(f"/api/cas/{cid}").get_json()["readonly"] is True
    assert "Vous avez passé cette fiche" in a.get(f"/cas/{cid}").get_data(as_text=True)


def test_retrait_et_refus(app):  # noqa: F811
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    _compte(adm, tok, "agent.b", "Ganga", "Ganga")
    a, ta = _client(app, "agent.a")
    b, _tb = _client(app, "agent.b")
    cid, _ = _fiche(app, a, ta)
    assert a.post(f"/cas/{cid}/partager", data={"csrf": ta, "mode": "partage", "destinataires": ["inconnu"]}).status_code == 302
    assert not PART.du_cas(app.store, cid)
    a.post(f"/cas/{cid}/partager", data={"csrf": ta, "mode": "partage", "destinataires": ["agent.b"]})
    pid = PART.du_cas(app.store, cid)[0]["id"]
    assert b.get(f"/cas/{cid}").status_code == 200
    assert b.post(f"/cas/{cid}/partages/{pid}/retirer", data={"csrf": _tb}).status_code == 403
    a.post(f"/cas/{cid}/partages/{pid}/retirer", data={"csrf": ta})
    assert b.get(f"/cas/{cid}").status_code == 403
    assert "cloche" in a.get("/").get_data(as_text=True)


def test_fiche_partagee_non_supprimable(app):  # noqa: F811
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    _compte(adm, tok, "agent.b", "Ganga", "Ganga")
    a, ta = _client(app, "agent.a")
    b, tb = _client(app, "agent.b")
    cid, _ = _fiche(app, a, ta)
    a.post(f"/cas/{cid}/partager", data={"csrf": ta, "mode": "passation", "destinataires": ["agent.b"]})
    assert b.post(f"/cas/{cid}/supprimer", data={"csrf": tb}).status_code == 403
    assert app.store.load(cid) is not None
