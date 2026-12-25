"""Lecture tolérante des valeurs saisies à la main dans les modèles Excel, Word et PowerPoint.

Les équipes de terrain écrivent « 35 ans », « le 02/12/2026 », « 12 décembre 2026 », « Féminin », « OUI »,
« Décédé », « POSITIF », « urgent », « fait »… Ce module ramène chaque valeur à ce que l'outil attend :
    date_souple / datetime_souple   dates JJ/MM/AAAA, AAAA-MM-JJ, mois en lettres, « le », « à 14h30 », nombre Excel
    nombre_souple                   premier nombre d'un texte (« 12 personnes » → 12), « ? » / « ND » → inconnu
    bool_souple                     oui / non / x / ✓ …
    choix_souple                    orthographe de la liste (casse, accents, pluriel, synonymes de terrain)
    symptomes_souples               liste découpée sur ; , • / et retours à la ligne, noms de la liste de l'outil
    age_souple                      « 35 ans », « 8 mois », « 1 an 6 mois », « 5 jours » → (années, mois, jours)
Une valeur illisible lève ValueError avec un message en français : l'import la signale au lieu de la perdre.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Iterable, List, Optional, Tuple


def norm(s) -> str:
    """Minuscules, sans accents, ponctuation réduite à des espaces."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = s.replace("\n", " ").replace("*", " ")
    return " ".join(re.sub(r"[^a-z0-9?' ]+", " ", s).split())


VIDES = {"", "?", "??", "nd", "n d", "na", "n a", "nc", "inconnu", "inconnue", "non renseigne", "non renseignee",
         "ne sait pas", "nsp", "-", "aucune donnee", "pas d'information", "pas d information", "x x", "jj mm aaaa"}


def est_vide(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        s = v.strip()
        return s == "" or s.strip("?-_. /") == "" or norm(s) in VIDES
    return False


# ---------------------------------------------------------------------------------------------- dates
MOIS = {
    "janvier": 1, "janv": 1, "jan": 1, "january": 1,
    "fevrier": 2, "fevr": 2, "fev": 2, "february": 2, "feb": 2,
    "mars": 3, "mar": 3, "march": 3,
    "avril": 4, "avr": 4, "april": 4, "apr": 4,
    "mai": 5, "may": 5,
    "juin": 6, "june": 6, "jun": 6,
    "juillet": 7, "juil": 7, "july": 7, "jul": 7,
    "aout": 8, "august": 8, "aug": 8,
    "septembre": 9, "sept": 9, "sep": 9, "september": 9,
    "octobre": 10, "oct": 10, "october": 10,
    "novembre": 11, "nov": 11, "november": 11,
    "decembre": 12, "dec": 12, "december": 12,
}
_EXCEL_0 = date(1899, 12, 30)


def _annee(y: str) -> int:
    n = int(y)
    return n + 2000 if n < 100 else n


def _construire(j, m, a, s) -> date:
    try:
        return date(_annee(a), int(m), int(j))
    except ValueError:
        raise ValueError(f"Date impossible : « {s} » (jour {j}, mois {m})") from None


def _sans_heure(s: str) -> str:
    return re.split(r"\s+(?:a|vers|de)\s+\d{1,2}\s+h\b|\s+\d{1,2}\s+h\b|\s+\d{1,2}\s+h\s+\d{2}|\s+t\s*\d{2}", s)[0]


def date_souple(v) -> Optional[date]:
    """Date d'une cellule ou d'un texte ; None si vide ou « ? » ; ValueError si illisible."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if 20000 <= v <= 80000:                      # nombre de série Excel (cellule au format Nombre)
            return _EXCEL_0 + timedelta(days=int(v))
        raise ValueError(f"Date invalide : « {v} » (format attendu JJ/MM/AAAA)")
    if est_vide(v):
        return None
    brut = str(v).strip()
    s = norm(brut.replace("/", " / ").replace("-", " - ").replace(".", " . "))
    s = re.sub(r"^(?:le|du|depuis le|depuis|vers le|vers|environ|autour du|aux environs du|date|en date du|~)\s+", "", s)
    s = s.replace("1er ", "1 ").replace("1 er ", "1 ")
    s = re.sub(r"\b(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\b", " ", s)
    s = " ".join(s.split())
    s = _sans_heure(s)
    # AAAA-MM-JJ
    m = re.match(r"^(\d{4})\s*[ /\-.]\s*(\d{1,2})\s*[ /\-.]\s*(\d{1,2})(?!\d)", brut.strip())
    if m:
        return _construire(m.group(3), m.group(2), m.group(1), brut)
    # JJ/MM/AAAA, JJ-MM-AA, JJ.MM.AAAA, JJ MM AAAA
    m = re.match(r"^(\d{1,2})\s*[/\-. ]\s*(\d{1,2})\s*[/\-. ]\s*(\d{2}|\d{4})\b", s.replace(" / ", "/").replace(" - ", "-").replace(" . ", "."))
    if m:
        return _construire(m.group(1), m.group(2), m.group(3), brut)
    # 12 décembre 2026, 12 dec. 26, décembre 12 2026
    m = re.match(r"^(\d{1,2})\s+([a-z]+)\s*\.?\s*(\d{2}|\d{4})\b", s.replace(" . ", " "))
    if m and m.group(2) in MOIS:
        return _construire(m.group(1), MOIS[m.group(2)], m.group(3), brut)
    m = re.match(r"^([a-z]+)\s+(\d{1,2})\s+(\d{4})\b", s)
    if m and m.group(1) in MOIS:
        return _construire(m.group(2), MOIS[m.group(1)], m.group(3), brut)
    if re.fullmatch(r"\d{5}(?:\.0+)?", brut):
        return date_souple(float(brut))
    raise ValueError(f"Date illisible : « {brut} » (écrire JJ/MM/AAAA, ex. 05/12/2026)")


_HEURE = re.compile(r"(?<![\d/.\-])(\d{1,2})\s*[hH:]\s*(\d{2})?(?!\d)")


def heure_souple(s: str) -> Optional[Tuple[int, int]]:
    """« à 14h30 », « 14:30 », « 9h », « 14 h 30 » → (14, 30) ; None sans heure."""
    m = _HEURE.search(str(s))
    if not m:
        return None
    h, mn = int(m.group(1)), int(m.group(2) or 0)
    if h > 23 or mn > 59:
        raise ValueError(f"Heure impossible : « {s} »")
    return h, mn


def datetime_souple(v) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if 20000 <= v <= 80000:
            return datetime.combine(_EXCEL_0, datetime.min.time()) + timedelta(days=float(v))
        raise ValueError(f"Date/heure invalide : « {v} » (format attendu JJ/MM/AAAA HH:MM)")
    if est_vide(v):
        return None
    brut = str(v).strip()
    d = date_souple(brut)
    reste = re.sub(r"^\d{4}-\d{1,2}-\d{1,2}T?", " ", brut)
    hm = heure_souple(reste)
    return datetime(d.year, d.month, d.day, *(hm or (0, 0)))


# ---------------------------------------------------------------------------------------------- nombres
_MOTS_NOMBRES = {"zero": 0, "aucun": 0, "aucune": 0, "personne": 0, "un": 1, "une": 1, "deux": 2, "trois": 3,
                 "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10}


def nombre_souple(v, entier: bool = True):
    """Premier nombre d'une cellule : « 35 ans » → 35, « environ 12 personnes » → 12, « ? » → None."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return int(round(v)) if entier else float(v)
    if est_vide(v):
        return None
    brut = str(v).strip()
    s = brut.replace("\xa0", " ").replace("\u202f", " ")
    m = re.search(r"-?\d[\d ]*(?:[.,]\d+)?", s)
    if m:
        t = m.group(0).replace(" ", "")
        if entier:
            return int(round(float(t.replace(",", "."))))
        return float(t.replace(",", "."))
    n = norm(brut)
    if n.split() and n.split()[0] in _MOTS_NOMBRES:
        return _MOTS_NOMBRES[n.split()[0]]
    raise ValueError(f"Nombre illisible : « {brut} » (écrire un nombre, ou ? si inconnu)")


def age_souple(v) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    """(années, mois, jours) : « 35 ans », « 8 mois », « 1 an 6 mois », « 5 jours », « 2 semaines », 35."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v), None, None
    if est_vide(v):
        return None, None, None
    s = norm(v)
    a = re.search(r"(\d+)\s*(?:ans?|annees?|a)\b", s)
    mo = re.search(r"(\d+)\s*(?:mois|m)\b", s)
    j = re.search(r"(\d+)\s*(?:jours?|j)\b", s)
    sem = re.search(r"(\d+)\s*(?:semaines?|sem)\b", s)
    if a or mo or j or sem:
        jours = (int(j.group(1)) if j else 0) + (7 * int(sem.group(1)) if sem else 0)
        mois = int(mo.group(1)) if mo else None
        annees = int(a.group(1)) if a else 0
        if mois is not None and mois >= 12:
            annees, mois = annees + mois // 12, mois % 12
        if jours >= 31 and not mo:
            mois, jours = jours // 30, jours % 30
        return annees, mois, (jours or None)
    return nombre_souple(v), None, None


# ---------------------------------------------------------------------------------------------- oui / non
_OUI = {"oui", "o", "x", "1", "true", "vrai", "yes", "y", "ok", "coche", "fait", "+"}
_NON = {"non", "n", "0", "false", "faux", "no", "pas", "aucun", "aucune", "neant", "-"}


def bool_souple(v) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if v is None:
        return False
    brut = str(v).strip()
    if brut in ("✓", "✔", "☑", "☒", "■", "x", "X"):
        return True
    if brut in ("", "☐", "□"):
        return False
    n = norm(brut)
    if n in _OUI or n.split()[:1] == ["oui"]:
        return True
    if n in _NON or n in VIDES or n.split()[:1] == ["non"]:
        return False
    raise ValueError(f"Réponse oui / non illisible : « {brut} » (écrire oui ou non)")


# ---------------------------------------------------------------------------------------------- listes
# synonymes de terrain → valeur exacte de la liste (clé = texte normalisé par norm())
SYNONYMES = {
    "sexe": {"m": "M", "masculin": "M", "homme": "M", "h": "M", "male": "M", "garcon": "M", "masc": "M",
             "f": "F", "feminin": "F", "femme": "F", "female": "F", "fille": "F", "fem": "F"},
    "oui_non": {"o": "Oui", "yes": "Oui", "y": "Oui", "x": "Oui", "1": "Oui", "vrai": "Oui",
                "n": "Non", "no": "Non", "0": "Non", "faux": "Non",
                "nsp": "Inconnu", "ne sait pas": "Inconnu", "nd": "Inconnu", "?": "Inconnu", "inconnue": "Inconnu"},
    "maladie": {"ebola": "MVE", "maladie a virus ebola": "MVE", "evd": "MVE", "ebola virus disease": "MVE",
                "fhv ebola": "MVE", "mve 17": "MVE", "mvm": "Marburg", "maladie a virus marburg": "Marburg",
                "monkeypox": "Mpox", "variole simienne": "Mpox", "variole du singe": "Mpox", "measles": "Rougeole",
                "cholera": "Choléra"},
    "statut": {"cas confirme": "Confirmé", "confirmee": "Confirmé", "conf": "Confirmé", "cas probable": "Probable",
               "suspecte": "Suspect", "cas suspect": "Suspect"},
    "issue": {"decede": "Décès", "decedee": "Décès", "deces": "Décès", "dcd": "Décès", "mort": "Décès",
              "morte": "Décès", "dead": "Décès", "decede e": "Décès", "deces communautaire": "Décès",
              "gueri": "Guéri", "guerie": "Guéri", "sorti gueri": "Guéri", "sortie guerie": "Guéri", "gueri e": "Guéri",
              "vivante": "Vivant", "en vie": "Vivant", "alive": "Vivant",
              "hospitalise": "En traitement", "hospitalisee": "En traitement", "sous traitement": "En traitement",
              "au cte": "En traitement", "en cours de traitement": "En traitement", "traitement": "En traitement",
              "en isolement": "En traitement", "pris en charge": "En traitement", "cte": "En traitement"},
    "contact": {"oui": "Contact connu", "connu": "Contact connu", "contact": "Contact connu", "o": "Contact connu",
                "contact connu non suivi": "Contact connu", "oui non suivi": "Contact connu",
                "oui suivi": "Contact connu suivi", "contact suivi": "Contact connu suivi",
                "connu et suivi": "Contact connu suivi", "contact connu et suivi": "Contact connu suivi",
                "suivi": "Contact connu suivi", "oui et suivi": "Contact connu suivi",
                "non": "Non contact", "n": "Non contact", "pas de contact": "Non contact",
                "aucun contact": "Non contact", "non connu": "Non contact", "contact non connu": "Non contact",
                "pas un contact": "Non contact", "non contact connu": "Non contact"},
    "phase_dds": {"seche": "Phase sèche", "sec": "Phase sèche", "humide": "Phase humide", "critique": "Phase critique",
                  "hemorragique": "Phase critique", "phase hemorragique": "Phase critique", "inconnu": "Inconnue"},
    "risque": {"tres haut": "Très élevé", "maximal": "Très élevé", "tres fort": "Très élevé", "haut": "Élevé",
               "fort": "Élevé", "eleve": "Élevé", "moyen": "Modéré", "moyenne": "Modéré", "bas": "Faible",
               "faible": "Faible", "inconnue": "Inconnu"},
    "contact_risk": {"tres eleve": "Très haut", "tres fort": "Très haut", "eleve": "Haut", "fort": "Haut",
                     "moyen": "Modéré", "moyenne": "Modéré", "bas": "Faible"},
    "ipc": {"decontaminee": "Décontaminé", "fait": "Décontaminé", "faite": "Décontaminé", "oui": "Décontaminé",
            "complet": "Décontaminé", "complete": "Décontaminé", "total": "Décontaminé", "totale": "Décontaminé",
            "partielle": "Partiel", "en partie": "Partiel", "en cours": "Partiel", "non fait": "Non",
            "pas fait": "Non", "non faite": "Non", "a faire": "Non"},
    "result": {"pos": "Positif", "positive": "Positif", "+": "Positif", "detecte": "Positif", "detectee": "Positif",
               "neg": "Négatif", "negative": "Négatif", "-": "Négatif", "non detecte": "Négatif",
               "non detectee": "Négatif", "attente": "En attente", "en cours": "En attente", "pending": "En attente",
               "pas encore": "En attente"},
    "priority": {"urgente": "Urgent", "tres urgent": "Urgent", "haute": "Urgent", "immediat": "Urgent",
                 "immediate": "Urgent", "importante": "Important", "moyenne": "Important", "normale": "Normal",
                 "basse": "Normal", "faible": "Normal"},
    "action_status": {"a faire": "À faire", "non fait": "À faire", "pas fait": "À faire", "non commence": "À faire",
                      "non realise": "À faire", "todo": "À faire", "encours": "En cours", "en cours": "En cours",
                      "faite": "Fait", "realise": "Fait", "realisee": "Fait", "termine": "Fait", "terminee": "Fait",
                      "ok": "Fait", "acheve": "Fait", "fini": "Fait", "oui": "Fait"},
    "event_type": {"consultation": "Soins / consultation", "soins": "Soins / consultation",
                   "consultation au cs": "Soins / consultation", "visite medicale": "Soins / consultation",
                   "soin": "Soins / consultation", "hospitalise": "Hospitalisation", "admission": "Hospitalisation",
                   "voyage": "Déplacement", "trajet": "Déplacement", "deplacement": "Déplacement",
                   "mort": "Décès", "deuil": "Funérailles", "veillee": "Funérailles", "veillee mortuaire": "Funérailles",
                   "inhumation": "Enterrement", "eds": "Enterrement", "echantillon": "Prélèvement",
                   "prelevement": "Prélèvement", "resultat": "Laboratoire", "labo": "Laboratoire",
                   "debut des symptomes": "Début maladie", "debut symptomes": "Début maladie",
                   "premiers signes": "Début maladie", "dds": "Début maladie", "maladie": "Début maladie",
                   "transfert": "Référence", "refere": "Référence", "eglise": "Rassemblement religieux",
                   "culte": "Rassemblement religieux", "priere": "Rassemblement religieux",
                   "contact": "Exposition", "enquete": "Investigation", "marche": "Activité communautaire",
                   "rassemblement": "Activité communautaire", "reponse": "Riposte", "vaccination": "Riposte"},
    "transport": {"voiture": "Véhicule", "vehicule": "Véhicule", "taxi": "Véhicule", "bus": "Véhicule",
                  "camion": "Véhicule", "taxi moto": "Moto", "moto taxi": "Moto", "motocyclette": "Moto",
                  "pied": "À pied", "marche": "À pied", "a pieds": "À pied", "bateau": "Pirogue", "canot": "Pirogue",
                  "baleiniere": "Pirogue", "bicyclette": "Vélo"},
    "place_type": {"maison": "Ménage", "domicile": "Ménage", "famille": "Ménage", "parcelle": "Ménage",
                   "cs": "Centre de santé", "poste de sante": "Centre de santé", "centre de sante": "Centre de santé",
                   "csr": "Centre de santé", "hgr": "Hôpital", "hopital general": "Hôpital", "clinique": "Hôpital",
                   "eglise": "Église / lieu de culte", "lieu de culte": "Église / lieu de culte",
                   "mosquee": "Église / lieu de culte", "chambre de priere": "Église / lieu de culte",
                   "quartier": "Village / quartier", "village": "Village / quartier", "deuil": "Funérailles",
                   "cimetiere": "Enterrement", "labo": "Laboratoire", "zs": "Bureau ZS", "bcz": "Bureau ZS"},
    "sample": {"sang": "Sang total", "sang veineux": "Sang total", "st": "Sang total", "ecouvillon": "Swab",
               "ecouvillonnage": "Swab", "prelevement buccal": "Swab", "frottis": "Swab", "urines": "Urine"},
    "unite": {"an": "ans", "annee": "ans", "annees": "ans", "a": "ans"},
    "lien_source": {"menage": "Ménage / famille", "famille": "Ménage / famille", "familial": "Ménage / famille",
                    "meme menage": "Ménage / famille", "soins": "Soins à un malade à domicile",
                    "soins a domicile": "Soins à un malade à domicile", "garde malade": "Soins à un malade à domicile",
                    "nosocomial": "Nosocomial (structure de santé)", "structure de sante": "Nosocomial (structure de santé)",
                    "hopital": "Nosocomial (structure de santé)", "funerailles": "Funérailles / toilette mortuaire",
                    "toilette mortuaire": "Funérailles / toilette mortuaire", "deuil": "Funérailles / toilette mortuaire",
                    "enterrement": "Funérailles / toilette mortuaire", "tradipraticien": "Tradipraticien / lieu de prière",
                    "priere": "Tradipraticien / lieu de prière", "eglise": "Tradipraticien / lieu de prière",
                    "communautaire": "Communautaire / voisinage", "voisin": "Communautaire / voisinage",
                    "voisinage": "Communautaire / voisinage", "agent de sante": "Exposition professionnelle (agent de santé)",
                    "professionnel": "Exposition professionnelle (agent de santé)",
                    "professionnelle": "Exposition professionnelle (agent de santé)"},
}
SYNONYMES["expo_reponse"] = SYNONYMES["oui_non"]
SYNONYMES["bool"] = {"o": "oui", "x": "oui", "yes": "oui", "n": "non", "no": "non"}


def _racine(s: str) -> str:
    """Accord ignoré : « décédées » ~ « décédé », « vomissement » ~ « vomissements »."""
    return " ".join(re.sub(r"(?:es|s|e)$", "", w) if len(w) > 3 else w for w in s.split())


def choix_souple(kind: str, v, valeurs: Iterable[str]) -> str:
    """Valeur exacte de la liste pour une saisie libre ; ValueError si rien ne correspond."""
    valeurs = list(valeurs)
    brut = str(v).strip()
    n = norm(brut)
    for x in valeurs:
        if norm(x) == n:
            return x
    syn = SYNONYMES.get(kind, {})
    if n in syn and syn[n] in valeurs:
        return syn[n]
    r = _racine(n)
    for x in valeurs:
        if _racine(norm(x)) == r:
            return x
    for k, x in syn.items():
        if _racine(k) == r and x in valeurs:
            return x
    if len(n) >= 3:                       # début ou mot entier non ambigu (« sang » → « Sang total »)
        cand = [x for x in valeurs if norm(x).startswith(n) or n in norm(x).split()
                or norm(x).split("/")[0].strip() == n]
        if len(cand) == 1:
            return cand[0]
        cand = [x for x in valeurs if re.search(r"\b" + re.escape(norm(x)) + r"\b", n)]
        if len(cand) == 1:
            return cand[0]
    raise ValueError(f"Valeur non reconnue : « {brut} » (choisir parmi : {', '.join(x for x in valeurs if x)})")


# ---------------------------------------------------------------------------------------------- symptômes
_SYMPT_SYN = {
    "fievre": "Fièvre", "febrile": "Fièvre", "hyperthermie": "Fièvre", "corps chaud": "Fièvre",
    "fatigue": "Fatigue / asthénie", "asthenie": "Fatigue / asthénie", "faiblesse": "Fatigue / asthénie",
    "cephalee": "Céphalées (maux de tête)", "cephalees": "Céphalées (maux de tête)", "maux de tete": "Céphalées (maux de tête)",
    "mal de tete": "Céphalées (maux de tête)", "arthralgie": "Douleurs articulaires", "arthralgies": "Douleurs articulaires",
    "myalgie": "Douleurs musculaires", "myalgies": "Douleurs musculaires", "lombalgie": "Mal au dos",
    "douleur lombaire": "Mal au dos", "odynophagie": "Mal de gorge", "vomissement": "Vomissements",
    "nausee": "Nausées", "diarrhees": "Diarrhée", "hemorragie": "Saignements", "hemorragies": "Saignements",
    "saignement": "Saignements", "hoquets": "Hoquet", "yeux rouges": "Rougeur oculaire",
    "conjonctivite": "Rougeur oculaire", "injection conjonctivale": "Rougeur oculaire",
    "selles noires": "Méléna", "vomissement de sang": "Hématémèse", "saignement gingival": "Gingivorragie",
    "saignement des gencives": "Gingivorragie", "saignement du nez": "Épistaxis", "perte d'appetit": "Anorexie",
    "perte d appetit": "Anorexie", "douleur abdominale": "Douleurs abdominales", "maux de ventre": "Douleurs abdominales",
    "mal de ventre": "Douleurs abdominales", "eruption": "Éruption cutanée", "rash": "Éruption cutanée",
    "toux seche": "Toux",
}


def symptomes_souples(v, connus: Iterable[str]) -> List[str]:
    """« Fièvre, vomissement; céphalées • diarrhée » → noms de la liste de l'outil (les autres gardés tels quels)."""
    if est_vide(v):
        return []
    if isinstance(v, (list, tuple)):
        morceaux = [str(x) for x in v]
    else:
        morceaux = re.split(r"[;,•\n\r·]+|\s+-\s+", str(v))
    connus = list(connus)
    out: List[str] = []

    def un(s: str) -> Optional[str]:
        n = norm(s)
        if not n:
            return None
        for x in connus:
            if norm(x) == n or _racine(norm(x)) == _racine(n):
                return x
        if n in _SYMPT_SYN:
            return _SYMPT_SYN[n]
        if _racine(n) in {_racine(k) for k in _SYMPT_SYN}:
            return next(x for k, x in _SYMPT_SYN.items() if _racine(k) == _racine(n))
        for x in connus:                            # « Céphalées » → « Céphalées (maux de tête) »
            if norm(x).split("(")[0].strip().startswith(n) and len(n) >= 4:
                return x
        return None

    for m in morceaux:
        m = m.strip(" .")
        if not m:
            continue
        x = un(m)
        if x is None and re.search(r"\s+et\s+|/", m):
            parts = [p for p in re.split(r"\s+et\s+|/", m) if p.strip()]
            trad = [un(p) for p in parts]
            if all(trad):
                for t in trad:
                    if t not in out:
                        out.append(t)
                continue
        x = x or (m[:1].upper() + m[1:])
        if x not in out:
            out.append(x)
    return out


# ---------------------------------------------------------------------------------------------- champs de l'outil
def _types(model, key):
    from typing import get_args
    ann = model.model_fields[key].annotation
    args = [a for a in get_args(ann) if a is not type(None)]
    return (args[0] if args else ann), bool(get_args(ann)) and type(None) in get_args(ann)


def valeur(model, key: str, kind: str, v):
    """Valeur d'une cellule convertie pour le champ `key` du modèle (`kind` = type de la colonne du modèle Excel)."""
    from core.excel_model import LISTS
    t, optionnel = _types(model, key)
    if t is bool:
        return bool_souple(v)
    if kind in LISTS and kind != "bool" and t is str:
        if v is None or str(v).strip() == "":
            d = model.model_fields[key].default
            return d if isinstance(d, str) else ""
        if est_vide(v) and "Inconnu" in LISTS[kind]:
            return "Inconnu"
        if est_vide(v) and "Inconnue" in LISTS[kind]:
            return "Inconnue"
        if est_vide(v):
            return ""
        return choix_souple(kind, v, LISTS[kind])
    if t is datetime:
        return datetime_souple(v)
    if t is date:
        return date_souple(v)
    if t is int:
        return nombre_souple(v)
    if t is float:
        return nombre_souple(v, entier=False)
    if v is None:
        return None if optionnel else ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        v = v.strftime("%d/%m/%Y")
    return str(v).strip()


def remplir_cas(c, key: str, kind: str, v) -> bool:
    """Écrit une valeur de la fiche « Cas » ; True si une valeur a été retenue. ValueError si illisible."""
    from config import theme
    if key == "note_pied":
        if str(v or "").strip():
            c.note_pied = str(v).strip()
        return bool(str(v or "").strip())
    if key == "symptomes":
        c.symptomes = symptomes_souples(v, theme.SYMPTOMS)
        return bool(c.symptomes)
    if key == "age":
        a, m, j = age_souple(v)
        c.age = a
        if m is not None:
            c.age_mois = m
        if j:
            c.age_jours = j
        return a is not None
    if key in ("age_mois", "age_jours") and (v is None or str(v).strip() == "") and getattr(c, key) is not None:
        return False                 # déjà lu dans « Âge » (« 1 an 6 mois ») : la case vide ne l'efface pas
    x = valeur(type(c), key, kind, v)
    setattr(c, key, x)
    return x not in (None, "", False)


def cas_kinds():
    """{libellé normalisé: (clé, type)} de la feuille « Cas » (anciens libellés compris)."""
    from core.excel_model import CASE_SECTIONS
    out = {norm(label): (key, kind) for _s, fields in CASE_SECTIONS for key, label, _a, _r, kind in fields}
    out[norm("Issue")] = ("issue", "issue")
    out[norm("Symptômes")] = ("symptomes", "text")
    out[norm("Age")] = ("age", "int")
    return out


def table_kinds():
    """{(feuille, clé): type} des feuilles-tableaux."""
    from core.excel_model import TABLES
    return {(sheet, key): kind for sheet, _t, _c, cols in TABLES for key, _l, _w, kind, _a in cols}


def pyramide_canonique(c) -> List[str]:
    """Province / ZS / AS à l'orthographe de la pyramide ; renvoie les niveaux introuvables (à vérifier)."""
    from core import pyramide
    pyr = pyramide.get()
    c.province, c.zs, c.aire_sante = pyr.canonical(c.province, c.zs, c.aire_sante)
    return pyr.hors_liste(c.province, c.zs, c.aire_sante)
