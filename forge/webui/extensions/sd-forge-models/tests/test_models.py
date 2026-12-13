"""python tests/test_models.py (any Python 3.10+, no Forge): the catalog, the queue and the downloader against a
small Hugging Face of our own (fake_hub.py). Nothing outside a temporary folder is touched."""

import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = os.path.dirname(HERE)
sys.path[:0] = [EXT, HERE]
sys.stdout.reconfigure(encoding="utf8")

import fake_hub  # noqa: E402
from forgemodels import catalog, jobs, runtimes  # noqa: E402

MB = 2 ** 20
catalog.NOTE_SIZE = 1 * MB
real_installer = catalog.installer_dir()


class Box:
    """A temporary Forge Studio: an installer with a small catalog, an empty forge/webui, a hub."""

    def __init__(self, rate=0, flux=6):
        self.dir = tempfile.mkdtemp(prefix="forge-models-")
        self.hub = fake_hub.Hub(rate)
        inst = os.path.join(self.dir, "installer")
        self.webui = os.path.join(self.dir, "forge", "webui")
        os.makedirs(inst)
        os.makedirs(os.path.join(self.webui, "models"))
        shutil.copy(os.path.join(real_installer, "download_models.py"), inst)
        big = self.hub.add("maker/flux", "flux.safetensors", flux * MB, gated=True)
        free = self.hub.add("maker/free", "text.safetensors", 4 * MB)
        small = self.hub.add("maker/free", "tokenizer.json", 500)
        data = {"hf": self.hub.url, "presets": {}, "groups": [
                    {"id": "flux3", "title": "Flux", "name": "Flux", "section": "Pictures"},
                    {"id": "free", "title": "Free", "runtime": "toy", "runtime_mb": 1}],
                "files": [{"group": "flux3", "dest": "models/Stable-diffusion/flux.safetensors", "mb": flux, "gated": True, "url": big},
                          {"group": "flux3", "dest": "models/text_encoder/text.safetensors", "mb": 4, "url": free},
                          {"group": "flux3", "dest": "models/text_encoder/tok/tokenizer.json", "mb": 0, "url": small}],
                "window": {"groups": [{"id": "more", "title": "More"}],
                           "files": [{"group": "more", "dest": "models/text_encoder/text.safetensors", "mb": 4, "url": free}]}}
        with open(os.path.join(inst, "models.json"), "w", encoding="utf8") as f:
            json.dump(data, f)
        os.environ.update(FORGE_MODELS_INSTALLER=inst, FORGE_MODELS_WEBUI=self.webui,
                          HF_HOME=os.path.join(self.dir, "hf"))
        catalog._engine = None
        catalog._cache.clear()
        self.engine = catalog.engine()
        self.engine.HUB = self.hub.url
        self.engine.BIG = 1 * MB
        self.token = fake_hub.GOOD
        self.finished = []
        self.queue = jobs.Queue(lambda: self.token, self.finished.append)

    def wait(self, seconds=60):
        t = time.time()
        while True:
            state = self.queue.state()  # one look: between two of them a group moves from "waiting" to "now"
            if not state["now"] and not state["waiting"]:
                return state
            assert time.time() - t < seconds, state
            time.sleep(0.05)

    def same(self, dest, url):
        with open(os.path.join(self.webui, dest), "rb") as f:
            return f.read() == next(v for k, v in self.hub.files.items() if k.endswith(url))

    def close(self):
        self.hub.server.shutdown()
        shutil.rmtree(self.dir, ignore_errors=True)


def test_a_group_comes_whole():
    for aria in (True, False):
        box = Box()
        real = jobs.aria2c
        if not aria:
            jobs.aria2c = lambda: None
        try:
            assert aria is False or real(), "aria2c is not on this computer"
            before = catalog.view(catalog.group("flux3"))
            assert not before["installed"] and before["left"] == 10 * MB and not before["begun"]
            box.queue.start("flux3")
            end = box.wait()
            assert not end["problems"], end["problems"]
            assert end["done"] == ["flux3"] and box.finished == ["flux3"]
            assert box.same("models/Stable-diffusion/flux.safetensors", "flux.safetensors")
            assert box.same("models/text_encoder/text.safetensors", "text.safetensors")
            assert box.same("models/text_encoder/tok/tokenizer.json", "tokenizer.json")
            after = catalog.view(catalog.group("flux3"))
            assert after["installed"] and after["left"] == 0 and after["checkpoint"] == "flux.safetensors"
            assert catalog.view(catalog.group("more"))["installed"], "a file two groups share counts for both"
            assert not box.hub.leaks, "the token went to the CDN"
            left = [n for _, _, fs in os.walk(box.webui) for n in fs if ".part" in n]
            assert not left, left
        finally:
            jobs.aria2c = real
            box.close()


def test_progress_stop_and_going_on():
    """A file large enough for several connections at once: they write in several places, so after Stop the file is full
    of holes, and only aria2c's own map (the .aria2 file) tells what is there."""
    box = Box(rate=600_000, flux=40)
    try:
        box.queue.start("flux3")
        seen = []
        t = time.time()
        while time.time() - t < 60:
            now = box.queue.state()["now"]
            if now and now["phase"] == "download":
                seen.append(now["done"])
                if now["done"] > 22 * MB:
                    break
            time.sleep(0.1)
        assert seen and seen == sorted(seen) and seen[-1] > 22 * MB, seen[-5:]
        assert now["total"] in (44 * MB + 500, 44 * MB), now
        assert now["speed"] > 1_200_000 and now["left"], ("several connections", now)
        box.queue.stop("flux3")
        end = box.wait(10)
        assert end["problems"]["flux3"]["kind"] == "stopped" and not end["done"]
        uses = dict(box.hub.uses)
        time.sleep(1.5)
        assert uses == box.hub.uses, "aria2c went on after Stop"
        part = os.path.join(box.webui, "models", "Stable-diffusion", "flux.safetensors.part")
        assert os.path.isfile(part + ".aria2"), "without its map aria2c cannot go on"
        there = box.engine.blocks_on_disk(part)
        assert seen[-1] - 16 * MB < there <= seen[-1] + 8 * MB and there < os.path.getsize(part), (there, seen[-1])
        view = catalog.view(catalog.group("flux3"))
        assert view["begun"] and view["left"] == 44 * MB - there, view["left"]
        box.hub.rate = 0
        box.queue.start("flux3")
        lowest = []
        while True:
            s = box.queue.state()
            if not s["now"] and not s["waiting"]:
                break
            if s["now"] and s["now"]["phase"] == "download":
                lowest.append(s["now"]["done"])
            time.sleep(0.02)
        assert not lowest or min(lowest) >= there, (min(lowest), there)
        end = box.wait()
        assert end["done"] == ["flux3"] and not end["problems"], end
        assert box.same("models/Stable-diffusion/flux.safetensors", "flux.safetensors")
    finally:
        box.close()


def test_a_link_that_ends_is_asked_for_again():
    box = Box()
    try:
        box.hub.link_life = 0
        real = box.engine.remote_file
        calls = []

        def again(url, token):
            calls.append(url)
            if len(calls) > 2:  # the size, the first link (refused), and from here on good ones
                box.hub.link_life = 1e9
            return real(url, token)

        box.engine.remote_file = again
        box.queue.start("flux3")
        end = box.wait()
        assert end["done"] == ["flux3"], end
        assert box.same("models/Stable-diffusion/flux.safetensors", "flux.safetensors")
    finally:
        box.close()


def test_what_is_missing_is_said():
    box = Box()
    try:
        for token, code, kind in ((None, 2, "token"), ("hf_wrong", 2, "token"), (fake_hub.NO_LICENSE, 3, "license")):
            box.token = token
            assert box.engine.token_state(token, catalog.gated_url("flux3"))[0] == code
            box.queue.start("flux3")
            end = box.wait()
            assert end["problems"]["flux3"]["kind"] == kind, (token, end)
        assert box.engine.token_state("שלום\n", None)[0] == 2
        assert box.engine.token_state(fake_hub.GOOD, catalog.gated_url("flux3")) == (0, "tester")
        box.hub.server.shutdown()
        box.hub.server.server_close()
        assert box.engine.token_state(fake_hub.GOOD, None)[0] == 4
        box.queue.start("more")
        assert box.wait()["problems"]["more"]["kind"] == "network", box.queue.state()
    finally:
        box.close()


def test_a_damaged_file_is_not_kept():
    box = Box()
    try:
        path = next(k for k in box.hub.files if k.endswith("text.safetensors"))
        real = box.engine.remote_file
        box.engine.remote_file = lambda url, token: {**real(url, token), "sha256": "0" * 64}
        box.queue.start("more")
        end = box.wait()
        assert "damaged" in end["problems"]["more"]["text"], (path, end)
        assert not catalog.view(catalog.group("more"))["installed"]
        assert not [n for _, _, fs in os.walk(box.webui) for n in fs]
    finally:
        box.close()


def test_the_token_file():
    box = Box()
    try:
        assert box.engine.token_files()[0] == os.path.join(box.dir, "hf", "token")
        path = box.engine.save_token("hf_abc")
        with open(path, "rb") as f:
            assert f.read() == b"hf_abc"
        assert box.engine.saved_token() == "hf_abc"
    finally:
        box.close()


def test_a_runtime_is_set_up_after_the_files():
    box = Box()
    real = runtimes.ready, runtimes.steps, jobs.LOG
    try:
        flag = os.path.join(box.dir, "runtime-ready")
        runtimes.ready = lambda name: os.path.exists(flag)
        jobs.LOG = os.path.join(box.dir, "log", "setup.log")
        make = [sys.executable, "-c", f"open({flag!r}, 'w').close(); print('made')"]
        runtimes.steps = lambda name: [("Setting up", make)]
        assert not catalog.view(catalog.group("free"))["installed"]
        box.queue.start("free")
        assert box.wait()["done"] == ["free"]
        assert catalog.view(catalog.group("free"))["installed"]

        os.remove(flag)
        runtimes.steps = lambda name: [("Setting up", [sys.executable, "-c", "print('no room'); raise SystemExit(3)"])]
        box.queue.start("free")
        problem = box.wait()["problems"]["free"]
        assert problem["kind"] == "other" and "no room" in problem["text"], problem

        runtimes.steps = lambda name: [("Setting up", [sys.executable, "-c", "import time; time.sleep(60)"])]
        box.queue.start("free")
        time.sleep(1.5)
        assert box.queue.state()["now"]["phase"] == "setup"
        t = time.time()
        box.queue.stop("free")
        box.wait(10)
        assert time.time() - t < 8
    finally:
        runtimes.ready, runtimes.steps, jobs.LOG = real
        box.close()


def test_an_engine_is_counted_once():
    """Ideogram runs on FIBO's engine: with that one here, the window asked for its 4 GB again (and for that much room)."""
    real = runtimes.ready, catalog.load
    base, top = {"id": "a", "runtime": "fibo", "runtime_mb": 4200}, {"id": "b", "runtime": "ideogram", "runtime_mb": 4300}
    try:
        catalog.load = lambda: {"groups": [base, top], "files": []}
        for here, sizes in (((), (4200, 4300)), (("fibo",), (0, 100)), (("fibo", "ideogram"), (0, 0))):
            runtimes.ready = lambda name, here=here: name in here
            assert (catalog.runtime_bytes(base), catalog.runtime_bytes(top)) == tuple(s * catalog.MB for s in sizes), here
    finally:
        runtimes.ready, catalog.load = real


def test_a_download_that_ends_while_the_window_asks():
    """The state the page gets may be a moment old, but never "nothing runs" beside a list from before the end: the page
    stops asking then (a real download on 2026-12-13 stayed "Partly here" after everything had come)."""
    import importlib.util
    import types
    fake = types.ModuleType("modules")
    fake.script_callbacks = types.SimpleNamespace(on_app_started=lambda f: None)
    before = sys.modules.get("modules")
    sys.modules["modules"] = fake
    box = Box()
    view = catalog.view
    try:
        spec = importlib.util.spec_from_file_location("forge_models_route", os.path.join(EXT, "scripts", "forge_models.py"))
        route = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(route)
        route.token = lambda: None
        route.QUEUE.now = {"group": "flux3", "phase": "check"}

        def slow_view(group):
            answer = view(group)
            route.QUEUE.now = None          # the last file went into its place right here
            return answer
        catalog.view = slow_view
        assert route.state()["now"], "the window would stop asking with an old list"
    finally:
        catalog.view = view
        box.close()
        if before is None:
            del sys.modules["modules"]
        else:
            sys.modules["modules"] = before


def test_the_real_catalog():
    for key in ("FORGE_MODELS_INSTALLER", "FORGE_MODELS_WEBUI", "HF_HOME"):
        os.environ.pop(key, None)
    catalog._engine = None
    catalog._cache.clear()
    data = catalog.load()
    ids = [g["id"] for g in data["groups"]]
    assert len(ids) == len(set(ids)) and {"flux3", "ideogram", "fibo", "video"} <= set(ids)
    for g in data["groups"]:
        assert g.get("name") and g.get("section") in ("Pictures", "Video", "Control", "Helpers"), g["id"]
        assert catalog.files(g["id"]), g["id"]
    for f in data["files"]:
        assert f["dest"].startswith(("models/", "extensions/")) and ".." not in f["dest"], f["dest"]
    assert catalog.license_page("flux3") == "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy"
    assert catalog.license_page("ideogram").endswith("/ideogram-ai/Ideogram-4.6-dev-Comfy")
    assert catalog.license_page("video") is None


if __name__ == "__main__":
    only = sys.argv[1:]
    for name, test in list(globals().items()):
        if name.startswith("test_") and (not only or name in only):
            test()
            print("ok ", name, flush=True)
