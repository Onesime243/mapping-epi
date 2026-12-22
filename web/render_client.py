"""Lance le rendu PNG / PDF dans un processus séparé (Qt WebEngine), un à la fois.

Le serveur web reste léger et stable : chaque export ouvre un petit processus
qui produit le fichier puis se ferme. Même moteur que l'application de bureau,
donc des fichiers identiques.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent
_lock = threading.Lock()


def render(case: dict, visual: str, fmt: str, out: Path, others: List[dict] | None = None, zone: str = "",
           focus: bool = True,
           timeout: int = 150) -> Tuple[bool, str]:
    from render import html_renderer as H
    from core.models import Case as _Case
    try:
        src = H.find_source(_Case.model_validate(case))
    except Exception:
        src = None
    from core import langue as _LG
    job = {"langue": _LG.actuelle(), "source": src.model_dump(mode="json") if src else None, "case": case, "visual": visual, "fmt": fmt, "out": str(out), "others": others or [], "zone": zone,
           "focus": focus}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(job, f)
        job_path = f.name
    env = dict(os.environ)
    env["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"   # pas d'icône dans le Dock (macOS)
    if sys.platform.startswith("linux") and not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
        # serveur sans écran : pas de GPU ; le bac à sable Chromium est souvent bloqué par AppArmor (Ubuntu 24.04).
        # Le moteur n'affiche que les pages générées par l'outil lui-même.
        env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
    try:
        with _lock:
            from core.paths import commande
            p = subprocess.run(commande("rendu", job_path), cwd=str(ROOT), env=env,
                               capture_output=True, text=True, timeout=timeout)
        if p.returncode == 0 and out.exists() and out.stat().st_size > 0:
            return True, ""
        return False, (p.stderr or p.stdout or "erreur inconnue").strip()[-400:]
    except subprocess.TimeoutExpired:
        return False, "délai dépassé"
    except Exception as exc:     # PySide6 absent, etc.
        return False, str(exc)
    finally:
        try:
            os.unlink(job_path)
        except OSError:
            pass


def render_lot(items: List[dict], progression: Path, timeout: int = 0) -> Tuple[bool, str]:
    """Rendu groupé en PNG (export « Télécharger tout ») : un seul processus pour toutes les images.

    items : [{case, visual, out, others, zone, focus, largeur}] ; la fiche source de chaque cas est ajoutée ici.
    Le processus écrit une ligne par image dans `progression`. Le verrou est pris par paquets de 25 images
    pour laisser passer les exports d'une seule fiche entre deux paquets."""
    from render import html_renderer as H
    from core.models import Case as _Case
    from core import langue as _LG
    for it in items:
        try:
            src = H.find_source(_Case.model_validate(it["case"]))
        except Exception:
            src = None
        it["source"] = src.model_dump(mode="json") if src else None
    env = dict(os.environ)
    env["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"
    if sys.platform.startswith("linux") and not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
        env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
    from core.paths import commande
    erreurs = []
    for i in range(0, len(items), 25):
        paquet = items[i:i + 25]
        job = {"langue": _LG.actuelle(), "lot": paquet, "progression": str(progression)}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(job, f)
            job_path = f.name
        try:
            with _lock:
                p = subprocess.run(commande("rendu", job_path), cwd=str(ROOT), env=env, capture_output=True,
                                   text=True, timeout=timeout or 120 + 60 * len(paquet))
            if p.returncode != 0:
                erreurs.append((p.stderr or p.stdout or "erreur inconnue").strip()[-300:])
        except subprocess.TimeoutExpired:
            erreurs.append("délai dépassé")
        except Exception as exc:
            erreurs.append(str(exc))
        finally:
            try:
                os.unlink(job_path)
            except OSError:
                pass
    return (not erreurs), " | ".join(erreurs)


def render_diapos(svgs: List[str], fmt: str, out: Path, titre: str = "", timeout: int = 300) -> Tuple[bool, str]:
    """Diapositives SVG (menu Laboratoire) → png (première), pdf ou pptx, dans un processus séparé."""
    from core import langue as _LG
    job = {"langue": _LG.actuelle(), "diapos": svgs, "fmt": fmt, "out": str(out), "titre": titre}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(job, f)
        job_path = f.name
    env = dict(os.environ)
    env["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"
    if sys.platform.startswith("linux") and not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
        env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
    try:
        with _lock:
            from core.paths import commande
            p = subprocess.run(commande("rendu", job_path), cwd=str(ROOT), env=env,
                               capture_output=True, text=True, timeout=timeout)
        if p.returncode == 0 and out.exists() and out.stat().st_size > 0:
            return True, ""
        return False, (p.stderr or p.stdout or "erreur inconnue").strip()[-400:]
    except subprocess.TimeoutExpired:
        return False, "délai dépassé"
    except Exception as exc:
        return False, str(exc)
    finally:
        try:
            os.unlink(job_path)
        except OSError:
            pass
