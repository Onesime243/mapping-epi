"""Champs obligatoires avant l'enregistrement d'une fiche (config/champs_obligatoires.yaml)."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import yaml

from core.langue import tr
from core.models import Case

ROOT = Path(__file__).resolve().parent.parent
_CHAMPS: Optional[List[Tuple[str, str]]] = None
VIDES = (None, "", "Inconnu", "Inconnue", "?")


def champs() -> List[Tuple[str, str]]:
    global _CHAMPS
    if _CHAMPS is None:
        with open(ROOT / "config" / "champs_obligatoires.yaml", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        _CHAMPS = [(c["cle"], c.get("libelle") or c["cle"]) for c in data.get("champs", []) if hasattr(Case, c["cle"])
                   or c["cle"] in Case.model_fields]
    return _CHAMPS


def manquants(c: Case) -> List[str]:
    out = []
    for cle, lib in champs():
        if cle == "date_confirmation" and (c.statut or "Confirmé") != "Confirmé":
            continue                      # cas probable ou suspect : pas de confirmation au laboratoire
        v = getattr(c, cle, None)
        if isinstance(v, str):
            v = v.strip()
        if v in VIDES:
            out.append(tr(lib))           # libellé affiché dans la langue de l'utilisateur
    return out


def vide(c: Case) -> bool:
    """Brouillon jamais rempli (seuls les champs pré-remplis depuis le compte : province, zone…)."""
    return (not c.code_cas.strip() and not c.aire_sante.strip() and c.age is None and c.sexe in VIDES
            and not c.debut_symptomes and not c.date_confirmation and not c.events and not c.places
            and not c.contacts and not c.labs and not c.ipc)


def complet(c: Case) -> bool:
    return not manquants(c)


def message(m: List[str]) -> str:
    return (tr("Enregistrement impossible : champ(s) obligatoire(s) manquant(s) : ") + ", ".join(m) +
            tr(". La saisie est gardée en brouillon."))
