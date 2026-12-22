"""Processus de rendu (appelé par web/render_client.py) : python -m web.render_worker job.json"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.models import Case  # noqa: E402
from render import chains, chrono, clinique, common_places, dashboard, gantt, html_renderer as H, map_view, network  # noqa: E402
from render.pptx_exporter import export_report_pptx  # noqa: E402


def visual_html(c: Case, key: str, others, zone: str = "", focus: bool = True) -> str:
    if key == "mapping":
        return H.render_mapping_html(c)
    if key in ("chains", "common"):
        # focus = False : analyse d'un périmètre (page Chaînes), aucune fiche mise en avant
        mod = chains if key == "chains" else common_places
        return H.render_svg_page(mod.render_svg(others or [c], c if focus else None, zone), key)
    if key == "dashboard":
        return H.render_svg_page(dashboard.render_svg(others or [c], c.zs), "Multi-cas")
    mod = {"network": network, "route": map_view, "gantt": gantt, "chrono": chrono, "clin": clinique}[key]
    return H.render_svg_page(mod.render_svg(c), key)


def lot(job: dict, app) -> int:
    """Rendu groupé : un seul moteur pour toute une liste d'images PNG (export « Télécharger tout »).

    Chaque élément : {case, source, visual, out, others, zone, focus, largeur}. Après chaque image,
    une ligne « ok|echec <out> » est ajoutée au fichier job["progression"] (suivi côté serveur)."""
    from ui.exporter import Exporter
    items = job.get("lot") or []
    prog = Path(job["progression"]) if job.get("progression") else None
    ex = Exporter()
    etat = {"i": 0, "fait": 0}

    def noter(ok: bool, out: str):
        if prog:
            with prog.open("a", encoding="utf-8") as f:
                f.write(f"{'ok' if ok else 'echec'} {out}\n")

    def suivant(ok=None, _p=None):
        if ok is not None:
            it = items[etat["i"]]
            noter(bool(ok), it["out"])
            etat["fait"] += 1 if ok else 0
            etat["i"] += 1
        if etat["i"] >= len(items):
            app.quit()
            return
        it = items[etat["i"]]
        moment = etat["i"]
        QTimer.singleShot(90_000, lambda: suivant(False) if etat["i"] == moment else None)   # garde par image
        try:
            c = Case.model_validate(it["case"])
            if it.get("source"):
                _src = Case.model_validate(it["source"])
                H.SOURCE_RESOLVER = lambda code: _src
            else:
                H.SOURCE_RESOLVER = None
            others = [Case.model_validate(o) for o in it.get("others", [])]
            html = visual_html(c, it["visual"], others, it.get("zone", ""), it.get("focus", True))
        except Exception as exc:     # une fiche illisible ne bloque pas tout le lot
            print(f"{it.get('out')}: {exc}", file=sys.stderr)
            QTimer.singleShot(0, lambda: suivant(False))
            return
        ex.to_png(html, Path(it["out"]), int(it.get("largeur") or 1920),
                  lambda ok, _p=None, m=moment: suivant(ok) if etat["i"] == m else None)

    QTimer.singleShot(0, suivant)
    app.exec()
    return 0 if etat["fait"] == len(items) else (0 if etat["fait"] else 1)


def diapos(job: dict, app) -> int:
    """Diapositives SVG 1280 × 720 déjà construites (menu Laboratoire) → PNG (une page), PDF ou PowerPoint."""
    from ui.exporter import Exporter, pdf_pages_to_png, pdf_to_png
    svgs = job["diapos"]
    out, fmt = Path(job["out"]), job["fmt"]
    html = H.page("".join(f'<div class="page"><div class="svgpage">{s}</div></div>' for s in svgs),
                  job.get("titre") or "Laboratoire").replace(
        "html, body { width: 1280px; height: 720px; overflow: hidden; }", "html, body { width: 1280px; }")
    tmp = Path(tempfile.mkdtemp(prefix="labo_"))
    ex = Exporter()
    result = {"ok": False}

    def finish(ok, _p=None):
        result["ok"] = bool(ok)
        app.quit()

    def after(ok, _p=None):
        if not ok:
            return finish(False)
        try:
            if fmt == "png":
                finish(pdf_to_png(tmp / "d.pdf", out, int(job.get("largeur") or 2560)))
            elif fmt == "pptx":
                from pptx import Presentation
                from pptx.util import Emu
                prs = Presentation()
                prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
                for img in pdf_pages_to_png(tmp / "d.pdf", tmp, 2560):
                    sl = prs.slides.add_slide(prs.slide_layouts[6])
                    sl.shapes.add_picture(str(img), 0, 0, prs.slide_width, prs.slide_height)
                prs.save(str(out))
                finish(True)
            else:
                import shutil
                shutil.copyfile(tmp / "d.pdf", out)
                finish(True)
        except Exception as exc:
            print(exc, file=sys.stderr)
            finish(False)
    QTimer.singleShot(0, lambda: ex.to_pdf(html, tmp / "d.pdf", after))
    QTimer.singleShot(240_000, lambda: finish(False))
    app.exec()
    return 0 if result["ok"] else 1


def main() -> int:
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    from core import langue as _LG
    _LG.definir(job.get("langue", "fr"))          # images et PDF dans la langue de l'utilisateur
    app = QApplication(sys.argv[:1])
    if "lot" in job:
        return lot(job, app)
    if "diapos" in job:
        return diapos(job, app)
    from ui.exporter import Exporter, pdf_pages_to_png
    c = Case.model_validate(job["case"])
    if job.get("source"):
        _src = Case.model_validate(job["source"])
        H.SOURCE_RESOLVER = lambda code: _src
    others = [Case.model_validate(o) for o in job.get("others", [])]
    out = Path(job["out"])
    fmt, key = job["fmt"], job["visual"]
    ex = Exporter()
    result = {"ok": False}

    def finish(ok, _p=None):
        result["ok"] = bool(ok)
        app.quit()

    def start():
        if fmt in ("png", "png4k"):
            ex.to_png(visual_html(c, key, others, job.get("zone", ""), job.get("focus", True)), out, 3840 if fmt == "png4k" else 1920, finish)
        elif fmt in ("pdf", "pdfa4"):
            html = visual_html(c, key, others, job.get("zone", ""), job.get("focus", True))
            if fmt == "pdfa4":
                html = H.with_css(html, H.A4_CSS)
            ex.to_pdf(html, out, finish, a4=(fmt == "pdfa4"))
        elif fmt == "rapport-pdf":
            ex.to_pdf(H.render_report_html(c, [network.render_svg(c), map_view.render_svg(c), gantt.render_svg(c)]),
                      out, finish)
        elif fmt == "rapport-pptx":
            tmp = Path(tempfile.mkdtemp(prefix="rapport_"))
            svgs = [network.render_svg(c), map_view.render_svg(c), gantt.render_svg(c)]
            html = H.page("".join(f'<div class="page"><div class="svgpage">{s}</div></div>' for s in svgs),
                          "Visuels").replace("html, body { width: 1280px; height: 720px; overflow: hidden; }",
                                             "html, body { width: 1280px; }")

            def after(ok, _p):
                if ok:
                    export_report_pptx(c, pdf_pages_to_png(tmp / "v.pdf", tmp, 2560), out)
                finish(ok)
            ex.to_pdf(html, tmp / "v.pdf", after)
        else:
            finish(False)

    QTimer.singleShot(0, start)
    QTimer.singleShot(120_000, lambda: finish(False))
    app.exec()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
