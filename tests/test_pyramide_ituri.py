"""Pyramide de l'Ituri : ZS Mongbwalu et Gety (anciennes orthographes reconnues), aires des contours présentes."""
import json
from pathlib import Path

from core import access
from core.pyramide import Pyramide, norm

ROOT = Path(__file__).resolve().parents[1]


def pyr(tmp_path):
    return Pyramide(perso=tmp_path / "perso.csv")


def test_mongbwalu_toutes_les_aires(tmp_path):
    p = pyr(tmp_path)
    aires = p.aires("Ituri", "Mongbwalu")
    for a in ("Abelkozo", "NDCM", "Pilipili", "Sayo", "Mongbwalu"):
        assert a in aires
    assert p.aires("Ituri", "Mongbalu") == aires          # ancien nom
    assert p.canonical("Ituri", "Mongbalu", "ndcm") == ("Ituri", "Mongbwalu", "NDCM")
    assert "Mongbalu" not in p.zones("Ituri")


def test_gety_ancien_nom(tmp_path):
    p = pyr(tmp_path)
    assert p.canonical("Ituri", "Gethy")[1] == "Gety"
    assert access._same("Gethy", "Gety") and access._same("Mongbalu", "Mongbwalu")
    assert norm("Mongbwalu") != norm("Mangala")


def test_aires_des_contours_dans_la_liste(tmp_path):
    p = pyr(tmp_path)
    geo = json.loads((ROOT / "config/geo/aires_ituri.json").read_text(encoding="utf-8"))["aires"]
    zones = {norm(z) for z in p.zones("Ituri")}
    assert {norm(x["z"]) for x in geo} <= zones
    assert len(p.aires("Ituri", "Kilo")) == 10
    # l'ajout manuel d'une aire sous l'ancien nom de ZS rejoint la bonne ZS
    p.remember("Ituri", "Mongbalu", "Nouvelle aire")
    assert "Nouvelle aire" in Pyramide(perso=tmp_path / "perso.csv").aires("Ituri", "Mongbwalu")
