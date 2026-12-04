"""Dialogue projects on disk: plain folders, like the character library and the storyboard.

    output/dialogue/<project>/dialogue.json    the rows, in order, with how each one speaks
    output/dialogue/<project>/files/           what the user gave (faces, recordings, face videos, voice samples)
    output/dialogue/<project>/takes/           what was made (one video per take, with its sound)
    output/dialogue/<project>/scene/           the rows' chosen takes joined, in order
    output/dialogue/_trash/                    deleted projects (moved, never erased)

A row: {id, face, face_type, mode, text, language, voice, sample, emotion, audio, acting, lips, polish, takes, chosen,
note}. `mode` is "text" (words -> voice -> lips), "audio" (the user's recording -> lips) or "acting" (the user's face
video drives the face, with its own sound). `face_type` "human" or "creature" decides the lip engine when `lips` is
"auto". Files are names inside files/ or takes/.
"""

import json
import os
import re
import shutil
import threading
import time
import uuid

from . import ROOT

TRASH = "_trash"
FILE = "dialogue.json"
MODES = ("text", "audio", "acting")
LIPS = ("auto", "edtalk", "wav2lip", "musetalk")
_lock = threading.RLock()


class StoreError(ValueError):
    pass


def clean_name(name, fallback=""):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name or "")).strip().strip(".").strip()
    name = re.sub(r"\s+", " ", name)[:60]
    return name if name and not name.startswith("_") else fallback


def folder(project):
    name = clean_name(project)
    if not name:
        raise StoreError("No project")
    path = os.path.realpath(os.path.join(ROOT, name))
    if os.path.dirname(path) != os.path.realpath(ROOT):
        raise StoreError("Not a dialogue project")
    return path


def projects():
    if not os.path.isdir(ROOT):
        return []
    out = []
    for d in os.listdir(ROOT):
        p = os.path.join(ROOT, d, FILE)
        if not d.startswith("_") and os.path.isfile(p):
            out.append((os.path.getmtime(p), d))
    return [d for _, d in sorted(out, reverse=True)]


def new_line(**fields):
    line = {"id": uuid.uuid4().hex[:10], "face": None, "face_type": "human", "mode": "text", "text": "",
            "language": "Hebrew", "voice": "", "sample": None, "emotion": 0.5, "audio": None, "acting": None,
            "lips": "auto", "polish": "auto", "takes": [], "chosen": None, "note": "",
            # when the words begin inside the face's video (seconds), and the cuts of the user's media (None = all)
            "speech_start": 0.0, "face_in": None, "face_out": None, "audio_in": None, "audio_out": None,
            "acting_in": None, "acting_out": None, "region": "exp",
            # 👥 multi-dialogue: the shot's people (found in faces/<faces>), and the parts they say on its timeline
            "multi": False, "faces": None, "people": [], "parts": [], "keep_sound": True}
    line.update({k: v for k, v in fields.items() if k in line and k != "id"})
    return line


def new_part(**fields):
    """A piece of speech in a multi-dialogue shot: said by `person` (p1, p2...), from `start` seconds of the shot.
    `kind` "audio" (a recording, ✂ in/out), "acting" (the user's face video saying it: LivePortrait copies its
    expression - `region` exp / lip / all - and its sound is the speech) or "text" (words made into a voice: `file` is that voice, made from
    `voiced` - the words it was made of)."""
    part = {"id": uuid.uuid4().hex[:8], "person": "p1", "kind": "audio", "file": None, "in": None, "out": None,
            "start": 0.0, "text": "", "voice": "", "language": "Hebrew", "emotion": 0.5, "voiced": None, "seconds": None,
            "region": "exp"}
    part.update({k: v for k, v in fields.items() if k in part and k != "id"})
    return part


def update_part(project, line_id, part_id, fields):
    with _lock:
        data = load(project)
        line = line_of(data, line_id)
        for part in line["parts"]:
            if part["id"] == part_id:
                part.update({k: v for k, v in fields.items() if k != "id"})
                save(project, data)
                return part
    raise StoreError("That part is gone")


def add_part(project, line_id, seconds, **fields):
    """A new part at the end of the shot's parts, said by the next person in turn (a dialogue goes back and forth)."""
    with _lock:
        data = load(project)
        line = line_of(data, line_id)
        parts = line["parts"]
        people = [p["id"] for p in line.get("people") or []] or ["p1"]
        if "person" not in fields:
            last = max(parts, key=lambda p: p.get("start") or 0, default=None)
            fields["person"] = people[(people.index(last["person"]) + 1) % len(people)] if last and last.get("person") in people else people[0]
        if "start" not in fields:
            ends = [(p.get("start") or 0) + ((p["out"] if p.get("out") is not None else (p.get("seconds") or 0)) - (p.get("in") or 0))
                    for p in parts]
            fields["start"] = round(max(ends or [0]) + (0.2 if parts else 0), 2)
        part = new_part(seconds=seconds, **fields)
        parts.append(part)
        save(project, data)
        return part


def load(project):
    p = os.path.join(folder(project), FILE)
    with _lock:
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except OSError:
            raise StoreError(f'There is no dialogue "{project}"')
    data.setdefault("lines", [])
    # a row saved before a field existed gets its default (rows of older dialogues keep working)
    base = new_line()
    for line in data["lines"]:
        for k, v in base.items():
            line.setdefault(k, v)
    return data


def save(project, data):
    base = folder(project)
    os.makedirs(base, exist_ok=True)
    data["updated"] = time.time()
    with _lock:
        tmp = os.path.join(base, FILE + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(base, FILE))


def create(name, scene=None):
    name = clean_name(name)
    if not name:
        raise StoreError("Give the dialogue a name")
    base = os.path.join(ROOT, name)
    if os.path.exists(base):
        raise StoreError(f'There is already a dialogue "{name}"')
    os.makedirs(os.path.join(base, "files"))
    save(name, {"name": name, "created": time.time(), "scene": scene, "lines": [new_line()]})
    return name


def rename(project, name):
    new = clean_name(name)
    if not new:
        raise StoreError("Give it a name")
    old = folder(project)
    if os.path.exists(os.path.join(ROOT, new)):
        raise StoreError(f'There is already a dialogue "{new}"')
    os.rename(old, os.path.join(ROOT, new))
    data = load(new)
    data["name"] = new
    save(new, data)
    return new


def trash(project):
    base = folder(project)
    t = os.path.join(ROOT, TRASH)
    os.makedirs(t, exist_ok=True)
    target = os.path.join(t, f"{time.strftime('%Y%m%d-%H%M%S')} {os.path.basename(base)}")
    # one rename (the trash is on the same drive): the whole dialogue moves or nothing does. shutil.move falls back to
    # copy-and-delete when a file is in use, and left half a dialogue behind (2026-12-01).
    try:
        os.rename(base, target)
    except PermissionError:
        raise RuntimeError("A file of this dialogue is in use (a video playing, or a folder open in another program); "
                           "close it and delete again") from None
    return target


def line_of(data, line_id):
    for line in data["lines"]:
        if line["id"] == line_id:
            return line
    raise StoreError("That row is gone")


def update_line(project, line_id, fields):
    with _lock:
        data = load(project)
        line = line_of(data, line_id)
        for k, v in fields.items():
            if k in ("id", "takes"):
                continue
            if k == "mode" and v not in MODES:
                raise StoreError("unknown row type")
            if k == "lips" and v not in LIPS:
                raise StoreError("unknown lip engine")
            if k in line:
                line[k] = v
        save(project, data)
        return line


def add_line(project, after=None, copy=None):
    """A new row after `after` (at the end without it); `copy` starts it as a copy of that row's face and voice."""
    with _lock:
        data = load(project)
        fields = {}
        if copy:
            src = line_of(data, copy)
            fields = {k: src.get(k) for k in ("face", "face_type", "language", "voice", "sample", "emotion", "lips", "polish",
                                              "face_in", "face_out")}
        line = new_line(**fields)
        ids = [l["id"] for l in data["lines"]]
        at = ids.index(after) + 1 if after in ids else len(ids)
        data["lines"].insert(at, line)
        save(project, data)
        return line


def remove_line(project, line_id):
    with _lock:
        data = load(project)
        data["lines"] = [l for l in data["lines"] if l["id"] != line_id]
        save(project, data)


def reorder(project, order):
    with _lock:
        data = load(project)
        by = {l["id"]: l for l in data["lines"]}
        data["lines"] = [by[i] for i in order if i in by] + [l for l in data["lines"] if l["id"] not in order]
        save(project, data)


def add_file(project, source, name):
    """Copies a file the user gave into files/; returns its name there."""
    base = os.path.join(folder(project), "files")
    os.makedirs(base, exist_ok=True)
    stem, ext = os.path.splitext(clean_name(os.path.basename(name), "file"))
    target, n = os.path.join(base, stem + ext.lower()), 2
    while os.path.exists(target):
        target, n = os.path.join(base, f"{stem} ({n}){ext.lower()}"), n + 1
    shutil.copyfile(source, target)
    return os.path.basename(target)


def path_of(project, name, sub="files"):
    if not name:
        return None
    p = os.path.realpath(os.path.join(folder(project), sub, os.path.basename(name)))
    return p if os.path.isfile(p) else None


def add_take(project, line_id, source, engine, seconds):
    base = os.path.join(folder(project), "takes")
    os.makedirs(base, exist_ok=True)
    with _lock:
        data = load(project)
        line = line_of(data, line_id)
        n = len(line["takes"]) + 1
        name = f"{line_id}-take{n}.mp4"
        while os.path.exists(os.path.join(base, name)):
            n += 1
            name = f"{line_id}-take{n}.mp4"
        shutil.move(source, os.path.join(base, name))
        line["takes"].append({"file": name, "engine": engine, "made": time.time(), "seconds": round(seconds, 1)})
        line["chosen"] = name
        save(project, data)
        return name


def choose(project, line_id, take):
    with _lock:
        data = load(project)
        line = line_of(data, line_id)
        if take not in [t["file"] for t in line["takes"]]:
            raise StoreError("That take is gone")
        line["chosen"] = take
        save(project, data)


def drop_take(project, line_id, take):
    with _lock:
        data = load(project)
        line = line_of(data, line_id)
        line["takes"] = [t for t in line["takes"] if t["file"] != take]
        if line["chosen"] == take:
            line["chosen"] = line["takes"][-1]["file"] if line["takes"] else None
        save(project, data)
    p = path_of(project, take, "takes")
    if p:
        t = os.path.join(ROOT, TRASH)
        os.makedirs(t, exist_ok=True)
        shutil.move(p, os.path.join(t, f"{time.strftime('%Y%m%d-%H%M%S')} {os.path.basename(p)}"))
