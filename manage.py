"""Administration en ligne de commande (serveur ou poste local).

    python manage.py creer-admin            créer un compte administrateur (questions interactives)
    python manage.py creer-utilisateur      créer un compte (niveau aire, zone, province ou national)
    python manage.py niveau IDENT           changer le niveau / le périmètre d'un compte
    python manage.py utilisateurs           lister les comptes
    python manage.py mot-de-passe IDENT     définir un nouveau mot de passe
    python manage.py desactiver IDENT       désactiver un compte
    python manage.py activer IDENT          réactiver un compte
    python manage.py sauvegarde DOSSIER     copie cohérente de la base + fiches JSON (archive .tar.gz)
    python manage.py renommer-action "ANCIEN" "NOUVEAU" [--appliquer]
    python manage.py harmoniser-lieux [--appliquer]
                                            province, ZS et AS des fiches à l'orthographe de la liste de référence
                                            (sans --appliquer : essai ; avec : sauvegarde puis correction)
    python manage.py dhis2-sync              synchroniser avec DHIS2 : concordance des contacts et identité des cas
                                            pour le pré-remplissage des fiches (variable DHIS2_TOKEN)
                                            renommer une action dans toutes les fiches (sans --appliquer : essai,
                                            rien n'est modifié ; avec --appliquer : sauvegarde de la base d'abord)
"""
from __future__ import annotations

import getpass
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core.paths import data_dir, db_path  # noqa: E402
from core.storage import Store  # noqa: E402
from core.users import NIVEAUX, Users, generate_password  # noqa: E402


def _ask_password() -> str:
    while True:
        p1 = getpass.getpass("Mot de passe (vide = en générer un) : ")
        if not p1:
            p = generate_password()
            print(f"Mot de passe généré : {p}")
            return p
        if p1 == getpass.getpass("Confirmer : "):
            return p1
        print("Les deux saisies diffèrent, recommencez.")


def _ask_scope() -> tuple:
    """Niveau + périmètre, posés en questions."""
    keys = list(NIVEAUX)
    print("Niveau : " + "  ".join(f"{i + 1}={NIVEAUX[k]}" for i, k in enumerate(keys)))
    rep = input("Choix [1 = aire de santé] : ").strip() or "1"
    niveau = keys[int(rep) - 1] if rep.isdigit() and 1 <= int(rep) <= len(keys) else "aire"
    province = zs = aire = ""
    if niveau != "national":
        province = input("Province : ").strip()
    if niveau in ("zone", "aire"):
        zs = input("Zone de santé : ").strip()
    if niveau == "aire":
        aire = input("Aire de santé (facultatif) : ").strip()
    return niveau, province, zs, aire


def create(role: str) -> int:
    us = Users(Store())
    username = input("Identifiant (ex. admin, as.tumba, zs.ganga) : ").strip().lower()
    nom = input("Nom complet : ").strip()
    niveau, province, zs, aire = ("national", "", "", "") if role == "admin" else _ask_scope()
    try:
        u = us.create(username, _ask_password(), nom, role, zs, niveau, province, aire)
    except ValueError as exc:
        print(f"Erreur : {exc}")
        return 1
    print(f"Compte « {u.username} » ({u.role}, {u.niveau_label} : {u.perimetre}) créé.")
    return 0


def backup(dest: str) -> int:
    dest_dir = Path(dest)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "mapping_epi.sqlite"
        src = sqlite3.connect(str(db_path()))
        dst = sqlite3.connect(str(snap))
        src.backup(dst)                     # copie cohérente même pendant l'utilisation
        src.close()
        dst.close()
        out = dest_dir / f"mapping_epi_{stamp}.tar.gz"
        with tarfile.open(out, "w:gz") as tar:
            tar.add(snap, arcname="mapping_epi.sqlite")
            for name in ("cas", "pyramide_perso.csv"):
                p = data_dir() / name
                if p.exists():
                    tar.add(p, arcname=name)
    out.chmod(0o600)
    print(out)
    return 0


def renommer_action(ancien: str, nouveau: str, appliquer: bool) -> int:
    """Remplace le texte d'une action (texte exact, sans tenir compte des espaces autour) dans les fiches
    enregistrées et les brouillons. Les exemples fictifs sont compris. Chaque fiche modifiée garde sa date de
    dernière modification et reçoit une version dans son historique."""
    ancien, nouveau = ancien.strip(), nouveau.strip()
    if not ancien or not nouveau or ancien == nouveau:
        print("Erreur : donner l'ancien et le nouveau texte, différents.")
        return 1
    st = Store()
    fiches = []
    for cid, _maj, owner, c in st.rows_full(None):
        n = sum(1 for a in c.actions if a.texte.strip() == ancien)
        if n:
            fiches.append(("fiche", cid, owner, c, n))
    for cid, _maj, owner, c in st.brouillons():
        n = sum(1 for a in c.actions if a.texte.strip() == ancien)
        if n:
            fiches.append(("brouillon", cid, owner, c, n))
    total = sum(f[4] for f in fiches)
    print(f"« {ancien} » → « {nouveau} » : {total} action(s) dans {len(fiches)} fiche(s) "
          f"({sum(1 for f in fiches if f[0] == 'fiche')} enregistrée(s), {sum(1 for f in fiches if f[0] == 'brouillon')} brouillon(s)).")
    for genre, _cid, owner, c, n in fiches[:50]:
        print(f"  - {genre:9} {(c.code_cas or c.titre_court())[:40]:40} compte {owner or '?':20} {n} action(s)")
    if len(fiches) > 50:
        print(f"  … et {len(fiches) - 50} autre(s).")
    if not appliquer:
        print("Essai seulement : rien n'a été modifié. Relancer avec --appliquer pour faire le remplacement.")
        return 0
    if not fiches:
        return 0
    print("Sauvegarde de la base avant modification :")
    try:
        backup(str(data_dir() / "sauvegardes"))            # dans le dossier des données : toujours accessible
    except OSError as exc:
        print(f"Sauvegarde impossible ({exc}) : rien n'a été modifié.")
        return 1
    for genre, _cid, owner, c, _n in fiches:
        for a in c.actions:
            if a.texte.strip() == ancien:
                a.texte = nouveau
        if genre == "fiche":
            st.save(c, version=True, auteur="renommage", commentaire=f"Action renommée : « {ancien} » → « {nouveau} »",
                    owner=owner, garder_date=True)
        else:
            st.save_brouillon(c, owner or "")
    print(f"Fait : {total} action(s) renommée(s) dans {len(fiches)} fiche(s).")
    return 0


def harmoniser_lieux(appliquer: bool) -> int:
    """Ramène province, zone de santé et aire de santé des fiches et brouillons à l'orthographe de la liste de
    référence (saisies d'avant les menus déroulants : « ITURI », « PROVINCE DE L'ITURI », « IYURI », « ZS Bunia »…).
    Chaque fiche modifiée garde sa date de dernière modification et reçoit une version dans son historique."""
    from collections import Counter
    from core import pyramide
    pyr = pyramide.get()
    st = Store()
    fiches, changements, inconnus = [], Counter(), Counter()
    sources = [("fiche", r) for r in st.rows_full(None)] + [("brouillon", r) for r in st.brouillons()]
    for genre, (cid, _maj, owner, c) in sources:
        avant = (c.province or "", c.zs or "", c.aire_sante or "")
        apres = pyr.canonical(*avant)
        if apres != avant:
            fiches.append((genre, cid, owner, c, apres))
            for nom, a, b in zip(("Province", "ZS", "AS"), avant, apres):
                if a != b:
                    changements[(nom, a, b)] += 1
        for niv in pyr.hors_liste(*apres):
            val = {"la province": apres[0], "la zone de santé": apres[1]}.get(niv, apres[2])
            ctx = {"la province": "", "la zone de santé": apres[0]}.get(niv, f"{apres[0]} / {apres[1]}")
            inconnus[(niv, val, ctx)] += 1
    print(f"{len(fiches)} fiche(s) à corriger ({sum(1 for f in fiches if f[0] == 'fiche')} enregistrée(s), "
          f"{sum(1 for f in fiches if f[0] == 'brouillon')} brouillon(s)) sur {len(sources)}.")
    for (nom, a, b), n in sorted(changements.items(), key=lambda kv: (kv[0][0] != "Province", kv[0][0], kv[0][2], -kv[1])):
        print(f"  {nom:9} « {a or 'vide'} » → « {b} » : {n} fiche(s)")
    if inconnus:
        print("Non reconnus (laissés tels quels, à corriger dans la fiche ou à ajouter à la liste) :")
        for (niv, val, ctx), n in sorted(inconnus.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][1])):
            print(f"  {niv:18} « {val} »{(' (' + ctx + ')') if ctx else ''} : {n} fiche(s)")
    if not appliquer:
        print("Essai seulement : rien n'a été modifié. Relancer avec --appliquer pour faire la correction.")
        return 0
    if not fiches:
        return 0
    print("Sauvegarde de la base avant modification :")
    try:
        backup(str(data_dir() / "sauvegardes"))
    except OSError as exc:
        print(f"Sauvegarde impossible ({exc}) : rien n'a été modifié.")
        return 1
    for genre, _cid, owner, c, (p, z, a) in fiches:
        c.province, c.zs, c.aire_sante = p, z, a
        if genre == "fiche":
            st.save(c, version=True, auteur="harmonisation", commentaire="Lieux harmonisés (province, ZS, AS)",
                    owner=owner, garder_date=True)
        else:
            st.save_brouillon(c, owner or "")
    print(f"Fait : {len(fiches)} fiche(s) corrigée(s).")
    return 0


def main(argv) -> int:
    if not argv or argv[0] in ("-h", "--help", "aide"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    if cmd == "creer-admin":
        return create("admin")
    if cmd == "creer-utilisateur":
        return create("agent")
    if cmd == "sauvegarde":
        return backup(args[0] if args else str(data_dir().parent / "sauvegardes"))
    if cmd == "dhis2-sync":
        from core import dhis2
        try:
            d = dhis2.synchroniser_api(etape=lambda m: print("  " + m, flush=True))
        except RuntimeError as exc:
            print(f"Erreur : {exc}")
            return 1
        print(f"DHIS2 synchronisé : {d['n_ll']} alertes, {d['n_contacts']} contacts ({d['n_cas_avec_contacts']} cas index), "
              f"{d.get('n_identite', 0)} identités pour le pré-remplissage des fiches.")
        return 0
    if cmd == "harmoniser-lieux":
        return harmoniser_lieux("--appliquer" in args)
    if cmd == "renommer-action":
        pos = [x for x in args if x != "--appliquer"]
        if len(pos) != 2:
            print('Usage : manage.py renommer-action "ANCIEN" "NOUVEAU" [--appliquer]')
            return 1
        return renommer_action(pos[0], pos[1], "--appliquer" in args)
    us = Users(Store())
    if cmd == "utilisateurs":
        for u in us.list():
            print(f"{u.username:24} {u.role:6} {u.niveau_label:14} {u.perimetre:32} {'actif' if u.actif else 'désactivé':10} {u.nom}  "
                  f"(dernière connexion : {u.derniere_connexion or 'jamais'})")
        return 0
    if cmd == "niveau" and args:
        try:
            us.set_scope(args[0], *_ask_scope())
        except ValueError as exc:
            print(f"Erreur : {exc}")
            return 1
        u = us.get(args[0])
        print(f"Fait : {u.niveau_label}, {u.perimetre}.")
        return 0
    if cmd in ("mot-de-passe", "desactiver", "activer") and args:
        try:
            if cmd == "mot-de-passe":
                us.set_password(args[0], _ask_password())
            else:
                us.update(args[0], actif=(cmd == "activer"))
        except ValueError as exc:
            print(f"Erreur : {exc}")
            return 1
        print("Fait.")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
