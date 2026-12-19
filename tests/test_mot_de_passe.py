"""Changement de mot de passe par l'utilisateur : page Mon compte, mot de passe provisoire, autres appareils."""
import re

import pytest

from core import pyramide
from core.storage import Store
from core.users import Users


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPPING_EPI_DONNEES", str(tmp_path / "donnees"))
    pyramide._SINGLETON = None
    from web.server import create_app
    a = create_app(Store(tmp_path / "donnees" / "mapping_epi.sqlite"))
    a.testing = True
    Users(a.store).create("chef", "Secret123", "Chef", role="admin")
    return a


def _csrf(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def _login(c, u, p):
    tok = _csrf(c.get("/connexion").get_data(as_text=True))
    return c.post("/connexion", data={"csrf": tok, "username": u, "password": p})


def _changer(c, old, new, new2=None):
    tok = _csrf(c.get("/mon-compte").get_data(as_text=True))
    return c.post("/mon-compte", data={"csrf": tok, "old": old, "new": new, "new2": new2 or new})


def test_changement_volontaire(app):
    Users(app.store).create("agent.a", "Secret123")
    c = app.test_client()
    _login(c, "agent.a", "Secret123")
    assert c.get("/cas").status_code == 200                       # compte normal : pas de passage obligatoire
    html = c.get("/mon-compte").get_data(as_text=True)
    assert "Changer mon mot de passe" in html and "au moins une lettre et un chiffre" in html
    assert "mdp-oeil" in html
    # erreurs : mot de passe actuel faux, confirmation différente, trop faible, identique
    assert "Mot de passe actuel incorrect" in _changer(c, "Faux1234", "Nouveau123").get_data(as_text=True)
    assert "ne correspondent pas" in _changer(c, "Secret123", "Nouveau123", "Autre1234").get_data(as_text=True)
    assert "une lettre et un chiffre" in _changer(c, "Secret123", "sanschiffre").get_data(as_text=True)
    assert "doit être différent de l" in _changer(c, "Secret123", "Secret123").get_data(as_text=True)
    us = Users(app.store)
    assert us.authenticate("agent.a", "Secret123")
    # changement réussi : la session en cours reste ouverte
    html = _changer(c, "Secret123", "Nouveau123").get_data(as_text=True)
    assert "Mot de passe modifié" in html
    assert c.get("/cas").status_code == 200
    assert us.authenticate("agent.a", "Nouveau123") and not us.authenticate("agent.a", "Secret123")


def test_autres_appareils_deconnectes(app):
    Users(app.store).create("agent.b", "Secret123")
    pc, tel = app.test_client(), app.test_client()
    _login(tel, "agent.b", "Secret123")
    _login(pc, "agent.b", "Secret123")          # session unique : le téléphone est déjà remplacé par le PC
    _changer(pc, "Secret123", "Nouveau123")
    assert pc.get("/cas").status_code == 200
    _login(tel, "agent.b", "Nouveau123")
    _changer(tel, "Nouveau123", "Encore4567")    # changé depuis le téléphone : le PC est déconnecté
    r = pc.get("/cas")
    assert r.status_code == 302 and "/connexion" in r.headers["Location"]
    html = pc.get("/connexion").get_data(as_text=True)
    assert "mot de passe de votre compte a été changé" in html


def test_mot_de_passe_provisoire_obligatoire(app):
    c = app.test_client()
    _login(c, "chef", "Secret123")
    tok = _csrf(c.get("/utilisateurs").get_data(as_text=True))
    html = c.post("/utilisateurs", data={"csrf": tok, "action": "create", "username": "as.nouveau", "nom": "Nouveau",
                                         "role": "agent", "niveau": "national"}).get_data(as_text=True)
    assert "provisoire" in html
    pwd = re.search(r'<code style="font-size:16px">([^<]+)</code>', html).group(1)
    us = Users(app.store)
    assert us.get("as.nouveau").provisoire
    assert not us.get("chef").provisoire                       # comptes existants non touchés
    c.get("/deconnexion")
    # première connexion : envoyé sur Mon compte, rien d'autre n'est accessible
    r = _login(c, "as.nouveau", pwd)
    assert r.headers["Location"].endswith("/mon-compte")
    r = c.get("/cas")
    assert r.status_code == 302 and r.headers["Location"].endswith("/mon-compte")
    assert c.get("/api/pyramide").status_code in (200, 403)
    html = c.get("/mon-compte").get_data(as_text=True)
    assert "Choisissez votre mot de passe personnel" in html and "Mot de passe reçu" in html
    assert "Créer un jeton" not in html                       # jetons de synchronisation cachés tant que provisoire
    r = _changer(c, pwd, "MonPropre42")
    assert r.status_code == 302 and r.headers["Location"].endswith("/")
    assert not us.get("as.nouveau").provisoire
    assert c.get("/cas").status_code == 200
    # réinitialisation par l'administrateur : de nouveau provisoire
    c.get("/deconnexion")
    _login(c, "chef", "Secret123")
    tok = _csrf(c.get("/utilisateurs").get_data(as_text=True))
    c.post("/utilisateurs", data={"csrf": tok, "action": "reset", "username": "as.nouveau"})
    assert us.get("as.nouveau").provisoire and not us.authenticate("as.nouveau", "MonPropre42")


def test_migration_base_existante(tmp_path):
    import sqlite3
    db = tmp_path / "ancien.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE users(username TEXT PRIMARY KEY, nom TEXT, pwd TEXT NOT NULL, role TEXT NOT NULL "
                "DEFAULT 'agent', actif INTEGER NOT NULL DEFAULT 1, zs TEXT DEFAULT '', cree_le TEXT, "
                "derniere_connexion TEXT)")
    from core.users import hash_password
    con.execute("INSERT INTO users(username, nom, pwd, role) VALUES('vieux', 'Vieux', ?, 'agent')",
                (hash_password("Secret123"),))
    con.commit()
    con.close()
    us = Users(Store(db))
    u = us.get("vieux")
    assert u and not u.provisoire and us.authenticate("vieux", "Secret123")
