"""Models that run in a Python of their own (FIBO 2.0, and Ideogram 4.6 on top of it): is it there, and setting it up.
Their extensions own the recipe (setup_runtime.py); this only asks and runs it."""

import os
import subprocess
import sys

from . import WEBUI_DIR
from .childguard import bind

EXTENSIONS = os.path.join(WEBUI_DIR, "extensions")
ON_TOP_OF = {"ideogram": "fibo"}  # this engine is a small addition to that one


def _module(extension, name):
    import importlib
    folder = os.path.join(EXTENSIONS, extension)
    if folder not in sys.path:
        sys.path.append(folder)
    return importlib.import_module(name)


def ready(name):
    try:
        if name == "fibo":
            return bool(_module("sd-forge-fibo2", "fibo2.models").status()["runtime_installed"])
        if name == "ideogram":
            return bool(_module("sd-forge-ideogram46", "forge_ideogram46.models").status()["runtime_installed"])
    except Exception:  # noqa: BLE001 - the extension is switched off or not here
        return False
    return True


def model_ready(group_id):
    """The model is here under another name or in another folder, as its own extension finds it."""
    from . import catalog
    if os.path.normcase(catalog.engine().WEBUI) != os.path.normcase(WEBUI_DIR):
        return False  # asked about another installation's folder (the tests)
    try:
        if group_id == "flux3":
            glue = sys.modules.get("flux3.glue")
            if glue is None:
                return False
            for info in glue.sd_models.checkpoints_list.values():
                if glue.is_flux3_info(info):
                    try:
                        glue.components(info)
                        return True
                    except (OSError, ValueError):
                        continue
            return False
        if group_id == "ideogram":
            return bool(_module("sd-forge-ideogram46", "forge_ideogram46.models").status()["model_ready"])
    except Exception:  # noqa: BLE001
        return False
    return False


def steps(name):
    """[(words for the window, command)] that set this runtime up; only what is missing."""
    out = []
    fibo = _module("sd-forge-fibo2", "fibo2.ui")
    if not ready("fibo"):
        python = fibo.setup_python()
        if not python:
            raise RuntimeError("Python 3.11 was not found and could not be fetched (uv is missing). "
                               "Run install.bat again: it brings uv.")
        out.append(("Setting up the engine (PyTorch and ComfyUI in a folder of their own)",
                    [python, os.path.join(EXTENSIONS, "sd-forge-fibo2", "fibo2", "setup_runtime.py"), "install"]))
    if name == "ideogram":
        python = str(_module("sd-forge-ideogram46", "forge_ideogram46").python_executable())
        out.append(("Setting up Ideogram's part of the engine",
                    [python, os.path.join(EXTENSIONS, "sd-forge-ideogram46", "forge_ideogram46", "setup_runtime.py"),
                     "install"]))
    return out


def run(command, log, stop, stopped_error):
    """One setup command, its words in `log`. `stop()` ends it (with what it started)."""
    from . import catalog
    os.makedirs(os.path.dirname(log), exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env["PYTHONUTF8"] = "1"
    with open(log, "a", encoding="utf8") as out:
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env,
                                cwd=os.path.dirname(log), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    bind(proc)
    while True:
        try:
            code = proc.wait(0.5)
            break
        except subprocess.TimeoutExpired:
            if stop():
                catalog.engine().end(proc)  # git and pip are its children
                raise stopped_error
    if code:
        with open(log, encoding="utf8", errors="replace") as f:
            tail = [line.strip() for line in f.read().splitlines() if line.strip()][-3:]
        raise RuntimeError("The engine's setup stopped: " + " / ".join(tail) + f" (all of it is in {log})")
