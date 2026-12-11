"""Téléchargement groupé : sélection par périmètre, structure du ZIP, index, nettoyage après 24 h."""
import io
import json
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

from core import export_groupe as EG
from core import partages as PART
from core.models import Case
from tests.test_liste_fermee import _admin
from tests.test_partages import _client, _compte
from tests.test_web import app  # noqa: F401  (fixture)


def _faux_rendu(items, prog: Path):
    """Remplace le moteur d'images : un petit fichier par image, et la progression comme le vrai."""
    for it in items:
        Path(it["out"]).write_bytes(b"\x89PNG\r\n\x1a\nfaux")
        with prog.open("a", encoding="utf-8") as f:
            f.write(f"ok {it['out']}\n")
    return True, ""


def _cas(code, prov, zs, aire, statut="Confirmé", j0=date(2026, 11, 20)):
    return Case(code_cas=code, province=prov, zs=zs, aire_sante=aire, statut=statut, debut_symptomes=j0)


def test_filtrer_et_planifier(tmp_path):
    cas = [_cas("RDC-BUE-GAN-26-001", "Bas-Uele", "Ganga", "Dingila"),
           _cas("RDC-BUE-GAN-26-002", "Bas-Uele", "Ganga", "Ganga", "Probable", date(2026, 12, 1)),
           _cas("RDC-BUE-BON-26-001", "Bas-Uele", "Bondo", "Baye"),
           _cas("", "Ituri", "Bunia", "Lumumba")]
    assert len(EG.filtrer(cas, zs="ganga")) == 2
    assert [c.code_cas for c in EG.filtrer(cas, statut="Probable")] == ["RDC-BUE-GAN-26-002"]
    assert len(EG.filtrer(cas, du=date(2026, 11, 25))) == 1
    plan = EG.planifier(cas, ["mapping", "network", "chains", "narratif"], tmp_path)
    outs = [Path(i["out"]).relative_to(tmp_path).as_posix() for i in plan["images"]]
    assert "01_Mappings/Bas-Uele/Ganga/RDC-BUE-GAN-26-001_mapping.png" in outs
    assert "02_Reseaux_de_contacts/Bas-Uele/Bondo/RDC-BUE-BON-26-001_reseau.png" in outs
    assert "03_Chaines_de_transmission/Bas-Uele_Ganga_chaines.png" in outs
    assert "03_Chaines_de_transmission/00_Ensemble_chaines.png" in outs          # plusieurs zones
    assert any(o.startswith("01_Mappings/Ituri/Bunia/fiche_") for o in outs)    # fiche sans ID
    chaine_ganga = next(i for i in plan["images"] if i["out"].endswith("Bas-Uele_Ganga_chaines.png"))
    assert len(chaine_ganga["others"]) == 2 and chaine_ganga["focus"] is False
    assert len(plan["narratifs"]) == 4


def test_meme_id_pas_d_ecrasement(tmp_path):
    cas = [_cas("RDC-X-26-001", "P", "Z", "A"), _cas("RDC-X-26-001", "P", "Z", "A")]
    outs = {i["out"] for i in EG.planifier(cas, ["mapping"], tmp_path)["images"]}
    assert len(outs) == 2


def test_executer_zip_index_et_message(app, tmp_path):  # noqa: F811
    cas = [_cas("RDC-BUE-GAN-26-001", "Bas-Uele", "Ganga", "Dingila"), _cas("RDC-BUE-BON-26-001", "Bas-Uele", "Bondo", "Baye")]
    jid = EG.creer(app.store, "x", cas, ["mapping", "chains", "narratif"], "E-Mapping_Test", {})
    vus = []
    EG.executer(app.store, tmp_path, jid, cas, ["mapping", "chains", "narratif"], "Test", "fr", _faux_rendu, vus.append)
    e = EG.avancement(app.store, tmp_path, jid)
    assert e["etat"] == "pret" and e["pct"] == 100 and vus and vus[0]["etat"] == "pret"
    with zipfile.ZipFile(EG.fichier_zip(tmp_path, jid)) as z:
        noms = z.namelist()
        assert "E-Mapping_Test/Index.xlsx" in noms and "E-Mapping_Test/LISEZMOI.txt" in noms
        assert "E-Mapping_Test/04_Narratifs/Bas-Uele/Ganga/RDC-BUE-GAN-26-001_narratif.docx" in noms
        assert sum(n.startswith("E-Mapping_Test/03_Chaines") for n in noms) == 3
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(z.read("E-Mapping_Test/Index.xlsx"))).active
        assert ws.max_row == 3 and ws["A2"].value == "RDC-BUE-BON-26-001"


def test_echec_total_et_purge(app, tmp_path):  # noqa: F811
    cas = [_cas("RDC-1", "P", "Z", "A")]
    jid = EG.creer(app.store, "x", cas, ["mapping"], "E", {})
    EG.executer(app.store, tmp_path, jid, cas, ["mapping"], "T", "fr", lambda items, prog: (False, "pas de moteur"))
    assert EG.un(app.store, jid)["etat"] == "echec"
    jid2 = EG.creer(app.store, "x", cas, ["narratif"], "E2", {})
    EG.executer(app.store, tmp_path, jid2, cas, ["narratif"], "T", "fr", _faux_rendu)
    assert EG.fichier_zip(tmp_path, jid2).exists()
    vieux = (datetime.now() - timedelta(hours=25)).isoformat(timespec="seconds")
    app.store.db.execute("UPDATE exports_groupes SET cree_le=? WHERE id=?", (vieux, jid2))
    app.store.db.commit()
    assert EG.purger(app.store, tmp_path) >= 1
    assert not EG.fichier_zip(tmp_path, jid2).exists() and EG.un(app.store, jid2)["etat"] == "expire"


def test_reprise_apres_redemarrage(app):  # noqa: F811
    jid = EG.creer(app.store, "x", [], ["mapping"], "E", {})
    EG.reprendre_au_demarrage(app.store)
    assert EG.un(app.store, jid)["etat"] == "interrompu"


def _fiche(c, tok, code, zs, aire):
    cid = c.post("/cas/nouveau", data={"csrf": tok}).headers["Location"].rsplit("/", 1)[1]
    hdr = {"X-CSRF": tok, "Content-Type": "application/json"}
    case = c.get(f"/api/cas/{cid}").get_json()["case"]
    case.update(code_cas=code, province="Bas-Uele", zs=zs, aire_sante=aire, sexe="F", age=30,
                debut_symptomes="2026-11-20", date_confirmation="2026-11-24", issue="En traitement")
    c.put(f"/api/cas/{cid}", data=json.dumps(case), headers=hdr)
    return cid


def _attendre(app, jid):
    for _ in range(100):
        if EG.un(app.store, jid)["etat"] != "en_cours":
            return
        time.sleep(0.05)


def test_perimetre_par_compte(app, monkeypatch):  # noqa: F811
    from web import render_client
    monkeypatch.setattr(render_client, "render_lot", _faux_rendu)
    adm, tok = _admin(app)
    _compte(adm, tok, "agent.a", "Ganga", "Dingila")
    _compte(adm, tok, "agent.y", "Bondo", "Baye")
    a, ta = _client(app, "agent.a")
    y, ty = _client(app, "agent.y")
    _fiche(a, ta, "RDC-BUE-GAN-26-001", "Ganga", "Dingila")
    _fiche(y, ty, "RDC-BUE-BON-26-001", "Bondo", "Baye")
    page = a.get("/telechargement-groupe").get_data(as_text=True)
    assert "1 fiche(s) visibles" in page
    assert 'value="chains"' not in page and 'value="mapping"' in page and 'value="narratif"' in page
    # l'agent ne reçoit que sa fiche, et pas les chaînes même s'il les demande
    r = a.post("/telechargement-groupe", data={"csrf": ta, "contenu": ["mapping", "chains", "narratif"]})
    assert r.status_code == 302
    jid = EG.liste(app.store, "agent.a")[0]["id"]
    _attendre(app, jid)
    z = a.get(f"/telechargement-groupe/{jid}/telecharger")
    assert z.status_code == 200
    noms = zipfile.ZipFile(io.BytesIO(z.data)).namelist()
    assert any("RDC-BUE-GAN-26-001_mapping.png" in n for n in noms)
    assert not any("BON" in n for n in noms) and not any("Chaines" in n for n in noms)
    assert PART.messages(app.store, "agent.a")[0]["type"] == "export"
    # un autre compte ne peut ni suivre ni télécharger cet export
    assert y.get(f"/telechargement-groupe/{jid}/telecharger").status_code == 404
    assert y.get(f"/telechargement-groupe/{jid}/etat").status_code == 404
    # le super-administrateur reçoit toutes les fiches, chaînes comprises
    assert "2 fiche(s) visibles" in adm.get("/telechargement-groupe").get_data(as_text=True)
    adm.post("/telechargement-groupe", data={"csrf": tok, "contenu": ["mapping", "chains"]})
    jid2 = EG.liste(app.store, "admin")[0]["id"] if EG.liste(app.store, "admin") else None
    assert jid2
    _attendre(app, jid2)
    noms = zipfile.ZipFile(io.BytesIO(adm.get(f"/telechargement-groupe/{jid2}/telecharger").data)).namelist()
    assert any("GAN-26-001_mapping" in n for n in noms) and any("BON-26-001_mapping" in n for n in noms)
    assert any("00_Ensemble_chaines.png" in n for n in noms)
