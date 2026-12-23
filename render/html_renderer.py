"""Construction du modèle de vue et rendu HTML (Jinja2) du mapping principal.

Toutes les visualisations sont des pages HTML de 1280×720 px CSS (16:9).
L'aperçu, le PDF, le PNG et le SVG partent du même HTML : ce que l'on voit
est exactement ce qui est exporté.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, List, Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from config import theme
from core import rules
from core.models import Case, Event, NOTE_PIED_DEFAUT
from render.icons import icon_svg
from render.libelles import en, jour, regle, tr, trf, val

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
def _version() -> str:
    try:
        v = (ROOT / "packaging" / "VERSION").read_text(encoding="utf-8").strip()
        return ".".join(v.split(".")[:2]) or "1.7"
    except OSError:
        return "1.7"


APP_VERSION = _version()
PAGE_W, PAGE_H = 1280, 720

_env = Environment(loader=FileSystemLoader(str(ROOT / "render" / "templates")),
                   autoescape=select_autoescape(["html", "j2"]), trim_blocks=True, lstrip_blocks=True)
_env.filters["soft"] = theme.soft
_env.filters["ink"] = theme.ink_on
_env.filters["tr"] = tr
_env.globals["tr"] = tr



def _note_libre(note: str) -> str:
    """Observations propres au cas, sans répéter la mention institutionnelle (toujours affichée)."""
    n = (note or "").strip()
    if not n or n == NOTE_PIED_DEFAUT:
        return ""
    return n.replace(NOTE_PIED_DEFAUT, "").strip(" .·-")

def assets_uri() -> str:
    return ASSETS.resolve().as_uri() + "/"


# ---------------------------------------------------------------------------
# Libellés
# ---------------------------------------------------------------------------
def ordinal(n: Optional[int]) -> str:
    if not n:
        return ""
    if en():
        return f"{n}{'st' if n % 10 == 1 and n % 100 != 11 else 'nd' if n % 10 == 2 and n % 100 != 12 else 'rd' if n % 10 == 3 and n % 100 != 13 else 'th'}"
    return "1er" if n == 1 else f"{n}e"


def date_label(ev: Event) -> str:
    d1, d2 = ev.date_debut, ev.date_fin
    if not d1:
        txt = "?"
    elif d2 and d2 != d1:
        txt = f"{d1:%d}–{d2:%d/%m}" if (d1.month, d1.year) == (d2.month, d2.year) else f"{d1:%d/%m}–{d2:%d/%m}"
    else:
        txt = f"{d1:%d/%m}"
    if ev.heure.strip():
        txt += f" {'~' if ev.heure_approx else ''}{ev.heure.strip()}"
    return txt


def place_label(ev: Event) -> str:
    if ev.lieu and ev.lieu_arrivee:
        return f"{ev.lieu} → {ev.lieu_arrivee}"
    return ev.lieu or ev.lieu_arrivee or "?"


# fonction qui retrouve un cas enregistré à partir de son ID (code_cas) : sert à dater l'exposition d'un contact
# connu à partir de son cas source. Branchée par web/server.py, ui/main_window.py et web/render_worker.py.
SOURCE_RESOLVER: Optional[Callable[[str], Optional[Case]]] = None


def find_source(case: Case) -> Optional[Case]:
    if not (case.id_cas_source or "").strip() or SOURCE_RESOLVER is None:
        return None
    try:
        src = SOURCE_RESOLVER(case.id_cas_source)
    except Exception:
        return None
    return src if src is not None and src.id != case.id else None


def _sources(src: str) -> str:
    """Repères d'estimation du J0 (« début maladie + décès ») dans la langue courante."""
    return " + ".join(val(x) for x in (src or "").split(" + "))


def fmt_date(d) -> str:
    return d.strftime("%d/%m/%Y") if d else "?"


def _dm(d) -> str:
    return d.strftime("%d/%m") if d else "?"


def build_phase_strip(case: Case, ph: "rules.Phases") -> List[dict]:
    """Les phases de la maladie, datées pour ce cas (bandeau sous « Chronologie du parcours »)."""
    P = theme.PHASES
    out: List[dict] = []

    def add(key, dates, detail):
        c = P[key]["color"]
        out.append({"key": key, "label": tr(P[key]["label"]), "contag": tr(P[key]["contag"]), "dates": jour(dates),
                    "detail": jour(detail), "color": c, "fill": theme.soft(c)})

    j0, inc = ph.j0, ph.incubation
    estime = ph.j0_source not in ("", "rapportée")
    if ph.exposition_source == "à rechercher":
        add("infection", tr("contact connu : dates du cas source à rechercher"),
            tr("renseigner la date du dernier contact avec le cas source (pas d'estimation pour un contact connu)"))
    elif ph.exposition and ph.exposition_source in ("dernier contact", "cas source"):
        d1, d2 = ph.exposition
        quand = _dm(d1) if d1 == d2 else f"{_dm(d1)} → {_dm(d2)}"
        if ph.exposition_source == "dernier contact":
            add("infection", trf("{quand} (dernier contact avec le cas source)", quand=quand),
                trf("contact connu de {src} : exposition datée par l'investigation",
                    src=case.id_cas_source.strip() or tr("cas source ?")))
        else:
            add("infection", trf("{quand} (cas source contagieux)", quand=quand),
                trf("période contagieuse de {src} dans la fenêtre d'incubation",
                    src=ph.source_label or case.id_cas_source.strip()))
    elif ph.exposition:
        add("infection", trf("{d1} → {d2} (date estimée)", d1=_dm(ph.exposition[0]), d2=_dm(ph.exposition[1])),
            trf("exposition à un malade ou un corps, J-{a} → J-{b} du J0 estimé depuis : {src}", a=inc[1], b=inc[0],
                src=_sources(ph.j0_source)) if estime else
            trf("exposition à un malade ou un corps, J-{a} → J-{b} du J0 retenu", a=inc[1], b=inc[0]))
    else:
        add("infection", tr("? (aucune date pour estimer)"), tr("renseigner le début des symptômes, la phase humide ou le décès"))
    fin = ph.deces

    def signes(groupe: set, defaut: str) -> str:
        vus = [val(x) for x in case.symptomes if x in groupe]
        if not vus:
            return trf("signes habituels : {s}", s=tr(defaut))
        return trf("signes rapportés : {s}", s=", ".join(x[0].lower() + x[1:] if not x[:2].isupper() else x for x in vus))
    dry = signes(theme.SYMPTOMES_SECS, theme.SIGNES_SECS)
    wet = signes(theme.SYMPTOMES_HUMIDES, theme.SIGNES_HUMIDES)
    if ph.deux_phases:
        if j0:
            sec_end = (ph.humide - timedelta(days=1)) if ph.humide and ph.humide > j0 else None
            if estime:
                suffixe = " " + trf("(estimé, {src})", src=_sources(ph.j0_source))
            else:
                suffixe = " " + (trf("(rapporté {d})", d=_dm(ph.j0_rapporte)) if ph.recul else tr("(rapporté)"))
            add("seche", f"J0 {'~' if estime else ''}{_dm(j0)}" + (f" → {_dm(sec_end)}" if sec_end else "") + suffixe, dry)
            rel = rules.relative_day(ph.humide, j0)
            hum_end = (ph.critique - timedelta(days=1)) if ph.critique and ph.humide and ph.critique > ph.humide else None
            add("humide", (trf("dès le {d} ({rel}, {src})", d=_dm(ph.humide), rel=rel, src=val(ph.humide_source))
                           if ph.humide else "?")
                + (f" → {_dm(hum_end)}" if hum_end else ""), wet)
            if ph.critique:
                crit = signes(theme.HEMORRHAGIC, theme.SIGNES_CRITIQUES)
                add("critique", trf("dès le {d} ({rel}, {src})", d=_dm(ph.critique),
                                    rel=rules.relative_day(ph.critique, j0), src=val(ph.critique_source)),
                    tr("guérison ou aggravation ; ") + crit)
        else:
            add("seche", "J0 ?", dry)
            add("humide", "?", wet)
    else:
        add("symptomes", (f"J0 {_dm(j0)} " + (trf("(rapporté {d})", d=_dm(ph.j0_rapporte)) if ph.recul else tr("(rapporté)")))
            if j0 else "J0 ?", tr("période contagieuse"))
    if fin:
        add("deces", f"{_dm(fin)}" + (f" ({rules.relative_day(fin, j0)})" if j0 else ""),
            tr("charge virale maximale : corps très contagieux"))
    return out


def event_chips(ev: Event) -> list:
    out = []
    if ev.transport and ev.transport.lower() not in ev.description.lower():
        icon = "moto" if ev.transport.lower() == "moto" else "arrow"
        out.append({"t": val(ev.transport), "icon": icon_svg(icon, 10, theme.NAVY, 2.2), "warn": False})
    if ev.contact_corps:
        out.append({"t": tr("Contact corps"), "icon": icon_svg("cross", 10, theme.RED, 2.2), "warn": True})
    if ev.liquides and not any(k in ev.description.lower() for k in ("méléna", "hématémèse", "saign", "vomi")):
        out.append({"t": tr("Liquides biol."), "icon": icon_svg("alert", 10, theme.RED, 2.2), "warn": True})
    if ev.sans_pci:
        out.append({"t": tr("Sans PCI"), "icon": icon_svg("alert", 10, theme.RED, 2.2), "warn": True})
    if ev.personnes.strip():
        out.append({"t": ev.personnes, "icon": icon_svg("people", 10, theme.NAVY, 2.2), "warn": False})
    elif ev.type not in theme.SANS_PERSONNES:
        # information obligatoire : affichée en premier pour rester visible même sur deux rangées
        out.insert(0, {"t": tr("Personnes : à compléter"), "icon": icon_svg("people", 10, theme.RED, 2.2), "warn": True,
                       "todo": True})
    return out[:3]


# ---------------------------------------------------------------------------
# Modèle de vue
# ---------------------------------------------------------------------------
@dataclass
class Card:
    date: str
    place: str
    title: str
    desc: str
    risk: str
    risk_color: str
    type_color: str
    icon: str
    rel: str
    phase: str
    uncertain: bool
    reason: str
    auto: bool
    chips: list = field(default_factory=list)


@dataclass
class Band:
    col: int
    span: int
    phase: str
    label: str


@dataclass
class MappingView:
    title: str
    subtitle: str
    identity: List[dict]
    rows: List[List[Card]]
    bands: List[List[Band]]
    places: List[dict]
    contacts: List[dict]
    contact_phrase: str
    ipc: List[dict]
    ipc_phrase: str
    actions: List[dict]
    actions_auto: bool
    footer: str
    meta: str
    org: str = ""
    recul: int = 0
    phase_strip: List[dict] = field(default_factory=list)
    contact: Optional[dict] = None
    badges: List[dict] = field(default_factory=list)
    theme: dict = field(default_factory=dict)
    v2: dict = field(default_factory=dict)          # mapping repensé (v1.8) : en-tête, frise à l'échelle, blocs


def _badges(case: Case) -> List[dict]:
    """Vaccination et agent de santé (PPL), affichés à côté du statut de contact."""
    out = []
    if case.vaccine == "Oui":
        t = (trf("Vacciné le {d}", d=_dm(case.date_vaccination)) if case.date_vaccination else tr("Vacciné")).upper()
        out.append({"t": t, "fill": theme.soft(theme.GREEN)})
    elif case.vaccine == "Non":
        out.append({"t": tr("NON VACCINÉ"), "fill": theme.soft(theme.ORANGE)})
    else:
        out.append({"t": tr("Vaccination : à compléter"), "todo": True})
    if case.agent_sante == "Oui":
        t = tr("PPL : oui") + (f" · {case.agent_sante_structure.strip()}" if case.agent_sante_structure.strip() else "")
        out.append({"t": t.upper(), "fill": theme.soft(theme.RED)})
    elif case.agent_sante == "Non":
        out.append({"t": tr("PPL : NON"), "fill": theme.soft(theme.BLUE)})
    else:
        out.append({"t": tr("PPL : à compléter"), "todo": True})
    oui = [tr(theme.EXPO_COURT.get(x.cle, x.cle)) for x in case.expositions if x.reponse == "Oui"]
    if oui:
        txt = " · ".join(oui[:2]) + (f" +{len(oui) - 2}" if len(oui) > 2 else "")
        out.append({"t": (tr("Expositions : ") + txt).upper(), "fill": theme.soft(theme.ORANGE)})
    elif case.expositions and all(x.reponse for x in case.expositions):
        out.append({"t": tr("Expositions : aucune retrouvée").upper(), "fill": theme.soft(theme.BLUE)})
    else:
        out.append({"t": tr("Expositions : à compléter"), "todo": True})
    for b in out:
        if b.get("fill"):
            b["ink"] = theme.ink_on(b["fill"])
    return out


def _notification(case: Case, ph: "rules.Phases") -> dict:
    ref = case.debut_symptomes or ph.j0
    if case.date_notification and ref:
        n = (case.date_notification - ref).days
        return {"k": trf("Notifié (J0{n} j)", n=f"{n:+d}") if case.debut_symptomes else trf("Notifié (J0 ~{n} j)", n=f"{n:+d}"),
                "v": fmt_date(case.date_notification),
                "tip": trf("{n} jour(s) entre le début des symptômes rapporté et la notification", n=n),
                "color": theme.RED if n > 7 else (theme.ORANGE if n > 3 else None)}
    return {"k": tr("Notifié le"), "v": fmt_date(case.date_notification)}


def build_mapping_view(case: Case, source: Optional[Case] = None) -> MappingView:
    w = rules.windows(case)
    source = source or find_source(case)
    ph = rules.phases(case, source)
    params = rules.disease_params(case.maladie)
    grisk, grisk_why = rules.global_risk(case)

    cards: List[Card] = []
    for ev in case.events:
        sug, why = rules.suggest_event_risk(ev, case, w, ph)
        risk = ev.risque or sug
        et = theme.EVENT_TYPES.get(ev.type, theme.EVENT_TYPES["Autre"])
        cards.append(Card(
            date=date_label(ev), place=place_label(ev), title=val(ev.titre) or val(ev.type),
            desc=ev.description, risk=risk, risk_color=theme.risk_color(risk), type_color=et["color"],
            icon=icon_svg(et["icon"], 13, "#fff", 2.2), rel=rules.relative_day(ev.date_debut, w.j0),
            phase=rules.event_stage(ev, ph), uncertain=ev.date_incertaine or not ev.date_debut,
            reason=(tr("Saisi") if ev.risque else tr("Suggéré")) + f" : {regle(why)}", auto=not ev.risque,
            chips=event_chips(ev)))

    n = len(cards)
    per_row = n if n <= 12 else (n + 1) // 2
    rows = [cards[i:i + per_row] for i in range(0, n, per_row)] if n else [[]]

    bands: List[List[Band]] = []

    def band_label(stage: str, span: int) -> str:
        d = theme.PHASES[stage]
        if span == 1 and len(rows[0]) > 5:
            return tr(d["label"])
        if stage == "infection":
            return tr(d["label"]) + " · " + jour(trf("exposition J-{a} → J-{b}", a=params["incubation_max"],
                                                      b=params["incubation_min"]))
        return f"{tr(d['label'])} · {tr(d['contag'])}"
    for row in rows:
        rb: List[Band] = []
        i = 0
        while i < len(row):
            st = row[i].phase
            j = i
            while j + 1 < len(row) and row[j + 1].phase == st:
                j += 1
            if st:
                rb.append(Band(i + 1, j - i + 1, st, band_label(st, j - i + 1)))
            i = j + 1
        bands.append(rb)

    identity = [
        {"k": tr("Sexe"), "v": case.sexe if case.sexe != "Inconnu" else "?"},
        {"k": tr("Âge"), "v": case.age_texte()},
        {"k": tr("AS"), "v": case.aire_sante or "?"},
        {"k": tr("ZS"), "v": case.zs or "?"},
        _exposition_cell(ph),
        {"k": jour(tr("J0 rapporté")), "v": fmt_date(case.debut_symptomes), "tip": tr("Date rapportée par l'équipe d'investigation")},
        ({"k": jour(tr("J0 estimé")), "v": "~" + fmt_date(ph.j0),
          "tip": jour(tr("Pas de date rapportée : J0 remonté depuis la phase où le cas a été trouvé"))}
         if ph.j0_source not in ("", "rapportée") else
         {"k": jour(trf("J0 retenu (−{n} j)", n=ph.recul) if ph.recul else tr("J0 retenu")), "v": fmt_date(ph.j0),
          "tip": jour(trf("Premiers signes rapportés en {p} : J0 = date rapportée − {n} j", p=val(case.phase_dds).lower(), n=ph.recul)
                      if ph.phase_dds else trf("Phase des premiers signes non précisée : J0 = date rapportée − {n} j (phase sèche)",
                                               n=ph.recul))}),
        _notification(case, ph),
        {"k": val(case.statut) if case.statut != "Confirmé" else tr("Confirmation"), "v": fmt_date(case.date_confirmation)},
        {"k": tr("État"), "v": val(case.issue), "color": theme.ISSUE_COLORS.get(case.issue)},
        {"k": tr("Risque"), "v": val(grisk).upper(), "color": theme.risk_color(grisk), "tip": regle(grisk_why)},
    ]

    places = []
    for i, p in enumerate(case.places, 1):
        r = rules.suggest_place_risk(p, case)
        places.append({"n": i, "name": p.nom, "popu": p.population or "?", "risk": val(r).upper(),
                       "color": theme.risk_color(r), "count": p.nombre})

    contacts = [{"name": val(g.categorie), "n": "?" if g.nombre is None else str(g.nombre),
                 "suffix": val(g.libelle_nombre), "risk": val(g.risque),
                 "color": theme.CONTACT_RISKS.get(g.risque, theme.BLUE), "unknown": g.nombre is None}
                for g in case.contacts]
    cs = rules.contact_summary(case)

    ipc = [{"site": x.site, "status": tr("DÉCONTAMINÉ") if x.statut == "Décontaminé" else val(x.statut).upper(),
            "color": theme.IPC_STATUS.get(x.statut, theme.BLUE)} for x in case.ipc]
    if any(x.statut != "Décontaminé" for x in case.ipc):
        ipc_phrase = tr("Priorité : fermer les sites non décontaminés et documenter la date / équipe / produit.")
    elif case.ipc:
        ipc_phrase = tr("Tous les sites sont décontaminés : vérifier la traçabilité (date / équipe / produit).")
    else:
        ipc_phrase = tr("Aucun site renseigné.")

    actions_auto = False
    if case.actions:
        prio = {k: i for i, k in enumerate(theme.ACTION_PRIORITY_CHOICES)}
        actions = [{"t": val(a.texte) + (" " + tr("(en cours)") if a.statut == "En cours" else ""),
                    "color": theme.ACTION_PRIORITY.get(a.priorite, theme.BLUE), "done": a.statut == "Fait",
                    "k": (a.statut == "Fait", prio.get(a.priorite, 9), i)}
                   for i, a in enumerate(case.actions) if a.texte.strip()]
        actions.sort(key=lambda d: d["k"])
    else:
        actions_auto = True
        actions = [{"t": regle(s.texte), "color": theme.ACTION_PRIORITY.get(s.priorite, theme.BLUE), "done": False}
                   for s in rules.suggest_actions(case)[:7]]

    statut = {"Confirmé": "CONFIRMÉ", "Probable": "PROBABLE", "Suspect": "SUSPECT"}.get(case.statut, case.statut.upper())
    rang = f"DU {ordinal(case.rang)} CAS" if case.rang else "DU CAS"
    title = f"MAPPING COMPLET – PARCOURS THÉRAPEUTIQUE {rang} {statut} {case.maladie.upper()} | ZS {(case.zs or '?').upper()}"
    if en():
        st_en = {"Confirmé": "CONFIRMED", "Probable": "PROBABLE", "Suspect": "SUSPECTED"}.get(case.statut, val(case.statut).upper())
        rang_en = f"OF THE {ordinal(case.rang).upper()} " if case.rang else "OF THE "
        title = (f"FULL MAPPING – CARE PATHWAY {rang_en}{st_en} {val(case.maladie).upper()} CASE"
                 f" | HZ {(case.zs or '?').upper()}")
    contact = None
    if case.contact_connu and case.contact_connu != "Inconnu":
        cc = theme.soft(theme.CONTACT_STATUS_COLORS.get(case.contact_connu, theme.RED))
        contact = {"t": (case.contact_connu.replace(" suivi", " · suivi") if not en() else
                         {"Contact connu suivi": "Known contact · followed up"}.get(case.contact_connu, val(case.contact_connu))).upper(),
                   "fill": cc, "ink": theme.ink_on(cc)}
        if case.contact_connu in theme.CONTACT_AVEC_SOURCE:
            src = case.id_cas_source.strip()
            contact["src"] = (trf("de {src}", src=src) if src else "") + \
                (f" · {val(case.lien_source)}".upper() if case.lien_source else "")
            contact["todo"] = not src
    score, _ = rules.completeness(case)
    meta = trf("Généré le {d} à {h} • Complétude de la fiche : {score} % • E-Mapping DRC v{v}",
               d=f"{datetime.now():%d/%m/%Y}", h=f"{datetime.now():%H:%M}", score=score, v=APP_VERSION)
    from render import mapping_v2
    v2 = mapping_v2.vue(case, ph, cards, grisk, grisk_why, score)
    return MappingView(
        title=title, subtitle=(f"ID {case.code_cas.strip()} • " if case.code_cas.strip() else "")
        + tr("Lecture décisionnelle : chronologie • lieux • contacts • risque • PCI • laboratoire • actions"),
        identity=identity, rows=rows, bands=bands, places=places, contacts=contacts, contact_phrase=regle(cs.phrase),
        ipc=ipc, ipc_phrase=ipc_phrase, actions=actions, actions_auto=actions_auto, footer=_note_libre(case.note_pied), org=tr(NOTE_PIED_DEFAUT), recul=ph.recul if ph.j0_source == "rapportée" else 0,
        meta=meta, phase_strip=build_phase_strip(case, ph), contact=contact, badges=_badges(case), v2=v2)


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------
def theme_ctx() -> dict:
    return {k: getattr(theme, k) for k in dir(theme) if k.isupper()}


def page(body: str, title: str = "Mapping", extra_css: str = "", assets: Optional[str] = None) -> str:
    """assets : adresse du dossier assets/ (fichier local par défaut, « /assets/ » pour la version web)."""
    tpl = _env.get_template("base.html.j2")
    return tpl.render(body=body, title=title, extra_css=extra_css, assets=assets or assets_uri(), t=theme_ctx(),
                      W=PAGE_W, H=PAGE_H, lang="en" if en() else "fr", tr=tr)


def _exposition_cell(ph: "rules.Phases") -> dict:
    if ph.exposition_source == "à rechercher":
        return {"k": tr("Exposition"), "v": tr("à rechercher"), "color": theme.RED,
                "tip": tr("Contact connu : renseigner la date du dernier contact avec le cas source")}
    if not ph.exposition:
        return {"k": tr("Exposition estimée"), "v": "?"}
    d1, d2 = ph.exposition
    v = _dm(d1) if d1 == d2 else f"{_dm(d1)} → {_dm(d2)}"
    if ph.exposition_source == "dernier contact":
        return {"k": tr("Dernier contact"), "v": v, "tip": tr("Date du dernier contact avec le cas source")}
    if ph.exposition_source == "cas source":
        return {"k": tr("Expo. (cas source)"), "v": v,
                "tip": tr("Période contagieuse du cas source dans la fenêtre d'incubation du cas")}
    return {"k": tr("Exposition estimée"), "v": v,
            "tip": jour(tr("Calculée depuis le J0 retenu ou estimé (J-21 → J-2 pour la MVE), quelle que soit la phase du cas"))}


def render_mapping_body(case: Case) -> str:
    view = build_mapping_view(case)
    return _env.get_template("mapping.html.j2").render(v=view, t=theme_ctx(), tr=tr, jour=jour, val=val, trf=trf)


def render_mapping_html(case: Case, assets: Optional[str] = None) -> str:
    return page(render_mapping_body(case), title=build_mapping_view(case).title, assets=assets)


def render_report_html(case: Case, svgs: List[str]) -> str:
    """Rapport multi-pages : mapping + visuels complémentaires (une page 16:9 chacun)."""
    body = render_mapping_body(case) + "".join(f'<div class="page"><div class="svgpage">{s}</div></div>' for s in svgs)
    return page(body, title=tr("Rapport complet")).replace(
        "html, body { width: 1280px; height: 720px; overflow: hidden; }", "html, body { width: 1280px; }")


A4_CSS = ("@page { size: 297mm 210mm; margin: 0; } "
          "html, body { height: auto !important; overflow: visible !important; } "
          "body { zoom: 0.8766; } .page { margin-top: 92px; margin-bottom: 92px; }")


def with_css(html: str, css: str) -> str:
    return html.replace("</style>", css + "\n</style>", 1)


def render_svg_page(svg: str, title: str, assets: Optional[str] = None) -> str:
    return page(f'<div class="svgpage">{svg}</div>', title=tr(title), assets=assets)


def html_to_svg_wrapper(html: str) -> str:
    """SVG autonome embarquant la page HTML (foreignObject) : vectoriel, lisible dans les navigateurs."""
    import re
    head_css = "\n".join(re.findall(r"<style>(.*?)</style>", html, flags=re.S))
    body = re.search(r"<body[^>]*>(.*)</body>", html, flags=re.S).group(1)
    body = re.sub(r"<script.*?</script>", "", body, flags=re.S)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{PAGE_W}" height="{PAGE_H}" '
            f'viewBox="0 0 {PAGE_W} {PAGE_H}"><foreignObject x="0" y="0" width="{PAGE_W}" height="{PAGE_H}">'
            f'<div xmlns="http://www.w3.org/1999/xhtml"><style>{head_css}</style>{_xhtml(body)}</div>'
            f'</foreignObject></svg>')


def _xhtml(s: str) -> str:
    import re
    s = re.sub(r"<(br|hr|img|meta|link|input)([^>]*?)(?<!/)>", r"<\1\2/>", s)
    return s.replace("&nbsp;", "&#160;")
