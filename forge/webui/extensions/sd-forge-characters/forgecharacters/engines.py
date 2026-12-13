"""Who draws the sheets: FLUX 3 Klein or Ideogram 4.6, chosen in the tab, whatever checkpoint is selected at the top
of the page (as Video Studio draws its first frames). Klein runs on its own engine, or on the loaded one when FLUX 3
is the checkpoint; Ideogram in its own worker process. Also the job the tab shows while it works (the frog's share
done, the stage and the time left) and the upscaler of the HD views (RTX Video Super Resolution, else R-ESRGAN)."""

import contextlib
import json
import threading
import time
import types

KLEIN = "FLUX 3 Klein"
IDEOGRAM = "Ideogram 4.6"
MODELS = (KLEIN, IDEOGRAM)
KLEIN_STEPS = 16


class Stopped(RuntimeError):
    pass


# ---------------------------------------------------------------------- the job

class Job:
    """The work of one press of a button, in stages with the seconds each usually takes here (measured on this
    PC, an RTX card with 8 GB): the share done follows the stages, the time left the pace of this run."""

    def __init__(self, plan):
        self.plan = [(key, float(seconds)) for key, seconds in plan if seconds > 0]
        self.total = sum(s for _, s in self.plan) or 1.0
        self.index = -1
        self.fraction = 0.0
        self.label = "Starting…"
        self.started = time.time()
        self.cancel = threading.Event()
        self.watch = None  # called by the tab's loop (Ideogram's progress is read from Forge's state)

    def stage(self, key, label):
        keys = [k for k, _ in self.plan]
        if key in keys:
            self.index = keys.index(key)
        self.fraction = 0.0
        self.label = label

    def part(self, fraction, label=None):
        self.fraction = max(self.fraction, min(1.0, float(fraction)))
        if label:
            self.label = label

    def done_seconds(self):
        before = sum(s for _, s in self.plan[:max(0, self.index)])
        here = self.plan[self.index][1] * self.fraction if 0 <= self.index < len(self.plan) else 0.0
        return before + here

    def share(self):
        return max(0.0, min(0.99, self.done_seconds() / self.total))

    def left(self):
        """Seconds left, at this run's pace (None until there is enough to go by)."""
        done = self.done_seconds()
        elapsed = time.time() - self.started
        if done < 0.04 * self.total or elapsed < 5:
            return None
        return max(0.0, (self.total - done) * elapsed / done)

    def stopped(self):
        return self.cancel.is_set()

    def check(self):
        if self.cancel.is_set():
            raise Stopped("Stopped")


def clock(seconds):
    if seconds is None:
        return ""
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds >= 60 else f"{seconds} s"


# ---------------------------------------------------------------------- what is installed

def klein_info(glue):
    """An installed, complete FLUX 3 Klein checkpoint (Video Studio's way: it does not change the selected one)."""
    candidates = sorted(glue.sd_models.checkpoints_list.values(),
                        key=lambda info: ("klein" not in info.filename.lower(), info.filename.lower()))
    for info in candidates:
        if glue.is_flux3_info(info):
            try:
                glue.components(info)
                return info
            except (OSError, ValueError):
                continue
    return None


def klein_glue():
    try:
        from flux3 import glue
        from modules import shared
        return glue if glue.active(shared.sd_model) or klein_info(glue) else None
    except Exception:
        return None


def ideogram_ready():
    try:
        from forge_ideogram46 import models
        state = models.status()
        return bool(state["runtime_installed"] and state["model_ready"])
    except Exception:
        return False


def available():
    """The models that can draw here, in the tab's order."""
    return [m for m, ok in ((KLEIN, klein_glue() is not None), (IDEOGRAM, ideogram_ready())) if ok]


def free_forge_memory():
    """Forge's loaded models off the card, so the drawing engine has it (Video Studio's runner does the same)."""
    import importlib
    import sys
    for name in ("backend.memory_management", "ldm_patched.modules.model_management"):
        if name not in sys.modules:
            continue
        try:
            manager = importlib.import_module(name)
            manager.unload_all_models()
            manager.soft_empty_cache()
        except Exception:
            pass
    engine = getattr(sys.modules.get("flux3.glue"), "ENGINE", None)
    if engine is not None:
        with engine.lock:
            engine.offload_all()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


# ---------------------------------------------------------------------- FLUX 3 Klein

@contextlib.contextmanager
def klein():
    """(glue, engine): the loaded FLUX 3 engine when FLUX 3 is the checkpoint, else Klein's own, loaded for this
    job and let go after it (the selected checkpoint and its options stay)."""
    import torch
    from modules import devices, shared
    glue = klein_glue()
    if glue is None:
        raise RuntimeError("FLUX 3 Klein is not installed here.")
    if glue.active(shared.sd_model) and glue.ENGINE is not None:
        yield glue, glue.ENGINE
        return
    info = klein_info(glue)
    if info is None:
        raise RuntimeError("The installed FLUX 3 Klein model is incomplete.")
    free_forge_memory()
    engine = glue.feng.Flux3Engine(glue.components(info))
    try:
        engine.load(devices.device)
        yield glue, engine
    finally:
        engine.unload()
        torch.cuda.empty_cache()


def klein_draw(glue, engine, prompt, refs, width, height, seed, job, steps=KLEIN_STEPS, init=None, denoise=1.0,
               on_step=None):
    """One picture: `refs` (PIL) are Klein's reference pictures (the pose sheet first), `init` + `denoise` a
    picture to start from (the detail pass of an HD view)."""
    import torch
    width, height = int(width) // 16 * 16, int(height) // 16 * 16

    def step(i, total, latent):
        if on_step:
            on_step((i + 1) / max(1, total))

    with engine.lock, torch.inference_mode(), torch.autocast("cuda", enabled=False):
        embedding = engine.encode(glue.clean_prompt(prompt))
        latents = glue.encode_references(engine, refs) if refs else None
        start = engine.encode_image(glue._from_pil(init, width, height)) if init is not None else None
        noise = torch.randn((1, 128, height // 16, width // 16), generator=torch.Generator("cpu").manual_seed(int(seed)))
        latent = engine.sample(noise, embedding, int(steps), denoise=denoise if start is not None else 1.0,
                               init=start, refs=latents, callback=step, should_stop=job.stopped)
        job.check()
        return glue._to_pil(engine.decode(latent)[0])


# ---------------------------------------------------------------------- Ideogram 4.6

def ideogram_draw(caption, refs, width, height, seed, count, job, edit=False, items=None, what="sheet"):
    """`count` sheets in one worker job (the model is loaded once): a list of PIL pictures. `caption`: Ideogram's
    JSON caption (a dict); `refs`: up to five reference pictures (image 1 ...). `items` [(caption, width, height)]:
    pictures with captions and sizes of their own instead (the drawn views), still in one job."""
    from PIL import Image
    from forge_ideogram46 import service
    from forge_ideogram46.contracts import Generation
    from forge_ideogram46.runner import runner
    from modules import shared
    if items:
        caption, width, height = items[0]
        count = len(items)
    request = Generation(
        mode="edit" if edit else "generate", prompt=json.dumps(caption, ensure_ascii=False, separators=(",", ":")),
        source_prompt=f"Characters: a character {what}", width=int(width) // 16 * 16, height=int(height) // 16 * 16,
        seed=int(seed), count=int(count),
        # never put the pose sheet's black back where Ideogram "kept" it
        snapback=False)

    def watch():
        if job.stopped():
            runner.cancel()
        stage = (shared.state.textinfo or "").replace("Ideogram 4.6: ", "")
        steps = max(1, int(shared.state.sampling_steps or 12))
        if stage.startswith("sampling") or shared.state.sampling_step:
            done = (int(shared.state.job_no or 0) + int(shared.state.sampling_step or 0) / steps) / max(1, count)
            job.part(0.25 + 0.75 * done, f"Ideogram 4.6 draws {what} {min(count, int(shared.state.job_no or 0) + 1)} "
                                         f"of {count}")
        else:
            # loading the model (about 45 s here): the share grows with the time
            job.part(min(0.24, (time.time() - begin) / 45 * 0.24), "Ideogram 4.6 is loading its model…")

    free_forge_memory()  # Ideogram runs in its own process: the card is all its own
    shared.state.textinfo, shared.state.job_no, shared.state.sampling_step = "", 0, 0  # not an earlier job's
    begin = time.time()
    job.watch = watch
    try:
        response = service.generate(request, list(refs)[:5], None, [], manage_forge_job=False,
                                    p=types.SimpleNamespace(do_not_save_samples=True),
                                    **({"items": [{"prompt": json.dumps(c, ensure_ascii=False, separators=(",", ":")),
                                                   "width": int(w) // 16 * 16, "height": int(h) // 16 * 16}
                                                  for c, w, h in items]} if items else {}))
    except Exception:
        job.check()
        raise
    finally:
        job.watch = None
    job.check()
    out = []
    for item in response.get("images", []):
        with Image.open(item["path"]) as im:
            out.append(im.convert("RGB"))
    return out


# ---------------------------------------------------------------------- upscaling

# The HD views' upscaler, the first one there is. Compared on a FLUX 3 Klein sheet (2026-12-11), heads of about 170
# pixels enlarged to 1536: NVIDIA's RTX Video Super Resolution kept the face as drawn (the result shrunk back matched
# the view at 41-43 dB) in about 3 s a view; DAT x2 was as faithful but took 46 s; R-ESRGAN 4x+ painted faces in wax
# with ringed eyes (32-39 dB), worst when Forge ran it twice to pass 4x. Without an RTX card (no nvidia-vfx) Forge
# does not list RTX VSR, and R-ESRGAN 4x+ follows.
UPSCALERS = ("RTX Video Super Resolution", "R-ESRGAN 4x+", "R-ESRGAN 4x+ Anime6B", "ESRGAN_4x", "R-ESRGAN General 4xV3")
ONE_PASS = 4  # the most one pass of a model enlarges; Lanczos does the rest


def upscale(image, scale):
    """`image` `scale` times larger by the first upscaler of UPSCALERS that Forge has and that works, in one pass of
    its model (a second pass of a GAN model paints wax), Lanczos for the rest and when none works."""
    from PIL import Image
    image = image.convert("RGB")
    size = (round(image.width * scale), round(image.height * scale))
    try:
        from modules import shared
        upscalers = {u.name: u for u in shared.sd_upscalers}
    except Exception:
        upscalers = {}
    for name in UPSCALERS:
        u = upscalers.get(name)
        if u is None:
            continue
        try:
            out = u.scaler.upscale(image, min(scale, ONE_PASS), u.data_path)
        except Exception as error:
            print(f"[Characters] {name} could not enlarge a view ({error}); trying the next upscaler")
            continue
        return out if out.size == size else out.resize(size, Image.LANCZOS)
    return image.resize(size, Image.LANCZOS)
