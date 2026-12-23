"""Modèles de données (pydantic v2).

Principe : une valeur inconnue reste explicitement inconnue.
- un nombre de contacts inconnu est `None` (affiché « ? »), différent de 0 ;
- une date inconnue est `None` (affichée « ? »).
"""
from __future__ import annotations

import datetime as _dt
import uuid
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


def _id() -> str:
    return uuid.uuid4().hex[:10]



# Nombres plausibles : au-delà, la valeur est une erreur de saisie (souvent un numéro de téléphone tapé dans
# une colonne « Nombre »). Elle n'est ni affichée ni additionnée ni conservée (un téléphone ne doit pas rester
# dans l'outil) ; le champ redevient « ? » et l'anomalie est signalée dans les contrôles de la fiche.
LIMITE_GROUPE = 10000        # personnes d'une catégorie de contacts (listés, suivis, vaccinés…)
LIMITE_LIEU = 100000         # personnes exposées dans un lieu


def _plausible(obj, champs, limite):
    garde = set(obj.aberrants)
    for k in champs:
        v = getattr(obj, k)
        if v is not None and (v < 0 or v > limite):
            object.__setattr__(obj, k, None)
            garde.add(k)
        elif v is not None:
            garde.discard(k)              # valeur ressaisie correctement : l'alerte disparaît
    object.__setattr__(obj, "aberrants", sorted(garde))
    return obj


NOTE_PIED_DEFAUT = "TASK FORCE PRÉSIDENTIELLE EBOLA 17 - Système de Gestion de l'Incident MVE 17"
_ANCIENNE_NOTE = "À mettre à jour à chaque nouvelle information d'investigation."

class Event(BaseModel):
    id: str = Field(default_factory=_id)
    date_debut: Optional[date] = None
    date_fin: Optional[date] = None
    heure: str = ""                 # ex. "23h", "04h", "15–17h"
    heure_approx: bool = False      # affiche "~23h"
    date_incertaine: bool = False
    lieu: str = ""
    lieu_arrivee: str = ""          # pour un déplacement « A → B »
    type: str = "Autre"
    titre: str = ""
    description: str = ""
    transport: str = ""
    personnes: str = ""             # personnes présentes / accompagnants
    contact_corps: bool = False     # contact avec le corps / toilette mortuaire
    liquides: bool = False          # liquides biologiques (saignements, vomissements…)
    sans_pci: bool = False          # soins ou contact sans mesures PCI
    securise: bool = False          # enterrement digne et sécurisé / transport sécurisé
    risque: str = ""                # vide = risque suggéré automatiquement
    nb_trajets: Optional[int] = None  # déplacement répété (ex. 5 allers) : une seule flèche épaisse sur la carte
    poe_poc: str = ""               # point d'entrée / de contrôle franchi pendant ce déplacement


class Place(BaseModel):
    id: str = Field(default_factory=_id)
    nom: str = ""
    type: str = "Autre"
    population: str = ""            # personnes exposées
    nombre: Optional[int] = None
    risque: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    aberrants: List[str] = Field(default_factory=list)   # colonnes dont la valeur saisie était aberrante (supprimée)

    @model_validator(mode="after")
    def _nombres(self):
        return _plausible(self, ("nombre",), LIMITE_LIEU)


class ContactGroup(BaseModel):
    id: str = Field(default_factory=_id)
    categorie: str = ""
    lien: str = ""
    nombre: Optional[int] = None    # None = « ? »
    suivis: Optional[int] = None
    vaccines: Optional[int] = None  # contacts vaccinés (vaccination en anneau) ; None = « ? »
    risque: str = "Haut"
    lieu: str = ""
    dernier_contact: Optional[date] = None
    libelle_nombre: str = ""        # suffixe affiché, ex. « listés »
    # cascade des contacts : chaque étape a son propre nombre, saisi, jamais déduit (None = « ? »)
    exposes: Optional[int] = None         # personnes exposées estimées
    symptomatiques: Optional[int] = None  # contacts devenus symptomatiques
    confirmes: Optional[int] = None       # contacts devenus cas confirmés
    eligibles: Optional[int] = None       # contacts éligibles à la vaccination
    motif_non_vaccination: str = ""       # principal motif de non-vaccination (config.theme.MOTIFS_NON_VACCINATION)
    aberrants: List[str] = Field(default_factory=list)   # colonnes dont la valeur saisie était aberrante (supprimée)

    @model_validator(mode="after")
    def _nombres(self):
        return _plausible(self, ("nombre", "suivis", "vaccines", "exposes", "symptomatiques", "confirmes", "eligibles"),
                          LIMITE_GROUPE)


class IPCSite(BaseModel):
    id: str = Field(default_factory=_id)
    site: str = ""
    statut: str = "Non"
    date: Optional[_dt.date] = None
    equipe: str = ""
    produit: str = ""
    adresse: str = ""               # adresse du site (avenue, quartier, repère) : carte du parcours, pas le mapping
    identifie_le: Optional[_dt.date] = None   # site identifié comme à décontaminer
    verifie_le: Optional[_dt.date] = None     # vérification après décontamination
    preuve: str = ""                # preuve de l'intervention (photo, fiche, rapport)


class LabSample(BaseModel):
    id: str = Field(default_factory=_id)
    type: str = "Swab"
    laboratoire: str = ""
    prelevement: Optional[datetime] = None
    envoi: Optional[datetime] = None
    reception: Optional[datetime] = None
    resultat_le: Optional[datetime] = None
    resultat: str = ""              # Positif / Négatif / En attente


class Action(BaseModel):
    id: str = Field(default_factory=_id)
    texte: str = ""
    priorite: str = "Important"
    responsable: str = ""
    echeance: Optional[date] = None
    statut: str = "À faire"
    auto: bool = False              # issue d'une suggestion automatique
    pilier: str = ""                # vide = déduit du texte (core/piliers.py)
    obstacle: str = ""              # cause de blocage ou de retard (config.theme.OBSTACLES) ; vide = aucun
    preuve: str = ""                # preuve ou justificatif de réalisation (photo, fiche, rapport, référence)
    valide_par: str = ""            # superviseur qui a vérifié la réalisation


def _sans_coordonnees(t: str) -> str:
    """Retire téléphones et courriels d'un texte libre (jamais de coordonnées personnelles dans la fiche)."""
    import re
    t = re.sub(r"(?:\+?243|\b0)\s?\d{2,3}[\s.-]?\d{3}[\s.-]?\d{3,4}", "", t or "")
    t = re.sub(r"\S+@\S+", "", t)
    return re.sub(r"\s{2,}", " ", t).strip()


class Exposition(BaseModel):
    """Une exposition recherchée dans les 21 jours avant le début des symptômes (liste fixe : config.theme.EXPOSITIONS)."""
    cle: str = ""
    reponse: str = ""               # Oui / Non / Inconnu ; vide = non renseigné (à compléter)
    date_debut: Optional[date] = None
    date_fin: Optional[date] = None
    lieu: str = ""                  # lieu ou structure de santé (jamais un nom de personne)
    precision: str = ""
    contact_corps: bool = False     # funérailles : contact avec le corps

    @field_validator("lieu", "precision")
    @classmethod
    def _texte(cls, v):
        return _sans_coordonnees(v)

    @field_validator("reponse")
    @classmethod
    def _reponse(cls, v):
        n = (v or "").strip().lower()
        if n in ("oui", "o", "yes", "y", "x"):
            return "Oui"
        if n in ("non", "n", "no"):
            return "Non"
        if n in ("inconnu", "inconnue", "inc", "?", "ne sait pas", "nsp", "unknown"):
            return "Inconnu"
        return ""

    @property
    def question(self) -> str:
        from config.theme import EXPOSITIONS
        return next((q for k, q, *_ in EXPOSITIONS if k == self.cle), self.cle)


def expo_cle(question) -> str:
    """Clé de la question d'exposition (libellé de la liste, casse et accents ignorés, ou clé elle-même)."""
    import unicodedata
    from config.theme import EXPOSITIONS
    n = lambda t: " ".join(unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower().split())
    q = n(question)
    for k, lib, *_ in EXPOSITIONS:
        if q in (k, n(lib)) or (len(q) > 12 and n(lib).startswith(q[:20])):
            return k
    return ""


def expositions_normalisees(liste) -> List[Exposition]:
    """Toujours les questions de la liste fixe, dans l'ordre ; les réponses déjà saisies sont gardées."""
    from config.theme import EXPO_CLES
    par = {}
    for x in liste or []:
        x = x if isinstance(x, Exposition) else Exposition.model_validate(x)
        if x.cle in EXPO_CLES and x.cle not in par:
            par[x.cle] = x
    return [par.get(k) or Exposition(cle=k) for k in EXPO_CLES]


class Case(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    code_cas: str = ""                      # identifiant alphanumérique (ex. N° EPID : RDC-HUE-WAM-26-001)
    rang: Optional[int] = None
    maladie: str = "MVE"
    sexe: str = "Inconnu"
    age: Optional[int] = None               # années révolues (0 pour un bébé de moins d'un an)
    age_unite: str = "ans"                  # toujours « ans » ; les anciennes fiches « mois » sont converties
    age_mois: Optional[int] = None          # mois en plus des années (0 à 11)
    age_jours: Optional[int] = None         # jours en plus (0 à 30) : nouveau-nés et nourrissons
    profession: str = ""
    province: str = ""
    zs: str = ""
    aire_sante: str = ""
    village: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    statut: str = "Confirmé"
    date_confirmation: Optional[date] = None
    issue: str = "Inconnu"
    investigateur: str = ""
    date_investigation: Optional[date] = None

    debut_symptomes: Optional[date] = None   # date RAPPORTÉE par l'équipe (J0), jamais recalculée
    debut_phase_humide: Optional[date] = None   # vide = détectée dans la chronologie ou estimée (J0 + 4)
    phase_dds: str = "Inconnue"              # phase des premiers signes rapportés : Phase sèche / humide / critique
    contact_connu: str = "Inconnu"           # Contact connu / Contact connu suivi / Non contact / Inconnu
    id_cas_source: str = ""                  # ID du cas dont il est le contact (obligatoire si contact connu)
    date_contact_source: Optional[date] = None   # dernier contact avec le cas source (contact connu)
    lien_source: str = ""                    # type de lien avec le cas source (config.theme.LIEN_SOURCE_CHOICES)
    lien_source_precision: str = ""          # précision courte, sans nom de personne
    date_notification: Optional[date] = None
    date_alerte: Optional[date] = None           # alerte remontée (structure, communauté, RECO…)
    date_isolement: Optional[date] = None        # isolement effectif du cas
    date_admission_cte: Optional[date] = None    # admission au CTE / CTI
    contacts_dhis2_listes: Optional[int] = None  # contacts listés dans DHIS2 (saisie manuelle en attendant l'API)
    contacts_dhis2_suivis: Optional[int] = None  # contacts suivis dans DHIS2
    # parcours de prise en charge (étape 2 Clinique)
    date_premiere_consultation: Optional[date] = None
    date_reference: Optional[date] = None
    date_decision_transfert: Optional[date] = None
    date_debut_traitement: Optional[date] = None
    date_sortie: Optional[date] = None
    date_rdv_post_guerison: Optional[date] = None
    # besoins du cas (étape 9) : statuts seulement, vide = « Non renseigné »
    suivi_obstetrical: str = ""
    suivi_nouveau_ne: str = ""
    suivi_post_partum: str = ""
    soutien_nutritionnel: str = ""
    continuite_sortie: str = ""
    besoin_psychosocial: str = ""
    soutien_famille: str = ""
    vaccine: str = "Inconnu"                 # Oui / Non / Inconnu
    date_vaccination: Optional[date] = None
    date_debut_anneau: Optional[date] = None     # début de la vaccination de l'anneau autour du cas
    sequencage: str = ""                     # résultat du séquençage (clade, lignée, lien génomique)
    agent_sante: str = "Inconnu"             # agent de santé / prestataire (PPL) : Oui / Non / Inconnu
    agent_sante_structure: str = ""          # catégorie et structure de l'agent de santé
    symptomes: List[str] = Field(default_factory=list)
    symptomes_autres: str = ""
    date_deces: Optional[date] = None

    risque_global: str = ""         # vide = calculé automatiquement

    events: List[Event] = Field(default_factory=list)
    expositions: List[Exposition] = Field(default_factory=lambda: expositions_normalisees([]))   # 21 jours avant les symptômes (liste fixe)

    @field_validator("expositions", mode="before")
    @classmethod
    def _expositions(cls, v):
        return expositions_normalisees(v)

    @field_validator("lien_source_precision")
    @classmethod
    def _lien_prec(cls, v):
        return _sans_coordonnees(v)

    @field_validator("note_pied")
    @classmethod
    def _note_pied(cls, v):
        # Les cas déjà enregistrés avec l'ancien texte standard reçoivent le nouveau.
        v = (v or "").strip()
        return NOTE_PIED_DEFAUT if (not v or v.startswith(_ANCIENNE_NOTE)) else v

    @field_validator("symptomes")
    @classmethod
    def _symptomes(cls, v):
        from config.theme import SYMPTOM_ALIASES
        out: List[str] = []
        for s in v or []:
            s = SYMPTOM_ALIASES.get(str(s).strip(), str(s).strip())
            if s and s not in out:
                out.append(s)
        return out

    places: List[Place] = Field(default_factory=list)
    contacts: List[ContactGroup] = Field(default_factory=list)
    ipc: List[IPCSite] = Field(default_factory=list)
    labs: List[LabSample] = Field(default_factory=list)
    actions: List[Action] = Field(default_factory=list)
    suggestions_rejetees: List[str] = Field(default_factory=list)
    aberrants: List[str] = Field(default_factory=list)   # champs dont la valeur saisie était aberrante (supprimée)

    @model_validator(mode="after")
    def _age(self):
        # anciennes fiches « 18 mois » → 1 an 6 mois ; mois seuls → 0 an ; mois > 11 reportés en années
        if (self.age_unite or "").startswith("mois") and self.age is not None:
            tot = self.age + (self.age_mois or 0)
            self.age, self.age_mois = tot // 12, (tot % 12) or None
        self.age_unite = "ans"
        if self.age_jours is not None:
            if self.age_jours < 0:
                self.age_jours = None
            elif self.age_jours > 30:          # 45 jours → 1 mois 15 jours (mois de 30 jours)
                self.age_mois = (self.age_mois or 0) + self.age_jours // 30
                self.age_jours = (self.age_jours % 30) or None
            elif self.age_mois is None and self.age is None:
                self.age = 0
        if self.age_mois is not None:
            if self.age_mois < 0:
                self.age_mois = None
            elif self.age_mois > 11:
                self.age = (self.age or 0) + self.age_mois // 12
                self.age_mois = (self.age_mois % 12) or None
            elif self.age is None:
                self.age = 0
        return self

    def age_annees(self) -> Optional[float]:
        """Âge exact en années décimales (8 mois → 0,67) ; None si inconnu."""
        if self.age is None:
            return None
        return round(self.age + (self.age_mois or 0) / 12 + (self.age_jours or 0) / 365.25, 3)

    def age_texte(self, vide: str = "?") -> str:
        """« 25 ans », « 1 an 6 mois », « 8 mois », « 2 mois 10 jours », « 5 jours », « moins d'un an » (traduit).
        Les jours ne s'affichent que avant un an."""
        from core.langue import tr
        if self.age is None:
            return vide
        a, m, j = self.age, self.age_mois or 0, self.age_jours or 0
        an = lambda n: f"{n} " + tr("an" if n == 1 else "ans")
        jr = lambda n: f"{n} " + tr("jour" if n == 1 else "jours")
        if a and m:
            return f"{an(a)} {m} " + tr("mois")
        if a:
            return an(a)
        if m and j:
            return f"{m} " + tr("mois") + " " + jr(j)
        if m:
            return f"{m} " + tr("mois")
        return jr(j) if j else tr("moins d'un an")

    @model_validator(mode="after")
    def _nombres(self):
        return _plausible(self, ("contacts_dhis2_listes", "contacts_dhis2_suivis"), 10 * LIMITE_GROUPE)

    entrainement: bool = False      # exemple fictif : hors liste des cas, analyses, carte et synchronisation
    note_pied: str = NOTE_PIED_DEFAUT
    modifie_le: Optional[datetime] = None
    modifie_par: str = ""

    # ------------------------------------------------------------------
    def exemple(self) -> bool:
        """Fiche d'entraînement (exemple fictif) : jamais comptée avec les vrais cas."""
        return self.entrainement or self.code_cas.strip().upper().startswith("FICTIF")

    def titre_court(self) -> str:
        rang = self.code_cas.strip() or (f"Cas {self.rang}" if self.rang else "Cas")
        return f"{rang} – {self.maladie} – ZS {self.zs or '?'} ({self.aire_sante or '?'})"

    def sorted_events(self) -> List[Event]:
        def key(e: Event):
            return (e.date_debut or date.max, _hour_key(e.heure), e.date_fin or e.date_debut or date.max)
        return sorted(self.events, key=key)


def _hour_key(h: str) -> int:
    digits = ""
    for ch in h or "":
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    try:
        return int(digits[:2])
    except ValueError:
        return -1
