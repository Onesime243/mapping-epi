"""Pré-remplissage d'un nouveau mapping à partir de l'ID : identité reprise de la liste linéaire DHIS2.
Aucun appel réseau ; données fictives."""
import csv

import pytest

from core import dhis2, dhis2_identite as DI, langue, pyramide
from core.users import Users
from tests.test_web import _csrf, _login, app  # noqa: F401  (fixture)

H = "République Démocratique du Congo / it Ituri Province / it {zs} Zone de Santé / it {aire} Aire de Santé / CS X"

ENTETES = ["Organisation unit name hierarchy", "Date de rapportage ", "MVE-N-Numéro d’identification de l’alerte",
           "MVE - Nom, post nom et prénom du cas ", "MVE-N-Sexe", "MVE - Age(ans)", "MVE - Age (Mois)",
           "MVE - Adresse complète (Village/Rue n°/Quartier/AS/ZS)", "MVE - N° Téléphone ", "MVE-N-Age < 1 an ?",
           "S1 -  Personnel santé - position", "MVE - DDS (Date de début des symptômes)",
           "MVE-N-Date & Heure d'investigation", "MVE-N-Nom de l’équipe / Investigateur ",
           "MPOX-N-Date et heure de notification de l'alerte", "S1 -  Statut vaccinal du malade: vacciné contre MVE",
           "MVE - LAB - Date d'analyse", "MVE - Classification finale du cas ",
           "MVE - S1 -  Lieu de Résidence Permanente : Aire de Santé",
           "MVE - S1 -  Lieu de Résidence Permanente : Village/Quartier", "107 - MVE - S4 - MA-1 - Nom du malade potentiel",
           "MVE - PEC - Date d’admission", "MVE - PEC - Date de sortie",
           "106 - MVE - S4 - 1. Il y a-t-il eu contacts avec un malade Ebola, connu/suspect, ou simplement avec une personne malade?",
           "127b - MVE - S4 - MA-1 - Cas Ebola ?", "127c - MVE - S4 - MA-1 - Si Cas Ebola, Numéro d'identification"]


def _ligne(epid, zs="Rwampara", aire="Hoho", kw=None):
    d = dict.fromkeys(ENTETES, "")
    d.update({ENTETES[0]: H.format(zs=zs, aire=aire), ENTETES[2]: epid, ENTETES[3]: "NOM SECRET",
              ENTETES[7]: "AVENUE SECRETE 12", ENTETES[8]: "0999111222", ENTETES[20]: "MALADE SECRET"})
    d.update({ENTETES[i]: v for i, v in (kw or {}).items()})
    return [d[h] for h in ENTETES]


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPPING_EPI_DONNEES", str(tmp_path / "donnees"))
    pyramide._SINGLETON = None
    dhis2._CACHE.clear()
    DI.lieu_hierarchie.cache_clear()
    langue.definir("fr")
    yield
    dhis2._CACHE.clear()


def _fichier(tmp_path, lignes):
    f = tmp_path / "LINELIST_19122026.csv"
    with f.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(ENTETES)
        w.writerows(lignes)
    return f


def test_colonnes_nominatives_jamais_lues():
    lues = {h: DI.cle_colonne(h) for h in ENTETES}
    for h in (ENTETES[3], ENTETES[7], ENTETES[8], ENTETES[20]):
        assert lues[h] is None                                   # nom, adresse, téléphone, malade potentiel
    assert lues[ENTETES[2]] == "epid" and lues[ENTETES[21]] == "date_admission"     # apostrophes typographiques
    assert set(DI.COLONNES) <= set(lues.values())
    assert DI.cle_colonne("107 - MVE - S4 - MA-1 - Nom du malade potentiel") is None
    # S4 : contact avec un malade non-Ebola → exposition ; malade Ebola confirmé → ID du cas source (jamais le nom)
    assert DI.convertir({"expo_malade": "O", "ma1_ebola": "N"}) == {"expo_malade": "Oui"}
    assert DI.convertir({"expo_malade": "O", "ma1_ebola": "C", "ma1_id": "rdc-nkv-ben-26-0001"}) == \
        {"id_cas_source": "RDC-NKV-BEN-26-0001"}
    uids = " ".join(DI.dimensions())
    for uid in ("GK0zoBqrpAx", "Bti2G8YA1tX", "KqP9ZJ3wvrs", "J1l3uRoAzwB"):
        assert uid not in uids


def test_conversion():
    r = {"hierarchie": H.format(zs="Rwampara", aire="Hoho"), "sexe": "Feminin", "age_ans": "34", "age_mois": "",
         "dds": "2026-05-03 00:00:00.0", "date_notification": "2026-05-04 06:00:00.0", "classif": "CC",
         "date_analyse": "2026-05-14 00:00:00.0", "vaccin": "N", "village": "Kasanga", "personnel_sante": "Infirmier",
         "date_investigation": "2031-01-01 00:00:00.0", "date_admission": "2026-05-15 00:00:00.0"}
    f = DI.convertir(r)
    assert f == {"sexe": "F", "age": 34, "province": "Ituri", "zs": "Rwampara", "aire_sante": "Hoho", "village": "Kasanga",
                 "debut_symptomes": "2026-05-03", "date_notification": "2026-05-04", "date_admission_cte": "2026-05-15",
                 "statut": "Confirmé", "date_confirmation": "2026-05-14", "vaccine": "Non", "agent_sante": "Oui",
                 "agent_sante_structure": "Infirmier"}             # date d'investigation dans le futur : ignorée
    bebe = DI.convertir({"sexe": "M", "moins_1an": "1", "age_mois": "8", "classif": "CP", "date_analyse": "2026-05-14"})
    assert bebe == {"sexe": "M", "age": 0, "age_mois": 8, "statut": "Probable"}   # date de confirmation : CC seulement
    # AS de résidence reconnue dans la ZS : préférée à l'AS de la structure de notification
    p, z, _a = DI.lieu_hierarchie(H.format(zs="Rwampara", aire="Hoho"))
    pyr = pyramide.get()
    autre = next(a for a in pyr.aires(p, z) if a != "Hoho")
    assert DI.convertir({"hierarchie": H.format(zs="Rwampara", aire="Hoho"), "as_residence": autre.upper()})["aire_sante"] == autre
    assert DI.convertir({"hierarchie": H.format(zs="Rwampara", aire="Hoho"), "as_residence": "Inconnue xyz"})["aire_sante"] == "Hoho"
    assert DI.convertir({"hierarchie": "RDC / it Nulle part Province / it X Zone de Santé"}) == {}


def test_import_fichier_fiche_et_confidentialite(tmp_path):
    f = _fichier(tmp_path, [_ligne("RDC-ITU-RWA-26-001058-MVE", kw={4: "Masculin", 5: "12", 17: "NC"}),
                            _ligne("RDC-ITU-RWA-26-001058-MVE", kw={4: "Masculin", 5: "12", 17: "CC", 11: "2026-05-02"}),
                            _ligne("RDC-ITU-BUN-26-000007", zs="Bunia", aire="Ngezi", kw={4: "Feminin", 5: "3"})])
    d = dhis2.importer_fichiers([f])
    assert d["n_identite"] == 2 and d["ll"]["RDC-ITU-RWA-26-1058"] == "CC"
    x = DI.fiche("rdc-itu-rwa-26-1058")                        # même ID, écrit autrement
    assert x["classif"] == "Confirmé" and x["champs"]["sexe"] == "M" and x["champs"]["age"] == 12
    assert x["champs"]["statut"] == "Confirmé" and x["champs"]["debut_symptomes"] == "2026-05-02"   # la ligne CC gardée
    assert DI.fiche("RDC-ITU-XXX-26-999") is None
    brut = DI._base().read_bytes()
    for secret in (b"NOM SECRET", b"AVENUE SECRETE", b"0999111222", b"MALADE SECRET"):
        assert secret not in brut
    assert DI.info()["n"] == "2"


def test_suggestions_par_perimetre(tmp_path):
    dhis2.importer_fichiers([_fichier(tmp_path, [_ligne("RDC-ITU-RWA-26-001058-MVE"), _ligne("RDC-ITU-RWA-26-001059-MVE"),
                                                 _ligne("RDC-ITU-BUN-26-000007", zs="Bunia", aire="Ngezi")])])
    tout = DI.suggestions("RDC-ITU", lambda p, z, a: True)
    assert {s["id"] for s in tout} == {"RDC-ITU-RWA-26-001058-MVE", "RDC-ITU-RWA-26-001059-MVE", "RDC-ITU-BUN-26-000007"}
    assert DI.suggestions("RDC-I", lambda p, z, a: True) == []           # 6 caractères au moins
    assert [s["id"] for s in DI.suggestions("RDC-ITU", lambda p, z, a: z == "Bunia")] == ["RDC-ITU-BUN-26-000007"]
    assert len(DI.suggestions("rdc-itu-rwa-26-00105", lambda p, z, a: True)) == 2   # zéros en tête tapés


def test_routes_web(app, tmp_path):  # noqa: F811
    dhis2.importer_fichiers([_fichier(tmp_path, [_ligne("RDC-ITU-RWA-26-001058-MVE", kw={4: "Feminin", 17: "CC"}),
                                                 _ligne("RDC-ITU-BUN-26-000007", zs="Bunia", aire="Ngezi")])])
    us = Users(app.store)
    us.create("zs.bunia", "Secret123", niveau="zone", province="Ituri", zs="Bunia")
    us.create("partenaire.x", "Secret123", role="partenaire")
    c = app.test_client()
    _login(c, "zs.bunia", "Secret123")
    j = c.get("/api/dhis2/identite?code=RDC-ITU-RWA-26-1058").get_json()
    assert j["trouve"] and j["champs"]["sexe"] == "F" and j["champs"]["zs"] == "Rwampara" and j["maj"]
    assert "NOM" not in str(j)
    assert c.get("/api/dhis2/identite?code=RDC-ITU-XXX-26-1").get_json() == {"trouve": False, "maj": j["maj"]}
    ids = [x["id"] for x in c.get("/api/dhis2/suggestions?q=RDC-ITU").get_json()["ids"]]
    assert ids == ["RDC-ITU-BUN-26-000007"]                         # périmètre de la ZS Bunia seulement
    p = app.test_client()
    tok = _csrf(p.get("/connexion").get_data(as_text=True))
    p.post("/connexion", data={"csrf": tok, "username": "partenaire.x", "password": "Secret123"})
    assert p.get("/api/dhis2/identite?code=RDC-ITU-RWA-26-1058").status_code == 403


def test_sans_copie_locale(app):  # noqa: F811
    Users(app.store).create("agent.a", "Secret123")
    c = app.test_client()
    _login(c, "agent.a", "Secret123")
    assert c.get("/api/dhis2/identite?code=RDC-ITU-RWA-26-1058").get_json() == {"trouve": False, "maj": ""}
    assert c.get("/api/dhis2/suggestions?q=RDC-ITU-RWA").get_json() == {"ids": []}
