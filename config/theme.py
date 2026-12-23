"""Thème central : couleurs, niveaux de risque, types d'étapes, polices.

Toute la charte graphique du mapping est définie ici. Modifier une couleur ici
la modifie partout (aperçu, PNG, PDF, SVG, PPTX).
"""

NAVY = "#1F3A5F"
NAVY_DARK = "#152B47"
BG = "#FFFFFF"        # fond blanc (projection)
CARD = "#FFFFFF"
BORDER = "#C5CDD8"   # bordures un peu plus marquées : fond blanc
TEXT = "#000000"      # textes en noir (projection)
MUTED = "#000000"     # anciennement gris : noir pour la projection

# Couleurs modérées (esprit des cartes épidémiologiques) : teinte « appuyée » pour les traits, icônes et textes
BLUE = "#4A7699"     # Inconnu / À investiguer / En cours
GREEN = "#4F8F58"    # Contrôlé / Faible / Décontaminé
ORANGE = "#C77B3A"   # Élevé / Haut / Partiel
RED = "#B4554E"      # Très élevé / Très haut / Non / Décès
PURPLE = "#7B629B"
TEAL = "#3D8783"
YELLOW = "#B8962E"   # Modéré
GREY = "#6B7785"

# … et teinte « douce » pour les badges et étiquettes (fonds), comme la légende d'une carte
SOFT = {BLUE: "#BCCFE0", GREEN: "#A6CB91", ORANGE: "#EBAA82", RED: "#CC746C", PURPLE: "#CBBCDD",
        TEAL: "#A3D1CB", YELLOW: "#EBD68E", GREY: "#DCE1E7"}
INK = "#000000"      # texte foncé, bien lisible


def soft(color: str) -> str:
    """Teinte douce (fond de badge) correspondant à une couleur du thème."""
    return SOFT.get(color, color)


def ink_on(fill: str) -> str:
    """Couleur du texte lisible sur un fond donné : blanc sur fond sombre, encre foncée sinon."""
    h = (fill or "#FFFFFF").lstrip("#")[:6]
    try:
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return INK
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return "#FFFFFF" if lum < 0.3 else INK

FONT_STACK = "'Inter', 'Segoe UI', 'Helvetica Neue', Arial, sans-serif"
PPTX_FONT = "Calibri"

# --- Niveaux de risque des étapes / lieux -----------------------------------
# rang : sert au calcul du risque global (le plus élevé l'emporte)
RISK_LEVELS = {
    "Inconnu":       {"color": BLUE,   "rank": 1, "pattern": "dots"},
    "À investiguer": {"color": BLUE,   "rank": 1, "pattern": "dots"},
    "En cours":      {"color": BLUE,   "rank": 0, "pattern": "none"},
    "Contrôlé":      {"color": GREEN,  "rank": 0, "pattern": "none"},
    "Faible":        {"color": GREEN,  "rank": 1, "pattern": "none"},
    "Modéré":        {"color": YELLOW,  "rank": 2, "pattern": "none"},
    "Élevé":         {"color": ORANGE, "rank": 3, "pattern": "stripes"},
    "Très élevé":    {"color": RED,    "rank": 4, "pattern": "cross"},
}
RISK_CHOICES = ["Inconnu", "À investiguer", "En cours", "Contrôlé", "Faible",
                "Modéré", "Élevé", "Très élevé"]

CONTACT_RISKS = {"Faible": GREEN, "Modéré": YELLOW, "Haut": ORANGE, "Très haut": RED, "Inconnu": BLUE}
CONTACT_RISK_CHOICES = ["Très haut", "Haut", "Modéré", "Faible", "Inconnu"]

IPC_STATUS = {"Décontaminé": GREEN, "Partiel": ORANGE, "Non": RED, "Inconnu": BLUE}
IPC_CHOICES = ["Non", "Partiel", "Décontaminé", "Inconnu"]

ACTION_PRIORITY = {"Urgent": RED, "Important": ORANGE, "Normal": BLUE}
ACTION_PRIORITY_CHOICES = ["Urgent", "Important", "Normal"]
ACTION_STATUS_CHOICES = ["À faire", "En cours", "Fait"]
# piliers de la riposte (actions) ; vide = classé automatiquement d'après le texte de l'action
PILIERS = ["Surveillance", "Suivi des contacts", "Vaccination", "PCI", "Laboratoire", "Prise en charge",
           "Engagement communautaire", "Coordination"]
# causes de blocage ou de retard d'une action (tableau de bord : « obstacles »)
OBSTACLES = ["Réticence communautaire", "Sécurité ou accès", "Rupture d'intrants ou de vaccins",
             "Coordination interzones", "Logistique ou transport", "Ressources humaines", "Fiche non synchronisée", "Autre"]

# Lien épidémiologique : le cas était-il un contact connu (listé) avant sa confirmation ?
CONTACT_STATUS_CHOICES = ["Inconnu", "Contact connu", "Contact connu suivi", "Non contact"]
CONTACT_STATUS_COLORS = {"Contact connu": RED, "Contact connu suivi": RED, "Non contact": RED, "Inconnu": BLUE}

# Phases de la maladie (MVE / Marburg) : point d'infection → incubation → phase sèche → phase humide
CRITIQUE = "#8E3B46"    # phase critique (phase 3 : tournant, aggravation possible)
PHASES = {
    "infection":  {"label": "Point d'infection", "contag": "exposition", "color": BLUE},
    "incubation": {"label": "Avant symptômes", "contag": "non contagieux", "color": TEAL},
    "seche":      {"label": "Phase sèche", "contag": "contagieux dès la fièvre", "color": YELLOW},
    "humide":     {"label": "Phase humide", "contag": "très contagieux", "color": ORANGE},
    "critique":   {"label": "Phase critique", "contag": "très contagieux", "color": CRITIQUE},
    "deces":      {"label": "Décès", "contag": "le plus contagieux", "color": RED},
    "symptomes":  {"label": "Phase symptomatique", "contag": "contagieux", "color": ORANGE},
}
SIGNES_SECS = "fièvre, fatigue, céphalées, douleurs articulaires et musculaires, mal de dos, mal de gorge"
SIGNES_HUMIDES = "diarrhée, nausées / vomissements, saignements, hoquet, rougeur oculaire"
# mots qui signalent l'entrée en phase humide dans la description d'une étape
MOTS_HUMIDES = ("diarrh", "selles liquides", "vomiss", "nausée", "saign", "hémorrag", "hemorrag", "hoquet",
                "rougeur oculaire", "yeux rouges", "conjonctiv", "méléna", "hématémèse", "gingivorr", "épistaxis")
SYMPTOMES_HUMIDES = {"Vomissements", "Nausées", "Diarrhée", "Hoquet", "Rougeur oculaire", "Saignements", "Méléna",
                     "Hématémèse", "Gingivorragie", "Épistaxis", "Saignements aux points d'injection"}

ISSUE_CHOICES = ["En traitement", "Vivant", "Guéri", "Décès", "Inconnu"]     # champ « État » du cas
PHASE_DDS_CHOICES = ["Inconnue", "Phase sèche", "Phase humide", "Phase critique"]
PHASE_DDS_KEYS = {"Phase sèche": "seche", "Phase humide": "humide", "Phase critique": "critique"}
OUI_NON = ["Inconnu", "Oui", "Non"]
SIGNES_CRITIQUES = "défaillance des organes, confusion, convulsions, choc, saignements"
# mots qui signalent la phase critique (phase 3) dans une étape
MOTS_CRITIQUES = ("saign", "hémorrag", "hemorrag", "méléna", "hématémèse", "gingivorr", "épistaxis", "convuls",
                  "confusion", "choc", "coma", "anurie", "défaillance")
ISSUE_COLORS = {"Décès": RED, "Guéri": GREEN, "Vivant": GREEN, "En traitement": ORANGE, "Inconnu": BLUE}

# --- Types d'étapes de la chronologie ---------------------------------------
# color : barre supérieure de la carte ; icon : nom d'icône (render/icons.py)
EVENT_TYPES = {
    "Exposition":               {"color": BLUE,   "icon": "alert"},
    "Investigation":            {"color": BLUE,   "icon": "search"},
    "Période à documenter":     {"color": PURPLE, "icon": "question"},
    "Début maladie":            {"color": GREEN,  "icon": "thermo"},
    "Soins / consultation":     {"color": GREEN,  "icon": "clinic"},
    "Référence":                {"color": ORANGE, "icon": "arrow"},
    "Hospitalisation":          {"color": RED,    "icon": "hospital"},
    "Activité communautaire":   {"color": PURPLE, "icon": "people"},
    "Rassemblement religieux":  {"color": PURPLE, "icon": "church"},
    "Déplacement":              {"color": ORANGE, "icon": "moto"},
    "Décès":                    {"color": RED,    "icon": "cross"},
    "Funérailles":              {"color": ORANGE, "icon": "people"},
    "Enterrement":              {"color": RED,    "icon": "grave"},
    "Prélèvement":              {"color": TEAL,   "icon": "swab"},
    "Laboratoire":              {"color": GREEN,  "icon": "lab"},
    "Riposte":                  {"color": TEAL,   "icon": "shield"},
    "Autre":                    {"color": GREY,   "icon": "dot"},
}
EVENT_TYPE_CHOICES = list(EVENT_TYPES.keys())
# étapes sans personnes exposées autour du cas (pas de « Personnes présentes : à compléter »)
SANS_PERSONNES = {"Investigation", "Laboratoire", "Riposte"}

LAB_RESULTS = ["Positif", "Négatif", "En attente"]
CONTACT_AVEC_SOURCE = {"Contact connu", "Contact connu suivi"}

# Type de lien avec le cas source (contact connu) : un seul choix, enregistré en français
LIEN_SOURCE_CHOICES = ["Ménage / famille", "Soins à un malade à domicile", "Nosocomial (structure de santé)",
                       "Funérailles / toilette mortuaire", "Tradipraticien / lieu de prière", "Communautaire / voisinage",
                       "Exposition professionnelle (agent de santé)", "Autre", "Inconnu"]
# Expositions recherchées dans les 21 jours avant le début des symptômes : (clé, question, libellé du lieu, aide)
EXPOSITIONS = [
    ("malade", "Contact avec une personne malade (hors cas source)", "Lieu", "Qui (lien, sans nom), où, quand"),
    ("structure", "Hospitalisation ou consultation dans une structure de santé", "Structure de santé",
     "Nom de la structure et dates"),
    ("soins", "Soins donnés à un malade", "Lieu", "À domicile ou ailleurs ; protections utilisées"),
    ("funerailles", "Funérailles ou toilette mortuaire", "Lieu", "Lieu, date ; préciser s'il y a eu contact avec le corps"),
    ("deplacement", "Déplacement hors de l'aire de santé", "Destination", "Lieu et dates du déplacement"),
    ("tradi", "Tradipraticien ou lieu de prière", "Lieu", "Tradipraticien, église de prière, guérisseur"),
    ("animaux", "Contact avec des animaux sauvages ou de la viande de brousse", "Lieu", "Chasse, dépeçage, viande trouvée morte"),
    ("professionnel", "Exposition professionnelle (agent de santé)", "Structure de santé", "Soins sans PCI, accident d'exposition"),
]
EXPO_CLES = [k for k, *_ in EXPOSITIONS]
EXPO_COURT = {"malade": "contact avec un malade", "structure": "structure de santé", "soins": "soins à un malade",
              "funerailles": "funérailles", "deplacement": "déplacement", "tradi": "tradipraticien / prière",
              "animaux": "animaux / viande de brousse", "professionnel": "exposition professionnelle"}
EXPO_REPONSES = ["Oui", "Non", "Inconnu"]

PLACE_TYPES = ["Ménage", "Village / quartier", "Centre de santé", "Hôpital", "Église / lieu de culte",
               "Marché", "École", "Funérailles", "Enterrement", "Transport", "Laboratoire", "Bureau ZS", "Autre"]

TRANSPORTS = ["", "Moto", "Véhicule", "À pied", "Pirogue", "Vélo", "Ambulance", "Inconnu"]

ANNEE_MIN = 2026          # première année proposée par les calendriers

DISEASES = ["MVE", "Marburg", "Mpox", "Choléra", "Rougeole", "Autre"]
SEXES = ["M", "F", "Inconnu"]
CASE_STATUS = ["Confirmé", "Probable", "Suspect"]

# Symptômes groupés selon les phases de la maladie (schéma « phase sèche / phase humide »)
SYMPTOM_GROUPS = {
    "Phase sèche": ["Fièvre", "Fatigue / asthénie", "Céphalées (maux de tête)", "Douleurs articulaires",
                    "Douleurs musculaires", "Courbatures", "Mal au dos", "Mal de gorge"],
    "Phase humide": ["Diarrhée", "Nausées", "Vomissements", "Saignements", "Hoquet", "Rougeur oculaire"],
    "Signes hémorragiques": ["Méléna", "Hématémèse", "Gingivorragie", "Épistaxis", "Saignements aux points d'injection"],
    "Autres signes": ["Anorexie", "Douleurs abdominales", "Toux", "Éruption cutanée"],
}
SYMPTOMS = [s for g in SYMPTOM_GROUPS.values() for s in g]
HEMORRHAGIC = set(SYMPTOM_GROUPS["Signes hémorragiques"]) | {"Saignements"}
SYMPTOMES_SECS = set(SYMPTOM_GROUPS["Phase sèche"])
# anciens libellés → libellés actuels (fiches enregistrées avant cette version)
SYMPTOM_ALIASES = {"Asthénie": "Fatigue / asthénie", "Céphalées": "Céphalées (maux de tête)",
                   "Conjonctivite": "Rougeur oculaire", "Myalgies": "Douleurs musculaires",
                   "Arthralgies": "Douleurs articulaires", "Polyarthralgie": "Douleurs articulaires"}


def risk_color(level: str) -> str:
    return RISK_LEVELS.get(level, {"color": GREY})["color"]


def risk_rank(level: str) -> int:
    return RISK_LEVELS.get(level, {"rank": 0})["rank"]


# --- E-Mapping DRC 2.0 : besoins du cas (statuts seulement ; vide = « Non renseigné », jamais un statut inventé)
BESOIN_CHOICES = ["Documenté", "À vérifier", "À planifier", "Sans objet"]
PSY_CHOICES = ["Non évalué", "Évaluation en cours", "Besoin identifié", "Soutien en cours", "Satisfait", "Référé"]
MOTIFS_NON_VACCINATION = ["Refus", "Non joignable", "Grossesse", "Âge", "Contre-indication", "Rupture de vaccins", "Autre"]
BESOINS_CSSE = [("suivi_obstetrical", "Suivi obstétrical"), ("suivi_nouveau_ne", "Suivi du nouveau-né"),
                ("suivi_post_partum", "Suivi post-partum"), ("soutien_nutritionnel", "Soutien nutritionnel"),
                ("continuite_sortie", "Continuité des soins après la sortie")]
BESOINS_PSY = [("besoin_psychosocial", "Besoin psychosocial du cas"), ("soutien_famille", "Soutien à la famille")]
