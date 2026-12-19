"""Comptes utilisateurs (stockés dans la base locale).

Mots de passe hachés PBKDF2-SHA256 (240 000 itérations, sel aléatoire) :
aucun mot de passe n'est jamais enregistré en clair.
Rôles : « admin » (gère les comptes, voit et corrige tous les cas) et « agent ».
Niveaux (pyramide sanitaire), voir core/access.py pour les droits :
  national   : voit les cas de toutes les provinces
  province   : voit les cas de sa province
  zone       : voit et corrige les cas de sa zone de santé
  aire       : voit et corrige uniquement ses propres cas
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from core.storage import Store

ITER = 240_000
import os

ROLES = ("agent", "admin", "partenaire")     # partenaire : consultation seule, tous les cas
# compte principal : seul lui peut se modifier ou être supprimé par lui-même ; il peut supprimer tout compte
SUPER_ADMIN = os.environ.get("MAPPING_EPI_SUPERADMIN", "adminone").strip().lower()
# super-administrateurs : seuls à voir le menu Riposte et les rapports détaillés (rapports par pilier)
SUPER_ADMINS = {x.strip().lower() for x in os.environ.get("MAPPING_EPI_SUPERADMINS", "adminone,john,steve.ahuka")
                .split(",") if x.strip()} | {SUPER_ADMIN}
NIVEAUX = {"national": "National", "province": "Provincial", "zone": "Zone de santé", "aire": "Aire de santé"}


@dataclass
class User:
    username: str
    nom: str
    role: str
    actif: bool
    zs: str
    cree_le: str
    derniere_connexion: str
    niveau: str = "aire"
    province: str = ""
    aire: str = ""
    provisoire: bool = False        # mot de passe donné par un administrateur : à changer à la connexion

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_partenaire(self) -> bool:
        """Partenaire : voit tous les cas (accueil, cas, visuels, téléchargements choisis), ne modifie rien."""
        return self.role == "partenaire"

    @property
    def is_super(self) -> bool:
        """Super-administrateur (menu Riposte, rapports détaillés)."""
        return self.username in SUPER_ADMINS

    @property
    def is_admin_national(self) -> bool:
        return self.is_admin and self.niveau == "national"

    @property
    def is_admin_provincial(self) -> bool:
        """Administrateur provincial : gère les comptes des zones de santé de sa province seulement."""
        return self.is_admin and self.niveau == "province"

    @property
    def niveau_label(self) -> str:
        if self.is_partenaire:
            return "Partenaire"
        return NIVEAUX.get(self.niveau, self.niveau)

    @property
    def perimetre(self) -> str:
        """Libellé du périmètre géographique, ex. « ZS Ganga (Bas-Uele) »."""
        if self.niveau == "national":
            return "Toute la RDC"
        if self.niveau == "province":
            return f"Province {self.province or '?'}"
        if self.niveau == "zone":
            return f"ZS {self.zs or '?'} ({self.province or '?'})"
        return f"AS {self.aire or '?'} – ZS {self.zs or '?'}"


def hash_password(pwd: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pwd.encode("utf-8"), salt, ITER)
    return f"pbkdf2_sha256${ITER}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def check_password(pwd: str, stored: str) -> bool:
    try:
        algo, it, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pwd.encode("utf-8"), base64.b64decode(salt), int(it))
        return algo == "pbkdf2_sha256" and hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def validate_password(pwd: str) -> Optional[str]:
    if len(pwd) < 8:
        return "Le mot de passe doit contenir au moins 8 caractères."
    if not re.search(r"[A-Za-z]", pwd) or not re.search(r"\d", pwd):
        return "Le mot de passe doit contenir au moins une lettre et un chiffre."
    return None


def validate_username(u: str) -> Optional[str]:
    if not re.fullmatch(r"[a-z0-9._-]{3,32}", u):
        return "Identifiant : 3 à 32 caractères, minuscules, chiffres, point, tiret ou souligné."
    return None


class Users:
    def __init__(self, store: Store):
        self.store = store
        self.db = store.db

    def _row(self, r) -> User:
        niveau = r[7] or ("national" if r[2] == "admin" else "aire")
        return User(r[0], r[1] or r[0], r[2], bool(r[3]), r[4] or "", r[5] or "", r[6] or "", niveau, r[8] or "", r[9] or "",
                    (r[10] or "") == "1")

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def list(self) -> List[User]:
        return [self._row(r) for r in self.db.execute(
            "SELECT username, nom, role, actif, zs, cree_le, derniere_connexion, niveau, province, aire, mdp_provisoire "
            "FROM users ORDER BY role DESC, username")]

    def get(self, username: str) -> Optional[User]:
        r = self.db.execute("SELECT username, nom, role, actif, zs, cree_le, derniere_connexion, niveau, province, aire, mdp_provisoire "
                            "FROM users "
                            "WHERE username=?", (username,)).fetchone()
        return self._row(r) if r else None

    def create(self, username: str, password: str, nom: str = "", role: str = "agent", zs: str = "",
               niveau: str = "", province: str = "", aire: str = "", provisoire: bool = False) -> User:
        """provisoire=True : mot de passe choisi par un administrateur, la personne devra le changer."""
        username = username.strip().lower()
        for err in (validate_username(username), validate_password(password)):
            if err:
                raise ValueError(err)
        if role not in ROLES:
            raise ValueError("Rôle inconnu.")
        if self.get(username):
            raise ValueError("Cet identifiant existe déjà.")
        niveau, province, zs, aire = normalize_scope(role, niveau, province, zs, aire)
        with self.store.lock:
            self.db.execute("INSERT INTO users(username, nom, pwd, role, actif, zs, cree_le, niveau, province, aire, mdp_provisoire) "
                            "VALUES(?,?,?,?,1,?,?,?,?,?,?)",
                            (username, nom.strip(), hash_password(password), role, zs,
                             datetime.now().isoformat(timespec="seconds"), niveau, province, aire,
                             "1" if provisoire else ""))
            self.db.commit()
        return self.get(username)

    def authenticate(self, username: str, password: str) -> Optional[User]:
        username = (username or "").strip().lower()
        r = self.db.execute("SELECT pwd, actif FROM users WHERE username=?", (username,)).fetchone()
        if not r:
            check_password(password, hash_password("x"))     # temps constant
            return None
        if not r[1] or not check_password(password, r[0]):
            return None
        with self.store.lock:
            self.db.execute("UPDATE users SET derniere_connexion=? WHERE username=?",
                            (datetime.now().isoformat(timespec="seconds"), username))
            self.db.commit()
        return self.get(username)

    # -- session unique : un compte connecté sur un seul appareil à la fois (version web) -----------------
    PREFIXE_MDP = "m."      # jeton posé par un changement de mot de passe (message adapté sur les autres appareils)

    def nouvelle_session(self, username: str, apres_mdp: bool = False) -> str:
        """Jeton de la nouvelle connexion ; toute connexion précédente du compte devient invalide."""
        jeton = (self.PREFIXE_MDP if apres_mdp else "") + secrets.token_urlsafe(24)
        with self.store.lock:
            self.db.execute("UPDATE users SET session_jeton=? WHERE username=?", (jeton, username))
            self.db.commit()
        return jeton

    def jeton_session(self, username: str) -> str:
        r = self.db.execute("SELECT session_jeton FROM users WHERE username=?", (username,)).fetchone()
        return (r[0] or "") if r else ""

    def set_password(self, username: str, password: str, provisoire: bool = False) -> str:
        """Change le mot de passe et ferme les sessions web ouvertes du compte sur les autres appareils.
        Renvoie le nouveau jeton de session (à garder dans la session de l'appareil qui a fait le changement).
        provisoire=True : réinitialisé par un administrateur, à changer à la prochaine connexion."""
        err = validate_password(password)
        if err:
            raise ValueError(err)
        jeton = self.PREFIXE_MDP + secrets.token_urlsafe(24)
        with self.store.lock:
            self.db.execute("UPDATE users SET pwd=?, mdp_provisoire=?, session_jeton=? WHERE username=?",
                            (hash_password(password), "1" if provisoire else "", jeton, username))
            self.db.commit()
        return jeton

    def update(self, username: str, nom: Optional[str] = None, role: Optional[str] = None,
               actif: Optional[bool] = None, zs: Optional[str] = None) -> None:
        u = self.get(username)
        if not u:
            raise ValueError("Utilisateur introuvable.")
        if u.is_admin and (role == "agent" or actif is False) and self.admin_count() <= 1:
            raise ValueError("Impossible : il doit rester au moins un administrateur actif.")
        with self.store.lock:
            self.db.execute("UPDATE users SET nom=COALESCE(?,nom), role=COALESCE(?,role), "
                            "actif=COALESCE(?,actif), zs=COALESCE(?,zs) WHERE username=?",
                            (nom, role, None if actif is None else int(actif), zs, username))
            if role == "admin":
                self.db.execute("UPDATE users SET niveau='national' WHERE username=?", (username,))
            self.db.commit()

    def set_scope(self, username: str, niveau: str, province: str = "", zs: str = "", aire: str = "") -> None:
        """Change le niveau et le périmètre géographique d'un compte."""
        u = self.get(username)
        if not u:
            raise ValueError("Utilisateur introuvable.")
        niveau, province, zs, aire = normalize_scope(u.role, niveau, province, zs, aire)
        with self.store.lock:
            self.db.execute("UPDATE users SET niveau=?, province=?, zs=?, aire=? WHERE username=?",
                            (niveau, province, zs, aire, username))
            self.db.commit()

    # -- protection du compte principal et suppression -------------------------------------------------
    @staticmethod
    def protege(actor: "User", username: str) -> Optional[str]:
        """Message d'erreur si `actor` ne peut pas modifier le compte `username` (compte principal)."""
        if username == SUPER_ADMIN and actor.username != SUPER_ADMIN:
            return f"Seul le compte « {SUPER_ADMIN} » peut modifier ou supprimer ce compte."
        return None

    @staticmethod
    def peut_gerer(actor: "User", role: str = "agent", niveau: str = "", province: str = "",
                   cible: Optional["User"] = None) -> Optional[str]:
        """Message d'erreur si `actor` ne peut pas créer / modifier ce compte, sinon None.
        Admin national (et super-admin) : tous les comptes. Admin provincial : comptes de zone de santé ou
        d'aire de santé de SA province, jamais un administrateur."""
        from core.access import _same
        if actor.is_super or actor.is_admin_national:
            return None
        if not actor.is_admin_provincial:
            return "Action réservée aux administrateurs."
        hors = f"Un administrateur provincial ne gère que les comptes de la province {actor.province}."
        if cible is not None and (cible.is_admin or not _same(cible.province, actor.province)):
            return hors
        if role == "admin":
            return "Un administrateur provincial ne peut pas créer ni nommer d'administrateur."
        if role == "partenaire":
            return "Seul un administrateur national crée un compte partenaire."
        if niveau and niveau not in ("zone", "aire"):
            return "Un administrateur provincial crée des comptes de zone de santé ou d'aire de santé."
        if niveau and not _same(province, actor.province):
            return hors
        return None

    @staticmethod
    def peut_voir_comptes(actor: "User") -> bool:
        """Page Utilisateurs : administrateurs et comptes nationaux (pas les partenaires)."""
        return (actor.is_admin or actor.niveau == "national") and not actor.is_partenaire

    @staticmethod
    def peut_supprimer(actor: "User") -> bool:
        """Supprimer un compte : seulement les super-administrateurs (adminone, john, steve.ahuka)."""
        return actor.is_super

    def delete(self, actor: "User", username: str, motif: str = "", fiches: int = 0) -> None:
        """Supprime un compte et garde la trace dans l'historique (les fiches du compte sont conservées)."""
        username = (username or "").strip().lower()
        u = self.get(username)
        if not u:
            raise ValueError("Utilisateur introuvable.")
        if not self.peut_supprimer(actor):
            raise ValueError("Suppression de compte réservée aux super-administrateurs.")
        if u.username == actor.username:
            raise ValueError("Vous ne pouvez pas supprimer votre propre compte.")
        err = self.protege(actor, u.username)
        if err:
            raise ValueError(err)
        if u.is_admin and not actor.is_admin:
            raise ValueError("Seul un administrateur peut supprimer un compte administrateur.")
        if u.is_admin and u.actif and self.admin_count() <= 1:
            raise ValueError("Impossible : il doit rester au moins un administrateur actif.")
        with self.store.lock:
            self.db.execute("INSERT INTO comptes_supprimes(ts, auteur, username, nom, role, niveau, perimetre, fiches, motif) "
                            "VALUES(?,?,?,?,?,?,?,?,?)",
                            (datetime.now().isoformat(timespec="seconds"), actor.username, u.username, u.nom, u.role,
                             u.niveau_label, u.perimetre, int(fiches), (motif or "").strip()[:300]))
            self.db.execute("DELETE FROM users WHERE username=?", (u.username,))
            self.db.commit()

    def suppressions(self) -> List[dict]:
        cols = ("ts", "auteur", "username", "nom", "role", "niveau", "perimetre", "fiches", "motif")
        return [dict(zip(cols, r)) for r in self.db.execute(
            "SELECT ts, auteur, username, nom, role, niveau, perimetre, fiches, motif FROM comptes_supprimes "
            "ORDER BY id DESC")]

    def admin_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND actif=1").fetchone()[0]


def normalize_scope(role: str, niveau: str, province: str, zs: str, aire: str) -> tuple:
    """Vérifie et met à l'orthographe de référence le périmètre d'un compte.

    Un administrateur est national ou provincial (provincial : sa province est obligatoire).
    Sans niveau précisé, un agent est de niveau « aire » (il ne voit que ses propres cas).
    """
    from core import pyramide
    province, zs, aire = (province or "").strip(), (zs or "").strip(), (aire or "").strip()
    if role == "admin" and niveau not in ("national", "province"):
        niveau = "national"
    if role == "partenaire":            # un partenaire voit les cas de toute la RDC
        niveau = "national"
    niveau = niveau or "aire"
    if niveau not in NIVEAUX:
        raise ValueError("Niveau inconnu.")
    pyr = pyramide.get()
    if zs and not province:
        province = pyr.province_of(zs) or ""
    province, zs, aire = pyr.canonical(province, zs, aire)
    if niveau == "national":
        return niveau, "", "", ""
    if niveau == "aire":
        # un compte d'aire ne voit que ses propres cas : son AS sert à pré-remplir les nouvelles fiches
        return niveau, province, zs, aire
    if not province:
        raise ValueError("Choisissez la province du compte.")
    if niveau == "province":
        return niveau, province, "", ""
    if not zs:
        raise ValueError("Choisissez la zone de santé du compte.")
    return niveau, province, zs, ""


def generate_password() -> str:
    """Mot de passe lisible (sans caractères ambigus) pour un nouveau compte."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    while True:
        p = "".join(secrets.choice(alphabet) for _ in range(10))
        if not validate_password(p):
            return p
