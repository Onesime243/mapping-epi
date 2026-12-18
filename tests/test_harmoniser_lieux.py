"""Saisies libres d'avant les menus (« ITURI », « PROVINCE DE L'ITURI », « IYURI »…) ramenées à la liste de référence."""
import uuid

import pytest

import manage
from core.pyramide import get as pyramide
from core.storage import Store


@pytest.mark.parametrize("saisie, attendu", [
    (("ITURI", "BUNIA", "as kindia"), ("Ituri", "Bunia", "Kindia")),
    (("IYURI", "ZS RWAMPARA", ""), ("Ituri", "Rwampara", "")),
    (("PROVINCE DE L'ITURI", "Mongbalu", "ndcm"), ("Ituri", "Mongbwalu", "NDCM")),
    (("PROVINCE DU NORD KIVU", "ZS de Butembo", ""), ("Nord-Kivu", "Butembo", "")),
    (("NORD KIVU", "beni", ""), ("Nord-Kivu", "Beni", "")),
    (("Haut Uélé", "", ""), ("Haut-Uele", "", "")),
    (("?", "Nyankunde", ""), ("Ituri", "Nyankunde", "")),
    (("", "Bunia.", "Mudzi-Maria"), ("Ituri", "Bunia", "Mudzi Maria")),
    (("Ituri", "Niania", ""), ("Ituri", "Nia Nia", "")),
])
def test_reconnaissance(saisie, attendu):
    assert pyramide().canonical(*saisie) == attendu


def test_pas_de_confusion():
    p = pyramide()
    assert p.canonical("Sud Kivu")[0] == "Sud-Kivu" and p.canonical("Nord Ubangi")[0] == "Nord-Ubangi"
    assert p.canonical("Kasai")[0] == "Kasaï"
    assert p.canonical("Kinshasa", "Mont Ngafula 3")[1] == "Mont Ngafula 3"      # pas « 1 » ni « 2 »
    assert p.canonical("Ituri", "Bunia", "Kindiaa")[2] == "Kindiaa"              # aire : jamais de correction approchée
    assert p.canonical("Ituri", "Zone inconnue")[1] == "Zone inconnue"


def test_commande(demo, capsys):
    st = Store()
    ids = []
    for prov, zs, a in [("PROVINCE DE L'ITURI", "BUNIA", "AS KINDIA"), ("IYURI", "Rwampara", ""), ("?", "Nyankunde", "")]:
        c = demo.model_copy(deep=True)
        c.id, c.province, c.zs, c.aire_sante = uuid.uuid4().hex[:12], prov, zs, a
        st.save(c, owner="agent.test")
        ids.append(c.id)
    manage.harmoniser_lieux(False)
    out = capsys.readouterr().out
    assert "« IYURI » → « Ituri »" in out and "Essai seulement" in out
    assert st.load(ids[0]).province == "PROVINCE DE L'ITURI"                    # essai : rien n'a changé
    manage.harmoniser_lieux(True)
    assert (st.load(ids[0]).province, st.load(ids[0]).zs, st.load(ids[0]).aire_sante) == ("Ituri", "Bunia", "Kindia")
    assert st.load(ids[1]).province == "Ituri" and st.load(ids[2]).province == "Ituri"
    capsys.readouterr()
    manage.harmoniser_lieux(False)                                               # deuxième passage : plus rien pour ces fiches
    out = capsys.readouterr().out
    assert "IYURI" not in out and "PROVINCE DE L'ITURI" not in out
