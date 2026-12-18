"""Pyramide sanitaire de la RDC : Province → Zone de santé → Aire de santé.

Référence : config/rdc_pyramide.csv (26 provinces, ~520 zones de santé,
~7 100 aires de santé) construite à partir du jeu GRID3 / HDX
« DRC Health Zone and Health Area boundaries » (mise à jour 2022),
orthographes harmonisées.

Les aires de santé saisies à la main et absentes de la référence sont
mémorisées dans <données>/pyramide_perso.csv et proposées ensuite.
"""
from __future__ import annotations

import csv
import threading
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "config" / "rdc_pyramide.csv"
_lock = threading.Lock()


# anciennes orthographes de la référence, encore présentes dans des comptes ou des fiches : comparées comme la nouvelle
ALIAS = {"mongbalu": "mongbwalu", "gethy": "gety"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    n = " ".join("".join(c for c in s if unicodedata.category(c) != "Mn").replace("-", " ").split())
    return ALIAS.get(n, n)


import difflib  # noqa: E402
import re  # noqa: E402

# préfixes saisis à la main devant le nom (comparés sur le texte normalisé, apostrophes devenues espaces)
_PREFIXES = {
    "province": ("province de la ", "province de l ", "province du ", "province des ", "province de ", "province ",
                 "prov ", "dps de l ", "dps du ", "dps de ", "dps "),
    "zs": ("zone de sante de ", "zone de sante du ", "zone de sante ", "zs de ", "zs du ", "zs "),
    "aire": ("aire de sante de ", "aire de sante du ", "aire de sante ", "as de ", "as du ", "as "),
}


def cle(s: str) -> str:
    """Nom réduit aux lettres et chiffres (ni espace, ni tiret, ni apostrophe, ni point)."""
    return re.sub(r"[^a-z0-9]", "", norm(s))


def _sans_prefixe(s: str, niveau: str) -> str:
    n = " ".join(re.sub(r"['’`.,;:()]", " ", norm(s)).split())
    for pre in _PREFIXES.get(niveau, ()):
        if n.startswith(pre) and len(n) > len(pre):
            return n[len(pre):]
    return n


def _trouver(keys, value: str, niveau: str, flou: bool = True) -> Optional[str]:
    """Clé de référence correspondant à une saisie libre, ou None.

    1. même nom normalisé ; 2. mêmes lettres et chiffres ; 3. idem sans préfixe (« Province de l'… », « ZS », « AS ») ;
    4. (province et zone seulement) faute de frappe proche, même nombres, sans ambiguïté."""
    keys = list(keys)
    if not value or not keys:
        return None
    n = norm(value)
    for k in keys:
        if norm(k) == n:
            return k
    par_cle = {}
    for k in keys:
        par_cle.setdefault(cle(k), []).append(k)
    for c in (cle(value), cle(_sans_prefixe(value, niveau))):
        if c and len(par_cle.get(c, [])) == 1:
            return par_cle[c][0]
    if not flou or niveau == "aire":
        return None
    c = cle(_sans_prefixe(value, niveau))
    if len(c) < 4:
        return None
    seuil = 0.8 if niveau == "province" else 0.85
    notes = sorted(((difflib.SequenceMatcher(None, c, kc).ratio(), kc) for kc in par_cle
                    if re.findall(r"\d+", kc) == re.findall(r"\d+", c)), reverse=True)
    if notes and notes[0][0] >= seuil and len(par_cle[notes[0][1]]) == 1 and \
            (len(notes) == 1 or notes[0][0] - notes[1][0] >= 0.1):
        return par_cle[notes[0][1]][0]
    return None


class Pyramide:
    def __init__(self, ref: Path = REF, perso: Optional[Path] = None):
        if perso is None:
            from core.paths import data_dir
            perso = data_dir() / "pyramide_perso.csv"
        self.perso = Path(perso)
        self.tree: Dict[str, Dict[str, set]] = defaultdict(lambda: defaultdict(set))
        self._load(ref)
        if self.perso.exists():
            self._load(self.perso)

    def _load(self, path: Path):
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter=";"):
                p, z, a = r["province"].strip(), r["zone_sante"].strip(), r["aire_sante"].strip()
                if not p:
                    continue
                zs = self.tree[p]
                if z:
                    zs[z]
                    if a:
                        zs[z].add(a)

    # -- lecture ------------------------------------------------------------
    def provinces(self) -> List[str]:
        return sorted(self.tree, key=norm)

    def _match(self, keys, value: str) -> Optional[str]:
        n = norm(value)
        for k in keys:
            if norm(k) == n:
                return k
        return None

    def zones(self, province: str = "") -> List[str]:
        if province:
            p = self._match(self.tree, province)
            return sorted(self.tree[p], key=norm) if p else []
        return sorted({z for p in self.tree.values() for z in p}, key=norm)

    def aires(self, province: str = "", zone: str = "") -> List[str]:
        out = set()
        for p, zs in self.tree.items():
            if province and norm(p) != norm(province):
                continue
            for z, aa in zs.items():
                if zone and norm(z) != norm(zone):
                    continue
                out |= aa
        return sorted(out, key=norm)

    def province_of(self, zone: str) -> Optional[str]:
        hits = [p for p, zs in self.tree.items() if self._match(zs, zone)]
        if not hits and zone:                           # « ZS de Bunia », « RWAMPARA. »… : même nom sans préfixe ni ponctuation
            hits = [p for p, zs in self.tree.items() if _trouver(zs, zone, "zs", flou=False)]
        return hits[0] if len(hits) == 1 else None

    def canonical(self, province: str, zone: str = "", aire: str = "") -> tuple:
        """Retourne l'orthographe de référence (ou la saisie si inconnue).

        Tolère les saisies libres d'avant les menus : majuscules, accents, tirets, ponctuation, préfixes
        (« Province de l'Ituri », « ZS Bunia », « AS Kindia ») et, pour la province et la zone de santé
        seulement, une faute de frappe proche (« IYURI »). Province vide ou « ? » : déduite de la zone de santé."""
        province, zone, aire = (province or "").strip(), (zone or "").strip(), (aire or "").strip()
        if province.strip("?. ") == "":
            province = ""
        p = _trouver(self.tree, province, "province") if province else None
        if not p and zone:
            p = self.province_of(zone)
        p = p or province
        z = (_trouver(self.tree[p], zone, "zs") if p in self.tree else None) or zone if zone else zone
        a = aire
        if aire and p in self.tree and z in self.tree[p]:
            a = _trouver(self.tree[p][z], aire, "aire", flou=False) or aire
        return p, z, a

    def hors_liste(self, province: str, zone: str = "", aire: str = "") -> List[str]:
        """Niveaux renseignés absents de la pyramide (province, zone de santé, aire de santé)."""
        out = []
        p = self._match(self.tree, province) if province else None
        if province and not p:
            out.append("la province")
        z = self._match(self.tree[p], zone) if (p and zone) else None
        if zone and not z:
            out.append("la zone de santé")
        if aire and z and not self._match(self.tree[p][z], aire):
            out.append("l’aire de santé")
        return out

    def as_dict(self) -> dict:
        """Structure compacte pour la version web : {province: {zs: [as…]}}."""
        return {p: {z: sorted(a, key=norm) for z, a in sorted(zs.items(), key=lambda kv: norm(kv[0]))}
                for p, zs in sorted(self.tree.items(), key=lambda kv: norm(kv[0]))}

    # -- ajout ---------------------------------------------------------------
    def remember(self, province: str, zone: str, aire: str = "") -> bool:
        """Mémorise une ZS / AS saisie absente de la référence. Retourne True si ajoutée."""
        province, zone, aire = province.strip(), zone.strip(), aire.strip()
        if not province or not zone:
            return False
        p = self._match(self.tree, province)
        if not p:
            return False                     # les provinces sont fixes
        z = self._match(self.tree[p], zone)
        if z and (not aire or self._match(self.tree[p][z], aire)):
            return False
        with _lock:
            new = not self.perso.exists()
            self.perso.parent.mkdir(parents=True, exist_ok=True)
            with open(self.perso, "a", encoding="utf-8", newline="") as f:
                w = csv.writer(f, delimiter=";")
                if new:
                    w.writerow(["province", "zone_sante", "aire_sante"])
                w.writerow([p, z or zone, aire])
        self.tree[p][z or zone]
        if aire:
            self.tree[p][z or zone].add(aire)
        return True


def ajouts(perso: Optional[Path] = None) -> List[dict]:
    """Aires (et zones) ajoutées hors référence GRID3, dans l'ordre d'ajout."""
    if perso is None:
        perso = get().perso
    if not Path(perso).exists():
        return []
    with open(perso, encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f, delimiter=";") if r.get("province")]


_SINGLETON: Optional[Pyramide] = None


def get() -> Pyramide:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = Pyramide()
    return _SINGLETON
