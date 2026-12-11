"""Un ID (N° EPID) = un seul mapping : contrôle en direct, à l'enregistrement et à l'import."""
import io
import json

from core import id_unique as IDU
from tests.test_liste_fermee import _admin
from tests.test_partages import _client, _compte
from tests.test_web import app  # noqa: F401  (fixture)


def _nouvelle(c, tok):
    return c.post("/cas/nouveau", data={"csrf": tok}).headers["Location"].rsplit("/", 1)[1]


def _put(c, tok, cid, **champs):
    hdr = {"X-CSRF": tok, "Content-Type": "application/json"}
    case = c.get(f"/api/cas/{cid}").get_json()["case"]
    case.update(champs)
    return c.put(f"/api/cas/{cid}", data=json.dumps(case), headers=hdr)


COMPLET = dict(province="Bas-Uele", zs="Ganga", aire_sante="Dingila", sexe="F", age=30,
               debut_symptomes="2026-11-20", date_confirmation="2026-11-24", issue="En traitement")


def test_meme_id_refuse_dans_le_perimetre(app):  # noqa: F811
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    _compte(adm, tok, "agent.b", "Ganga", "Ganga")
    a, ta = _client(app, "agent.a")
    cid1 = _nouvelle(a, ta)
    assert _put(a, ta, cid1, code_cas="RDC-BUE-GAN-26-001", **COMPLET).status_code == 200
    # même agent, deuxième fiche, même ID écrit autrement : refusé, rien n'est enregistré
    cid2 = _nouvelle(a, ta)
    r = _put(a, ta, cid2, code_cas="rdc bue gan 26 001", **COMPLET)
    assert r.status_code == 409
    d = r.get_json()["doublon"]
    assert "existe déjà" in d["message"] and d["url"].endswith(f"/cas/{cid1}")
    assert app.store.load(cid2) is None
    got = app.store.load_brouillon(cid2)
    assert not got or got[0].code_cas != "rdc bue gan 26 001"
    # contrôle en direct
    j = a.get(f"/api/id-existe?code=RDC-BUE-GAN-26-001&cid={cid2}").get_json()
    assert j["existe"] and j["bloque"] and j["url"]
    assert a.get(f"/api/id-existe?code=RDC-BUE-GAN-26-001&cid={cid1}").get_json()["existe"] is False   # sa propre fiche
    # un autre ID passe
    assert _put(a, ta, cid2, code_cas="RDC-BUE-GAN-26-002", **COMPLET).status_code == 200


def test_brouillon_d_un_autre_compte_hors_perimetre(app):  # noqa: F811
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    _compte(adm, tok, "agent.y", "Bondo", "Baye")
    a, ta = _client(app, "agent.a")
    y, ty = _client(app, "agent.y")
    cid1 = _nouvelle(a, ta)
    assert _put(a, ta, cid1, code_cas="RDC-BUE-GAN-26-009").get_json()["brouillon"] is True     # brouillon
    cid2 = _nouvelle(y, ty)
    r = _put(y, ty, cid2, code_cas="RDC-BUE-GAN-26-009", province="Bas-Uele", zs="Bondo", aire_sante="Baye")
    assert r.status_code == 409
    d = r.get_json()["doublon"]
    assert d["brouillon"] and "en cours de saisie" in d["message"] and d["url"] is None    # hors périmètre : pas de lien


def test_ancien_doublon_reste_modifiable(app):  # noqa: F811
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    a, ta = _client(app, "agent.a")
    cid1 = _nouvelle(a, ta)
    _put(a, ta, cid1, code_cas="RDC-BUE-GAN-26-003", **COMPLET)
    # doublon créé avant le contrôle (ex. paquet de fiches) : enregistré directement
    vieux = app.store.load(cid1).model_copy(update={"id": "ancien1"})
    app.store.save(vieux, owner="agent.a")
    assert _put(a, ta, "ancien1", profession="Ménagère").status_code == 200       # pas bloqué
    j = a.get("/api/id-existe?code=RDC-BUE-GAN-26-003&cid=ancien1").get_json()
    assert j["existe"] and j["bloque"] is False


def test_fiches_fictives_ignorees(app):  # noqa: F811
    assert IDU.existants(app.store, "FICTIF-TUM-26-003") == []
    assert IDU.existants(app.store, "") == []


def test_import_refuse(app):  # noqa: F811
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    a, ta = _client(app, "agent.a")
    cid1 = _nouvelle(a, ta)
    _put(a, ta, cid1, code_cas="RDC-BUE-GAN-26-004", **COMPLET)
    fiche = app.store.load(cid1).model_dump_json().encode("utf-8")
    n = len(app.store.rows_full(None))
    r = a.post("/cas/importer", data={"csrf": ta, "fichier": (io.BytesIO(fiche), "fiche.json")},
               content_type="multipart/form-data")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/cas/{cid1}")
    assert len(app.store.rows_full(None)) == n
