"""The storyboard: projects made of folders inside folders (episodes, scenes, shots or any names), each folder with
what happens in it, its pictures (characters, a location, props) and the results made from them.

    output/storyboard/<project>/node.json            the project's own record (kind "project")
    output/storyboard/<project>/<folder>/node.json   a folder: kind, what happens, camera, order of its folders,
                                                     its pictures and results (labels, which result is chosen)
                                    .../assets/      the pictures given to it (copies: a folder stays whole when a
                                                     character is renamed or moved)
                                    .../results/     what was made from it (pictures, videos)
    output/storyboard/_trash/                        deleted folders (moved, never erased)

Plain folders on purpose, like the character library: they can be browsed, copied and backed up. Any folder can
hold folders and also pictures and results; a "shot" is simply a folder the user works in.
"""

import json
import os
import re
import shutil
import time

NODE_FILE = "node.json"
ASSETS = "assets"
RESULTS = "results"
TRASH = "_trash"
RESERVED = {ASSETS, RESULTS}
KINDS = ("project", "episode", "scene", "shot", "folder")
# what "+" adds under a folder of each kind, and the name it starts with
CHILD = {"project": "scene", "episode": "scene", "scene": "shot", "shot": "shot", "folder": "shot"}
KIND_NAME = {"episode": "Episode", "scene": "Scene", "shot": "Shot", "folder": "Folder"}
TEMPLATES = {
    "film": [("scene", 1, [("shot", 3, [])])],
    "series": [("episode", 1, [("scene", 1, [("shot", 3, [])])])],
    "empty": [],
}
NO_LIBRARY = ".no-library"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".mkv", ".m4v"}


class BoardError(ValueError):
    pass


def clean_name(name, fallback="Folder"):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name or "")).strip().strip(".").strip()
    name = re.sub(r"\s+", " ", name)[:60]
    if not name or name.startswith("_") or name.lower() in RESERVED:
        return fallback
    return name


def media_kind(path):
    ext = os.path.splitext(path)[1].lower()
    return "video" if ext in VIDEO_EXT else "image" if ext in IMAGE_EXT else "file"


# ---------------------------------------------------------------------- paths

def projects(root):
    if not os.path.isdir(root):
        return []
    return sorted((d for d in os.listdir(root) if not d.startswith("_") and os.path.isdir(os.path.join(root, d))),
                  key=str.lower)


def folder_of(root, project, path=""):
    """The folder of `project`/`path` ("Scene 1/Shot 2"), refusing anything that leaves the project."""
    project = clean_name(project, "")
    if not project:
        raise BoardError("No project")
    base = os.path.realpath(os.path.join(root, project))
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p]
    if any(p in (".", "..") or p.startswith("_") or p.lower() in RESERVED for p in parts):
        raise BoardError(f"Not a folder of the board: {path}")
    folder = os.path.realpath(os.path.join(base, *parts))
    if folder != base and not folder.startswith(base + os.sep):
        raise BoardError(f"Not a folder of the board: {path}")
    return folder


def read(folder):
    try:
        with open(os.path.join(folder, NODE_FILE), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write(folder, data):
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, NODE_FILE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(folder, NODE_FILE))


def children(folder):
    """The folder's own folders, in the user's order (new ones at the end, by name)."""
    if not os.path.isdir(folder):
        return []
    names = [d for d in os.listdir(folder) if os.path.isdir(os.path.join(folder, d))
             and not d.startswith("_") and d.lower() not in RESERVED]
    order = [n for n in read(folder).get("order", []) if n in names]
    rest = sorted((n for n in names if n not in order), key=_natural)
    return order + rest


def _natural(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _free(base, name):
    target, n = os.path.join(base, name), 2
    while os.path.exists(target):
        target, n = os.path.join(base, f"{name} ({n})"), n + 1
    return target


# ---------------------------------------------------------------------- the tree

def create_project(root, name, template="film"):
    name = clean_name(name, "")
    if not name:
        raise BoardError("Give the project a name")
    folder = os.path.join(root, name)
    if os.path.exists(folder):
        raise BoardError(f'There is already a project "{name}"')
    write(folder, {"kind": "project", "created": time.time(), "note": ""})

    def grow(parent, plan):
        for kind, count, inner in plan:
            for k in range(count):
                child = add_folder(root, name, parent, kind=kind)
                grow(child, inner)
    grow("", TEMPLATES.get(template, []))
    return name


def add_folder(root, project, parent="", name="", kind=""):
    """A new folder under `parent`; returns its path. With no name it is "<Kind> <n>" (the next number)."""
    base = folder_of(root, project, parent)
    if not os.path.isdir(base):
        raise BoardError("That folder is gone")
    parent_kind = read(base).get("kind") or ("project" if not parent else "folder")
    kind = kind if kind in KINDS[1:] else CHILD.get(parent_kind, "folder")
    if not str(name or "").strip():
        word = KIND_NAME.get(kind, "Folder")
        taken = {c.lower() for c in children(base)}
        n = 1 + sum(1 for c in children(base) if (read(os.path.join(base, c)).get("kind") == kind))
        while f"{word} {n}".lower() in taken:
            n += 1
        name = f"{word} {n}"
    folder = _free(base, clean_name(name, KIND_NAME.get(kind, "Folder")))
    write(folder, {"kind": kind, "created": time.time(), "note": ""})
    return _rel(root, project, folder)


def _rel(root, project, folder):
    base = os.path.realpath(os.path.join(root, clean_name(project, "")))
    folder = os.path.realpath(folder)
    return "" if folder == base else os.path.relpath(folder, base).replace("\\", "/")


def tree(root, project, url_of):
    """The project as nested folders: {name, path, kind, note, thumb, counts, children}."""
    base = folder_of(root, project, "")

    def node(folder, path):
        data = read(folder)
        kids = [node(os.path.join(folder, c), f"{path}/{c}" if path else c) for c in children(folder)]
        assets, results = _list(folder, ASSETS), _list(folder, RESULTS)
        chosen = data.get("chosen")
        thumb_file = (chosen if chosen in results else (results[-1] if results else (assets[0] if assets else None)))
        thumb = None
        if thumb_file:
            sub = RESULTS if thumb_file in results else ASSETS
            thumb = {"url": url_of(os.path.join(folder, sub, thumb_file)), "kind": media_kind(thumb_file)}
        elif kids:
            thumb = next((k["thumb"] for k in kids if k["thumb"]), None)
        return {"name": os.path.basename(folder) if path else project, "path": path,
                "kind": data.get("kind") or ("project" if not path else "folder"), "note": data.get("note", ""),
                "status": data.get("status") or ("done" if results else "sent" if data.get("sent") else
                                                 "ready" if assets else "idea"),
                "thumb": thumb, "assets": len(assets), "results": len(results), "children": kids}
    return node(base, "")


def _list(folder, sub):
    d = os.path.join(folder, sub)
    if not os.path.isdir(d):
        return []
    files = [f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)) and not f.endswith(".tmp") and not f.startswith(".")]
    return sorted(files, key=lambda f: os.path.getmtime(os.path.join(d, f)))


def node(root, project, path, url_of):
    """One folder for the page: what happens, camera, its pictures (in their order) and results."""
    folder = folder_of(root, project, path)
    if not os.path.isdir(folder):
        raise BoardError("That folder is gone")
    data = read(folder)
    files = _list(folder, ASSETS)
    labels = data.get("assets", {})
    order = [f for f in data.get("asset_order", []) if f in files] + [f for f in files if f not in data.get("asset_order", [])]
    assets = [dict(labels.get(f, {}), file=f, url=url_of(os.path.join(folder, ASSETS, f)), kind=media_kind(f),
                   label=(labels.get(f, {}).get("label") or os.path.splitext(f)[0])) for f in order]
    results = [{"file": f, "url": url_of(os.path.join(folder, RESULTS, f)), "kind": media_kind(f),
                "path": os.path.join(folder, RESULTS, f), "chosen": f == data.get("chosen"),
                "made": os.path.getmtime(os.path.join(folder, RESULTS, f))}
               for f in reversed(_list(folder, RESULTS))]
    return {"project": project, "path": path, "name": os.path.basename(folder) if path else project,
            "kind": data.get("kind") or ("project" if not path else "folder"), "note": data.get("note", ""),
            "camera": data.get("camera", []), "prompt": data.get("prompt", ""), "assets": assets, "results": results,
            "children": children(folder), "folder": folder}


def update(root, project, path, **fields):
    folder = folder_of(root, project, path)
    data = read(folder)
    for key in ("note", "camera", "prompt", "kind", "status"):
        if key in fields and fields[key] is not None:
            data[key] = fields[key]
    data["updated"] = time.time()
    write(folder, data)


def rename(root, project, path, name):
    folder = folder_of(root, project, path)
    if not path:
        raise BoardError("Rename a project from its menu")
    parent = os.path.dirname(folder)
    new = clean_name(name, "")
    if not new:
        raise BoardError("Give it a name")
    if new == os.path.basename(folder):
        return path
    target = _free(parent, new)
    os.rename(folder, target)
    pdata = read(parent)
    if "order" in pdata:
        pdata["order"] = [os.path.basename(target) if n == os.path.basename(folder) else n for n in pdata["order"]]
        write(parent, pdata)
    return _rel(root, project, target)


def rename_project(root, project, name):
    old = folder_of(root, project, "")
    new = clean_name(name, "")
    if not new:
        raise BoardError("Give it a name")
    if new == os.path.basename(old):
        return new
    if os.path.exists(os.path.join(root, new)):
        raise BoardError(f'There is already a project "{new}"')
    os.rename(old, os.path.join(root, new))
    return new


def reorder(root, project, parent, order):
    folder = folder_of(root, project, parent)
    data = read(folder)
    names = children(folder)
    data["order"] = [n for n in order if n in names] + [n for n in names if n not in order]
    write(folder, data)


def move(root, project, path, new_parent):
    """A folder moved under another folder of the same project (not into itself)."""
    folder = folder_of(root, project, path)
    target_parent = folder_of(root, project, new_parent)
    if target_parent == folder or target_parent.startswith(folder + os.sep):
        raise BoardError("A folder cannot go inside itself")
    if os.path.dirname(folder) == target_parent:
        return path
    target = _free(target_parent, os.path.basename(folder))
    shutil.move(folder, target)
    return _rel(root, project, target)


def duplicate(root, project, path):
    folder = folder_of(root, project, path)
    if not path:
        raise BoardError("Duplicate a folder, not the project")
    target = _free(os.path.dirname(folder), os.path.basename(folder) + " copy")
    shutil.copytree(folder, target)
    parent = os.path.dirname(folder)
    pdata = read(parent)
    order = children(parent)
    if os.path.basename(target) in order:
        order.remove(os.path.basename(target))
    order.insert(order.index(os.path.basename(folder)) + 1, os.path.basename(target))
    pdata["order"] = order
    write(parent, pdata)
    return _rel(root, project, target)


def trash(root, project, path):
    folder = folder_of(root, project, path)
    base = os.path.join(root, TRASH)
    os.makedirs(base, exist_ok=True)
    label = project + (" - " + path.replace("/", " - ") if path else "")
    target = _free(base, f"{time.strftime('%Y%m%d-%H%M%S')} {label}")
    shutil.move(folder, target)
    return target


# ---------------------------------------------------------------------- pictures and results

def _unique_file(folder, name):
    stem, ext = os.path.splitext(clean_name(os.path.basename(name), "picture"))
    ext = ext.lower() or ".png"
    target, n = os.path.join(folder, stem + ext), 2
    while os.path.exists(target):
        target, n = os.path.join(folder, f"{stem} ({n}){ext}"), n + 1
    return target


def add_file(root, project, path, role, source_path, name="", label="", info=None):
    """Copies a picture (or a video, for results) into the folder's assets/ or results/; returns the file name."""
    if role not in (ASSETS, RESULTS):
        raise BoardError("role must be assets or results")
    folder = folder_of(root, project, path)
    if not os.path.isdir(folder):
        raise BoardError("That folder is gone")
    sub = os.path.join(folder, role)
    os.makedirs(sub, exist_ok=True)
    marker = os.path.join(sub, NO_LIBRARY)
    if not os.path.exists(marker):
        # copies of media listed elsewhere: Forge Studio's library (the Recent strip) leaves this folder out
        open(marker, "w").close()
    target = _unique_file(sub, name or os.path.basename(source_path))
    shutil.copyfile(source_path, target)
    data = read(folder)
    if role == ASSETS:
        data.setdefault("assets", {})[os.path.basename(target)] = dict(info or {}, label=(label or "").strip())
        order = data.get("asset_order", [])
        order.append(os.path.basename(target))
        data["asset_order"] = order
    else:
        data["chosen"] = data.get("chosen") or os.path.basename(target)
        data["status"] = "done"
    data["updated"] = time.time()
    write(folder, data)
    return os.path.basename(target)


def remove_file(root, project, path, role, file):
    folder = folder_of(root, project, path)
    src = os.path.join(folder, role, os.path.basename(file))
    if not os.path.isfile(src):
        return
    base = os.path.join(root, TRASH)
    os.makedirs(base, exist_ok=True)
    shutil.move(src, _free(base, f"{time.strftime('%Y%m%d-%H%M%S')} {os.path.basename(file)}"))
    data = read(folder)
    if role == ASSETS:
        data.get("assets", {}).pop(os.path.basename(file), None)
        data["asset_order"] = [f for f in data.get("asset_order", []) if f != os.path.basename(file)]
    elif data.get("chosen") == os.path.basename(file):
        data.pop("chosen", None)
    write(folder, data)


def set_assets(root, project, path, order=None, labels=None):
    folder = folder_of(root, project, path)
    data = read(folder)
    if order is not None:
        data["asset_order"] = [os.path.basename(f) for f in order]
    if labels:
        for f, label in labels.items():
            data.setdefault("assets", {}).setdefault(os.path.basename(f), {})["label"] = str(label or "").strip()
    write(folder, data)


def choose(root, project, path, file):
    folder = folder_of(root, project, path)
    data = read(folder)
    data["chosen"] = os.path.basename(file)
    write(folder, data)


def chosen_results(root, project, path):
    """The chosen result of every folder under `path` (itself first), in the board's order: for the timeline."""
    out = []

    def walk(folder):
        data = read(folder)
        results = _list(folder, RESULTS)
        pick = data.get("chosen") if data.get("chosen") in results else (results[-1] if results else None)
        if pick:
            out.append(os.path.join(folder, RESULTS, pick))
        for c in children(folder):
            walk(os.path.join(folder, c))
    walk(folder_of(root, project, path))
    return out
