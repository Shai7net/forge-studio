"""The rows waiting to be made, made one at a time in a thread of their own (they survive the page going away).

Each row holds Forge's queue while it is made (other tabs wait) and starts with Forge's models off the card. The page
reads `status()`: for every row asked for, its state (queued, running, done, error), what it is doing and how far.
"""

import os
import re
import shutil
import threading
import time
from collections import deque

from . import machine, multi, store

_lock = threading.Lock()
_queue = deque()           # (project, line id)
_state = {}                # (project, line id) -> {state, note, progress, error, take, engine, started, ended}
_current = {"task": None, "key": None}
_join = set()              # projects whose rows, once all made, are joined into the scene ("Generate all")
_scene = {}                # project -> {state: joining | done | error, url, error}
_wake = threading.Event()
_thread = None


def _ensure_thread():
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, name="dialogue-rows", daemon=True)
        _thread.start()


def add(project, line_ids, join=False):
    with _lock:
        if join:
            _join.add(project)
            _scene[project] = {"state": "waiting"}
        for lid in line_ids:
            key = (project, lid)
            if key in _queue or _current["key"] == key:
                continue
            _queue.append(key)
            _state[key] = {"state": "queued", "note": "waiting", "progress": 0.0}
    _ensure_thread()
    _wake.set()


def cancel(project=None):
    """Stops the row being made (of this project, or any) and empties the waiting rows."""
    with _lock:
        for key in list(_queue):
            if project is None or key[0] == project:
                _queue.remove(key)
                _state[key] = {"state": "idle", "note": "", "progress": 0.0}
        if project is None:
            _join.clear()
        else:
            _join.discard(project)
            _scene.pop(project, None)
        task, key = _current["task"], _current["key"]
    if task is not None and (project is None or (key and key[0] == project)):
        task.cancel()


def scene_status(project):
    with _lock:
        return dict(_scene.get(project) or {})


def status(project):
    with _lock:
        out = {lid: dict(s) for (p, lid), s in _state.items() if p == project}
        task, key = _current["task"], _current["key"]
    if task is not None and key and key[0] == project and key[1] in out:
        ev = task.events[-1] if task.events else None
        if ev:
            note = ev.get("note") or ev.get("stage") or ""
            out[key[1]].update(note=note, progress=float(ev.get("progress") or 0.0))
    return out


def _set(key, **fields):
    with _lock:
        _state.setdefault(key, {}).update(fields)


def _loop():
    while True:
        _wake.wait(2.0)
        _wake.clear()
        while True:
            with _lock:
                if not _queue:
                    break
                key = _queue.popleft()
            _make(key)
            _maybe_join(key[0])


def _maybe_join(project):
    """After "Generate all": when no row of the project waits any more, its chosen takes become one scene."""
    with _lock:
        if project not in _join or any(k[0] == project for k in _queue):
            return
        _join.discard(project)
        _scene[project] = {"state": "joining"}
    try:
        from . import api
        out = api.assemble(project)
        with _lock:
            _scene[project] = {"state": "done", "url": api.url_of(out), "made": time.time()}
    except Exception as e:  # noqa: BLE001 - shown on the page
        with _lock:
            _scene[project] = {"state": "error", "error": str(e)[:300]}


def voice_key(part):
    return "|".join(str(part.get(k) or "") for k in ("text", "voice", "language", "emotion"))


def default_voice(project, line_id, part, voices):
    """The voice a words part gets when none is chosen: a woman's for a woman found in the shot, a man's for a man."""
    try:
        people = store.line_of(store.load(project), line_id).get("people") or []
    except store.StoreError:
        people = []
    sex = next((p.get("sex") for p in people if p["id"] == part.get("person")), None)
    want = {"F": "woman", "M": "man"}.get(sex)
    pick = [v for v in voices if want and re.search(rf"\b{want}\b", v, re.I)]
    return (pick or voices or [None])[0]


def voice_for(project, line_id, part, locked=True, task=None):
    """👥 The voice of a words part: kept while its words and voice stay the same, made again when they change.
    Returns its file name. `locked` = the caller already holds Forge's queue."""
    if part.get("file") and part.get("voiced") == voice_key(part) and store.path_of(project, part["file"]):
        return part["file"]
    text = (part.get("text") or "").strip()
    if not text:
        raise machine.MachineError("Write what the person says")
    s = machine.sound()
    work = os.path.join(store.folder(project), "work", f"voice-{part['id']}-{time.strftime('%H%M%S')}")
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, "voice.wav")
    voices = [v for v in s.voice_choices() if v != s.CLONE]
    voice = part.get("voice") if part.get("voice") in voices else default_voice(project, line_id, part, voices) or s.PIPER

    def go():
        s.make_speech(task or s.Task(work), text, part.get("language") or "Hebrew", voice, out,
                      exaggeration=float(part.get("emotion") or 0.5), seed=0, span=(0.0, 0.1))
    try:
        if locked:
            go()
        else:
            from modules.call_queue import queue_lock
            with queue_lock:
                try:
                    from videostudio import runner
                    runner.free_forge_memory()
                except Exception:
                    pass
                go()
        name = store.add_file(project, out, f"words-{part['id']}.wav")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    store.update_part(project, line_id, part["id"], {"file": name, "voiced": voice_key(part), "seconds": machine.seconds_of(store.path_of(project, name))})
    return name


def _make(key):
    project, lid = key
    from modules.call_queue import queue_lock
    s = machine.sound()
    try:
        data = store.load(project)
        line = dict(store.line_of(data, lid))
    except store.StoreError as e:
        _set(key, state="error", error=str(e), note="", progress=0.0)
        return
    work = os.path.join(store.folder(project), "work", f"{lid}-{time.strftime('%H%M%S')}")
    os.makedirs(work, exist_ok=True)
    task = s.Task(work)
    with _lock:
        _current.update(task=task, key=key)
    _set(key, state="running", note="waiting for Forge to be free", progress=0.0, error=None, started=time.time())
    try:
        with queue_lock:
            try:
                from videostudio import runner
                runner.free_forge_memory()
            except Exception:
                pass
            out = os.path.join(work, "take.mp4")
            t0 = time.time()
            files = lambda name: store.path_of(project, name)  # noqa: E731
            if line.get("multi"):
                from . import api
                found = api.shot_of(project, line)
                engine = multi.make(line, files, task, work, out, found, lambda part: voice_for(project, lid, part, task=task))
            else:
                engine = machine.make(line, files, task, work, out)
            take = store.add_take(project, lid, out, engine, time.time() - t0)
        _set(key, state="done", note="", progress=1.0, take=take, engine=engine, ended=time.time())
    except Exception as e:  # noqa: BLE001 - shown on the row
        msg = str(e) if isinstance(e, (machine.MachineError, store.StoreError)) else f"{type(e).__name__}: {e}"
        _set(key, state="error" if not task.cancelled else "idle", error=None if task.cancelled else msg[:400],
             note="", progress=0.0)
    finally:
        with _lock:
            _current.update(task=None, key=None)
        shutil.rmtree(work, ignore_errors=True)
