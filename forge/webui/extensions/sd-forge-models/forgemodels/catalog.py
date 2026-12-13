"""What can be downloaded and what is here already."""

import importlib.util
import json
import os
import shutil

from . import ROOT_DIR, WEBUI_DIR
from . import runtimes

MB = 2 ** 20
MARGIN = 2 * 2 ** 30  # disk space left free after a download
NOTE_SIZE = 50 * MB   # a group counts as begun by its real files, not by a tokenizer other models share
_engine = None
_cache = {}


class NoCatalog(RuntimeError):
    pass


def installer_dir():
    """Forge Studio's installer folder: <root>/installer, or its source beside the maintainer's own Forge."""
    for folder in (os.environ.get("FORGE_MODELS_INSTALLER"), os.path.join(ROOT_DIR, "installer"),
                   os.path.join(os.path.dirname(WEBUI_DIR), "release-tools", "root", "installer")):
        if folder and os.path.isfile(os.path.join(folder, "models.json")):
            return folder
    raise NoCatalog("The list of models (installer/models.json) is not in this installation.")


def engine():
    """installer/download_models.py as a module, working on this Forge."""
    global _engine
    if _engine is None:
        path = os.path.join(installer_dir(), "download_models.py")
        spec = importlib.util.spec_from_file_location("forge_studio_download_models", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.ROOT = ROOT_DIR
        module.WEBUI = os.environ.get("FORGE_MODELS_WEBUI") or WEBUI_DIR
        _engine = module
    return _engine


def load():
    """{"hf", "groups", "files"}: the installer's groups and the ones only this window offers ("window")."""
    path = os.path.join(installer_dir(), "models.json")
    stamp = (path, os.stat(path).st_mtime_ns)
    if _cache.get("stamp") != stamp:
        with open(path, encoding="utf8") as f:
            data = json.load(f)
        more = data.get("window") or {}
        _cache.update(stamp=stamp, data={"hf": data["hf"], "groups": data["groups"] + (more.get("groups") or []),
                                         "files": data["files"] + (more.get("files") or [])})
    return _cache["data"]


def group(group_id):
    found = next((g for g in load()["groups"] if g["id"] == group_id), None)
    if found is None:
        raise KeyError(group_id)
    return found


def files(group_id):
    return [f for f in load()["files"] if f["group"] == group_id]


def path_of(entry):
    return os.path.normpath(os.path.join(engine().WEBUI, entry["dest"]))


def here(entry):
    """In its place and whole. The catalog's sizes are rounded, so a file much smaller than it should be is a torn one
    (the downloader itself only moves a checked file into place)."""
    try:
        size = os.path.getsize(path_of(entry))
    except OSError:
        return False
    return size >= (entry.get("mb", 0) - 2) * MB


def started(entry):
    """Bytes of an unfinished download."""
    part = path_of(entry) + ".part"
    return engine().blocks_on_disk(part) if os.path.isfile(part) else 0


def missing(group_id):
    return [f for f in files(group_id) if not here(f)]


def bytes_left(entries):
    return sum(max(0, f.get("mb", 0) * MB - started(f)) for f in entries)


def free_bytes():
    """Free space where the models go (a link to another drive is followed)."""
    folder = os.path.join(engine().WEBUI, "models")
    return shutil.disk_usage(os.path.realpath(folder) if os.path.isdir(folder) else engine().WEBUI).free


def gated_url(group_id, only_missing=True):
    """A file of this group that Hugging Face gives only to accounts that accepted its license, or None."""
    entries = missing(group_id) if only_missing else files(group_id)
    entry = next((f for f in entries if f.get("gated")), None)
    return engine().full_url(load(), entry["url"]) if entry else None


def license_page(group_id):
    url = gated_url(group_id, only_missing=False)
    return url.split("/resolve/")[0] if url else None


def source_page(entry):
    url = engine().full_url(load(), entry["url"])
    return url.split("/resolve/")[0] if "/resolve/" in url else url.split("/releases/")[0]


def runtime_bytes(entry_group):
    """What setting this model's engine up still takes. `runtime_mb` is the engine from nothing: when the one it is
    built on is already here, only the addition is left."""
    runtime = entry_group.get("runtime")
    if not runtime or runtimes.ready(runtime):
        return 0
    size = entry_group.get("runtime_mb", 0)
    base = runtimes.ON_TOP_OF.get(runtime)
    if base and runtimes.ready(base):
        size -= next((g.get("runtime_mb", 0) for g in load()["groups"] if g.get("runtime") == base), 0)
    return max(0, size) * MB


def view(entry_group):
    """One group as the window shows it."""
    gid = entry_group["id"]
    rows = []
    for f in files(gid):
        rows.append({"dest": f["dest"], "bytes": f.get("mb", 0) * MB, "here": here(f), "started": started(f),
                     "license": f.get("license", ""), "page": source_page(f), "gated": bool(f.get("gated"))})
    total = sum(r["bytes"] for r in rows)
    left = sum(max(0, r["bytes"] - r["started"]) for r in rows if not r["here"])
    whole = all(r["here"] for r in rows) or runtimes.model_ready(gid)
    runtime = entry_group.get("runtime")
    runtime_ready = runtimes.ready(runtime) if runtime else True
    checkpoint = next((os.path.basename(r["dest"]) for r in rows
                       if r["dest"].startswith("models/Stable-diffusion/")), None)
    return {"id": gid, "name": entry_group.get("name") or entry_group["title"], "why": entry_group.get("why", ""),
            "section": entry_group.get("section") or "More", "then": entry_group.get("then", ""),
            "files": rows, "bytes": total, "left": 0 if whole else left,
            "installed": whole and runtime_ready, "files_here": whole,
            "begun": not whole and any(r["here"] or r["started"] for r in rows if r["bytes"] > NOTE_SIZE),
            "runtime": runtime, "runtime_ready": runtime_ready,
            "runtime_bytes": runtime_bytes(entry_group),
            "license_page": license_page(gid), "checkpoint": checkpoint,
            "licenses": sorted({r["license"] for r in rows if r["license"]})}
