"""Partage d'un mapping et passation (le malade change de structure), messagerie interne.

Deux façons de faire travailler un collègue sur une fiche :
- **partage** : le destinataire peut compléter la fiche ; l'auteur reste responsable ;
- **passation** (transfert du malade vers une autre structure) : le destinataire devient responsable de la fiche
  (propriétaire) ; l'ancien responsable garde la lecture.
Chaque partage dépose un message dans la boîte du destinataire (cloche en haut de l'écran, page Messages).
Quand le destinataire complète la fiche pour la première fois, l'auteur du partage est prévenu.
Rien ne sort de l'outil (ni courriel ni WhatsApp). Un partage peut être retiré ; tout est daté et tracé.
"""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Set

MODES = ("partage", "passation")
MOTIFS = ["Transfert du malade vers une autre structure", "Renfort pour compléter le narratif",
          "Relecture / validation", "Autre"]


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


def init(store) -> None:
    store.db.execute("""CREATE TABLE IF NOT EXISTS partages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, de TEXT NOT NULL, a TEXT NOT NULL,
        mode TEXT NOT NULL, motif TEXT, message TEXT, cree_le TEXT, actif INTEGER NOT NULL DEFAULT 1,
        retire_le TEXT, retire_par TEXT, premiere_modif_le TEXT)""")
    store.db.execute("""CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, destinataire TEXT NOT NULL, de TEXT, type TEXT, titre TEXT,
        texte TEXT, case_id TEXT, cree_le TEXT, lu_le TEXT)""")
    store.db.execute("CREATE INDEX IF NOT EXISTS idx_partages_a ON partages(a, actif)")
    store.db.execute("CREATE INDEX IF NOT EXISTS idx_messages_dest ON messages(destinataire, lu_le)")
    store.db.commit()


_COLS = ("id", "case_id", "de", "a", "mode", "motif", "message", "cree_le", "actif", "retire_le", "retire_par",
         "premiere_modif_le")


def _ligne(r) -> dict:
    return dict(zip(_COLS, r))


# ------------------------------------------------------------------ droits
def droits_de(store, username: str) -> Dict[str, Set[str]]:
    """{"edition": cas qu'il peut compléter, "lecture": cas passés à un autre qu'il peut encore consulter}."""
    init(store)
    ed, lec = set(), set()
    for cid, de, a, mode in store.db.execute(
            "SELECT case_id, de, a, mode FROM partages WHERE actif=1 AND (a=? OR de=?)", (username, username)):
        if a == username:
            ed.add(cid)
        elif mode == "passation":
            lec.add(cid)                 # l'ancien responsable garde la lecture
    return {"edition": ed, "lecture": lec}


def du_cas(store, case_id: str, actifs: bool = True) -> List[dict]:
    init(store)
    sql = f"SELECT {', '.join(_COLS)} FROM partages WHERE case_id=?" + (" AND actif=1" if actifs else "")
    return [_ligne(r) for r in store.db.execute(sql + " ORDER BY id", (case_id,))]


# ------------------------------------------------------------------ partager / passer la main / retirer
def partager(store, case, de: str, destinataires: List[str], mode: str, motif: str, message: str,
             nom_de: str = "", structure_de: str = "") -> List[int]:
    if mode not in MODES:
        raise ValueError("mode inconnu")
    if not destinataires:
        raise ValueError("Choisissez au moins un destinataire.")
    if mode == "passation" and len(destinataires) != 1:
        raise ValueError("Une passation se fait vers une seule personne, qui devient responsable de la fiche.")
    init(store)
    motif, message = (motif or "").strip()[:120], (message or "").strip()[:500]
    deja = {p["a"] for p in du_cas(store, case.id)}
    ids = []
    code = case.code_cas or case.titre_court()
    with store.lock:
        for a in destinataires:
            if a == de or (a in deja and mode == "partage"):
                continue
            store.db.execute(
                "INSERT INTO partages(case_id, de, a, mode, motif, message, cree_le) VALUES(?,?,?,?,?,?,?)",
                (case.id, de, a, mode, motif, message, _maintenant()))
            ids.append(store.db.execute("SELECT MAX(id) FROM partages").fetchone()[0])
            titre = ("Une fiche vous a été passée : vous en êtes maintenant responsable" if mode == "passation"
                     else "Un mapping vous a été partagé")
            texte = f"{code} · {nom_de or de}" + (f" · {structure_de}" if structure_de else "")
            if motif:
                texte += f" · {motif}"
            if message:
                texte += f"\n« {message} »"
            store.db.execute("INSERT INTO messages(destinataire, de, type, titre, texte, case_id, cree_le) "
                             "VALUES(?,?,?,?,?,?,?)", (a, de, mode, titre, texte, case.id, _maintenant()))
        if mode == "passation" and ids:
            store.db.execute("UPDATE cases SET owner=? WHERE id=?", (destinataires[0], case.id))
            store.db.execute("UPDATE brouillons SET owner=? WHERE id=?", (destinataires[0], case.id))
        store.db.commit()
    return ids


def retirer(store, pid: int, par: str) -> Optional[dict]:
    """Retire un partage (pas une passation : la responsabilité ne se reprend que par une nouvelle passation)."""
    init(store)
    r = store.db.execute(f"SELECT {', '.join(_COLS)} FROM partages WHERE id=?", (int(pid),)).fetchone()
    if not r:
        return None
    p = _ligne(r)
    if p["mode"] != "partage" or not p["actif"]:
        return None
    with store.lock:
        store.db.execute("UPDATE partages SET actif=0, retire_le=?, retire_par=? WHERE id=?", (_maintenant(), par, p["id"]))
        store.db.commit()
    return p


def premiere_modification(store, case, username: str, nom: str = "") -> None:
    """Le destinataire complète la fiche pour la première fois : l'auteur du partage est prévenu (une fois)."""
    init(store)
    lignes = store.db.execute("SELECT id, de FROM partages WHERE case_id=? AND a=? AND actif=1 AND premiere_modif_le IS NULL",
                              (case.id, username)).fetchall()
    if not lignes:
        return
    code = case.code_cas or case.titre_court()
    with store.lock:
        for pid, de in lignes:
            store.db.execute("UPDATE partages SET premiere_modif_le=? WHERE id=?", (_maintenant(), pid))
            store.db.execute("INSERT INTO messages(destinataire, de, type, titre, texte, case_id, cree_le) VALUES(?,?,?,?,?,?,?)",
                             (de, username, "modification", "Le mapping partagé a été complété",
                              f"{code} · {nom or username}", case.id, _maintenant()))
        store.db.commit()


# ------------------------------------------------------------------ messagerie
_MCOLS = ("id", "destinataire", "de", "type", "titre", "texte", "case_id", "cree_le", "lu_le")


def deposer(store, destinataire: str, type_: str, titre: str, texte: str = "", case_id: Optional[str] = None,
            de: str = "") -> None:
    """Message interne simple (ex. « Votre téléchargement groupé est prêt »)."""
    init(store)
    with store.lock:
        store.db.execute("INSERT INTO messages(destinataire, de, type, titre, texte, case_id, cree_le) VALUES(?,?,?,?,?,?,?)",
                         (destinataire, de, type_, titre, texte, case_id, _maintenant()))
        store.db.commit()


def messages(store, username: str, n: int = 200) -> List[dict]:
    init(store)
    return [dict(zip(_MCOLS, r)) for r in store.db.execute(
        f"SELECT {', '.join(_MCOLS)} FROM messages WHERE destinataire=? ORDER BY id DESC LIMIT ?", (username, n))]


def non_lus(store, username: str) -> int:
    init(store)
    return store.db.execute("SELECT COUNT(*) FROM messages WHERE destinataire=? AND lu_le IS NULL", (username,)).fetchone()[0]


def lire(store, mid: int, username: str) -> Optional[dict]:
    init(store)
    r = store.db.execute(f"SELECT {', '.join(_MCOLS)} FROM messages WHERE id=? AND destinataire=?", (int(mid), username)).fetchone()
    if not r:
        return None
    with store.lock:
        store.db.execute("UPDATE messages SET lu_le=COALESCE(lu_le, ?) WHERE id=?", (_maintenant(), int(mid)))
        store.db.commit()
    return dict(zip(_MCOLS, r))


def tout_lu(store, username: str) -> None:
    init(store)
    with store.lock:
        store.db.execute("UPDATE messages SET lu_le=? WHERE destinataire=? AND lu_le IS NULL", (_maintenant(), username))
        store.db.commit()
