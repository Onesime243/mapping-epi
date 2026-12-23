"""Stockage : SQLite (cas + historique des versions), JSON et Excel."""
from __future__ import annotations

import getpass
import sqlite3
import threading
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Tuple, get_args

from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill

from config import theme
from core.models import (Action, Case, ContactGroup, Event, Exposition, IPCSite, LabSample, Place, expo_cle,
                         expositions_normalisees)

ROOT = Path(__file__).resolve().parent.parent


def current_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "inconnu"


class _Rows(list):
    """Résultat déjà lu d'une requête (sûr entre threads)."""

    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


class _SafeDB:
    """Connexion SQLite partagée par les threads du serveur web : chaque requête est exécutée et lue
    entièrement sous verrou (sinon deux requêtes simultanées peuvent se mélanger sur le même curseur)."""

    def __init__(self, conn: sqlite3.Connection, lock):
        self._c, self._lock = conn, lock

    def execute(self, sql, args=()):
        with self._lock:
            return _Rows(self._c.execute(sql, args).fetchall())

    def executescript(self, sql):
        with self._lock:
            self._c.executescript(sql)

    def commit(self):
        with self._lock:
            self._c.commit()

    def close(self):
        with self._lock:
            self._c.close()


class Store:
    """Base locale partagée par l'application de bureau et le serveur web."""

    def __init__(self, path: Path | str | None = None, mirror_json: bool = True):
        if path is None:
            from core.paths import db_path
            path = db_path()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.mirror_dir = (self.path.parent / "cas") if mirror_json else None
        self.lock = threading.RLock()
        self.db = _SafeDB(sqlite3.connect(str(self.path), check_same_thread=False, timeout=15), self.lock)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS cases(
                id TEXT PRIMARY KEY, titre TEXT, zs TEXT, maladie TEXT,
                updated TEXT, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS versions(
                vid INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, ts TEXT,
                auteur TEXT, commentaire TEXT, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS users(
                username TEXT PRIMARY KEY, nom TEXT, pwd TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'agent',
                actif INTEGER NOT NULL DEFAULT 1, zs TEXT DEFAULT '', cree_le TEXT, derniere_connexion TEXT);
            """
        )
        cols = [r[1] for r in self.db.execute("PRAGMA table_info(cases)")]
        if "owner" not in cols:     # migration v1.0 → v1.1
            self.db.execute("ALTER TABLE cases ADD COLUMN owner TEXT DEFAULT ''")
        self.db.execute("""CREATE TABLE IF NOT EXISTS comptes_supprimes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, auteur TEXT, username TEXT, nom TEXT, role TEXT,
            niveau TEXT, perimetre TEXT, fiches INTEGER, motif TEXT)""")
        # brouillons : fiches dont des champs obligatoires manquent (hors liste des cas, rien n'est perdu)
        self.db.execute("""CREATE TABLE IF NOT EXISTS brouillons(
            id TEXT PRIMARY KEY, owner TEXT DEFAULT '', updated TEXT, data TEXT NOT NULL)""")
        ucols = [r[1] for r in self.db.execute("PRAGMA table_info(users)")]
        for col in ("niveau", "province", "aire", "session_jeton", "mdp_provisoire"):   # pyramide ; session unique ; mot de passe à changer
            if col not in ucols:
                self.db.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT DEFAULT ''")
        self.db.commit()

    # -- cas -------------------------------------------------------------
    def save(self, case: Case, version: bool = False, auteur: str = "", commentaire: str = "",
             owner: Optional[str] = None, garder_date: bool = False) -> None:
        # garder_date : import d'un paquet de fiches, la date et l'auteur de la dernière modification sont conservés
        if not (garder_date and case.modifie_le):
            case.modifie_le = datetime.now().replace(microsecond=0)
            case.modifie_par = auteur or case.investigateur or current_user()
        data = case.model_dump_json()
        with self.lock:
            row = self.db.execute("SELECT owner FROM cases WHERE id=?", (case.id,)).fetchone()
            own = owner if owner is not None else (row[0] if row else "")
            self.db.execute(
                "INSERT INTO cases(id,titre,zs,maladie,updated,data,owner) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET titre=excluded.titre, zs=excluded.zs, "
                "maladie=excluded.maladie, updated=excluded.updated, data=excluded.data, owner=excluded.owner",
                (case.id, case.titre_court(), case.zs, case.maladie, case.modifie_le.isoformat(), data, own or ""),
            )
            self.db.execute("DELETE FROM brouillons WHERE id=?", (case.id,))
            if version:
                self.db.execute(
                    "INSERT INTO versions(case_id,ts,auteur,commentaire,data) VALUES(?,?,?,?,?)",
                    (case.id, case.modifie_le.isoformat(), case.modifie_par, commentaire, data),
                )
            self.db.commit()
        if self.mirror_dir:
            try:
                self.mirror_dir.mkdir(exist_ok=True)
                (self.mirror_dir / f"{case.id}.json").write_text(case.model_dump_json(indent=2), encoding="utf-8")
            except OSError:
                pass

    # -- brouillons (champs obligatoires manquants) -----------------------------------------------
    def save_brouillon(self, case: Case, owner: str = "") -> None:
        case.modifie_le = datetime.now().replace(microsecond=0)
        with self.lock:
            self.db.execute("INSERT INTO brouillons(id, owner, updated, data) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE "
                            "SET owner=excluded.owner, updated=excluded.updated, data=excluded.data",
                            (case.id, owner or "", case.modifie_le.isoformat(), case.model_dump_json()))
            self.db.commit()

    def load_brouillon(self, case_id: str) -> Optional[Tuple[Case, str]]:
        row = self.db.execute("SELECT data, owner FROM brouillons WHERE id=?", (case_id,)).fetchone()
        return (Case.model_validate_json(row[0]), row[1] or "") if row else None

    def purger_brouillons_vides(self, heures: int = 24) -> int:
        """Supprime les brouillons restés entièrement vides depuis plus de `heures` heures."""
        from datetime import timedelta
        from core.obligatoires import vide
        limite = (datetime.now() - timedelta(hours=heures)).isoformat()
        n = 0
        for cid, upd, _own, c in self.brouillons():
            if (upd or "") < limite and vide(c) and self.load(cid) is None:
                self.delete_brouillon(cid)
                n += 1
        return n

    def delete_brouillon(self, case_id: str) -> None:
        with self.lock:
            self.db.execute("DELETE FROM brouillons WHERE id=?", (case_id,))
            self.db.commit()

    def brouillons(self, owner: Optional[str] = None):
        """(id, modifié le, compte, fiche) des brouillons."""
        q, args = "SELECT id, updated, owner, data FROM brouillons", ()
        if owner is not None:
            q, args = q + " WHERE owner=?", (owner,)
        out = []
        for cid, upd, own, data in self.db.execute(q + " ORDER BY updated DESC", args).fetchall():
            try:
                out.append((cid, upd, own or "", Case.model_validate_json(data)))
            except Exception:
                continue
        return out

    def archive_version(self, case: Case, auteur: str = "", commentaire: str = "") -> None:
        """Garde une fiche telle quelle dans l'historique des versions (sans modifier la fiche active)."""
        ts = (case.modifie_le or datetime.now()).replace(microsecond=0).isoformat()
        with self.lock:
            self.db.execute("INSERT INTO versions(case_id,ts,auteur,commentaire,data) VALUES(?,?,?,?,?)",
                            (case.id, ts, auteur or case.modifie_par, commentaire, case.model_dump_json()))
            self.db.commit()

    def load(self, case_id: str) -> Optional[Case]:
        row = self.db.execute("SELECT data FROM cases WHERE id=?", (case_id,)).fetchone()
        return Case.model_validate_json(row[0]) if row else None

    def owner_of(self, case_id: str) -> Optional[str]:
        row = self.db.execute("SELECT owner FROM cases WHERE id=?", (case_id,)).fetchone()
        return row[0] if row else None

    def list(self, search: str = "", owner: Optional[str] = None) -> List[Tuple[str, str, str]]:
        q = "SELECT id, titre, updated FROM cases WHERE 1=1"
        args: list = []
        if search:
            q += " AND (titre LIKE ? OR data LIKE ?)"
            args += [f"%{search}%", f"%{search}%"]
        if owner is not None:
            q += " AND owner=?"
            args.append(owner)
        return self.db.execute(q + " ORDER BY updated DESC", args).fetchall()

    def list_full(self, owner: Optional[str] = None):
        q = "SELECT id, titre, updated, owner FROM cases"
        args: tuple = ()
        if owner is not None:
            q += " WHERE owner=?"
            args = (owner,)
        return self.db.execute(q + " ORDER BY updated DESC", args).fetchall()

    def created_dates(self) -> dict:
        """{id du cas : date de la première version enregistrée}."""
        return dict(self.db.execute("SELECT case_id, MIN(ts) FROM versions GROUP BY case_id").fetchall())

    def rows_full(self, owner: Optional[str] = None):
        """(id, modifiée le, compte propriétaire, fiche) : toutes les fiches si owner est None."""
        q = "SELECT id, updated, owner, data FROM cases"
        args: tuple = ()
        if owner is not None:
            q += " WHERE owner=?"
            args = (owner,)
        out = []
        for cid, upd, own, data in self.db.execute(q + " ORDER BY updated DESC", args).fetchall():
            try:
                out.append((cid, upd, own, Case.model_validate_json(data)))
            except Exception:
                continue
        return out

    def all_cases(self, owner: Optional[str] = None) -> List[Case]:
        if owner is None:
            rows = self.db.execute("SELECT data FROM cases")
        else:
            rows = self.db.execute("SELECT data FROM cases WHERE owner=?", (owner,))
        return [Case.model_validate_json(r[0]) for r in rows]

    def delete(self, case_id: str) -> None:
        # la fiche reste récupérable dans l'historique des versions
        with self.lock:
            self.db.execute("DELETE FROM cases WHERE id=?", (case_id,))
            self.db.execute("DELETE FROM brouillons WHERE id=?", (case_id,))
            self.db.commit()
        if self.mirror_dir:
            f = self.mirror_dir / f"{case_id}.json"
            if f.exists():
                f.rename(f.with_suffix(".supprime.json"))

    def versions(self, case_id: str):
        return self.db.execute(
            "SELECT vid, ts, auteur, commentaire FROM versions WHERE case_id=? ORDER BY vid DESC",
            (case_id,)).fetchall()

    def load_version(self, vid: int) -> Case:
        row = self.db.execute("SELECT data FROM versions WHERE vid=?", (vid,)).fetchone()
        return Case.model_validate_json(row[0])

    def close(self):
        self.db.close()


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------
def save_json(case: Case, path: Path | str) -> None:
    Path(path).write_text(case.model_dump_json(indent=2), encoding="utf-8")


def load_json(path: Path | str) -> Case:
    return Case.model_validate_json(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Comparaison de versions
# ---------------------------------------------------------------------------
def diff_cases(old: Case, new: Case) -> List[str]:
    out = []
    a, b = old.model_dump(mode="json"), new.model_dump(mode="json")
    skip = {"modifie_le", "modifie_par"}
    for k in b:
        if k in skip:
            continue
        if isinstance(b[k], list):
            la, lb = a.get(k) or [], b[k]
            if la != lb:
                ida = {x.get("id"): x for x in la if isinstance(x, dict)}
                idb = {x.get("id"): x for x in lb if isinstance(x, dict)}
                added = len(set(idb) - set(ida))
                removed = len(set(ida) - set(idb))
                changed = sum(1 for i in set(ida) & set(idb) if ida[i] != idb[i])
                if ida or idb:
                    out.append(f"{k} : {added} ajout(s), {removed} suppression(s), {changed} modification(s)")
                else:
                    out.append(f"{k} : {la} → {lb}")
        elif a.get(k) != b[k]:
            out.append(f"{k} : « {a.get(k)} » → « {b[k]} »")
    return out or ["Aucune différence."]


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
_CASE_FIELDS = [
    ("code_cas", "ID du cas"), ("rang", "Rang du cas"), ("maladie", "Maladie"), ("sexe", "Sexe"), ("age", "Âge"),
    ("age_mois", "Âge (mois en plus)"), ("age_jours", "Âge (jours en plus)"), ("age_unite", "Unité âge"), ("profession", "Profession"), ("province", "Province"),
    ("zs", "Zone de santé"), ("aire_sante", "Aire de santé"), ("village", "Village / quartier"),
    ("lat", "Latitude"), ("lon", "Longitude"), ("statut", "Statut"),
    ("date_confirmation", "Date confirmation"), ("issue", "État"), ("investigateur", "Investigateur"),
    ("date_investigation", "Date investigation"), ("debut_symptomes", "Début symptômes"),
    ("symptomes", "Symptômes (séparés par ;)"), ("symptomes_autres", "Autres symptômes"),
    ("date_deces", "Date décès"), ("risque_global", "Risque global (vide = auto)"),
    ("note_pied", "Observations (bas de page)"), ("debut_phase_humide", "Début phase humide"),
    ("contact_connu", "Contact connu ?"), ("id_cas_source", "ID du cas source"),
    ("phase_dds", "Phase des premiers signes"), ("date_contact_source", "Date du dernier contact avec le cas source"),
    ("date_notification", "Date de notification"), ("vaccine", "Vacciné"), ("date_vaccination", "Date de vaccination"),
    ("agent_sante", "Agent de santé (PPL)"), ("agent_sante_structure", "Catégorie et structure de l'agent de santé"),
    ("date_debut_anneau", "Début de la vaccination de l'anneau"), ("sequencage", "Séquençage"),
    ("date_alerte", "Date de l'alerte"), ("date_isolement", "Date d'isolement effectif"),
    ("date_admission_cte", "Date d'admission au CTE"), ("contacts_dhis2_listes", "Contacts listés dans DHIS2"),
    ("contacts_dhis2_suivis", "Contacts suivis dans DHIS2"),
    ("date_premiere_consultation", "Date de la 1re consultation"), ("date_reference", "Date de la référence"),
    ("date_decision_transfert", "Date de la décision de transfert"), ("date_debut_traitement", "Début du traitement spécifique"),
    ("date_sortie", "Date de sortie du CTE"), ("date_rdv_post_guerison", "Rendez-vous post-guérison"),
    ("suivi_obstetrical", "Suivi obstétrical"), ("suivi_nouveau_ne", "Suivi du nouveau-né"),
    ("suivi_post_partum", "Suivi post-partum"), ("soutien_nutritionnel", "Soutien nutritionnel"),
    ("continuite_sortie", "Continuité des soins après la sortie"), ("besoin_psychosocial", "Besoin psychosocial du cas"),
    ("soutien_famille", "Soutien à la famille"),
    ("lien_source", "Type de lien avec le cas source"),
    ("lien_source_precision", "Précision sur le lien avec le cas source"),
]
# anciens libellés de la feuille « Cas » encore acceptés à l'import
CASE_ALIAS = {"Issue": "issue"}
# anciens libellés de colonnes encore acceptés à l'import
ALIAS = {"Type de structure": ("Type",), "Personnes exposées": ("Population exposée",),
         "Nombre de personnes exposées": ("Nombre estimé",), "Nom laboratoire": ("Laboratoire",)}

SHEETS = {
    "Chronologie": (Event, [
        ("date_debut", "Date début"), ("date_fin", "Date fin"), ("heure", "Heure"),
        ("heure_approx", "Heure approx."), ("date_incertaine", "Date incertaine"), ("lieu", "Lieu"),
        ("lieu_arrivee", "Lieu d'arrivée"), ("type", "Type"), ("titre", "Titre"),
        ("description", "Description"), ("transport", "Transport"), ("personnes", "Personnes présentes"),
        ("contact_corps", "Contact corps"), ("liquides", "Liquides biologiques"), ("sans_pci", "Sans PCI"),
        ("securise", "Sécurisé"), ("risque", "Risque (vide = auto)"), ("nb_trajets", "Trajets (fois)"),
        ("poe_poc", "PoE / PoC franchi")]),
    "Lieux": (Place, [
        ("nom", "Lieu"), ("type", "Type de structure"), ("population", "Personnes exposées"), ("nombre", "Nombre de personnes exposées"),
        ("risque", "Risque"), ("lat", "Latitude"), ("lon", "Longitude")]),
    "Contacts": (ContactGroup, [
        ("categorie", "Catégorie"), ("lien", "Lien avec le cas"), ("nombre", "Nombre (? si inconnu)"),
        ("libelle_nombre", "Libellé"), ("suivis", "Suivis"), ("risque", "Risque"), ("lieu", "Lieu de contact"),
        ("dernier_contact", "Dernier contact"), ("vaccines", "Vaccinés (? si inconnu)"),
        ("exposes", "Exposés estimés (? si inconnu)"), ("symptomatiques", "Devenus symptomatiques (? si inconnu)"),
        ("confirmes", "Devenus confirmés (? si inconnu)"), ("eligibles", "Éligibles au vaccin (? si inconnu)"),
        ("motif_non_vaccination", "Motif de non-vaccination")]),
    "PCI": (IPCSite, [
        ("site", "Site"), ("statut", "Statut"), ("date", "Date"), ("equipe", "Équipe"), ("produit", "Produit"),
        ("adresse", "Adresse du site"), ("identifie_le", "Identifié le"), ("verifie_le", "Vérifié le"),
        ("preuve", "Preuve")]),
    "Laboratoire": (LabSample, [
        ("type", "Échantillon"), ("laboratoire", "Nom laboratoire"), ("prelevement", "Prélèvement"),
        ("envoi", "Envoi"), ("reception", "Réception"), ("resultat_le", "Résultat le"), ("resultat", "Résultat")]),
    "Actions": (Action, [
        ("texte", "Action"), ("priorite", "Priorité"), ("responsable", "Responsable"),
        ("echeance", "Échéance"), ("statut", "Statut"), ("pilier", "Pilier"), ("obstacle", "Blocage / obstacle"),
        ("preuve", "Preuve de réalisation"), ("valide_par", "Validé par")]),
    "Expositions": (Exposition, [
        ("question", "Question"), ("reponse", "Réponse"), ("date_debut", "Du"), ("date_fin", "Au"),
        ("lieu", "Lieu / structure"), ("precision", "Précision"), ("contact_corps", "Contact avec le corps")]),
}
# colonnes qui font exister une ligne (les autres seules (risque, type, statut, oui/non) ne suffisent pas)
ESSENTIEL = {
    "Chronologie": ("date_debut", "date_fin", "lieu", "lieu_arrivee", "titre", "description"),
    "Lieux": ("nom",),
    "Contacts": ("categorie", "lien", "nombre"),
    "PCI": ("site",),
    "Laboratoire": ("laboratoire", "prelevement", "envoi", "reception", "resultat_le", "resultat"),
    "Actions": ("texte",),
    "Expositions": ("question",),
}
DEFAULTED = {"Chronologie": ("type", "risque"), "Lieux": ("type", "risque"), "Contacts": ("risque",), "PCI": ("statut",),
             "Actions": ("priorite", "statut")}
_LIST_ATTR = {"Chronologie": "events", "Lieux": "places", "Contacts": "contacts", "PCI": "ipc",
              "Laboratoire": "labs", "Actions": "actions", "Expositions": "expositions"}
_CHOICES = {
    ("Chronologie", "type"): theme.EVENT_TYPE_CHOICES, ("Chronologie", "risque"): theme.RISK_CHOICES,
    ("Lieux", "risque"): theme.RISK_CHOICES, ("Lieux", "type"): theme.PLACE_TYPES,
    ("Contacts", "risque"): theme.CONTACT_RISK_CHOICES, ("PCI", "statut"): theme.IPC_CHOICES,
    ("Actions", "priorite"): theme.ACTION_PRIORITY_CHOICES, ("Actions", "statut"): theme.ACTION_STATUS_CHOICES,
}

_HEAD_FILL = PatternFill("solid", fgColor=theme.NAVY[1:])
_HEAD_FONT = Font(bold=True, color="FFFFFF")


def _to_cell(v):
    if isinstance(v, bool):
        return "oui" if v else ""
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, list):
        return "; ".join(v)
    return v


def parse_date(v) -> Optional[date]:
    if v in (None, "", "?"):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Date invalide : « {s} » (format attendu JJ/MM/AAAA)")


def parse_datetime(v) -> Optional[datetime]:
    if v in (None, "", "?"):
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    s = str(v).strip().replace("h", ":").rstrip(":")
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    raise ValueError(f"Date/heure invalide : « {v} » (format attendu JJ/MM/AAAA HH:MM)")


def _field_type(model, key):
    ann = model.model_fields[key].annotation
    args = [a for a in get_args(ann) if a is not type(None)]
    optional = bool(get_args(ann)) and type(None) in get_args(ann)
    return (args[0] if args else ann), optional


def _from_cell(model, key, v):
    t, optional = _field_type(model, key)
    if v is None or (isinstance(v, str) and v.strip() == ""):
        if t is bool:
            return False
        return None if optional else ""
    if t is bool:
        return str(v).strip().lower() in ("oui", "o", "x", "1", "true", "vrai", "yes")
    if t is datetime:
        return parse_datetime(v)
    if t is date:
        return parse_date(v)
    if t is int:
        if str(v).strip() == "?":
            return None
        return int(float(v))
    if t is float:
        return float(str(v).replace(",", "."))
    return str(v).strip()


def export_excel(case: Case, path: Path | str, preview_png: Optional[Path] = None) -> None:
    """Classeur mis en forme (modèle de saisie), réimportable tel quel : voir core/excel_model.py."""
    from core.excel_model import save_workbook
    save_workbook(case, path, preview_png)


def import_excel(path: Path | str, base: Optional[Case] = None) -> Case:
    wb = load_workbook(str(path), data_only=True)
    data = base.model_copy(deep=True) if base else Case()
    errors: List[str] = []
    if "Cas" in wb.sheetnames:
        labels = {label: key for key, label in _CASE_FIELDS} | CASE_ALIAS
        for row in wb["Cas"].iter_rows(min_row=1, values_only=True):
            if not row or len(row) < 2 or row[0] not in labels:
                continue
            key, v = labels[row[0]], row[1]
            try:
                if key == "note_pied":
                    if str(v or "").strip():
                        data.note_pied = str(v).strip()
                elif key == "symptomes":
                    setattr(data, key, [s.strip() for s in str(v or "").split(";") if s.strip()])
                else:
                    setattr(data, key, _from_cell(Case, key, v))
            except ValueError as exc:
                errors.append(f"Cas / {row[0]} : {exc}")
    for sheet, (model, cols) in SHEETS.items():
        if sheet not in wb.sheetnames:
            continue
        rows = list(wb[sheet].iter_rows(values_only=True))
        if not rows:
            continue
        # la ligne d'en-têtes est la première (parmi les 6 premières) qui contient le libellé de la 1re colonne
        hrow = 0
        for i, r in enumerate(rows[:6]):
            if cols[0][1] in [str(h or "").strip() for h in r]:
                hrow = i
                break
        header = [str(h or "").strip() for h in rows[hrow]]
        idx = {}
        for key, label in cols:
            for lab in (label,) + ALIAS.get(label, ()):
                if lab in header:
                    idx[key] = header.index(lab)
                    break
        items = []
        essentials = [k for k in ESSENTIEL[sheet] if k in idx]
        for n, r in enumerate(rows[hrow + 1:], start=hrow + 2):
            if not r or all(v in (None, "") for v in r):
                continue
            # une ligne n'est une étape / un lieu / … que si une colonne essentielle est remplie :
            # un risque, un type ou un « oui » laissé seul (reste d'un ancien cas, liste déroulante) est ignoré
            if not any(str(r[idx[k]] if idx[k] < len(r) and r[idx[k]] is not None else "").strip() for k in essentials):
                continue
            kw = {}
            for key, i in idx.items():
                if key not in model.model_fields:          # « Question » des expositions : devient la clé
                    continue
                try:
                    kw[key] = _from_cell(model, key, r[i] if i < len(r) else None)
                except ValueError as exc:
                    errors.append(f"{sheet} ligne {n} : {exc}")
            kw = {k: v for k, v in kw.items() if v is not None or _field_type(model, k)[1]}
            if sheet == "Expositions":
                kw["cle"] = expo_cle(r[idx["question"]] if idx["question"] < len(r) else "")
                if not kw["cle"]:
                    continue
            items.append(model(**kw))
        setattr(data, _LIST_ATTR[sheet], expositions_normalisees(items) if sheet == "Expositions" else items)
    if errors:
        raise ExcelImportError(data, errors)
    return data


class ExcelImportError(Exception):
    def __init__(self, case: Case, errors: List[str]):
        super().__init__("\n".join(errors))
        self.case = case
        self.errors = errors


def import_contact_list(path: Path | str) -> List[ContactGroup]:
    """Liste nominative (colonnes : Nom, Catégorie, Lieu, Dernier contact, Suivi [oui/non], Risque)
    agrégée par catégorie."""
    wb = load_workbook(str(path), data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = [str(h or "").strip().lower() for h in rows[0]]

    def col(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    ic, il, id_, isv, ir = (col("catégorie", "categorie"), col("lieu", "lieu de contact"),
                            col("dernier contact", "date dernier contact"), col("suivi", "suivis"), col("risque"))
    groups = defaultdict(lambda: {"n": 0, "s": 0, "lieu": "", "d": None, "r": "Haut"})
    for r in rows[1:]:
        if not r or all(v in (None, "") for v in r):
            continue
        cat = str(r[ic] if ic is not None and r[ic] else "Non classé")
        g = groups[cat]
        g["n"] += 1
        if isv is not None and str(r[isv] or "").lower() in ("oui", "o", "1", "x", "yes"):
            g["s"] += 1
        if il is not None and r[il]:
            g["lieu"] = str(r[il])
        if id_ is not None and r[id_]:
            try:
                d = parse_date(r[id_])
                g["d"] = max(g["d"], d) if g["d"] else d
            except ValueError:
                pass
        if ir is not None and r[ir] and str(r[ir]) in theme.CONTACT_RISK_CHOICES:
            if str(r[ir]) == "Très haut":
                g["r"] = "Très haut"
    return [ContactGroup(categorie=k, nombre=v["n"], suivis=v["s"], lieu=v["lieu"],
                         dernier_contact=v["d"], risque=v["r"], libelle_nombre="listés")
            for k, v in groups.items()]


def export_excel_template(path: Path | str) -> None:
    export_excel(Case(), path)
