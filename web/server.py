"""Version web de E-Mapping DRC (Flask).

- Connexion par identifiant + mot de passe (comptes créés par l'administrateur).
- Droits selon le niveau du compte (aire, zone, province, national) : voir core/access.py.
  L'administrateur voit et corrige tous les cas et gère les comptes.
- Toutes les données restent dans le dossier local (core/paths.py), partagé
  avec l'application de bureau.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, send_file,
                   send_from_directory, session, url_for)

from config import credits, theme
from core import narratif, pyramide, rules, schema, storage
from core.access import Access
from core.models import Action, Case, Event
from core.paths import data_dir
from core import obligatoires as OBL
from web import i18n as I18N
from core.langue import tr, trf
from core.users import NIVEAUX, SUPER_ADMIN, Users, generate_password
from core import tableaux as TBX
from render import chains, chrono, clinique, common_places, dashboard, gantt, html_renderer as H, map_view, network
from render.pptx_exporter import export_mapping_pptx
from web import render_client

log = logging.getLogger("mapping_epi.web")
ROOT = Path(__file__).resolve().parent.parent
VISUALS = {"mapping": "Mapping", "network": "Réseau de contacts", "route": "Carte du parcours",
           "gantt": "Frise temporelle", "dashboard": "Multi-cas", "chains": "Chaînes de transmission",
           "common": "Lieux communs", "chrono": "Chronologie simplifiée", "clin": "Parcours clinique"}
SORTS = {"code": "ID / fiche", "province": "Province", "zs": "ZS", "as": "AS", "j0": "J0",
         "owner": "Compte", "cree": "Créée le", "updated": "Modifiée le"}


def _secret_key() -> bytes:
    f = data_dir() / "secret.key"
    if not f.exists():
        f.write_bytes(secrets.token_bytes(32))
        try:
            f.chmod(0o600)
        except OSError:
            pass
    return f.read_bytes()


def _static_version() -> str:
    """Change à chaque modification des fichiers JS / CSS : le navigateur recharge toujours la dernière version."""
    st = Path(__file__).resolve().parent / "static"
    try:
        return f"{H.APP_VERSION}-{max(int(f.stat().st_mtime) for f in st.iterdir() if f.is_file())}"
    except ValueError:
        return H.APP_VERSION


def create_app(store: storage.Store | None = None) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    # un lien copié avec « / » final (…/connexion/) ouvre la même page au lieu d'une erreur 404
    app.url_map.strict_slashes = False
    public = os.environ.get("MAPPING_EPI_PUBLIC") == "1"      # serveur sur internet, derrière Caddy (HTTPS)
    app.config.update(SECRET_KEY=_secret_key(), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=public, SESSION_COOKIE_NAME="mapping_epi",
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=12), MAX_CONTENT_LENGTH=8 * 1024 * 1024,
                      TEMPLATES_AUTO_RELOAD=False)
    # derrière Caddy, waitress (serveur_web.py --public) restaure l'adresse réelle du client et le schéma https
    app.public = public
    app.store = store or storage.Store()
    app.users = Users(app.store)
    from core import export_groupe as _EG
    _EG.reprendre_au_demarrage(app.store)       # un téléchargement groupé coupé par un redémarrage : « interrompu »

    def _resolve_source(code: str):
        """Cas enregistré dont l'ID (N° EPID) est `code` : dates du cas source d'un contact connu."""
        from core.links import _id
        k = _id(code)
        if not k:
            return None
        for _cid, _u, _o, c in app.store.rows_full(None):
            if c.code_cas and _id(c.code_cas) == k:
                return c
        return None
    H.SOURCE_RESOLVER = _resolve_source
    failures: dict = {}

    # ------------------------------------------------------------------ outils
    def current_user():
        u = session.get("user")
        if not u:
            return None
        user = app.users.get(u)
        if not user or not user.actif:
            session.clear()
            return None
        actuel = app.users.jeton_session(u)
        if actuel and session.get("sid") != actuel:
            # le compte vient de se connecter sur un autre appareil : cette session-ci est fermée
            lg = session.get("lang")
            session.clear()
            if lg:
                session["lang"] = lg
            if actuel.startswith(app.users.PREFIXE_MDP):
                flash(I18N.t("Le mot de passe de votre compte a été changé. Reconnectez-vous avec le nouveau mot "
                             "de passe.", lg), "err")
            else:
                flash(I18N.t("Un autre utilisateur vient de se connecter avec votre compte sur un autre appareil. "
                             "Vous avez été déconnecté. Si ce n'est pas vous, changez votre mot de passe.", lg), "err")
            return None
        return user

    def login_required(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if app.users.count() == 0:
                return redirect(url_for("setup"))
            g.user = current_user()
            if not g.user:
                if request.path.startswith("/api/"):
                    return jsonify(error=tr("Session expirée : reconnectez-vous.")), 401
                return redirect(url_for("login", next=request.path))
            if g.user.provisoire and request.endpoint not in ("account", "logout"):
                # mot de passe donné par un administrateur : la personne choisit le sien avant tout le reste
                if request.path.startswith("/api/"):
                    return jsonify(error=tr("Choisissez d'abord votre mot de passe personnel (Mon compte).")), 403
                return redirect(url_for("account"))
            return fn(*a, **kw)
        return wrapper

    VUES_AGENT = ("mapping", "network")      # vues permises à un compte non administrateur
    EXPORTS_DONNEES = ("xlsx", "json")      # exports de la fiche complète : administrateurs seulement
    # compte partenaire : accueil et cas seulement, en lecture ; ces vues et ces téléchargements
    VUES_PARTENAIRE = ("mapping", "network", "route", "dashboard", "chains")
    FORMATS_PARTENAIRE = ("png", "png4k", "pdf", "pptx", "rapport-pdf")
    PAGES_PARTENAIRE = ("/", "/cas", "/connexion", "/deconnexion", "/mon-compte", "/sante", "/api/pyramide",
                        "/api/schema", "/pci", "/pci/lieux-adresses.xlsx", "/surveillance",
                        "/surveillance/contacts.xlsx")

    def acces_partenaire(p: str, methode: str) -> bool:
        """Ce qu'un compte partenaire peut ouvrir (tout le reste est refusé, même en tapant l'adresse)."""
        if p in PAGES_PARTENAIRE or p.startswith(("/static/", "/assets/", "/langue/")):
            return True
        if methode != "GET":
            return False
        m = re.fullmatch(r"/cas/([^/]+)(?:/(apercu|telecharger)/([^/]+))?", p)
        if m:
            if not m.group(2):
                return m.group(1) not in ("nouveau", "demo", "importer")
            if m.group(2) == "apercu":
                return m.group(3) in VUES_PARTENAIRE
            vis = request.args.get("visuel", "mapping")
            return (vis in VUES_PARTENAIRE and m.group(3) in FORMATS_PARTENAIRE
                    and (m.group(3) != "pptx" or vis == "mapping"))
        return bool(re.fullmatch(r"/api/cas/[^/]+(/lieux|/versions)?", p))     # lecture de la fiche ouverte

    def droits(u) -> dict:
        """Ce que le compte voit : super-admin (Riposte, rapports), admin (analyses, données), agent (fiche)."""
        sup = bool(u and u.is_super)
        adm = bool(u and (u.is_admin or sup))
        part = bool(u and u.is_partenaire and not sup)
        tdb = sup or bool(u and u.niveau in ("national", "province") and not part)     # tableau de bord
        return {"super": sup, "admin": adm, "tdb": tdb, "partenaire": part,
                "vues_partenaire": VUES_PARTENAIRE, "formats_partenaire": FORMATS_PARTENAIRE}

    @app.before_request
    def controle_acces():
        p = request.path
        u0 = current_user()
        if u0 and droits(u0)["partenaire"]:
            if not acces_partenaire(p, request.method):
                abort(403)
            return None
        reserve_super = (p.startswith("/riposte/") or p.startswith("/rapports") or p.startswith("/laboratoire")
                         or p == "/donnees/rapport-situation.docx")
        if p.startswith("/tableau-de-bord"):            # comptes nationaux et provinciaux aussi
            u = current_user()
            if u and not droits(u)["tdb"]:
                abort(403)
            return None
        reserve_admin = p.startswith("/analyse/") or p.startswith("/donnees") or "/telecharger/" in p
        if "/apercu/" in p and p.startswith("/cas/"):
            reserve_admin = p.rsplit("/", 1)[-1] not in VUES_AGENT
        if "/telecharger/" in p and p.startswith("/cas/"):
            # tout compte peut télécharger le mapping et le réseau de contacts d'une fiche qu'il voit (images, PDF,
            # PowerPoint, rapports) ; les exports de données brutes (Excel, JSON) restent aux administrateurs
            fmt = p.rsplit("/", 1)[-1]
            reserve_admin = (request.args.get("visuel", "mapping") not in VUES_AGENT
                             or fmt in EXPORTS_DONNEES)
        if not (reserve_super or reserve_admin):
            return None
        u = current_user()
        if not u:
            return None                     # login_required redirige vers la connexion
        d = droits(u)
        if (reserve_super and not d["super"]) or (reserve_admin and not d["admin"]):
            abort(403)
        return None

    def admin_required(fn):
        @wraps(fn)
        @login_required
        def wrapper(*a, **kw):
            if not g.user.is_admin:
                abort(403)
            return fn(*a, **kw)
        return wrapper

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return session["csrf"]

    @app.before_request
    def check_csrf():
        # synchronisation du bureau : authentifiée par jeton personnel (en-tête), jamais par cookie de session
        if request.path.startswith("/api/sync/"):
            return
        if request.path == "/riposte/carte":
            request.max_content_length = 80 * 1024 * 1024      # contours des aires (GeoPackage)
        if request.path == "/laboratoire/televerser":
            request.max_content_length = 60 * 1024 * 1024      # listes linéaires et tableaux des laboratoires
        if request.path == "/analyse/concordance/importer":
            request.max_content_length = 400 * 1024 * 1024     # exports DHIS2 (SUIVI_CONTACTS : ~200 Mo)
        if request.method in ("POST", "PUT", "DELETE"):
            sent = request.headers.get("X-CSRF") or request.form.get("csrf")
            if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
                abort(400, I18N.t("Jeton de sécurité invalide : rechargez la page.", langue()))

    def langue() -> str:
        """Langue de l'interface : choix de la session, sinon celui du compte, sinon le français."""
        lg = session.get("lang")
        if lg in I18N.LANGUES:
            return lg
        u = getattr(g, "user", None) or current_user()
        lg = I18N.langue_du_compte(app.store, u.username) if u else None
        return lg or "fr"

    @app.before_request
    def poser_langue():
        # langue des visuels et des fichiers produits pendant cette requête (core.langue.tr)
        from core import langue as LG
        LG.definir(langue())

    @app.context_processor
    def inject():
        lg = langue()
        return {"csrf": csrf_token(), "me": getattr(g, "user", None) or current_user(), "app_version": _static_version(),
                "credits": credits, "lang": lg, "langues": I18N.LANGUES, "t": lambda s: I18N.t(s, lg),
                "tf": lambda s, **kw: I18N.t(s, lg).format(**kw),
                "droits": droits(getattr(g, "user", None) or current_user()), "vues_tdb": TBX.VUES,
                "evigilis_url": os.environ.get("MAPPING_EPI_EVIGILIS_URL", "https://e-vigilis.37-27-154-249.sslip.io/").strip(),
                "n_messages": _n_messages()}

    def _n_messages() -> int:
        u = getattr(g, "user", None) or current_user()
        if not u:
            return 0
        from core import partages as PART
        try:
            return PART.non_lus(app.store, u.username)
        except Exception:                      # la cloche ne doit jamais empêcher une page de s'afficher
            return 0

    @app.route("/langue/<code>")
    def choisir_langue(code):
        if code in I18N.LANGUES:
            session["lang"] = code
            u = current_user()
            if u:
                I18N.enregistrer_langue(app.store, u.username, code)
        ref = request.referrer or ""
        host = request.host_url
        return redirect(ref if ref.startswith(host) else url_for("home"))

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        if app.public:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resp

    def access() -> Access:
        if "access" not in g:
            from core import partages as PART
            g.access = Access(g.user, {u.username: u for u in app.users.list()},
                              PART.droits_de(app.store, g.user.username))
        return g.access

    def get_case(cid: str, edit: bool = False) -> Case:
        c = app.store.load(cid)
        g.brouillon = False
        br = app.store.load_brouillon(cid)
        if br and (not c or br[1] == g.user.username):
            # brouillon (champs obligatoires manquants) : visible par son auteur et les administrateurs
            if not c and br[1] != g.user.username and not g.user.is_admin \
                    and cid not in access().partage_edition and cid not in access().partage_lecture:
                abort(403)
            g.brouillon = True
            if not c:
                g.case_owner = br[1]
                return br[0]
            c = br[0]
        if not c:
            abort(404)
        owner = app.store.owner_of(cid) or ""
        if not access().can_view(c, owner) or (edit and not access().can_edit(c, owner)):
            abort(403)
        g.case_owner = owner
        return c

    def visible_rows():
        """(id, modifiée le, compte, fiche) des fiches visibles selon le niveau du compte."""
        acc = access()
        # les exemples fictifs (mode entraînement) ne comptent jamais avec les vrais cas
        return [r for r in app.store.rows_full(None) if not r[3].exemple() and acc.can_view(r[3], r[2] or "")]

    def mes_exemples():
        return [r for r in app.store.rows_full(g.user.username) if r[3].exemple()]

    def mes_brouillons():
        app.store.purger_brouillons_vides(24)
        return app.store.brouillons(g.user.username)

    def visible_cases():
        return [r[3] for r in visible_rows()]

    def zone_cases(c: Case):
        """Cas de la même zone de santé que la fiche ouverte (tableau multi-cas)."""
        from core.lieux import cle
        allc = visible_cases()
        same = [x for x in allc if c.zs and cle(x.zs) == cle(c.zs)]
        return same or [c]

    # -------------------------------------------------------------- comptes
    @app.route("/installation", methods=["GET", "POST"])
    def setup():
        if app.users.count() > 0:
            return redirect(url_for("login"))
        if app.public and os.environ.get("MAPPING_EPI_WEB_SETUP") != "1":
            return render_template("error.html", code=503,
                                   msg=tr("Aucun compte administrateur. Sur le serveur, lancez : "
                                          "sudo mapping-epi creer-admin")), 503
        error = None
        if request.method == "POST":
            if request.form.get("password") != request.form.get("password2"):
                error = tr("Les deux mots de passe ne correspondent pas.")
            else:
                try:
                    app.users.create(request.form.get("username", ""), request.form.get("password", ""),
                                     request.form.get("nom", ""), "admin")
                    flash(tr("Compte administrateur créé. Connectez-vous."), "ok")
                    return redirect(url_for("login"))
                except ValueError as exc:
                    error = str(exc)
        return render_template("setup.html", error=error)

    @app.route("/connexion", methods=["GET", "POST"])
    def login():
        if app.users.count() == 0:
            return redirect(url_for("setup"))
        error = None
        ip = request.remote_addr or "?"
        if request.method == "POST":
            key = ip + "|" + request.form.get("username", "").strip().lower()
            n, until = max(failures.get(ip, (0, 0)), failures.get(key, (0, 0)))
            if until > time.time():
                error = tr("Trop de tentatives. Réessayez dans quelques minutes.")
            else:
                user = app.users.authenticate(request.form.get("username", ""), request.form.get("password", ""))
                if user:
                    failures.pop(key, None)
                    session.clear()
                    session.permanent = True
                    session["user"] = user.username
                    session["sid"] = app.users.nouvelle_session(user.username)
                    csrf_token()
                    nxt = request.args.get("next", "")
                    if user.provisoire:
                        return redirect(url_for("account"))
                    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("home"))
                n += 1
                lock = time.time() + 300 if n >= 8 else 0
                failures[key] = (n, lock)
                ip_n = failures.get(ip, (0, 0))[0] + 1
                failures[ip] = (ip_n, time.time() + 900 if ip_n >= 30 else 0)
                if len(failures) > 5000:
                    failures.clear()
                log.warning("Échec de connexion pour %s depuis %s", request.form.get("username", "")[:40], ip)
                error = tr("Identifiant ou mot de passe incorrect.")
        return render_template("login.html", error=error)

    @app.route("/deconnexion")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------- synchronisation de l'application de bureau (jetons)
    def _sync_user():
        from core import sync as SYNC
        auth = request.headers.get("Authorization", "")
        uname = SYNC.verifier(app.store, auth[7:].strip()) if auth.startswith("Bearer ") else None
        u = app.users.get(uname) if uname else None
        if not u or not u.actif:
            abort(Response(json.dumps({"error": tr("Jeton invalide ou révoqué : créez-en un dans « Mon compte ».")}),
                           status=401, mimetype="application/json"))
        g.user = u
        return u

    @app.route("/api/sync/envoyer", methods=["POST"])
    def sync_envoyer():
        from core import echanges as ECH
        u = _sync_user()
        acc = access()
        try:
            b = ECH.importer_paquet(app.store, request.get_data(), u.username, u.username,
                                    lambda c, own: acc.can_edit(c, own))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(bilan=b.texte(), compte=u.username)

    @app.route("/api/sync/recevoir")
    def sync_recevoir():
        from core import echanges as ECH
        u = _sync_user()
        return send_file(io.BytesIO(ECH.paquet_bytes(visible_cases(), u.username, u.perimetre)),
                         mimetype="application/zip", download_name="paquet.zip")

    @app.route("/mon-compte", methods=["GET", "POST"])
    @login_required
    def account():
        from core import sync as SYNC
        msg = err = None
        nouveau_jeton = None
        if request.method == "POST" and request.form.get("action") == "jeton":
            nouveau_jeton = SYNC.creer_jeton(app.store, g.user.username, request.form.get("nom", "").strip())
        elif request.method == "POST" and request.form.get("action") == "revoquer":
            SYNC.revoquer(app.store, g.user.username, int(request.form.get("id", "0") or 0))
            msg = tr("Jeton révoqué : l'ordinateur concerné ne peut plus se synchroniser.")
        elif request.method == "POST":
            ancien, nouveau = request.form.get("old", ""), request.form.get("new", "")
            if not app.users.authenticate(g.user.username, ancien):
                err = tr("Mot de passe actuel incorrect.")
            elif nouveau != request.form.get("new2"):
                err = tr("Les deux nouveaux mots de passe ne correspondent pas.")
            elif nouveau == ancien:
                err = tr("Le nouveau mot de passe doit être différent de l'actuel.")
            else:
                try:
                    premier = g.user.provisoire
                    # les autres appareils connectés à ce compte sont déconnectés ; celui-ci reste connecté
                    session["sid"] = app.users.set_password(g.user.username, nouveau)
                    if premier:
                        flash(tr("Votre mot de passe personnel est enregistré. Bienvenue !"), "ok")
                        return redirect(url_for("home"))
                    msg = tr("Mot de passe modifié. Les autres appareils connectés à ce compte ont été déconnectés.")
                    g.user = app.users.get(g.user.username)
                except ValueError as exc:
                    err = tr(str(exc))
        return render_template("account.html", msg=msg, err=err, jetons=SYNC.jetons(app.store, g.user.username),
                               nouveau_jeton=nouveau_jeton, adresse=request.host_url.rstrip("/"))

    @app.route("/utilisateurs", methods=["GET", "POST"])
    @login_required
    def users_admin():
        # administrateurs : gestion complète ; niveau national : consultation, suppression et historique
        if not Users.peut_voir_comptes(g.user):
            abort(403)
        new_pwd = None
        err = None
        if request.method == "POST":
            action = request.form.get("action")
            uname = request.form.get("username", "").strip().lower()
            try:
                if action != "delete" and not g.user.is_admin:
                    raise ValueError(tr("Action réservée aux administrateurs."))
                if action not in ("create", "delete"):
                    e = Users.protege(g.user, uname)
                    if e:
                        raise ValueError(e)
                cible = app.users.get(uname) if action != "create" else None
                if action == "create":
                    e = Users.peut_gerer(g.user, request.form.get("role", "agent"), request.form.get("niveau", "aire"),
                                         request.form.get("province", ""))
                elif action == "scope":
                    e = Users.peut_gerer(g.user, "agent", request.form.get("niveau", ""),
                                         request.form.get("province", ""), cible)
                elif action == "role":
                    e = Users.peut_gerer(g.user, "admin", cible=cible)
                elif g.user.is_admin and cible is not None:
                    e = Users.peut_gerer(g.user, cible=cible)
                else:
                    e = None
                if e:
                    raise ValueError(e)
                if action in ("create", "scope"):
                    niv = request.form.get("niveau", "aire")
                    f = request.form
                    _verif_lieu(f.get("province", "") if niv in ("province", "zone", "aire") else "",
                                f.get("zs", "") if niv in ("zone", "aire") else "",
                                f.get("aire", "") if niv == "aire" else "")
                if action == "delete":
                    n = sum(1 for _c, _t, _u, owner in app.store.list_full() if owner == uname)
                    app.users.delete(g.user, uname, request.form.get("motif", ""), n)
                    flash(trf("Compte « {u} » supprimé ({n} fiche(s) conservée(s)). La suppression est inscrite "
                              "dans l'historique.", u=uname, n=n), "ok")
                elif action == "create":
                    pwd = request.form.get("password") or generate_password()
                    app.users.create(uname, pwd, request.form.get("nom", ""), request.form.get("role", "agent"),
                                     request.form.get("zs", ""), request.form.get("niveau", "aire"),
                                     request.form.get("province", ""), request.form.get("aire", ""), provisoire=True)
                    new_pwd = (uname, pwd)
                elif action == "scope":
                    app.users.set_scope(uname, request.form.get("niveau", ""), request.form.get("province", ""),
                                        request.form.get("zs", ""), request.form.get("aire", ""))
                    flash(trf("Niveau du compte « {u} » modifié.", u=uname), "ok")
                elif action == "reset":
                    pwd = generate_password()
                    app.users.set_password(uname, pwd, provisoire=True)
                    new_pwd = (uname, pwd)
                elif action == "toggle":
                    u = app.users.get(uname)
                    if u.username == g.user.username:
                        raise ValueError(tr("Vous ne pouvez pas désactiver votre propre compte."))
                    app.users.update(uname, actif=not u.actif)
                elif action == "role":
                    u = app.users.get(uname)
                    if u.is_partenaire:
                        raise ValueError(tr("Un compte partenaire reste en consultation seule."))
                    app.users.update(uname, role="agent" if u.is_admin else "admin")
            except ValueError as exc:
                err = str(exc)
        counts = {}
        for _cid, _t, _u, owner in app.store.list_full():
            counts[owner] = counts.get(owner, 0) + 1
        from core.access import _same
        comptes = app.users.list()
        if g.user.is_admin_provincial and not g.user.is_super:
            comptes = [u for u in comptes if u.username == g.user.username or
                       (not u.is_admin and _same(u.province, g.user.province))]
        from collections import Counter as _C
        par_zone = _C((u.province or "?", u.zs) for u in comptes if u.actif and u.zs and not u.is_partenaire)
        par_zone = sorted(((p, z, n) for (p, z), n in par_zone.items()), key=lambda x: (pyramide.norm(x[0]), -x[2], x[1]))
        n_actifs = sum(1 for u in comptes if u.actif)
        return render_template("users.html", users=comptes, new_pwd=new_pwd, err=err, counts=counts,
                               par_zone=par_zone, n_actifs=n_actifs,
                               suggested=generate_password(), niveaux=NIVEAUX, suppressions=app.users.suppressions(),
                               super_admin=SUPER_ADMIN, provincial=g.user.is_admin_provincial and not g.user.is_super)

    # ------------------------------------------------------------------ cas
    @app.route("/")
    @login_required
    def home():
        """Accueil : quatre actions, sans liste (la liste est dans « Voir mes cas »)."""
        ex = mes_exemples()
        return render_template("accueil.html", n_cas=len(visible_rows()), n_brouillons=len(mes_brouillons()),
                               exemple=ex[0][0] if ex else None)

    @app.route("/cas")
    @login_required
    def cases():
        rows = visible_rows()
        acc = access()
        created = app.store.created_dates()
        f = {k: request.args.get(k, "").strip() for k in ("q", "agent", "province", "zs", "as", "tri", "ordre")}
        tri = f["tri"] if f["tri"] in SORTS else "updated"
        desc = (f["ordre"] != "asc") if f["ordre"] else tri in ("updated", "cree", "j0")
        q = f["q"].lower()
        opts = {"agent": set(), "province": set(), "zs": set(), "as": set()}
        items = []
        for cid, updated, owner, c in rows:
            opts["agent"].add(owner or "bureau")
            opts["province"].add(c.province or "?")
            if not f["province"] or (c.province or "?") == f["province"]:
                opts["zs"].add(c.zs or "?")
                if not f["zs"] or (c.zs or "?") == f["zs"]:
                    opts["as"].add(c.aire_sante or "?")
            if f["agent"] and (owner or "bureau") != f["agent"]:
                continue
            if f["province"] and (c.province or "?") != f["province"]:
                continue
            if f["zs"] and (c.zs or "?") != f["zs"]:
                continue
            if f["as"] and (c.aire_sante or "?") != f["as"]:
                continue
            blob = " ".join([c.titre_court(), c.code_cas, owner or "", c.zs, c.aire_sante, c.province, c.maladie]).lower()
            if q and q not in blob:
                continue
            items.append({"id": cid, "titre": c.titre_court(), "code": c.code_cas, "updated": (updated or "")[:16].replace("T", " "),
                          "owner": owner, "sub": f"{c.maladie} – {c.statut} – ZS {c.zs or '?'} ({c.aire_sante or '?'})", "province": c.province, "zs": c.zs, "as": c.aire_sante,
                          "j0": c.debut_symptomes.strftime("%d/%m/%Y") if c.debut_symptomes else "?", "statut": c.statut,
                          "j0_d": c.debut_symptomes, "cree": (created.get(cid) or "")[:16].replace("T", " "),
                          "edit": acc.can_edit(c, owner or ""), "mine": owner == g.user.username})

        def key(i):
            v = {"code": i["code"] or i["titre"], "j0": i["j0_d"]}.get(tri, i.get(tri))
            if v in (None, "", "?"):
                return (1, "")                      # valeurs inconnues toujours en fin de liste
            return (0, pyramide.norm(v) if isinstance(v, str) and tri not in ("cree", "updated") else v)
        known = sorted([i for i in items if key(i)[0] == 0], key=key, reverse=desc)
        items = known + [i for i in items if key(i)[0] == 1]
        opts = {k: sorted(v, key=str.lower) for k, v in opts.items()}
        args = {k: f[k] for k in ("q", "agent", "province", "zs", "as") if f[k]}
        onglet = request.args.get("onglet", "")
        onglet = onglet if onglet in ("brouillons", "exemples") else "cas"
        brouillons = [(cid, upd, c) for cid, upd, own, c in mes_brouillons()]
        exemples = [(cid, upd, c) for cid, upd, own, c in mes_exemples()]
        # pages de 20 fiches (« Précédent », numéros, « Suivant »)
        par_page = 20
        n_filtres = len(items)
        pages = max(1, -(-n_filtres // par_page))
        try:
            page = min(pages, max(1, int(request.args.get("page", "1"))))
        except ValueError:
            page = 1
        items = items[(page - 1) * par_page: page * par_page]
        args_page = dict(args, **{k: f[k] for k in ("tri", "ordre") if f[k]})
        n_comptes_zs = None
        if f["zs"]:
            from core.access import _same as _meme
            n_comptes_zs = sum(1 for u in app.users.list() if u.actif and _meme(u.zs, f["zs"]))
        return render_template("cases.html", items=items, q=f["q"], f=f, opts=opts, total=len(rows),
                               tri=tri, desc=desc, sorts=SORTS, args=args, brouillons=brouillons,
                               exemples=exemples, onglet=onglet, page=page, pages=pages, n_filtres=n_filtres,
                               par_page=par_page, args_page=args_page, n_comptes_zs=n_comptes_zs)

    # ------------------------------------------------- analyses multi-cas (limitées au périmètre du compte)
    def _selection(niveau: str):
        rows = visible_rows()
        f = {k: request.args.get(k, "").strip() for k in ("province", "zs", "as")}
        tree: dict = {}
        for _cid, _u, _o, c in rows:
            tree.setdefault(c.province or "?", {}).setdefault(c.zs or "?", set()).add(c.aire_sante or "?")
        sel = [(cid, c) for cid, _u, _o, c in rows
               if (not f["province"] or (c.province or "?") == f["province"])
               and (not f["zs"] or (c.zs or "?") == f["zs"])
               and (niveau != "as" or not f["as"] or (c.aire_sante or "?") == f["as"])]
        ready = bool(f["zs"]) and (niveau != "as" or bool(f["as"]))
        place = (trf("AS {a} (ZS {z})", a=f['as'].upper(), z=f['zs'].upper()) if niveau == "as"
                 else trf("ZS {z}", z=f['zs'].upper())) if ready else ""
        return f, tree, sel, ready, place

    @app.route("/analyse/lieux/<niveau>")
    @login_required
    def frequent_places(niveau):
        from core.lieux import case_label, frequentes
        if niveau not in ("zs", "as"):
            abort(404)
        f, tree, sel, ready, place = _selection(niveau)
        min_cas = max(1, min(10, request.args.get("min", 2, type=int)))
        lieux = frequentes([c for _, c in sel], min_cas=min_cas) if ready else []
        ids = {id(c): cid for cid, c in sel}
        rows = [{"nom": L.nom, "n": L.n_cas, "visites": L.visites, "risque": L.risque,
                 "fill": theme.soft(theme.risk_color(L.risque)), "ink": theme.ink_on(theme.soft(theme.risk_color(L.risque))),
                 "periode": (f"{L.debut:%d/%m/%Y}" + (f" → {L.fin:%d/%m/%Y}" if L.fin and L.fin != L.debut else "")) if L.debut else "?",
                 "aires": ", ".join(f"{a} ({n})" for a, n in L.aires.most_common()),
                 "cas": [{"id": ids.get(id(c)), "label": case_label(c)} for c in L.cas],
                 "types": ", ".join(tr(t) for t, _ in L.types.most_common(3))} for L in lieux]
        nmax = max((r["n"] for r in rows), default=1)
        qs = request.query_string.decode()
        return render_template("lieux.html", niveau=niveau, f=f, tree={k: {z: sorted(a) for z, a in v.items()} for k, v in tree.items()},
                               ready=ready, place=place, rows=rows, nmax=nmax, ncas=len(sel), min_cas=min_cas, qs=qs)

    @app.route("/analyse/lieux/<niveau>/<vue>")
    @login_required
    def frequent_places_visual(niveau, vue):
        from render import frequentes
        f, tree, sel, ready, place = _selection(niveau)
        vues = ("classement", "reseau", "communs")
        if niveau not in ("zs", "as") or vue.removesuffix(".svg") not in vues or not ready:
            abort(404)
        cases_ = [c for _, c in sel]
        min_cas = max(1, min(10, request.args.get("min", 2, type=int)))
        if vue.startswith("classement"):
            svg = frequentes.render_svg(cases_, trf("LIEUX LES PLUS FRÉQUENTÉS | {place}", place=place), min_cas)
        elif vue.startswith("communs"):
            svg = common_places.render_svg(cases_, None, place)
        else:
            svg = dashboard.render_svg(cases_, titre=trf("CAS RELIÉS PAR LES LIEUX FRÉQUENTÉS | {place}", place=place))
        if vue.endswith(".svg"):
            name = re.sub(r"[^A-Za-z0-9]+", "_", f"Lieux_{place}").strip("_") + ".svg"
            return send_file(io.BytesIO(svg.encode("utf-8")), as_attachment=True, download_name=name, mimetype="image/svg+xml")
        resp = Response(H.render_svg_page(svg, tr("Lieux fréquentés"), assets="/assets/"), mimetype="text/html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/analyse/zones")
    @login_required
    def zones_page():
        """Catégories des zones de santé, alertes « nouveau foyer » et délais (périmètre du compte)."""
        from core import indicateurs as IND
        prov = request.args.get("province", "").strip()
        try:
            ref = date.fromisoformat(request.args.get("ref", "")) if request.args.get("ref") else date.today()
        except ValueError:
            ref = date.today()
        allc = visible_cases()
        provinces = sorted({c.province for c in allc if c.province}, key=pyramide.norm)
        cases_ = [c for c in allc if not prov or pyramide.norm(c.province) == pyramide.norm(prov)]
        zs = IND.zones(cases_, ref)
        al = [a for a in IND.alertes_foyers(cases_) if (ref - a.quand).days <= 60 and a.quand <= ref]
        return render_template("zones.html", zones=zs, alertes=al, stats=IND.delais(cases_), ref=ref, prov=prov,
                               expo=IND.expositions(cases_),
                               provinces=provinces, ncas=len(cases_), cats=IND.config()["categories"],
                               seuil=IND.config().get("jours_foyer", 21))

    # ------------------------------------------------- riposte : indicateurs, courbe, actions, échanges
    def _filtres_riposte():
        prov = request.args.get("province", "").strip()
        per = request.args.get("periode", "21")
        periode = int(per) if per.isdigit() and int(per) > 0 else None
        try:
            ref = date.fromisoformat(request.args.get("ref", "")) if request.args.get("ref") else date.today()
        except ValueError:
            ref = date.today()
        allc = visible_cases()
        provinces = sorted({c.province for c in allc if c.province}, key=pyramide.norm)
        return allc, prov, periode, ref, provinces

    @app.route("/riposte/indicateurs")
    @login_required
    def riposte_indicateurs():
        """Indicateurs clés (OMS) et courbe épidémique, dans le périmètre du compte."""
        from core import riposte as RIP
        allc, prov, periode, ref, provinces = _filtres_riposte()
        tous = RIP.filtrer(allc, None, ref, prov)
        recents = RIP.filtrer(allc, periode, ref, prov)
        cb = RIP.courbe(tous)
        return render_template("riposte.html", frag=RIP.html_indicateurs(RIP.indicateurs(recents)),
                               repro=RIP.reproduction(tous, ref),
                               courbe=RIP.courbe_svg(cb), cb=cb, prov=prov, periode=periode, ref=ref,
                               provinces=provinces, n_tous=len(tous), n_recents=len(recents))

    @app.route("/riposte/actions")
    @login_required
    def riposte_actions():
        """Actions proposées sur les fiches : responsable, échéance, retard."""
        from core import riposte as RIP
        allc, prov, _periode, ref, provinces = _filtres_riposte()
        toutes = request.args.get("toutes") == "1"
        items = RIP.actions_ouvertes(RIP.filtrer(allc, None, ref, prov), ref, toutes)
        return render_template("actions.html", frag=RIP.html_actions(items, lambda c: url_for("editor", cid=c.id)),
                               bilan=RIP.bilan_actions(items), prov=prov, provinces=provinces, toutes=toutes)

    # ------------------------------------------------ E-Mapping DRC 2.0 : analyses et espaces des piliers
    def cas_reels():
        return [c for c in visible_cases() if not c.exemple() and (c.code_cas or "").strip()]

    @app.route("/analyse/goulots")
    @login_required
    def analyse_goulots():
        from core import coordination as CO
        return render_template("pilier.html", P=CO.goulots(cas_reels()))

    @app.route("/analyse/concordance")
    @login_required
    def analyse_concordance():
        from core import coordination as CO
        from core import dhis2 as DH
        return render_template("concordance.html", P=CO.concordance(cas_reels()), dh=DH.charger(), etat=DH.ETAT,
                               jeton=bool(DH.jeton()))

    @app.route("/analyse/concordance/synchroniser", methods=["POST"])
    @login_required
    def analyse_concordance_sync():
        from core import dhis2 as DH
        if not DH.jeton():
            flash(tr("Connexion à l'API DHIS2 non configurée sur ce serveur."), "err")
        elif not DH.lancer_synchronisation():
            flash(tr("Une synchronisation est déjà en cours."), "err")
        return redirect(url_for("analyse_concordance"))

    @app.route("/analyse/concordance/importer", methods=["POST"])
    @login_required
    def analyse_concordance_import():
        from core import dhis2 as DH
        tmp = data_dir() / "exports" / f"dhis2_{secrets.token_hex(6)}"
        tmp.mkdir(parents=True, exist_ok=True)
        chemins = []
        try:
            for f in request.files.getlist("fichiers")[:4]:
                ext = Path(f.filename or "").suffix.lower()
                if ext not in (".csv", ".xlsx"):
                    raise ValueError(tr("Formats acceptés : .csv et .xlsx exportés de DHIS2."))
                p = tmp / f"f{len(chemins)}{ext}"
                f.save(str(p))
                chemins.append(p)
            if not chemins:
                raise ValueError(tr("Aucun fichier choisi."))
            d = DH.importer_fichiers(chemins)
            flash(trf("Données DHIS2 importées : {n_ll} alertes, {n_ct} contacts.", n_ll=d["n_ll"], n_ct=d["n_contacts"]), "ok")
        except (ValueError, StopIteration, KeyError) as exc:
            flash(trf("Import impossible : {e}", e=str(exc) or tr("colonnes attendues absentes")), "err")
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)           # rien n'est gardé : les exports contiennent des noms
        return redirect(url_for("analyse_concordance"))

    @app.route("/analyse/concordance.xlsx")
    @login_required
    def analyse_concordance_xlsx():
        from core import dhis2 as DH
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.xlsx"
        DH.export_xlsx(cas_reels(), out, g.user.perimetre)
        return _send_and_delete(out, f"Concordance_Mapping_DHIS2_{date.today():%Y%m%d}.xlsx")

    @app.route("/riposte/vaccination")
    @login_required
    def riposte_vaccination():
        from core import coordination as CO
        return render_template("pilier.html", P=CO.vaccination(cas_reels()))

    @app.route("/riposte/psychosocial")
    @login_required
    def riposte_psychosocial():
        from core import coordination as CO
        return render_template("pilier.html", P=CO.psychosocial(cas_reels()))

    @app.route("/riposte/services-essentiels")
    @login_required
    def riposte_services():
        from core import coordination as CO
        return render_template("pilier.html", P=CO.services(cas_reels()))

    @app.route("/riposte/poe-poc", methods=["GET", "POST"])
    @login_required
    def riposte_poe():
        from core import coordination as CO
        from core import poe as POE
        if request.method == "POST":
            try:
                if request.form.get("action") == "supprimer":
                    POE.supprimer(request.form.get("rid", ""))
                    flash(tr("Rapport supprimé."), "ok")
                else:
                    POE.ajouter(request.form, g.user.username)
                    flash(tr("Rapport journalier enregistré."), "ok")
            except ValueError as exc:
                flash(trf("Rapport non enregistré : {e}", e=tr(str(exc))), "err")
            return redirect(url_for("riposte_poe"))
        rapports = POE.charger()
        return render_template("poe.html", P=CO.poe_poc(rapports, cas_reels()), peut_saisir=True,
                               aujourdhui=date.today().isoformat(),
                               points=sorted({r.get("point", "") for r in rapports if r.get("point")}),
                               derniers=sorted(rapports, key=lambda r: r.get("date", ""), reverse=True)[:10])

    @app.route("/riposte/carte", methods=["GET", "POST"])
    @login_required
    def riposte_carte():
        """Carte des cas : GPS de la fiche, sinon coordonnées de l'aire de santé, sinon centre de la ZS."""
        from core import carte as CARTE
        if request.method == "POST":
            if not (g.user.is_admin or g.user.niveau == "national"):
                abort(403)
            gp = request.files.get("contours")
            if gp and gp.filename:
                from core import geo as GEO
                tmp = data_dir() / "exports" / f"contours_{secrets.token_hex(4)}.gpkg"
                gp.save(str(tmp))
                try:
                    out, n = GEO.importer_gpkg(tmp)
                    flash(f"Contours importés : {n} aires de santé ({out.name}).", "ok")
                except Exception as exc:
                    flash(f"GeoPackage illisible : {exc}", "err")
                finally:
                    tmp.unlink(missing_ok=True)
                return redirect(url_for("riposte_carte"))
            f = request.files.get("coordonnees")
            n = CARTE.enregistrer(f.read().decode("utf-8", "replace")) if f else 0
            flash(f"{n} aire(s) de santé avec coordonnées enregistrée(s)." if n else
                  "Aucune coordonnée valide : colonnes attendues province;zone_sante;aire_sante;latitude;longitude.",
                  "ok" if n else "err")
            return redirect(url_for("riposte_carte"))
        allc, prov, periode, ref, provinces = _filtres_riposte()
        from core import riposte as RIP
        cases_ = RIP.filtrer(allc, periode, ref, prov)
        from core import geo as GEO
        # trois niveaux : nationale (provinces) › province (zones de santé) › zone de santé (aires)
        zs_carte = request.args.get("zs", "").strip()
        niveau = request.args.get("niveau") or ("province" if prov else "national")
        if niveau not in ("national", "province", "zone") or (niveau != "national" and not prov):
            niveau = "national"
        if niveau == "zone" and not zs_carte:
            niveau = "province"
        ct = CARTE.construire(cases_)

        def lien(n, p, z):
            return url_for("riposte_carte", niveau=n, province=p, zs=z or None, periode=periode or 0)
        N = GEO.niveaux()
        return render_template("carte.html", svg=CARTE.svg(ct, ref, niveau=niveau, province=prov, zs=zs_carte, lien=lien),
                               carte=ct, prov=prov, periode=periode, ref=ref, provinces=provinces, n=len(cases_),
                               niveau=niveau, province_carte=prov, zs_carte=zs_carte,
                               geo_provinces=[p["p"] for p in N["provinces"]],
                               n_aires=sum(z.get("n_aires", 0) for z in N["zones"]), n_zones=len(N["zones"]))

    @app.route("/riposte/reunion")
    @login_required
    def riposte_reunion():
        """Diaporama du briefing : chiffres, courbe, alertes, actions en retard, nouveaux cas (mapping)."""
        from core import indicateurs as IND
        from core import riposte as RIP
        allc, prov, _periode, ref, _provinces = _filtres_riposte()
        jours = request.args.get("depuis", "1")
        jours = int(jours) if jours.isdigit() else 1
        tous = RIP.filtrer(allc, None, ref, prov)
        crees = app.store.created_dates()
        nouveaux = []
        for c in tous:
            d, _ = IND.date_notification(c)
            cr = (crees.get(c.id) or "")[:10]
            if (d and 0 <= (ref - d).days <= jours) or (cr and 0 <= (ref - date.fromisoformat(cr)).days <= jours):
                nouveaux.append(c)
        ind = [i for i in RIP.indicateurs(RIP.filtrer(allc, 21, ref, prov)) if i.statut == "alerte"]
        al = [a for a in IND.alertes_foyers(tous) if 0 <= (ref - a.quand).days <= 21]
        acts = [a for a in RIP.actions_ouvertes(tous, ref) if a.retard]
        zones = [z for z in IND.zones(tous, ref) if z.cat.get("num") in (1, 2)]
        return render_template("reunion.html", nouveaux=nouveaux, ind=ind, alertes=al, actions=acts, zones=zones,
                               courbe=RIP.courbe_svg(RIP.courbe(tous)), ref=ref, jours=jours, prov=prov,
                               n_tous=len(tous), n_deces=sum(1 for c in tous if c.issue == "Décès"))

    @app.route("/tableau-de-bord")
    @login_required
    def tableau_bord():
        """Tableau de bord de la riposte (super-administrateurs) : indicateurs, alertes, actions, contacts, qualité."""
        from core import piliers as PIL
        from core import tableau_bord as TB
        from core.access import _same
        allc = visible_cases()
        fin = date.today()
        try:
            fin = date.fromisoformat(request.args.get("fin", "")) if request.args.get("fin") else fin
            debut = (date.fromisoformat(request.args["debut"]) if request.args.get("debut")
                     else fin - timedelta(days=27))
        except ValueError:
            flash(tr("Dates invalides : la période par défaut (4 dernières semaines) est affichée."), "err")
            fin = date.today()
            debut = fin - timedelta(days=27)
        if fin < debut:
            debut, fin = fin, debut
        prov = request.args.get("province", "").strip()
        zs = request.args.get("zs", "").strip()
        pil = request.args.get("pilier", "").strip()
        pil = pil if pil in theme.PILIERS else ""
        provinces = sorted({c.province for c in allc if c.province}, key=pyramide.norm)
        zones = sorted({c.zs for c in allc if c.zs and (not prov or _same(c.province, prov))}, key=pyramide.norm)
        if zs and zs not in zones:
            zs = ""
        n_brouillons = sum(1 for _i, _u, _o, c in app.store.brouillons()
                           if not c.exemple() and (not prov or _same(c.province, prov)))
        # filtres croisés de la vue d'ensemble (aire de santé, statut, risque, lien) : appliqués à toute la page
        from core import vue_ensemble as VE
        aires = sorted({c.aire_sante for c in allc if c.aire_sante and (not zs or _same(c.zs, zs))
                        and (not prov or _same(c.province, prov))}, key=pyramide.norm)
        fx = {k: request.args.get(k, "").strip() for k in ("as", "statut", "risque", "lien")}
        if fx["as"] not in aires:
            fx["as"] = ""
        perimetre_complet = allc
        allc = VE.filtrer(allc, fx["as"], fx["statut"], fx["risque"], fx["lien"])
        tb = TB.construire(allc, debut, fin, prov, zs, pil, n_brouillons)
        from core import alertes_suivi as AS
        AS.appliquer(tb.groupes, AS.etats(app.store))
        resolues = AS.resolues_depuis(app.store, 7)
        base = [c for c in allc if not zs or _same(c.zs, zs)]
        matrice = PIL.construire(base, debut, fin, prov, None, g.user.perimetre, app.store.created_dates(), n_brouillons)
        cas_vue = TB.selection(allc, debut, fin, prov, zs)
        niveau = ("zone", prov or (cas_vue[0].province if cas_vue else ""), zs) if zs else (
            ("province", prov, "") if prov else ("national", "", ""))
        vue = VE.construire(cas_vue, debut, fin, perimetre_complet, niveau)
        from core import coordination as CO
        cc = CO.command_center([c for c in cas_vue if not c.exemple()])
        ca = CO.centre_actions([c for c in cas_vue if not c.exemple()], pilier=request.args.get("pilier_ca", "").strip())
        focus = request.args.get("focus", "")
        return render_template("tableau_bord.html", tb=tb, TB=TB, matrice=matrice, cc=cc, ca=ca, provinces=provinces, zones=zones,
                               resolues=resolues, vue=vue, VE=VE, aires=aires, fx=fx,
                               focus=focus if focus in vue.focus else "", maintenant=datetime.now(),
                               statuts=theme.ISSUE_CHOICES, risques=["Très élevé", "Élevé", "Modéré", "Faible", "Inconnu"],
                               piliers=theme.PILIERS, piliers_rapport=PIL.PILIERS_RAPPORT,
                               svg_semaines=TB.svg_semaines(tb.semaines))

    SOUS_TITRES = {"strategique": "Situation de la riposte MVE 17 en un coup d'œil",
                   "couverture": "Collecte, complétude et couverture des mappings par zone de santé",
                   "dynamique": "Évolution des cas, tendances et détection précoce des résurgences",
                   "parcours": "Du premier signe à l'issue : délais, isolement et décès",
                   "chaines": "Identification et suivi des liens épidémiologiques entre les cas",
                   "contacts": "Listing, suivi des contacts et concordance avec DHIS2",
                   "actions": "Actions ouvertes sur les fiches et priorités opérationnelles",
                   "geo": "Répartition géographique et délai depuis le dernier cas",
                   "mobilite": "Déplacements des cas pendant la période contagieuse",
                   "pci": "Lieux d'exposition, décontamination et infections en structure de soins",
                   "clinique": "Âge, sexe, symptômes par phase et létalité",
                   "qualite": "Fiabilité des données sur lesquelles reposent les décisions"}

    @app.route("/tableau-de-bord/<vue>")
    @login_required
    def tableaux_vue(vue):
        """Les 12 tableaux de bord (sous-menus de « Tableau de bord ») : calculés en direct sur les fiches du périmètre."""
        if vue not in TBX.CLES:
            abort(404)
        from core import dhis2 as DH
        from core.access import _same
        tous = [c for c in visible_cases() if not c.exemple()]
        def jour(c):
            return c.date_confirmation or c.date_notification or c.debut_symptomes
        dates = [jour(c) for c in tous if jour(c)]
        fin = date.today()
        try:
            fin = date.fromisoformat(request.args["fin"]) if request.args.get("fin") else fin
            debut = (date.fromisoformat(request.args["debut"]) if request.args.get("debut")
                     else (min(dates) if dates else fin - timedelta(days=90)))
        except ValueError:
            debut, fin = (min(dates) if dates else date.today() - timedelta(days=90)), date.today()
        if fin < debut:
            debut, fin = fin, debut
        prov = request.args.get("province", "").strip()
        zs = request.args.get("zs", "").strip()
        provinces = sorted({c.province for c in tous if c.province}, key=pyramide.norm)
        zones = sorted({c.zs for c in tous if c.zs and (not prov or _same(c.province, prov))}, key=pyramide.norm)
        cas = [c for c in tous if (not prov or _same(c.province, prov)) and (not zs or _same(c.zs, zs))
               and (not jour(c) or debut <= jour(c) <= fin)]
        D = TBX.construire(cas, ref=min(fin, date.today()))
        cartes = {"nat": "", "prov": []}
        if vue in ("strategique", "geo") and cas:
            cartes = TBX.cartes(cas, ref=min(fin, date.today()), province=prov,
                                lien=lambda niveau, p="", z="": url_for("tableaux_vue", vue="geo", province=p, zs=z))
        titre, ico = next((l, i) for k, l, i in TBX.VUES if k == vue)
        dh = DH.charger()
        qs = {k: v for k, v in (("province", prov), ("zs", zs), ("debut", request.args.get("debut", "")),
                                ("fin", request.args.get("fin", ""))) if v}
        return render_template("tableaux.html", D=D, cartes=cartes, vue=vue, titre=titre, ico=ico, sous_titre=SOUS_TITRES[vue],
                               provinces=provinces, zones=zones, province=prov, zs=zs, debut=debut, fin=fin, filtres_qs=qs,
                               dh_maj=(dh["maj"].replace("T", " à ") if dh else ""))

    @app.route("/tableau-de-bord/rapport-kpi")
    @login_required
    def rapport_kpi():
        """Rapport d'évaluation des KPI (PowerPoint) : période choisie au calendrier, province et zone de santé."""
        from core import rapport_kpi as RK
        from core.access import _same
        tous = [c for c in visible_cases() if not c.exemple()]
        dates = [RK.jour(c) for c in tous if RK.jour(c)]
        prov = request.args.get("province", "").strip()
        zs = request.args.get("zs", "").strip()
        provinces = sorted({c.province for c in tous if c.province}, key=pyramide.norm)
        zones = sorted({c.zs for c in tous if c.zs and (not prov or _same(c.province, prov))}, key=pyramide.norm)
        fin = date.today()
        try:
            fin = date.fromisoformat(request.args["fin"]) if request.args.get("fin") else fin
            debut = date.fromisoformat(request.args["debut"]) if request.args.get("debut") else fin - timedelta(days=13)
        except ValueError:
            flash(tr("Choisissez une date de début et une date de fin."), "err")
            return redirect(url_for("rapport_kpi"))
        if fin < debut:
            debut, fin = fin, debut
        if request.args.get("generer") != "1":
            return render_template("rapport_kpi.html", provinces=provinces, zones=zones, province=prov, zs=zs,
                                   debut=debut, fin=fin, premier=(min(dates).isoformat() if dates else ""),
                                   cibles=RK.cibles(), defs=RK.DEFS, piliers=dict(RK.PILIERS))
        cas = [c for c in tous if (not prov or _same(c.province, prov)) and (not zs or _same(c.zs, zs))]
        rap = RK.construire(cas, debut, fin, g.user.perimetre, prov, zs)
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.pptx"
        out.parent.mkdir(parents=True, exist_ok=True)
        RK.rapport_pptx(rap, out)
        lieu = "".join(ch for ch in (zs or prov) if ch.isalnum() or ch in "-_")
        nom = f"Rapport_KPI_MVE{'_' + lieu if lieu else ''}_{debut:%Y-%m-%d}_au_{fin:%Y-%m-%d}.pptx"
        return _send_and_delete(out, nom)

    @app.route("/tableau-de-bord/alerte", methods=["POST"])
    @login_required
    def tableau_bord_alerte():
        """Je m'en occupe / marquer résolue : état d'un cas en alerte (super-administrateurs)."""
        from core import alertes_suivi as AS
        from core import tableau_bord as TB
        c = get_case(request.form.get("cid", ""))
        action = request.form.get("action", "")
        etat = {"prendre": "prise", "resoudre": "resolue"}.get(action)
        if not etat:
            abort(400)
        textes = [a.texte.rstrip(". ") for a in TB.ligne_cas(c, date.today()).alertes]
        AS.marquer(app.store, c.id, etat, g.user.username, textes, TB._code(c), request.form.get("note", ""))
        flash(tr("Cas pris en charge : " if etat == "prise" else "Cas marqué résolu : ") + TB._code(c), "ok")
        retour = request.form.get("retour", "")
        return redirect(url_for("tableau_bord") + ("?" + retour if retour and "//" not in retour else ""))

    @app.route("/rapports")
    @login_required
    def rapports_page():
        """Rapports par pilier (super-administrateurs) : période, province, piliers, Word ou PowerPoint."""
        from core import piliers as PIL
        allc = visible_cases()
        provinces = sorted({c.province for c in allc if c.province}, key=pyramide.norm)
        fin = date.today()
        return render_template("rapports.html", provinces=provinces, piliers=PIL.PILIERS_RAPPORT,
                               debut=(fin - timedelta(days=13)).isoformat(), fin=fin.isoformat())

    @app.route("/rapports/generer")
    @login_required
    def rapports_generer():
        from core import piliers as PIL
        from core import rapport_rendu as RR
        try:
            debut = date.fromisoformat(request.args.get("debut", ""))
            fin = date.fromisoformat(request.args.get("fin", ""))
        except ValueError:
            flash(tr("Choisissez une date de début et une date de fin."), "err")
            return redirect(url_for("rapports_page"))
        if fin < debut:
            debut, fin = fin, debut
        prov = request.args.get("province", "").strip()
        choix = [k for k in request.args.getlist("pilier") if k in dict(PIL.PILIERS_RAPPORT)]
        if not choix:
            flash(tr("Cochez au moins un pilier."), "err")
            return redirect(url_for("rapports_page"))
        allc = visible_cases()
        from core.access import _same
        n_brouillons = sum(1 for _i, _u, _o, c in app.store.brouillons()
                           if not c.exemple() and (not prov or _same(c.province, prov)))
        rap = PIL.construire(allc, debut, fin, prov, choix, g.user.perimetre, app.store.created_dates(), n_brouillons)
        fmt = "pptx" if request.args.get("format") == "pptx" else "docx"
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.{fmt}"
        (RR.rapport_pptx if fmt == "pptx" else RR.rapport_docx)(rap, out)
        suffixe = ("_" + "".join(ch for ch in prov if ch.isalnum() or ch in "-_")) if prov else ""
        nom = f"Rapport_piliers_MVE{suffixe}_{debut:%Y-%m-%d}_au_{fin:%Y-%m-%d}.{fmt}"
        return _send_and_delete(out, nom)

    @app.route("/donnees/pyramide", methods=["GET", "POST"])
    @login_required
    def donnees_pyramide():
        """Liste fermée des structures sanitaires : seul le super-administrateur ajoute une aire de santé manquante."""
        if not g.user.is_super:
            abort(403)
        pyr = pyramide.get()
        if request.method == "POST":
            prov, zs, aire = (request.form.get(k, "").strip() for k in ("province", "zs", "aire"))
            aire = " ".join(aire.split())[:80]
            if not (prov and zs and aire):
                flash(tr("Choisissez la province et la zone de santé, puis tapez le nom de l'aire de santé."), "err")
            elif pyr.hors_liste(prov, zs):
                flash(tr("Province ou zone de santé inconnue."), "err")
            elif not pyr.hors_liste(prov, zs, aire):
                flash(trf("L'aire de santé « {a} » existe déjà dans la zone de santé {z}.", a=aire, z=zs), "err")
            else:
                pyr.remember(prov, zs, aire)
                log.info("Aire de santé ajoutée à la pyramide par %s : %s / %s / %s", g.user.username, prov, zs, aire)
                flash(trf("Aire de santé « {a} » ajoutée à la zone de santé {z} : elle apparaît maintenant dans les menus.",
                          a=aire, z=zs), "ok")
            return redirect(url_for("donnees_pyramide"))
        return render_template("pyramide.html", ajouts=list(reversed(pyramide.ajouts())))

    # ------------------------------------------- Laboratoire (super-administrateurs seulement)
    LABO_VUES = ("operations", "tableau", "ensemble", "lieux", "tendances", "recus", "analyses", "positifs", "encours", "cte", "cartes")

    def _labo_contexte():
        """Données et filtres de la page Laboratoire : période (du, au), province, niveau de carte."""
        from core import labo as LB
        tous = LB.tous()
        prov = request.args.get("province", "").strip()
        zone = request.args.get("zone", "").strip() if prov else ""
        recs = LB.filtrer(tous, prov, zone) if prov else tous
        d0, d1 = LB.bornes(tous)
        periode = request.args.get("periode") or ("tout" if request.args.get("vue") in ("tendances", "cte") else "jour")

        def _d(k):
            try:
                return date.fromisoformat(request.args.get(k, ""))
            except ValueError:
                return None
        du, au = _d("du"), _d("au")
        if d1 and not (du and au):
            au = d1
            du = {"jour": d1, "7": d1 - timedelta(days=6), "30": d1 - timedelta(days=29)}.get(periode, d0)
        if du and au and du > au:
            du, au = au, du
        provinces = sorted({r.province for r in tous if r.province})
        return LB, tous, recs, prov, du, au, periode, d0, d1, provinces

    def _labo_niveau(prov):
        niveau = request.args.get("niveau") or ("province" if prov else "national")
        prov_c = request.args.get("pc", "").strip() or prov
        zs_c = request.args.get("zs", "").strip()
        if niveau not in ("national", "province", "zone") or (niveau != "national" and not prov_c):
            niveau = "national"
        if niveau == "zone" and not zs_c:
            niveau = "province"
        return niveau, prov_c, zs_c

    def _labo_diapos(vue, recs, du, au, prov, ind="recus"):
        from render import labo_visuels as LV
        zone = request.args.get("zone", "").strip() if prov else ""
        portee = " • ".join(x for x in (prov, (tr("ZS") + " " + zone) if zone else "") if x)
        if vue == "operations":
            return LV.operations_diapos(recs, du, au, portee, prov)
        if vue == "tableau":
            return LV.tableau_svgs(recs, du, au)
        if vue == "ensemble":
            return [LV.ensemble_svg(recs, du, au, portee)]
        if vue == "lieux":
            return LV.lieux_svgs(recs, du, au, portee)
        if vue == "tendances":
            return LV.tendances_svgs(recs, du, au, portee, prov)
        if vue == "cte":
            return [LV.cte_svg(recs, du, au, portee)]
        if vue in ("recus", "analyses", "positifs", "encours"):
            return [LV.bloc_svg(recs, vue, du, au, portee)]
        if vue == "cartes":
            niveau, pc, zc = _labo_niveau(prov)
            if request.args.get("ind") in ("recus", "analyses", "positifs", "encours"):
                return [LV.carte_svg(recs, request.args["ind"], du, au, niveau, pc, zc)]
            return [LV.carte_multiples(recs, du, au, niveau, pc, zc)]
        return [s for _k, s in LV.toutes_les_diapos(recs, du, au, portee, prov)]

    @app.route("/laboratoire")
    @login_required
    def laboratoire():
        if not g.user.is_super:
            abort(403)
        LB, tous, recs, prov, du, au, periode, d0, d1, provinces = _labo_contexte()
        vue = request.args.get("vue", "tableau")
        vue = vue if vue in LABO_VUES else "tableau"
        ind = request.args.get("ind", "")
        ind = ind if ind in LB.INDICATEURS else ""
        niveau, pc, zc = _labo_niveau(prov)
        svgs = []
        if du and au:
            from render import labo_visuels as LV
            base = {k: v for k, v in request.args.items() if k not in ("niveau", "pc", "zs")}

            def lien(n, p_, z_):
                return url_for("laboratoire", **{**base, "vue": "cartes", "niveau": n, "pc": p_, "zs": z_ or None})
            if vue == "cartes":
                svgs = ([LV.carte_svg(recs, ind, du, au, niveau, pc, zc, lien=lien)] if ind else
                        [LV.carte_multiples(recs, du, au, niveau, pc, zc)])
            else:
                svgs = _labo_diapos(vue, recs, du, au, prov)
        tot = LB.tableau(recs, du, au)[1] if du and au else None
        zones = sorted({r.zs for r in LB.filtrer(tous, prov) if r.zs}) if prov else []
        return render_template("laboratoire.html", vue=vue, svgs=svgs, du=du, au=au, d0=d0, d1=d1, periode=periode,
                               prov=prov, provinces=provinces, zone=request.args.get("zone", "") if prov else "",
                               zones=zones, ind=ind, niveau=niveau, pc=pc, zc=zc, tot=tot,
                               journal=LB.journal()[:15], jours_agregats=LB.jours_agregats(),
                               listes=LB.listes_resume(), sites_labo=LB.noms_sites(),
                               a_liste=any(r.source == "liste" for r in tous), n=sum(r.n for r in tous),
                               n_jours=len({r.recu for r in tous}))

    @app.route("/laboratoire/televerser", methods=["POST"])
    @login_required
    def laboratoire_televerser():
        if not g.user.is_super:
            abort(403)
        from core import labo as LB
        try:
            jour = date.fromisoformat(request.form.get("jour", "").strip())
        except ValueError:
            jour = None
        fichiers = [f for f in request.files.getlist("fichiers") if f and f.filename]
        if not fichiers:
            flash(tr("Choisissez au moins un fichier (PDF, Excel ou CSV)."), "err")
            return redirect(url_for("laboratoire"))
        labo = request.form.get("labo", "").strip()
        if labo and labo not in LB.noms_sites():
            labo = ""
        for f in fichiers:
            nom = f.filename
            try:
                lu = LB.lire_fichier(nom, f.read(), jour, labo)
                res = LB.enregistrer(lu, nom, g.user.username)
            except Exception as exc:          # fichier illisible : message clair, rien n'est enregistré
                log.warning("Laboratoire : %s illisible (%s)", nom, exc)
                flash(trf("{f} : {m}", f=nom, m=str(exc) if isinstance(exc, ValueError) else tr("fichier illisible.")),
                      "err")
                continue
            log.info("Laboratoire : %s déposé par %s (%s)", nom, g.user.username, lu["sorte"])
            if lu["sorte"] == "agregat":
                msg = trf("{f} : tableau du {d} lu ({s} sites, {n} échantillons).", f=nom, d=res["jour"],
                          s=res["sites"], n=res["echantillons"])
                ec = lu["info"].get("ecarts") or []
                if ec:
                    msg += " " + trf("Totaux à vérifier pour : {s}.", s=", ".join(ec[:8]))
                tg = lu["info"].get("total_general")
                if tg is not None and tg != res["echantillons"]:
                    msg += " " + trf("Attention : le total général du fichier ({a}) diffère de la somme des sites ({b}).",
                                     a=tg, b=res["echantillons"])
            else:
                msg = trf("{f} : liste linéaire lue ({n} échantillons, du {a} au {b}).", f=nom, n=res["lignes"],
                          a=res["du"], b=res["au"])
                msg += " " + (trf("Laboratoire : {l} (remplace ses lignes des tableaux agrégés sur ces jours).", l=res["labo"])
                              if res.get("labo") else
                              tr("Laboratoire non reconnu : la liste remplace tous les tableaux agrégés sur ces jours. "
                                 "Choisissez le laboratoire au téléversement pour l'éviter."))
                if lu["info"].get("sans_date"):
                    msg += " " + trf("{n} ligne(s) sans date ignorée(s).", n=lu["info"]["sans_date"])
            flash(msg, "ok")
        return redirect(url_for("laboratoire"))

    @app.route("/laboratoire/supprimer", methods=["POST"])
    @login_required
    def laboratoire_supprimer():
        if not g.user.is_super:
            abort(403)
        from core import labo as LB
        if "liste" in request.form:
            lab = request.form.get("liste", "")
            if LB.supprimer_liste(lab):
                log.info("Laboratoire : liste linéaire %r supprimée par %s", lab, g.user.username)
                flash(trf("Liste linéaire {l} supprimée.", l=lab or tr("sans laboratoire")), "ok")
            return redirect(url_for("laboratoire"))
        j = request.form.get("jour", "")
        if LB.supprimer_jour(j):
            log.info("Laboratoire : tableau du %s supprimé par %s", j, g.user.username)
            flash(trf("Tableau du {d} supprimé.", d=j), "ok")
        return redirect(url_for("laboratoire"))

    @app.route("/laboratoire/export/<quoi>.<fmt>")
    @login_required
    def laboratoire_export(quoi, fmt):
        if not g.user.is_super:
            abort(403)
        if quoi not in LABO_VUES + ("tout",) or fmt not in ("png", "pdf", "pptx", "xlsx"):
            abort(404)
        LB, _tous, recs, prov, du, au, _p, _d0, _d1, _pv = _labo_contexte()
        if not (du and au):
            flash(tr("Aucune donnée de laboratoire : téléversez d'abord un fichier."), "err")
            return redirect(url_for("laboratoire"))
        zone = request.args.get("zone", "").strip() if prov else ""
        suffixe = "".join("_" + "".join(ch for ch in x if ch.isalnum() or ch in "-_") for x in (prov, zone) if x)
        per = du.isoformat() if du == au else f"{du:%Y-%m-%d}_au_{au:%Y-%m-%d}"
        nom = f"Laboratoire_MVE_{quoi}{suffixe}_{per}.{fmt}"
        out = data_dir() / "exports" / f"labo_{secrets.token_hex(6)}.{fmt}"
        if fmt == "xlsx":
            from core import labo_excel as LX
            LX.classeur(recs, du, au, out)
            return _send_and_delete(out, nom)
        svgs = _labo_diapos(quoi, recs, du, au, prov)
        if fmt == "png":
            try:
                i = max(0, int(request.args.get("page", "1")) - 1)
            except ValueError:
                i = 0
            if len(svgs) > 1:
                nom = nom.replace(".png", f"_p{min(i, len(svgs) - 1) + 1}.png")
            svgs = [svgs[min(i, len(svgs) - 1)]]
        from web.render_client import render_diapos
        ok, err = render_diapos(svgs, fmt, out, tr("Laboratoire"))
        if not ok:
            log.error("Laboratoire : export %s impossible : %s", nom, err)
            flash(tr("Export impossible pour le moment : réessayez dans un instant."), "err")
            return redirect(request.referrer or url_for("laboratoire"))
        return _send_and_delete(out, nom)

    # ------------------------------------------- API partenaires (super-administrateur seulement)
    def _super_seul():
        if not g.user.is_super:
            abort(403)

    def _form_droits() -> dict:
        from core import api_partenaires as API
        return {slug: request.form.getlist("v__" + slug) for slug, _n in API.FEUILLES
                if request.form.get("f__" + slug)}

    def _form_expiration():
        try:
            return date.fromisoformat(request.form.get("expire_le", "").strip())
        except ValueError:
            return None

    def _provinces_api() -> list:
        return sorted(pyramide.get().provinces(), key=pyramide.norm)

    @app.route("/donnees/api")
    @login_required
    def api_partenaires():
        from core import api_partenaires as API
        _super_seul()
        return render_template("api_partenaires.html", acces=API.liste(app.store), journal=API.journal(app.store, n=40),
                               noms=API.NOMS, limite=API.LIMITE_HEURE)

    @app.route("/donnees/api/nouveau", methods=["GET", "POST"])
    @app.route("/donnees/api/<int:aid>", methods=["GET", "POST"])
    @login_required
    def api_partenaire_form(aid=None):
        from core import api_partenaires as API
        _super_seul()
        a = API.un(app.store, aid) if aid else None
        if aid and (not a or a["etat"] == "revoque"):
            abort(404)
        if request.method == "POST":
            droits_, prov, exp = _form_droits(), request.form.get("province", "").strip(), _form_expiration()
            if prov and pyramide.get().hors_liste(prov):
                flash(tr("Province inconnue."), "err")
                return redirect(request.path)
            try:
                if a:
                    API.modifier(app.store, aid, droits_, prov, exp)
                    log.info("API partenaire %s (%s) modifiée par %s : %s", aid, a["nom"], g.user.username,
                             {k: len(v) for k, v in droits_.items()})
                    flash(trf("Accès « {n} » mis à jour : la clé ne change pas.", n=a["nom"]), "ok")
                    return redirect(url_for("api_partenaires"))
                nid, cle = API.creer(app.store, request.form.get("nom", ""), request.form.get("contact", ""), prov,
                                     droits_, exp, g.user.username)
                log.info("API partenaire %s créée par %s : %s", nid, g.user.username, request.form.get("nom", ""))
                r = Response(render_template("api_cle.html", cle=cle, a=API.un(app.store, nid), noms=API.NOMS,
                                             base=_base_publique()))
                r.headers["Cache-Control"] = "no-store"          # la clé n'est jamais gardée en cache
                return r
            except ValueError as exc:
                flash(tr(str(exc)), "err")
                a = dict(a or {}, nom=request.form.get("nom", ""), contact=request.form.get("contact", ""),
                         province=prov, droits=droits_, expire_le=request.form.get("expire_le", ""))
        defaut = (date.today() + timedelta(days=API.DUREE_DEFAUT)).isoformat()
        return render_template("api_form.html", a=a, aid=aid, catalogue=API.catalogue(), feuilles=API.FEUILLES,
                               descriptions=API.DESCRIPTIONS,
                               sensibles=API.SENSIBLES, defaut=defaut, provinces=_provinces_api(),
                               exp_min=(date.today() + timedelta(days=1)).isoformat(),
                               exp_max=(date.today() + timedelta(days=API.DUREE_MAX)).isoformat())

    @app.route("/donnees/api/<int:aid>/etat", methods=["POST"])
    @login_required
    def api_partenaire_etat(aid):
        from core import api_partenaires as API
        _super_seul()
        etat = request.form.get("etat", "")
        a = API.un(app.store, aid) or abort(404)
        try:
            API.changer_etat(app.store, aid, etat)
        except ValueError:
            abort(400)
        log.info("API partenaire %s (%s) : état %s par %s", aid, a["nom"], etat, g.user.username)
        flash({"actif": tr("Accès réactivé."), "suspendu": tr("Accès suspendu : la clé est refusée jusqu'à réactivation."),
               "revoque": tr("Accès révoqué définitivement.")}[etat], "ok")
        return redirect(url_for("api_partenaires"))

    # ------------------------------------------- API partenaires : côté application (clé, lecture seule)
    def _base_publique() -> str:
        """Adresse du site pour la fiche d'aide (https derrière Caddy)."""
        b = request.host_url.rstrip("/")
        return b.replace("http://", "https://", 1) if os.environ.get("MAPPING_EPI_PUBLIC") == "1" else b

    def _ip_client() -> str:
        if os.environ.get("MAPPING_EPI_PUBLIC") == "1":          # derrière Caddy
            return (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "?")
        return request.remote_addr or "?"

    def _api_json(data, statut=200):
        r = Response(json.dumps(data, ensure_ascii=False, default=str), status=statut,
                     mimetype="application/json; charset=utf-8")
        r.headers["Cache-Control"] = "no-store"
        return r

    def _api_acces(feuille_: str):
        from core import api_partenaires as API
        auth = request.headers.get("Authorization", "")
        try:
            return API.authentifier(app.store, auth[7:] if auth.startswith("Bearer ") else ""), None
        except API.Refus as r:
            API.noter(app.store, r.aid, _ip_client(), feuille_, 0, r.statut, r.message)
            return None, _api_json({"erreur": r.message}, r.statut)

    def _cas_api() -> list:
        return [r[3] for r in app.store.rows_full(None)
                if not r[3].exemple() and (r[3].code_cas or "").strip() and OBL.complet(r[3])]

    @app.route("/api/v1/feuilles")
    def api_v1_feuilles():
        from core import api_partenaires as API
        a, refus = _api_acces("(liste)")
        if refus:
            return refus
        API.noter(app.store, a["id"], _ip_client(), "(liste)", 0, 200)
        base = _base_publique()
        return _api_json({"application": a["nom"], "perimetre": a["province"] or "Toute la RDC",
                          "expire_le": a["expire_le"], "limite_par_heure": API.LIMITE_HEURE,
                          "feuilles": [{"id": s, "nom": API.NOMS[s], "variables": v, "adresse": f"{base}/api/v1/feuilles/{s}"}
                                       for s, v in a["droits"].items()]})

    @app.route("/api/v1/feuilles/<slug>")
    def api_v1_feuille(slug):
        from core import api_partenaires as API
        a, refus = _api_acces(slug)
        if refus:
            return refus
        try:
            cols, lignes = API.feuille(a, slug, _cas_api())
        except API.Refus as r:
            API.noter(app.store, a["id"], _ip_client(), slug, 0, r.statut, r.message)
            return _api_json({"erreur": r.message}, r.statut)
        API.noter(app.store, a["id"], _ip_client(), slug, len(lignes), 200)
        if request.args.get("format") == "csv":
            import csv
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(cols)
            w.writerows(lignes)
            r = Response("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8")
            r.headers["Content-Disposition"] = f'attachment; filename="{slug}.csv"'
            r.headers["Cache-Control"] = "no-store"
            return r
        return _api_json({"feuille": slug, "nom": API.NOMS[slug], "perimetre": a["province"] or "Toute la RDC",
                          "extrait_le": datetime.now().isoformat(timespec="seconds"), "n": len(lignes),
                          "variables": cols, "lignes": [dict(zip(cols, l)) for l in lignes]})

    @app.route("/donnees/doublons")
    @login_required
    def donnees_doublons():
        from core import doublons as DB
        return render_template("doublons.html", doublons=DB.doublons(visible_cases()))

    @app.route("/donnees", methods=["GET", "POST"])
    @login_required
    def donnees_page():
        """Échanges : liste des cas, rapport de situation, paquet de fiches (synchronisation hors ligne)."""
        from core import echanges as ECH
        bilan = None
        if request.method == "POST":
            f = request.files.get("paquet")
            if not f:
                flash(tr("Choisissez un paquet de fiches (.zip)."), "err")
            else:
                acc = access()
                try:
                    bilan = ECH.importer_paquet(app.store, f.read(), g.user.username, g.user.username,
                                                lambda c, own: acc.can_edit(c, own))
                    flash(tr("Paquet importé : ") + bilan.texte(), "ok")
                except ValueError as exc:
                    flash(str(exc), "err")
        _allc, _prov, _per, _ref, provinces = _filtres_riposte()
        return render_template("donnees.html", provinces=provinces, n=len(_allc), bilan=bilan)

    @app.route("/donnees/<quoi>")
    @login_required
    def donnees_export(quoi):
        from core import echanges as ECH
        allc, prov, periode, ref, _provinces = _filtres_riposte()
        cases_ = [c for c in allc if not prov or pyramide.norm(c.province) == pyramide.norm(prov)]
        suffixe = ("_" + "".join(ch for ch in prov if ch.isalnum() or ch in "-_")) if prov else ""
        stamp = f"{ref:%Y-%m-%d}"
        if quoi == "paquet.zip":
            data = ECH.paquet_bytes(cases_, g.user.username, g.user.perimetre)
            return send_file(io.BytesIO(data), as_attachment=True, mimetype="application/zip",
                             download_name=f"Paquet_fiches_MappingEpi{suffixe}_{stamp}.zip")
        if quoi == "liste-cas.xlsx":
            out = data_dir() / "exports" / f"{secrets.token_hex(6)}.xlsx"
            ECH.liste_cas_xlsx(cases_, out, g.user.perimetre + (f" · {prov}" if prov else ""))
            return _send_and_delete(out, f"Liste_des_cas{suffixe}_{stamp}.xlsx")
        if quoi == "rapport-situation.docx":
            out = data_dir() / "exports" / f"{secrets.token_hex(6)}.docx"
            ECH.rapport_docx(allc, out, g.user.perimetre, periode, ref, prov)
            return _send_and_delete(out, f"Rapport_situation_MVE{suffixe}_{stamp}.docx")
        abort(404)

    @app.route("/analyse/chaines")
    @login_required
    def chains_page():
        f, tree, sel, _ready, _place = _selection("as")
        zone = _chains_zone(f)
        return render_template("chaines.html", f=f, tree={k: {z: sorted(a) for z, a in v.items()} for k, v in tree.items()},
                               ncas=len(sel), zone=zone, qs=request.query_string.decode())

    def _chains_zone(f) -> str:
        parts = [f"{tr('Province')} {f['province']}" if f["province"] else "", f"{tr('ZS')} {f['zs']}" if f["zs"] else "",
                 f"{tr('AS')} {f['as']}" if f["as"] else ""]
        return " – ".join(x for x in parts if x) or g.user.perimetre

    @app.route("/analyse/chaines/<vue>")
    @login_required
    def chains_visual(vue):
        if vue not in ("apercu", "chaines.svg", "chaines.png", "chaines.pdf"):
            abort(404)
        f, _tree, sel, _ready, _place = _selection("as")
        cases_ = [c for _, c in sel]
        zone = _chains_zone(f)
        if vue == "apercu":
            resp = Response(H.render_svg_page(chains.render_svg(cases_, None, zone), tr("Chaînes de transmission"),
                                              assets="/assets/"), mimetype="text/html")
            resp.headers["Cache-Control"] = "no-store"
            return resp
        name = re.sub(r"[^A-Za-z0-9]+", "_", f"Chaines_transmission_{zone}").strip("_") + vue[-4:]
        if vue.endswith(".svg"):
            return send_file(io.BytesIO(chains.render_svg(cases_, None, zone).encode("utf-8")), as_attachment=True,
                             download_name=name, mimetype="image/svg+xml")
        if not cases_:
            abort(404)
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}{vue[-4:]}"
        ok, msg = render_client.render(cases_[0].model_dump(mode="json"), "chains", vue[-3:], out,
                                       [c.model_dump(mode="json") for c in cases_], zone=zone, focus=False)
        if not ok:
            return Response(trf("Export impossible sur ce serveur : {msg}", msg=msg), status=503, mimetype="text/plain; charset=utf-8")
        return _send_and_delete(out, name)

    @app.route("/pci")
    @login_required
    def pci_page():
        """Menu PCI : lieux fréquentés par les cas du périmètre et adresse de chaque lieu."""
        from core import pci_lieux as PCI
        cas_id, sans_id = cas_avec_id()
        rows = PCI.lignes(cas_id)
        par_page = 20
        pages = max(1, -(-len(rows) // par_page))
        try:
            page = min(pages, max(1, int(request.args.get("page", "1"))))
        except ValueError:
            page = 1
        from core import coordination as CO
        return render_template("pci.html", rows=rows[(page - 1) * par_page: page * par_page], bilan=PCI.bilan(rows),
                               interv=CO.pci_delais(cas_id),
                               page=page, pages=pages, par_page=par_page, n=len(rows), sans_id=sans_id)

    def cas_avec_id():
        """Fiches du périmètre qui ont un ID (les anciennes fiches sans ID ne sont pas de vrais cas) ; et leur nombre."""
        tous = visible_cases()
        avec = [c for c in tous if (c.code_cas or "").strip()]
        return avec, len(tous) - len(avec)

    def _page(n: int, par_page: int = 20) -> tuple:
        pages = max(1, -(-n // par_page))
        try:
            page = min(pages, max(1, int(request.args.get("page", "1"))))
        except ValueError:
            page = 1
        return page, pages

    @app.route("/surveillance")
    @login_required
    def surveillance_page():
        """Menu Surveillance : contacts de chaque cas, lieu par lieu (à lister / total, fin du suivi à 21 jours)."""
        from core import surveillance as SUR
        cas_id, sans_id = cas_avec_id()
        rows = SUR.lignes(cas_id)
        page, pages = _page(len(rows))
        vue = rows[(page - 1) * 20: page * 20]
        return render_template("surveillance.html", rows=vue, bilan=SUR.bilan(rows), page=page, pages=pages,
                               par_page=20, n=len(rows), sans_id=sans_id, sans_lieu=SUR.SANS_LIEU,
                               n_lieux=max([len(r["lieux"]) for r in vue] + [1]), fraction=SUR.fraction, texte=SUR.texte,
                               aujourdhui=date.today())

    @app.route("/surveillance/contacts.xlsx")
    @login_required
    def surveillance_xlsx():
        from core import surveillance as SUR
        out = data_dir() / "exports" / f"surv_{secrets.token_hex(6)}.xlsx"
        out.parent.mkdir(parents=True, exist_ok=True)
        SUR.xlsx(cas_avec_id()[0], out, g.user.perimetre)
        return _send_and_delete(out, f"Surveillance_contacts_{date.today():%Y%m%d}.xlsx")

    @app.route("/pci/lieux-adresses.xlsx")
    @login_required
    def pci_xlsx():
        from core import pci_lieux as PCI
        out = data_dir() / "exports" / f"pci_{secrets.token_hex(6)}.xlsx"
        out.parent.mkdir(parents=True, exist_ok=True)
        PCI.xlsx(cas_avec_id()[0], out, g.user.perimetre)
        return _send_and_delete(out, f"PCI_lieux_adresses_{date.today():%Y%m%d}.xlsx")

    @app.route("/cas/nouveau", methods=["POST"])
    @login_required
    def new_case():
        u = g.user
        c = Case(investigateur=u.nom, province=u.province, zs=u.zs, aire_sante=u.aire if u.niveau == "aire" else "")
        p = pyramide.get().province_of(u.zs) if u.zs and not c.province else None
        if p:
            c.province = p
        # pas encore dans la liste des cas : enregistré quand les champs obligatoires seront remplis
        app.store.save_brouillon(c, g.user.username)
        return redirect(url_for("editor", cid=c.id))

    @app.route("/cas/demo", methods=["POST"])
    @login_required
    def demo_case():
        # mode entraînement : un seul exemple par compte, recommencé à neuf, jamais compté avec les vrais cas
        for cid, _u, _o, _c in mes_exemples():
            app.store.delete(cid)
        c = storage.load_json(ROOT / "sample_data" / "cas_exemple_fictif.json")
        import uuid
        c.id = uuid.uuid4().hex
        c.entrainement = True
        app.store.save(c, version=True, auteur=g.user.username, commentaire="Exemple fictif", owner=g.user.username)
        return redirect(url_for("editor", cid=c.id))

    def _signaler_lecture(c: Case, non_lues: list) -> None:
        """Pyramide à l'orthographe de référence, puis message listant ce que le fichier contenait sans être lu."""
        from core import saisie
        hors = saisie.pyramide_canonique(c)
        if hors:
            non_lues = list(non_lues) + [trf("{n} introuvable dans la pyramide sanitaire : à vérifier", n=", ".join(tr(h) for h in hors))]
        if non_lues:
            plus = len(non_lues) - 12
            flash(tr("Valeurs du fichier non lues (corrigez-les dans la fiche) : ") + " ; ".join(non_lues[:12])
                  + (trf(" ; et {n} autre(s)", n=plus) if plus > 0 else "") + ".", "err")

    @app.route("/cas/importer", methods=["GET", "POST"])
    @login_required
    def import_case():
        if request.method == "GET":       # page « Importer une fiche (Word / Excel) », depuis l'accueil
            return render_template("importer.html")
        f = request.files.get("fichier")
        if not f:
            abort(400)
        non_lues: list = []
        try:
            raw = f.read()
            nom = f.filename.lower()
            if nom.endswith(narratif.FORMATS):
                tmp = data_dir() / "exports" / f"narratif_{secrets.token_hex(4)}{Path(nom).suffix}"
                tmp.write_bytes(raw)
                try:
                    res = narratif.importer(tmp)
                finally:
                    tmp.unlink(missing_ok=True)
                c = res.case
                msg = tr("Narratif importé : ") + ", ".join(res.trouves) + "."
                if res.manquants:
                    msg += tr(" À compléter : ") + ", ".join(res.manquants) + "."
                flash(msg + tr(" Vérifiez chaque onglet avant d'enregistrer le mapping."), "ok")
                non_lues = res.erreurs
            elif nom.endswith(".xlsx"):
                tmp = data_dir() / "exports" / f"import_{secrets.token_hex(4)}.xlsx"
                tmp.write_bytes(raw)
                try:
                    c = storage.import_excel(tmp)
                except storage.ExcelImportError as exc:
                    c, non_lues = exc.case, exc.errors
                tmp.unlink(missing_ok=True)
            else:
                c = Case.model_validate_json(raw)
        except Exception as exc:
            flash(trf("Fichier illisible : {e}", e=exc), "err")
            return redirect(url_for("import_case") if request.form.get("depuis") == "page" else url_for("cases"))
        import uuid
        c.id = uuid.uuid4().hex
        _signaler_lecture(c, non_lues)
        dbl = _doublon_bloquant(c)
        if dbl:
            flash(dbl["message"] + " " + tr("Import annulé."), "err")
            if dbl["url"]:
                return redirect(dbl["url"])
            return redirect(url_for("import_case") if request.form.get("depuis") == "page" else url_for("cases"))
        manque = OBL.manquants(c)
        if manque:
            app.store.save_brouillon(c, g.user.username)
            flash(trf("Fiche gardée en brouillon : complétez {champs} pour l'enregistrer.", champs=", ".join(manque)), "err")
        else:
            app.store.save(c, version=True, auteur=g.user.username, commentaire=f"Import {f.filename}",
                           owner=g.user.username)
        return redirect(url_for("editor", cid=c.id))

    @app.route("/cas/<cid>")
    @login_required
    def editor(cid):
        from core import langue as LGF
        c = get_case(cid)
        acc = access()
        owner = g.case_owner
        owner_user = app.users.get(owner) if owner else None
        from core import partages as PART
        equipe = [] if c.exemple() else PART.du_cas(app.store, cid)
        noms = {u.username: u.nom for u in app.users.list()}
        return render_template("editor.html", case=c, visuals=VISUALS, readonly=not acc.can_edit(c, owner),
                               exemple=c.exemple(), peut_partager=acc.can_edit(c, owner) and not c.exemple(),
                               equipe=[dict(p, nom_a=noms.get(p["a"], p["a"])) for p in equipe if p["mode"] == "partage"],
                               passee=cid in acc.partage_lecture and owner != g.user.username,
                               partagee_avec_moi=cid in acc.partage_edition and owner != g.user.username,
                               can_delete=acc.can_delete(c, owner) and (g.user.is_admin or not _fiche_partagee(cid)),
                               owner_label=(owner_user.nom if owner_user else owner) or tr("application de bureau"),
                               # traductions du formulaire (editor.js : T("…")) ; vide en français
                               i18n_fiche=(LGF.dictionnaire() if LGF.actuelle() == "en" else {}))

    # ----------------------------------- fiche modifiable : Word / Excel pré-remplis, puis réimport dans la même fiche
    def _nom_fiche(c: Case, ext: str) -> str:
        return re.sub(r"[^A-Za-z0-9_-]+", "_", f"Fiche_{c.code_cas or 'cas'}").strip("_") + ext

    @app.route("/cas/<cid>/fiche.xlsx")
    @login_required
    def fiche_excel(cid):
        c = get_case(cid)
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.xlsx"
        out.parent.mkdir(parents=True, exist_ok=True)
        storage.export_excel(c, out)
        return _send_and_delete(out, _nom_fiche(c, ".xlsx"))

    @app.route("/cas/<cid>/fiche.docx")
    @login_required
    def fiche_word(cid):
        from core import modele_narratif
        c = get_case(cid)
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.docx"
        out.parent.mkdir(parents=True, exist_ok=True)
        modele_narratif.generer_docx(out, c)
        return _send_and_delete(out, _nom_fiche(c, ".docx"))

    @app.route("/cas/<cid>/reimporter", methods=["POST"])
    @login_required
    def reimporter(cid):
        """Fichier Word / Excel corrigé (téléchargé depuis cette fiche) : met à jour la même fiche (même ID, même compte)."""
        c = get_case(cid, edit=True)
        f = request.files.get("fichier")
        if not f or not f.filename:
            flash(tr("Choisissez le fichier Word ou Excel corrigé."), "err")
            return redirect(url_for("editor", cid=cid))
        nom = f.filename.lower()
        non_lues: list = []
        tmp = data_dir() / "exports" / f"reimport_{secrets.token_hex(4)}{Path(nom).suffix}"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        f.save(str(tmp))
        try:
            if nom.endswith(".xlsx"):
                try:
                    new = storage.import_excel(tmp, base=c)
                except storage.ExcelImportError as exc:
                    new, non_lues = exc.case, exc.errors
            elif nom.endswith((".docx", ".pptx", ".doc")):
                # notre modèle Word / PowerPoint, sinon le modèle Word des investigateurs de terrain (.docx ou .doc)
                from core import modele_narratif, modele_terrain
                lecture = modele_terrain.doc_vers_docx(tmp) if nom.endswith(".doc") else tmp
                lu = modele_narratif.lire_modele(lecture)
                if lu is not None:
                    new, non_lues = lu.case, lu.erreurs
                else:
                    terrain = modele_terrain.lire(lecture) if not nom.endswith(".pptx") else None
                    if terrain is None:
                        flash(tr("Fichier non reconnu : utilisez la fiche Word ou Excel de E-Mapping DRC, ou le rapport "
                                 "d'investigation MVE (modèle terrain)."), "err")
                        return redirect(url_for("editor", cid=cid))
                    new = terrain.case
            else:
                flash(tr("Format non reconnu : fichier Word (.docx, .doc) ou Excel (.xlsx) attendu."), "err")
                return redirect(url_for("editor", cid=cid))
        except Exception as exc:
            flash(trf("Fichier illisible : {e}", e=exc), "err")
            return redirect(url_for("editor", cid=cid))
        finally:
            tmp.unlink(missing_ok=True)
        new.id, new.entrainement = c.id, c.entrainement
        # ancien fichier sans la section Expositions ou sans le type de lien : les réponses déjà saisies restent
        if not any(x.reponse for x in new.expositions) and any(x.reponse for x in c.expositions):
            new.expositions = c.expositions
        if not new.lien_source and c.lien_source:
            new.lien_source, new.lien_source_precision = c.lien_source, c.lien_source_precision
        _signaler_lecture(new, non_lues)
        dbl = _doublon_bloquant(new)
        if dbl:
            flash(dbl["message"] + " " + tr("Réimport annulé : corrigez l'ID dans le fichier."), "err")
            return redirect(url_for("editor", cid=cid))
        manque = OBL.manquants(new)
        officielle = app.store.load(cid)
        if manque:
            app.store.save_brouillon(new, g.case_owner or g.user.username)
            flash(tr("Fichier réimporté, gardé en brouillon : complétez") + " " + ", ".join(manque) + ".", "err")
        else:
            if officielle is not None:          # l'état d'avant reste dans l'historique des versions
                app.store.save(officielle, version=True, auteur=g.user.username, commentaire="Avant réimport")
            app.store.save(new, version=True, auteur=g.user.username, commentaire=f"Réimport {f.filename}"[:200],
                           owner=None if officielle is not None else (g.case_owner or g.user.username))
            flash(trf("Fiche mise à jour à partir de « {f} ». L'état précédent reste dans l'historique des versions.",
                      f=f.filename), "ok")
        return redirect(url_for("editor", cid=cid))

    @app.route("/cas/<cid>/supprimer", methods=["POST"])
    @login_required
    def delete_case(cid):
        c = get_case(cid)
        if _fiche_partagee(cid) and not g.user.is_admin:
            abort(403)                  # fiche partagée ou passée : seule l'administration la supprime
        if g.brouillon and not app.store.load(cid):
            app.store.delete_brouillon(cid)
            flash(tr("Brouillon supprimé."), "ok")
            return redirect(url_for("cases"))
        if not access().can_delete(c, g.case_owner):
            abort(403)
        app.store.delete(cid)
        flash(tr("Fiche supprimée (récupérable dans l'historique par un administrateur)."), "ok")
        return redirect(url_for("cases"))

    # ------------------------------------------------------------------ API
    @app.route("/api/schema")
    @login_required
    def api_schema():
        # libellés et info-bulles traduits ; les choix restent en français (valeurs enregistrées), affichés traduits
        # par editor.js (T)
        def cols(cs):
            return [{"key": c.key, "label": tr(c.label), "kind": c.kind, "choices": list(c.choices), "width": c.width,
                     "tip": tr(c.tip), "complete": c.complete} for c in cs]
        return jsonify(
            tables={"events": cols(schema.EVENT_COLS), "places": cols(schema.PLACE_COLS),
                    "contacts": cols(schema.CONTACT_COLS), "ipc": cols(schema.IPC_COLS), "labs": cols(schema.LAB_COLS),
                    "actions": cols(schema.ACTION_COLS)},
            choices={"diseases": theme.DISEASES, "sexes": theme.SEXES, "status": theme.CASE_STATUS,
                     "issues": theme.ISSUE_CHOICES, "contact_status": theme.CONTACT_STATUS_CHOICES, "risks": theme.RISK_CHOICES, "symptoms": theme.SYMPTOMS, "symptom_groups": [[k, v] for k, v in theme.SYMPTOM_GROUPS.items()],
                     "hemorrhagic": sorted(theme.HEMORRHAGIC), "phase_dds": theme.PHASE_DDS_CHOICES,
                     "oui_non": theme.OUI_NON, "besoin": theme.BESOIN_CHOICES, "psy": theme.PSY_CHOICES,
                     "besoins_csse": [[k, tr(l)] for k, l in theme.BESOINS_CSSE],
                     "besoins_psy": [[k, tr(l)] for k, l in theme.BESOINS_PSY],
                     "lien_source": theme.LIEN_SOURCE_CHOICES, "expo_reponses": theme.EXPO_REPONSES,
                     "expositions": [[k, q, lieu, aide] for k, q, lieu, aide in theme.EXPOSITIONS]},
            annee_min=theme.ANNEE_MIN, obligatoires=[{"key": k, "label": tr(l)} for k, l in OBL.champs()],
            defaults={"events": Event().model_dump(mode="json"), "actions": Action().model_dump(mode="json")})

    @app.route("/api/pyramide")
    @login_required
    def api_pyramide():
        resp = jsonify(pyramide.get().as_dict())
        resp.headers["Cache-Control"] = "private, max-age=3600"
        return resp

    @app.route("/api/cas/<cid>/lieux")
    @login_required
    def api_lieux_zone(cid):
        """Lieux déjà saisis dans la zone de santé de la fiche (fiches visibles par le compte), pour l'autocomplétion."""
        from core import lieux as LX
        c = get_case(cid)
        zs = request.args.get("zs", c.zs) or ""
        prov = request.args.get("province", c.province) or ""
        return jsonify(zs=zs, lieux=LX.lieux_de_zone(visible_cases(), zs, prov, exclure=c.id)[:300])

    # ------------------------------------------- un ID (N° EPID) = un seul mapping
    def _info_doublon(code: str, r: dict) -> dict:
        from core import id_unique as IDU
        u = app.users.get(r["owner"]) if r["owner"] else None
        voit = access().can_view(r["case"], r["owner"])
        return {"message": IDU.message(code, r, u.nom if u and u.nom else ""), "id": r["id"] if voit else None,
                "url": url_for("editor", cid=r["id"]) if voit else None, "brouillon": r["brouillon"]}

    def _doublon_bloquant(c: Case) -> Optional[dict]:
        from core import id_unique as IDU
        r = IDU.bloquant(app.store, c)
        return _info_doublon(c.code_cas, r) if r else None

    @app.route("/api/id-existe")
    @login_required
    def api_id_existe():
        """Contrôle en direct du champ « ID du cas » : un autre mapping porte-t-il déjà cet ID ?"""
        from core import id_unique as IDU
        code, cid = request.args.get("code", "")[:60], request.args.get("cid", "")[:64]
        autres = IDU.existants(app.store, code, cid)
        if not autres:
            return jsonify(existe=False)
        ancien = bool(cid) and IDU.avait_deja(app.store, cid, code)
        return jsonify(existe=True, bloque=not ancien, n=len(autres), **_info_doublon(code, autres[0]))

    @app.route("/api/dhis2/identite")
    @login_required
    def api_dhis2_identite():
        """Champs d'un cas repris de la liste linéaire DHIS2 (copie locale, mise à jour toutes les 6 heures)
        pour pré-remplir la fiche à partir de l'ID. Jamais de nom ni de téléphone."""
        from core import dhis2_identite as DI
        f = DI.fiche(request.args.get("code", "")[:60])
        if f is None:
            return jsonify(trouve=False, maj=DI.info().get("maj", ""))
        return jsonify(trouve=True, **f)

    @app.route("/api/dhis2/suggestions")
    @login_required
    def api_dhis2_suggestions():
        """IDs DHIS2 qui commencent par le texte tapé (6 caractères au moins), dans le périmètre du compte."""
        from core import dhis2_identite as DI
        from core.access import _same
        u = g.user
        if u.niveau == "national" or u.is_super:
            garder = lambda p, z, a: True                                      # noqa: E731
        elif u.niveau == "province":
            garder = lambda p, z, a: _same(p, u.province)                     # noqa: E731
        elif u.niveau == "zone":
            garder = lambda p, z, a: _same(z, u.zs) and _same(p, u.province)  # noqa: E731
        else:
            garder = lambda p, z, a: _same(a, u.aire) and _same(z, u.zs)      # noqa: E731
        return jsonify(ids=DI.suggestions(request.args.get("q", "")[:60], garder))

    @app.route("/api/cas/<cid>", methods=["GET", "PUT"])
    @login_required
    def api_case(cid):
        c = get_case(cid)
        if request.method == "GET":
            return jsonify(case=c.model_dump(mode="json"), controls=controls(c),
                           readonly=not access().can_edit(c, g.case_owner))
        if not access().can_edit(c, g.case_owner):
            return jsonify(error=tr("Lecture seule : vous pouvez consulter cette fiche mais pas la modifier.")), 403
        try:
            data = request.get_json(force=True)
            data["id"] = cid
            new = Case.model_validate(data)
        except Exception as exc:
            return jsonify(error=trf("Données invalides : {e}", e=exc)), 400
        pyr = pyramide.get()
        new.province, new.zs, new.aire_sante = pyr.canonical(new.province, new.zs, new.aire_sante)
        # liste fermée : une province / ZS / AS absente de la pyramide n'est acceptée que si elle était déjà
        # dans la fiche (anciennes fiches, imports) ; elle y reste signalée « hors liste, à corriger »
        hors = pyr.hors_liste(new.province, new.zs, new.aire_sante)
        if hors and not _lieu_deja_connu(cid, new):
            return jsonify(error=_msg_hors_liste(hors)), 400
        dbl = _doublon_bloquant(new)
        if dbl:
            # même ID qu'un autre mapping : rien n'est enregistré (ni fiche ni brouillon), la saisie reste à l'écran
            return jsonify(error=dbl["message"], doublon=dbl), 409
        version = request.args.get("version") == "1"
        manque = OBL.manquants(new)
        if manque:
            # enregistrement refusé : la saisie est gardée en brouillon (la fiche officielle ne change pas)
            app.store.save_brouillon(new, g.case_owner if not app.store.load(cid) else g.user.username)
            _prevenir_partage(new)
            return jsonify(ok=True, brouillon=True, obligatoires=manque, message=OBL.message(manque),
                           saved_at=new.modifie_le.isoformat(), controls=controls(new),
                           case=new.model_dump(mode="json") if request.args.get("echo") else None)
        premiere = app.store.load(cid) is None
        app.store.save(new, version=version or premiere, auteur=g.user.username,
                       commentaire=(request.args.get("commentaire", "")[:200] or ("Création (web)" if premiere else "")),
                       owner=(g.case_owner or g.user.username) if premiere else None)
        _prevenir_partage(new)
        return jsonify(ok=True, brouillon=False, obligatoires=[], saved_at=new.modifie_le.isoformat(),
                       controls=controls(new), case=new.model_dump(mode="json") if request.args.get("echo") else None)

    def _fiche_partagee(cid: str) -> bool:
        from core import partages as PART
        return bool(PART.du_cas(app.store, cid, actifs=False))

    def _prevenir_partage(c: Case) -> None:
        if c.id in access().partage_edition:
            from core import partages as PART
            PART.premiere_modification(app.store, c, g.user.username, g.user.nom)

    # ------------------------------------------- partage d'un mapping / passation (changement de structure)
    def _structure(u) -> str:
        """« AS Dingila, ZS Ganga (Bas-Uele) » : la structure d'un compte, pour les messages et la chronologie."""
        if not u:
            return ""
        morceaux = []
        if u.niveau == "aire" and u.aire:
            morceaux.append(f"AS {u.aire}")
        if u.zs and u.niveau in ("aire", "zone"):
            morceaux.append(f"ZS {u.zs}")
        if u.province:
            morceaux.append(u.province if morceaux else tr("Province") + " " + u.province)
        if not morceaux:
            return tr("Niveau national")
        return ", ".join(morceaux[:2]) + (f" ({morceaux[2]})" if len(morceaux) > 2 else "")

    def _destinataires_possibles() -> list:
        return [u for u in app.users.list() if u.actif and not u.is_partenaire and u.username != g.user.username]

    @app.route("/api/destinataires")
    @login_required
    def api_destinataires():
        if g.user.is_partenaire:
            abort(403)
        return jsonify([{"u": u.username, "nom": u.nom, "niveau": u.niveau, "province": u.province, "zs": u.zs,
                         "aire": u.aire, "structure": _structure(u)} for u in _destinataires_possibles()])

    def _peut_passer_la_main(c: Case, owner: str) -> bool:
        # le responsable, sa ZS ou un administrateur ; pas un simple destinataire d'un partage
        return Access(g.user, {u.username: u for u in app.users.list()}).can_edit(c, owner)

    @app.route("/cas/<cid>/partager", methods=["GET", "POST"])
    @login_required
    def partager_cas(cid):
        from core import partages as PART
        c = get_case(cid, edit=True)
        owner = g.case_owner
        users = {u.username: u for u in app.users.list()}
        passation_ok = _peut_passer_la_main(c, owner)
        if request.method == "POST":
            mode = request.form.get("mode", "partage")
            choisis = [x for x in dict.fromkeys(request.form.getlist("destinataires")) if x]
            valides = {u.username for u in _destinataires_possibles()}
            try:
                if any(x not in valides for x in choisis):
                    raise ValueError(tr("Destinataire inconnu ou inactif."))
                if mode == "passation" and not passation_ok:
                    raise ValueError(tr("Seul le responsable de la fiche, sa zone de santé ou un administrateur peut passer la main."))
                if mode == "passation" and owner in choisis:
                    raise ValueError(tr("Cette personne est déjà responsable de la fiche."))
                ids = PART.partager(app.store, c, g.user.username, choisis, mode,
                                    request.form.get("motif", ""), request.form.get("message", ""),
                                    g.user.nom, _structure(g.user))
            except ValueError as exc:
                flash(tr(str(exc)), "err")
                return redirect(url_for("partager_cas", cid=cid))
            if not ids:
                flash(tr("Ces personnes ont déjà accès à cette fiche."), "err")
                return redirect(url_for("partager_cas", cid=cid))
            noms = ", ".join(users[x].nom for x in choisis if x in users)
            log.info("Fiche %s : %s par %s vers %s", cid, mode, g.user.username, ",".join(choisis))
            if mode == "passation":
                dest = users.get(choisis[0])
                if request.form.get("etape") == "1":
                    struct = _structure(dest)
                    c.events.append(Event(type="Référence", titre=trf("Transfert vers {s}", s=struct), lieu=struct,
                                          date_debut=date.today(), description=tr("Étape ajoutée lors de la passation de la fiche.")))
                    if g.brouillon:
                        app.store.save_brouillon(c, choisis[0])
                    else:
                        app.store.save(c, version=True, auteur=g.user.username,
                                       commentaire=f"Passation à {choisis[0]}")
                flash(trf("Fiche passée à {n} : cette personne en est maintenant responsable. Vous gardez la lecture.", n=noms), "ok")
                return redirect(url_for("editor", cid=cid))
            flash(trf("Mapping partagé avec {n} : un message a été déposé dans sa boîte.", n=noms), "ok")
            return redirect(url_for("partager_cas", cid=cid))
        equipe = [dict(p, nom_a=users[p["a"]].nom if p["a"] in users else p["a"],
                       nom_de=users[p["de"]].nom if p["de"] in users else p["de"],
                       structure_a=_structure(users.get(p["a"])))
                  for p in PART.du_cas(app.store, cid, actifs=False)]
        o = users.get(owner)
        return render_template("partager.html", c=c, cid=cid, equipe=equipe, motifs=PART.MOTIFS,
                               responsable=(o.nom if o else owner or "?"), structure_resp=_structure(o),
                               passation_ok=passation_ok, moi=g.user.username, owner=owner)

    @app.route("/cas/<cid>/partages/<int:pid>/retirer", methods=["POST"])
    @login_required
    def retirer_partage(cid, pid):
        from core import partages as PART
        c = get_case(cid)
        p = next((x for x in PART.du_cas(app.store, cid) if x["id"] == pid), None)
        if not p or not (p["de"] == g.user.username or g.case_owner == g.user.username or g.user.is_admin):
            abort(403)
        if PART.retirer(app.store, pid, g.user.username):
            log.info("Fiche %s : partage %s retiré par %s", cid, pid, g.user.username)
            flash(tr("Partage retiré : cette personne ne voit plus la fiche."), "ok")
        return redirect(url_for("partager_cas", cid=c.id))

    @app.route("/messages")
    @login_required
    def messages_page():
        from core import partages as PART
        users = {u.username: u for u in app.users.list()}
        return render_template("messages.html", messages=PART.messages(app.store, g.user.username),
                               noms={k: u.nom for k, u in users.items()})

    @app.route("/messages/<int:mid>")
    @login_required
    def lire_message(mid):
        from core import partages as PART
        m = PART.lire(app.store, mid, g.user.username) or abort(404)
        if m["case_id"] and app.store.load(m["case_id"]) is None and app.store.load_brouillon(m["case_id"]) is None:
            flash(tr("Cette fiche a été supprimée."), "err")
            return redirect(url_for("messages_page"))
        if m["type"] == "export":
            return redirect(url_for("export_groupe_page"))
        return redirect(url_for("editor", cid=m["case_id"])) if m["case_id"] else redirect(url_for("messages_page"))

    @app.route("/messages/tout-lu", methods=["POST"])
    @login_required
    def messages_tout_lu():
        from core import partages as PART
        PART.tout_lu(app.store, g.user.username)
        return redirect(url_for("messages_page"))

    # ------------------------------------------- téléchargement groupé : tous les mappings du périmètre dans un ZIP
    def _contenus_permis() -> list:
        from core import export_groupe as EG
        if g.user.is_admin or g.user.is_super:
            return list(EG.CONTENUS)
        return [k for k in EG.CONTENUS if k in VUES_AGENT or k == "narratif"]

    def _base_exports() -> Path:
        d = data_dir() / "exports"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _export_a_moi(jid: str) -> dict:
        from core import export_groupe as EG
        e = EG.avancement(app.store, _base_exports(), jid)
        if not e or e["username"] != g.user.username:
            abort(404)
        return e

    @app.route("/telechargement-groupe", methods=["GET", "POST"])
    @login_required
    def export_groupe_page():
        from core import export_groupe as EG
        if droits(g.user)["partenaire"]:
            abort(403)
        base = _base_exports()
        EG.purger(app.store, base)
        permis = _contenus_permis()
        tous = visible_cases()
        if request.method == "POST":
            if EG.en_cours(app.store, g.user.username):
                flash(tr("Un téléchargement groupé est déjà en préparation : attendez qu'il soit prêt."), "err")
                return redirect(url_for("export_groupe_page"))
            f = {k: request.form.get(k, "").strip() for k in ("province", "zs", "aire", "statut", "du", "au")}

            def _d(v):
                try:
                    return date.fromisoformat(v) if v else None
                except ValueError:
                    return None
            contenus = [k for k in request.form.getlist("contenu") if k in permis]
            if not contenus:
                flash(tr("Cochez au moins un contenu à télécharger."), "err")
                return redirect(url_for("export_groupe_page"))
            choix = EG.filtrer(tous, f["province"], f["zs"], f["aire"], f["statut"] if f["statut"] in EG.STATUTS else "",
                               _d(f["du"]), _d(f["au"]))
            if not choix:
                flash(tr("Aucune fiche ne correspond à ces filtres."), "err")
                return redirect(url_for("export_groupe_page"))
            nom = EG.nom_zip(g.user.perimetre, f)
            jid = EG.creer(app.store, g.user.username, choix, contenus, nom, {**f, "contenus": contenus})
            user, perimetre = g.user.username, g.user.perimetre + (
                " · " + " · ".join(v for v in (f["province"], f["zs"], f["aire"]) if v) if any(
                    f[k] for k in ("province", "zs", "aire")) else "")
            lang = langue()

            def prevenir(e: dict) -> None:
                from core import partages as PART
                if e.get("etat") == "pret":
                    PART.deposer(app.store, user, "export", "Votre téléchargement groupé est prêt",
                                 f"{e.get('nom')} · {e.get('n_cas')} fiche(s) · disponible 24 h")
                else:
                    PART.deposer(app.store, user, "export", "Le téléchargement groupé a échoué",
                                 (e.get("message") or "")[:200])

            def travail():
                EG.executer(app.store, base, jid, choix, contenus, perimetre, lang,
                            lambda items, prog: render_client.render_lot(items, prog), prevenir)
            threading.Thread(target=travail, name=f"export-groupe-{jid}", daemon=True).start()
            log.info("Téléchargement groupé %s lancé par %s : %d fiche(s), %s", jid, user, len(choix), ",".join(contenus))
            return redirect(url_for("export_groupe_page", suivi=jid))
        tree: dict = {}
        for c in tous:
            tree.setdefault(c.province or "?", {}).setdefault(c.zs or "?", set()).add(c.aire_sante or "?")
        exports = [EG.avancement(app.store, base, e["id"]) for e in EG.liste(app.store, g.user.username)]
        return render_template("export_groupe.html", n=len(tous), contenus=EG.CONTENUS, permis=permis,
                               statuts=EG.STATUTS, exports=exports, duree=EG.DUREE_H,
                               tree={k: {z: sorted(a) for z, a in sorted(v.items())} for k, v in sorted(tree.items())})

    @app.route("/telechargement-groupe/<jid>/etat")
    @login_required
    def export_groupe_etat(jid):
        e = _export_a_moi(jid)
        return jsonify({k: e.get(k) for k in ("id", "etat", "total", "fait_total", "pct", "message", "nom", "n_cas")})

    @app.route("/telechargement-groupe/<jid>/telecharger")
    @login_required
    def export_groupe_zip(jid):
        from core import export_groupe as EG
        e = _export_a_moi(jid)
        z = EG.fichier_zip(_base_exports(), jid)
        if e["etat"] != "pret" or not z.exists():
            flash(tr("Ce téléchargement n'est plus disponible : relancez-le."), "err")
            return redirect(url_for("export_groupe_page"))
        return send_file(str(z), as_attachment=True, download_name=f"{e['nom']}.zip", mimetype="application/zip")

    def _lieu_deja_connu(cid: str, new: Case) -> bool:
        """Lieu identique à celui déjà enregistré (fiche, brouillon) ou au périmètre du compte."""
        cle = lambda p, z, a: (pyramide.norm(p), pyramide.norm(z), pyramide.norm(a))
        cible = cle(new.province, new.zs, new.aire_sante)
        anciens = []
        c0 = app.store.load(cid)
        if c0:
            anciens.append(cle(c0.province, c0.zs, c0.aire_sante))
        b = app.store.load_brouillon(cid)
        if b:
            anciens.append(cle(b[0].province, b[0].zs, b[0].aire_sante))
        u = g.user
        anciens.append(cle(u.province or "", u.zs or "", (u.aire or "") if u.niveau == "aire" else ""))
        return cible in anciens

    def _msg_hors_liste(hors) -> str:
        return trf("Choisissez {n} dans la liste : les noms des structures sanitaires ne se saisissent pas à la main. "
                   "Si elle manque, demandez au super-administrateur de l'ajouter.", n=tr(hors[-1]))

    def _verif_lieu(province: str, zone: str = "", aire: str = ""):
        hors = pyramide.get().hors_liste(province, zone, aire)
        if hors:
            raise ValueError(_msg_hors_liste(hors))

    def controls(c: Case) -> dict:
        try:
            return _controls(c)
        except Exception:                       # une donnée mal formée ne doit jamais bloquer la fiche
            log.exception("Calcul des contrôles impossible pour %s", c.id)
            return {"score": 0, "missing": [tr("Contrôles indisponibles : vérifier les données saisies")], "risk": "Inconnu",
                    "risk_why": "", "risk_color": theme.BLUE, "exposure": None, "contagious": None,
                    "incubation": [2, 21], "followup": 21,
                    "contacts": {"phrase": "", "total": 0, "suivis": 0, "pct": None}, "lab_delay": None,
                    "lab_threshold": 48, "issues": [{"level": "erreur", "msg": tr("Une donnée empêche les calculs : "
                                                        "vérifier les lignes vides ou incomplètes des tableaux.")}],
                    "suggestions": [], "computed": {"events": [], "places": [], "contacts": [], "labs": []}}

    def _source_info(c: Case):
        src = H.find_source(c)
        if not src:
            return None
        cont = rules.periode_contagieuse(src)
        return {"code": src.code_cas, "j0": src.debut_symptomes.isoformat() if src.debut_symptomes else None,
                "contagieux": [cont[0].isoformat(), cont[1].isoformat()] if cont else None,
                "zs": src.zs, "etat": src.issue}

    def _controls(c: Case) -> dict:
        w = rules.windows(c)
        p = rules.disease_params(c.maladie)
        score, missing = rules.completeness(c)
        cs = rules.contact_summary(c)
        grisk, why = rules.global_risk(c)
        d = rules.lab_delay_hours(c)
        ph = rules.phases(c, H.find_source(c))
        notif = (c.date_notification - c.debut_symptomes).days if c.date_notification and c.debut_symptomes else None
        return {
            "source": _source_info(c), "notif_delai": notif, "j0_retenu": ph.j0.isoformat() if ph.j0 else None,
            "recul": ph.recul, "exposition_source": ph.exposition_source,
            "score": score, "missing": missing, "risk": grisk, "risk_why": why, "risk_color": theme.risk_color(grisk),
            "exposure": [w.exposition[0].isoformat(), w.exposition[1].isoformat()] if w.exposition else None,
            "contagious": [w.contagiosite[0].isoformat(), w.contagiosite[1].isoformat()] if w.contagiosite else None,
            "incubation": [p["incubation_min"], p["incubation_max"]], "followup": p["suivi_contacts"],
            "contacts": {"phrase": cs.phrase, "total": cs.total_connu, "suivis": cs.suivis, "pct": cs.pct_suivi},
            "lab_delay": d, "lab_threshold": p["labo_delai_alerte_h"],
            "issues": [{"level": i.niveau, "msg": i.message} for i in rules.check_consistency(c)],
            "suggestions": [{"texte": s.texte, "affiche": s.affiche or s.texte, "priorite": s.priorite, "raison": s.raison}
                            for s in rules.suggest_actions(c)],
            "computed": {
                "events": [dict(zip(("lvl", "why"), rules.suggest_event_risk(e, c, w))) |
                           {"color": theme.risk_color(rules.suggest_event_risk(e, c, w)[0])} for e in c.events],
                "places": [rules.suggest_place_risk(pl.model_copy(update={"risque": ""}), c) for pl in c.places],
                "contacts": [(lambda e: e.strftime("%d/%m/%Y") if e else "?")(rules.contact_followup_end(gr, c))
                             for gr in c.contacts],
                "labs": [f"{(lb.resultat_le - lb.prelevement).total_seconds() / 3600:.0f} h"
                         if lb.prelevement and lb.resultat_le else "?" for lb in c.labs],
            },
        }

    @app.route("/api/cas/<cid>/places-depuis-chronologie", methods=["POST"])
    @login_required
    def api_prefill(cid):
        c = get_case(cid)
        return jsonify(places=[p.model_dump(mode="json") for p in rules.places_from_events(c)])

    @app.route("/api/cas/<cid>/trous", methods=["POST"])
    @login_required
    def api_gaps(cid):
        c = get_case(cid)
        return jsonify(events=[Event(date_debut=a, date_fin=b, type="Période à documenter", titre="Période à documenter",
                                     description="Activités et contacts à reconstituer", risque="Inconnu",
                                     lieu="?").model_dump(mode="json") for a, b in rules.coverage_gaps(c)])

    @app.route("/api/cas/<cid>/versions")
    @login_required
    def api_versions(cid):
        get_case(cid)
        return jsonify([{"vid": v, "ts": ts, "auteur": a, "commentaire": com}
                        for v, ts, a, com in app.store.versions(cid)])

    # -------------------------------------------------------------- visuels
    def visual_html(c: Case, key: str) -> str:
        if key == "mapping":
            return H.render_mapping_html(c, assets="/assets/")
        if key == "network":
            return H.render_svg_page(network.render_svg(c), tr("Réseau"), assets="/assets/")
        if key == "route":
            return H.render_svg_page(map_view.render_svg(c), tr("Parcours"), assets="/assets/")
        if key == "gantt":
            return H.render_svg_page(gantt.render_svg(c), tr("Frise"), assets="/assets/")
        if key == "clin":
            return H.render_svg_page(clinique.render_svg(c), tr("Parcours clinique"), assets="/assets/")
        if key == "chrono":
            return H.render_svg_page(chrono.render_svg(c), tr("Chronologie simplifiée"), assets="/assets/")
        if key == "dashboard":
            return H.render_svg_page(dashboard.render_svg(zone_cases(c), c.zs), tr("Multi-cas"), assets="/assets/")
        if key in ("chains", "common"):
            return H.render_svg_page(multi_svg(c, key), tr(VISUALS[key]), assets="/assets/")
        abort(404)

    def multi_svg(c: Case, key: str) -> str:
        """Chaînes / lieux communs de la fiche, parmi tous les cas visibles par le compte."""
        mod = chains if key == "chains" else common_places
        return mod.render_svg(visible_cases(), c, g.user.perimetre)

    @app.route("/cas/<cid>/apercu/<key>")
    @login_required
    def preview(cid, key):
        c = get_case(cid)
        resp = Response(visual_html(c, key), mimetype="text/html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/assets/<path:p>")
    def assets(p):
        return send_from_directory(str(H.ASSETS), p, max_age=86400)

    @app.route("/cas/<cid>/telecharger/<fmt>")
    @login_required
    def download(cid, fmt):
        c = get_case(cid)
        key = request.args.get("visuel", "mapping")
        if key not in VISUALS:
            abort(404)
        name = _filename(c, key, fmt)
        if fmt == "json":
            return send_file(io.BytesIO(c.model_dump_json(indent=2).encode("utf-8")), as_attachment=True,
                             download_name=name, mimetype="application/json")
        if fmt == "xlsx":
            out = data_dir() / "exports" / f"{secrets.token_hex(6)}.xlsx"
            storage.export_excel(c, out)
            return _send_and_delete(out, name)
        if fmt == "svg":
            if key == "mapping":
                svg = H.html_to_svg_wrapper(H.render_mapping_html(c))
            elif key == "dashboard":
                svg = dashboard.render_svg(zone_cases(c), c.zs)
            elif key in ("chains", "common"):
                svg = multi_svg(c, key)
            else:
                svg = {"network": network, "route": map_view, "gantt": gantt, "chrono": chrono, "clin": clinique}[key].render_svg(c)
            return send_file(io.BytesIO(svg.encode("utf-8")), as_attachment=True, download_name=name,
                             mimetype="image/svg+xml")
        if fmt == "pptx":
            out = data_dir() / "exports" / f"{secrets.token_hex(6)}.pptx"
            export_mapping_pptx(c, out)
            return _send_and_delete(out, name)
        if fmt in ("png", "png4k", "pdf", "pdfa4", "rapport-pdf", "rapport-pptx"):
            others = [x.model_dump(mode="json") for x in
                      (zone_cases(c) if key == "dashboard" else visible_cases() if key in ("chains", "common") else [])]
            out = data_dir() / "exports" / f"{secrets.token_hex(6)}{Path(name).suffix}"
            ok, msg = render_client.render(c.model_dump(mode="json"), key, fmt, out, others,
                                           zone=g.user.perimetre if key in ("chains", "common") else "")
            if not ok:
                return Response(trf("Export impossible sur ce serveur : {msg}\n\nAstuce : utilisez « Imprimer → "
                                    "Enregistrer en PDF » depuis l'aperçu, ou les formats SVG / PowerPoint.", msg=msg),
                                status=503, mimetype="text/plain; charset=utf-8")
            return _send_and_delete(out, name)
        abort(404)

    def _send_and_delete(path: Path, name: str):
        # ?apercu=1 : le fichier est d'abord affiché dans une page, avec un bouton « Télécharger le fichier »
        if request.args.get("apercu") == "1" and path.suffix.lower() in (".xlsx", ".docx", ".pptx"):
            from urllib.parse import urlencode
            from core import apercu as AP
            try:
                contenu = AP.lire(path)
            except Exception:
                log.exception("Aperçu impossible : %s", name)
                contenu = None
            finally:
                try:
                    path.unlink()
                except OSError:
                    pass
            args = [(k, v) for k, vs in request.args.lists() for v in vs if k != "apercu"]
            lien = request.path + ("?" + urlencode(args) if args else "")
            if contenu is None:
                return redirect(lien)
            ref = request.referrer or "/"
            retour = ref if ref.startswith(request.host_url) else "/"
            return render_template("apercu.html", A=contenu, nom=name, lien=lien, retour=retour)
        data = path.read_bytes()
        try:
            path.unlink()
        except OSError:
            pass
        return send_file(io.BytesIO(data), as_attachment=True, download_name=name)

    # --------------------------------------------- tutoriel cliquable (public : cas fictif, aucune donnée réelle)
    TUTO = Path(__file__).resolve().parent / "static" / "tutoriel"

    @app.route("/tutoriel")
    def tutorial_root():
        return redirect("/tutoriel/")

    @app.route("/tutoriel/")
    @app.route("/tutoriel/<path:p>")
    def tutorial(p="index.html"):
        resp = send_from_directory(str(TUTO), p, max_age=3600)
        if p == "index.html":
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.route("/modele-excel")
    @login_required
    def excel_model():
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.xlsx"
        storage.export_excel_template(out)
        return _send_and_delete(out, "Modele_Mapping_ZS_vierge.xlsx")

    @app.route("/modele-word")
    @login_required
    def word_model():
        from core import modele_narratif
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.docx"
        modele_narratif.generer_docx(out)
        return _send_and_delete(out, "Modele_Narratif_Mapping_vierge.docx")

    @app.route("/modele-powerpoint")
    @login_required
    def pptx_model():
        from core import modele_narratif
        out = data_dir() / "exports" / f"{secrets.token_hex(6)}.pptx"
        modele_narratif.generer_pptx(out)
        return _send_and_delete(out, "Modele_Narratif_Mapping_vierge.pptx")

    @app.route("/sante")
    def health():
        return jsonify(ok=True, version=H.APP_VERSION)

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403,
                               msg=tr("Accès refusé : cette fiche n'est pas dans votre périmètre, ou vous pouvez seulement la consulter.")), 403

    @app.errorhandler(404)
    def notfound(e):
        return render_template("error.html", code=404, msg=tr("Page ou fiche introuvable.")), 404

    return app


def _filename(c: Case, key: str, fmt: str) -> str:
    import re

    def slug(s):
        return re.sub(r"[^\w\-]+", "_", s or "", flags=re.UNICODE).strip("_") or "x"
    base = {"mapping": "Mapping", "chrono": "Chronologie", "clin": "Parcours_clinique", "network": "Reseau", "route": "Parcours", "gantt": "Frise", "dashboard": "MultiCas",
            "chains": "Chaines_transmission", "common": "Lieux_communs"}[key]
    if fmt.startswith("rapport"):
        base = "Rapport"
    ext = {"png": "png", "png4k": "png", "pdf": "pdf", "pdfa4": "pdf", "svg": "svg", "pptx": "pptx", "json": "json",
           "xlsx": "xlsx", "rapport-pdf": "pdf", "rapport-pptx": "pptx"}[fmt]
    suffix = "_4K" if fmt == "png4k" else ("_A4" if fmt == "pdfa4" else "")
    return f"{base}_{slug(c.maladie)}_{slug(c.zs or 'ZS')}_Cas{c.rang or ''}_{date.today():%Y%m%d}{suffix}.{ext}"
