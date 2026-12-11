"""Un ID (N° EPID) = un seul mapping : contrôle à la saisie, à l'enregistrement et à l'import.

Le même cas était souvent créé deux ou trois fois. Avant d'enregistrer, on cherche le même ID (majuscules,
espaces et tirets ignorés) dans les fiches enregistrées et dans les brouillons des autres comptes.
Les fiches d'entraînement (FICTIF) ne comptent pas. Une fiche qui avait déjà cet ID avant (anciens doublons)
n'est pas bloquée : elle reste signalée dans « Doublons possibles » jusqu'à ce que l'équipe tranche.
"""
from __future__ import annotations

from typing import List, Optional

from core.links import _id
from core.models import Case


def _candidats(store, k: str, sauf_id: str) -> List[dict]:
    out = []
    for table, brouillon in (("cases", False), ("brouillons", True)):
        for cid, owner, upd, code in store.db.execute(
                f"SELECT id, owner, updated, json_extract(data, '$.code_cas') FROM {table}").fetchall():
            if cid == sauf_id or not code or _id(code) != k:
                continue
            out.append({"id": cid, "owner": owner or "", "updated": upd or "", "brouillon": brouillon})
    return out


def existants(store, code: str, sauf_id: str = "") -> List[dict]:
    """Autres fiches (enregistrées, puis brouillons) qui portent déjà cet ID. Chaque élément : id, owner,
    brouillon, case, cree_le."""
    k = _id(code or "")
    if not k or (code or "").strip().upper().startswith("FICTIF"):
        return []
    vus, out = set(), []
    crees = None
    for r in _candidats(store, k, sauf_id):
        if r["id"] in vus:            # fiche enregistrée qui a aussi un brouillon : une seule ligne
            continue
        if r["brouillon"]:
            got = store.load_brouillon(r["id"])
            c = got[0] if got else None
        else:
            c = store.load(r["id"])
        if c is None or c.exemple():
            continue
        if crees is None:
            crees = store.created_dates()
        r["case"] = c
        r["cree_le"] = (crees.get(r["id"]) or r["updated"] or "")[:10]
        vus.add(r["id"])
        out.append(r)
    out.sort(key=lambda r: (r["brouillon"], r["cree_le"]))
    return out


def avait_deja(store, cid: str, code: str) -> bool:
    """La fiche portait déjà cet ID (version enregistrée ou brouillon) : ancien doublon, pas de blocage."""
    k = _id(code or "")
    c = store.load(cid)
    if c is not None and _id(c.code_cas or "") == k:
        return True
    got = store.load_brouillon(cid)
    return bool(got and _id(got[0].code_cas or "") == k)


def bloquant(store, case: Case) -> Optional[dict]:
    """Première fiche qui empêche d'enregistrer `case` avec son ID, ou None."""
    if case.exemple():
        return None
    autres = existants(store, case.code_cas, case.id)
    if not autres or avait_deja(store, case.id, case.code_cas):
        return None
    return autres[0]


def _date_fr(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) >= 10 else "?"


def message(code: str, r: dict, nom_compte: str = "") -> str:
    from core.langue import trf
    c: Case = r["case"]
    lieu = ", ".join(x for x in (f"ZS {c.zs}" if c.zs else "", f"AS {c.aire_sante}" if c.aire_sante else "") if x) or "?"
    if r["brouillon"]:
        return trf("Un mapping avec l'ID {id} est déjà en cours de saisie ({lieu}, brouillon de {qui}). "
                   "N'en créez pas un deuxième : demandez à cette personne de vous le partager.",
                   id=(c.code_cas or code).strip(), lieu=lieu, qui=nom_compte or r["owner"] or "?")
    return trf("Un mapping existe déjà avec l'ID {id} ({lieu}, créé le {date} par {qui}). N'en créez pas un deuxième.",
               id=(c.code_cas or code).strip(), lieu=lieu, date=_date_fr(r["cree_le"]), qui=nom_compte or r["owner"] or "?")
