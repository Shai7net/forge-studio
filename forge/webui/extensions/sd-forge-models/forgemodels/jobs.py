"""The download queue: one group at a time in a background thread, whatever the rest of Forge is doing."""

import collections
import os
import shutil
import threading
import time

from . import WEBUI_DIR, catalog, runtimes
from .childguard import bind

LOG = os.path.join(WEBUI_DIR, "extensions", "sd-forge-models", "data", "setup.log")


class Speed:
    """Bytes a second over the last seconds (a short memory: the line's speed now, not since the start)."""

    def __init__(self, span=12):
        self.span = span
        self.points = collections.deque()

    def add(self, done, now=None):
        now = time.time() if now is None else now
        if self.points and done < self.points[-1][1]:
            self.points.clear()
        self.points.append((now, done))
        while len(self.points) > 2 and now - self.points[0][0] > self.span:
            self.points.popleft()

    def value(self):
        if len(self.points) < 2:
            return 0.0
        (t0, a), (t1, b) = self.points[0], self.points[-1]
        return (b - a) / (t1 - t0) if t1 - t0 > 0.5 else 0.0


class Queue:
    def __init__(self, token, finished=lambda group_id: None):
        self.token = token          # () -> the Hugging Face token to use now, or None
        self.finished = finished    # called with a group that is complete (Forge reads its lists again)
        self.lock = threading.Lock()
        self.waiting = []
        self.now = None             # the running group's state, as the window shows it
        self.problems = {}          # group -> {"kind", "text"} of its last try
        self.done = []              # groups completed since Forge started
        self.cancel = threading.Event()
        self.thread = None

    # ------------------------------------------------------------------ asked by the window

    def state(self):
        with self.lock:
            return {"now": dict(self.now) if self.now else None, "waiting": list(self.waiting),
                    "problems": {k: dict(v) for k, v in self.problems.items()}, "done": list(self.done)}

    def start(self, group_id):
        with self.lock:
            if group_id in self.waiting or (self.now and self.now["group"] == group_id):
                return
            self.problems.pop(group_id, None)
            self.waiting.append(group_id)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, name="forge-models", daemon=True)
                self.thread.start()

    def stop(self, group_id):
        with self.lock:
            if group_id in self.waiting:
                self.waiting.remove(group_id)
            elif self.now and self.now["group"] == group_id:
                self.cancel.set()
                self.now["phase"] = "stopping"

    # ------------------------------------------------------------------ the thread

    def _work(self):
        while True:
            with self.lock:
                if not self.waiting:
                    self.now = None
                    self.thread = None
                    return
                group_id = self.waiting.pop(0)
                self.cancel.clear()
                self.now = {"group": group_id, "phase": "start", "file": "", "done": 0, "total": 0, "speed": 0,
                            "left": None, "index": 0, "count": 0}
            problem = None
            try:
                self._group(group_id)
            except Exception as e:  # noqa: BLE001 - shown in the window, and the queue goes on
                problem = self._problem(group_id, e)
            with self.lock:
                if problem:
                    self.problems[group_id] = problem
                elif group_id not in self.done:
                    self.done.append(group_id)
            if not problem:
                try:
                    self.finished(group_id)
                except Exception as e:  # noqa: BLE001
                    print(f"[Models] reading the lists again after {group_id}: {type(e).__name__}: {e}")

    def _problem(self, group_id, error):
        engine = catalog.engine()
        if isinstance(error, engine.Stopped):
            return None if not catalog.missing(group_id) else {"kind": "stopped", "text": ""}
        print(f"[Models] {group_id}: {type(error).__name__}: {error}")
        if isinstance(error, engine.NotAllowed):
            return {"kind": "token" if error.code == 401 else "license", "text": ""}
        if isinstance(error, OSError) and getattr(error, "errno", None) == 28:
            return {"kind": "space", "text": ""}
        if isinstance(error, (engine.urllib.error.URLError, ConnectionError, TimeoutError)) \
                and not isinstance(error, engine.urllib.error.HTTPError):
            return {"kind": "network", "text": str(getattr(error, "reason", error))}
        return {"kind": "other", "text": str(error) or type(error).__name__}

    def _set(self, **values):
        with self.lock:
            if self.now and self.now["phase"] != "stopping":
                self.now.update(values)

    def _group(self, group_id):
        engine = catalog.engine()
        entries = catalog.missing(group_id) if not runtimes.model_ready(group_id) else []
        data = catalog.load()
        sizes = {f["dest"]: f.get("mb", 0) * catalog.MB for f in entries}
        aria = aria2c()
        finished_bytes = 0
        for index, entry in enumerate(entries, 1):
            speed, begun = Speed(), catalog.started(entry)
            self._set(phase="start", file=os.path.basename(entry["dest"]), index=index, count=len(entries),
                      total=sum(sizes.values()), done=finished_bytes + begun, speed=0, left=None)

            def report(phase, count, entry=entry, speed=speed, base=finished_bytes):
                if phase == "size":
                    sizes[entry["dest"]] = count
                    return
                total = sum(sizes.values())
                if phase == "check":
                    self._set(phase="check", total=total, done=base + sizes[entry["dest"]], speed=0, left=None,
                              checked=count / max(1, sizes[entry["dest"]]))
                    return
                speed.add(count)
                rate = speed.value()
                done = base + count
                self._set(phase="download", total=total, done=done, speed=rate,
                          left=(total - done) / rate if rate > 1000 else None)

            engine.fetch(data, entry, self.token(), aria, report=report, stop=self.cancel.is_set, started=bind)
            finished_bytes += sizes[entry["dest"]]
        runtime = catalog.group(group_id).get("runtime")
        if runtime and not runtimes.ready(runtime):
            for words, command in runtimes.steps(runtime):
                self._set(phase="setup", file=words, speed=0, left=None)
                runtimes.run(command, LOG, self.cancel.is_set, engine.Stopped("stopped"))
            if not runtimes.ready(runtime):
                raise RuntimeError(f"The engine's setup ended, but the engine does not answer (see {LOG}).")


def aria2c():
    """aria2c, if it is here (the installer keeps its own in <root>/system/aria2); None: Python downloads by itself."""
    from . import ROOT_DIR
    name = "aria2c.exe" if os.name == "nt" else "aria2c"
    for path in (os.path.join(ROOT_DIR, "system", "aria2", name), shutil.which("aria2c")):
        if path and os.path.isfile(path):
            return path
    return None
