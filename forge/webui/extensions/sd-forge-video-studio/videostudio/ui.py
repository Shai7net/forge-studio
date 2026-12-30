"""The Video Studio tab: Text to Video, Image to Video (one picture, a first and a last frame, or several pictures in a
row for a longer video) and Replace a character, one Generate for all of them."""

import glob
import hashlib
import html
import json
import math
import os
import random
import re
import shutil
import subprocess
import time
import threading
import functools

import gradio as gr
from PIL import Image

from . import (CACHE_DIR, JOBS_DIR, OUTPUT_DIR, WEBUI_DIR, comp, faceswap, h3, ltx, models, places, prompting, replace,
               runner, sheets, sound)

_FRAME_ACTIVE = False
_FRAME_STOP = threading.Event()


class FrameCancelled(RuntimeError):
    pass


def frame_task(function):
    @functools.wraps(function)
    def draw(*args, **kwargs):
        from modules import shared
        global _FRAME_ACTIVE
        _FRAME_STOP.clear()
        shared.state.begin(job='Video Studio first frame')
        _FRAME_ACTIVE = True
        try:
            result = function(*args, **kwargs)
            if _FRAME_STOP.is_set() or shared.state.interrupted:
                raise FrameCancelled()
            return result
        except Exception:
            if _FRAME_STOP.is_set():
                raise FrameCancelled() from None
            raise
        finally:
            _FRAME_ACTIVE = False
            shared.state.end()
    return draw

MODES = {"t2v": "Text to Video", "i2v": "Image to Video", "ingredients": "Ingredients to Video",
         "replace": "Replace a character", "environment": "Replace the environment",
         "object": "Replace or add an object",
         "ltx_audio": "Image + Audio to Video"}
MAX_INGREDIENTS = 4  # Phantom was trained on up to four
# Measured on his character sheet (2026-11-09): Phantom kept the clothes but drew a different, real person; FLUX 3
# Klein drawing the first frame from the sheet kept face, clothes and the 3D style, and Wan's Image to Video keeps
# what the first frame shows.
ING_FRAME = "First frame by FLUX 3 Klein from the pictures, then Wan 2.2 (keeps faces and style)"
ING_LTX_FRAME = 'First frame by FLUX 3 Klein from the pictures, then LTX 2.3 (keeps faces and style)'
ING_H3_FRAME = 'First frame by FLUX 3 Klein from the pictures, then MiniMax-H3 (keeps faces and style)'
ING_PHANTOM = "Phantom: the pictures go into the video (keeps clothes and things; faces and drawn styles drift)"
ING_AUTO = 'Automatic: use the best available reference workflow'
# FLUX 3 Klein (flow map) at 8 steps drew the two-character first frame as well as at 16, in 42 s instead of 83
# (1376x768 with two references, 2026-11-11)
FIRST_FRAME_STEPS = 8
# Text to Video: who draws the opening picture that the video model animates (Advanced; FLUX 3 by default)
FRAME_FLUX = "FLUX 3 Klein (best; used even when another image checkpoint is selected)"
FRAME_SELECTED = "The image checkpoint selected at the top of the page"
FRAME_NONE = "No picture: LTX/MiniMax-H3 makes the video from the words alone (Wan still needs a picture: FLUX 3)"
FRAME_CHOICES = (FRAME_FLUX, FRAME_SELECTED, FRAME_NONE)
ING_METHODS = (ING_AUTO, ING_FRAME, ING_PHANTOM)


def ingredient_methods(is_ltx, is_h3=False):
    if is_h3:
        return [ING_AUTO, ING_H3_FRAME, ING_PHANTOM]
    return [ING_AUTO, ING_LTX_FRAME, ING_PHANTOM] if is_ltx else list(ING_METHODS)


def ingredient_route(method, is_ltx, flux_available):
    if method == ING_PHANTOM:
        return 'phantom'
    if method in (ING_FRAME, ING_LTX_FRAME, ING_H3_FRAME):
        return 'flux'
    if flux_available:
        return 'flux'
    return 'phantom'
# Image to Video takes up to this many pictures: one is a start, two a first and a last frame, more make one part per
# pair, all made in one run and joined.
MAX_PICTURES = 6
REPLACE_QUALITY = {"480p - fast (about 6 min per 5 s)": 480 * 832, "576p - sharper (about 10 min per 5 s)": 576 * 1024}
MORE_CHARACTERS = 3  # pictures for other people of the video in Replace, besides the main one
WHO = ["Only the chosen person (with the chosen person of the picture)",
       "Everyone in the picture, in the same order from the left",
       "Everyone in the picture, in reverse order"]
MASK_SHAPES = {"Box: the character may differ in shape (official)": "box",
               "Outline: keeps more of the background": "outline"}
QUALITY = {
    "480p - fast (about 5 min for 5 s)": 480 * 832,
    "576p - balanced (about 8 min for 5 s)": 576 * 1024,
    "720p - best (about 16 min for 5 s)": 720 * 1280,
}
DEFAULT_QUALITY = next(iter(QUALITY))
ASPECTS = {"9:16 portrait": (9, 16), "16:9 landscape": (16, 9), "1:1 square": (1, 1), "4:5 portrait": (4, 5), "3:4 portrait": (3, 4)}
UPSCALE_OFF = "Off"
NO_LORA = "None"
STAGES = {
    "idle": "Ready", "start": "Starting", "text": "Reading the prompt", "condition": "Preparing the frames", "loading": "Loading the model",
    "sampling": "Making the video", "decode": "Turning it into frames", "interpolate": "Smoothing motion (FILM)",
    "upscale": "Enlarging", "writing": "Saving the video", "done": "Done", "error": "Error", "cancelled": "Stopped",
    "picture": "Drawing the first frame",
    "voice": "Making the voice", "effects": "Making the sound effects", "lips": "Moving the lips",
    "mixing": "Mixing the sound", "prepare": "Reading the video (pose, face, the person's outline)",
    "compose": "Putting the people back",
    "sharpen": "Drawing the new place again, sharp (SeedVR2)",
}
# Share of the whole job each stage takes (for one progress bar over all of them), measured at 480p.
WEIGHTS = [("start", 0.0), ("prepare", 0.0), ("text", 0.02), ("condition", 0.05), ("loading", 0.05), ("sampling", 0.75),
           ("decode", 0.07), ("sharpen", 0.08), ("compose", 0.02), ("interpolate", 0.03), ("upscale", 0.02),
           ("writing", 0.01)]


def fit_size(width, height, area, multiple=16):
    ratio = width / height
    h = (area / ratio) ** 0.5
    w = h * ratio
    return max(multiple, int(round(w / multiple)) * multiple), max(multiple, int(round(h / multiple)) * multiple)


def frames_for(seconds):
    return 1 + 4 * max(1, round(seconds * 16 / 4))


def overall(stage, progress):
    total, done = sum(w for _, w in WEIGHTS), 0.0
    for name, w in WEIGHTS:
        if name == stage:
            return min(1.0, (done + w * (progress or 0)) / total)
        done += w
    return 1.0 if stage == "done" else 0.0


def status_html(stage, progress=None, note="", elapsed=None, eta=None, error=None, absolute=False):
    if stage in ("error", "cancelled"):
        pct = 0
    elif absolute:
        pct = int(round(100 * min(1.0, max(0.0, progress or 0.0))))
    else:
        pct = int(round(100 * overall(stage, progress)))
    label = STAGES.get(stage, stage)
    extra = []
    if note:
        extra.append(html.escape(note))
    if elapsed is not None:
        extra.append(f"{int(elapsed // 60)}:{int(elapsed % 60):02d}")
    if eta:
        extra.append(f"~{int(eta // 60)}:{int(eta % 60):02d} left")
    color = "#d33" if stage == "error" else "#e0a000" if stage == "cancelled" else "#4caf50" if stage == "done" else "#3b82f6"
    body = f"<b>{html.escape(label)}</b>"
    if extra:
        body += " &middot; " + " &middot; ".join(extra)
    if error:
        body += f"<pre class='vs-error'>{html.escape(error)}</pre>"
    bar = f"<div class='vs-bar'><div style='width:{pct}%;background:{color}'></div></div>" if stage not in ("error",) else ""
    # data-stage: video-studio.js shows Stop instead of Generate, and the picture made so far, while it works
    left = f"{int(eta // 60)}:{int(eta % 60):02d}" if eta else ""
    return (f"<div class='vs-status' data-stage='{html.escape(stage)}' data-pct='{pct}' data-left='{left}' "
            f"data-label='{html.escape(label)}'>{bar}<div class='vs-status-text'>{body}</div></div>")


# The labels and notes below are the first look of Image to Video; afterwards videoStudioPictureLayout in
# javascript/video-studio.js shows them for the number of pictures (same texts, keep the two in step).
def picture_label(k, n):
    if n == 1:
        return "Start picture"
    if n == 2 and k < 2:
        return ("First frame", "Last frame")[k]
    return f"Picture {k + 1}"


def pictures_note(n):
    if n == 1:
        return "One picture: the video starts from it. ➕ Last frame makes it end on a picture of yours too."
    if n == 2:
        return ("The video goes from the first picture to the last. More pictures make a longer video: one part for "
                "each pair, joined into one.")
    return (f"{n} pictures: {n - 1} parts, one for each pair, joined into one video. The length below is per part; "
            "each part can have its own description.")


def _take_over_send_to_video(first_picture):
    """The 🎬 button under the txt2img and img2img results sent the picture to the old SVD tab. It now puts it into
    Image to Video here (switch_to_video_studio in javascript/video-studio.js opens the tab)."""
    try:
        from modules import infotext_utils as copypaste
    except ImportError:
        from modules import generation_parameters_copypaste as copypaste
    copypaste.add_paste_fields("video_studio", init_img=first_picture, fields=[])
    for binding in copypaste.registered_param_bindings:
        if binding.tabname == "svd":
            binding.tabname = "video_studio"


def models_markdown():
    lines = []
    for name in models.PRESETS:
        miss = models.missing(name)
        if not miss:
            lines.append(f"- **{name}**: ready")
        else:
            lines.append(f"- **{name}**: missing {len(miss)} file(s), {models.missing_bytes(name) / 1e9:.1f} GB to download")
    film = "ready" if models.film_model() else "missing (Deforum's film_net_fp16.pt)"
    lines.append(f"- FILM in-between frames: {film}")
    have = sound.status()
    for key, label in (("voices", "Voices (Chatterbox, 23 languages, copies a voice)"), ("piper", "Fast Hebrew voice (Piper)"),
                       ("effects", "Sound effects (MMAudio)"), ("lips", "Lip sync (MuseTalk)")):
        lines.append(f"- {label}: {'ready' if have[key] else 'not installed'}")
    py = runner.engine_python()
    lines.append('- LTX engine: ' + ('ready' if ltx.runtime_ready() else 'not set up (choose an LTX model and press Download and set up this model)'))
    lines.append('- MiniMax-H3 engine: ' + ('ready' if h3.runtime_ready() else 'not set up (choose MiniMax-H3 and press Download and set up this model)'))
    lines.append(f"- Engine: `{'Video Studio engine (PyTorch 2.9, SageAttention)' if 'video-studio' in py else 'Forge Python (slower: no SageAttention)'}`")
    st = models.DOWNLOADS.status()
    if st["active"]:
        lines.append(f"- Downloading {st['text']}: {st['done'] / 1e9:.1f} / {st['total'] / 1e9:.1f} GB")
    if st["error"]:
        lines.append(f"- Download problem: {st['error']}")
    if runner.SETUP['running'] or runner.SETUP['text']:
        lines.append('- ' + runner.SETUP['text'])
    if runner.SETUP['error']:
        lines.append('- Setup problem: ' + runner.SETUP['error'].replace('\n', ' '))
    if st["active"] or runner.SETUP['running']:
        lines.append('- (press Refresh to follow it; you can keep working meanwhile)')
    return "\n".join(lines)


def replace_models_markdown():
    gone = models.replace_missing()
    if not gone:
        return "Models: all here (Wan 2.2 Animate 14B Q3, lightx2v, relight, SAM 2.1, DWPose, CLIP-H)."
    size = sum(models.FILES[k]["size"] for k in gone) / 1e9
    return f"Models: {len(gone)} files missing ({size:.1f} GB): " + ", ".join(
        os.path.basename(models.file_path(k)) for k in gone)


def character_views(value):
    """{"front"|"side"|"back": path} from the JSON Characters sends (sheets.character_views)."""
    return sheets.character_views(value, WEBUI_DIR)


def character_views_html(value):
    """The views shown under the picture in Replace a character (empty: nothing sent)."""
    views = character_views(value)
    if not views:
        return ""
    try:
        name = json.loads(value).get("name") or ""
    except ValueError:
        name = ""
    labels = {"front": "Front", "side": "Side", "back": "Back"}
    tiles = "".join(f'<figure class="vs-rep-view"><img src="file={html.escape(p)}" alt=""><figcaption>{labels[k]}'
                    f'</figcaption></figure>' for k, p in views.items())
    title = (f"<b>{html.escape(name)}</b> · " if name else "") + "<span>The character's views</span>"
    return (f'<div class="vs-rep-views"><div class="vs-rep-views-title">{title}</div>'
            f'<div class="vs-rep-views-row">{tiles}</div></div>')


def _copy_input(path, job_dir, name):
    if not path:
        return None
    os.makedirs(job_dir, exist_ok=True)
    dest = os.path.join(job_dir, name + os.path.splitext(path)[1].lower())
    shutil.copyfile(path, dest)
    return dest


@frame_task
def draw_first_frame(prompt, negative, aspect, steps, cfg, sampler, seed, folder):
    """Text to Video's first frame, drawn by Forge with the checkpoint selected at the top of the page."""
    from modules import processing, shared
    aw, ah = ASPECTS.get(aspect, (9, 16))
    is_xl = bool(getattr(shared.sd_model, "is_sdxl", False))
    w, h = fit_size(aw, ah, 1024 * 1024 if is_xl else 640 * 640, 64)
    p = processing.StableDiffusionProcessingTxt2Img(
        sd_model=shared.sd_model, prompt=prompt, negative_prompt=negative or "", width=w, height=h,
        steps=int(steps), cfg_scale=float(cfg), sampler_name=sampler, seed=int(seed),
        do_not_save_samples=True, do_not_save_grid=True)
    try:
        res = processing.process_images(p)
    finally:
        p.close()
    image = res.images[0]
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "first_frame_drawn.png")
    image.save(path)
    return path


def installed_flux3_checkpoint(glue):
    """A complete installed Klein checkpoint, without changing Forge's selected model."""
    candidates = sorted(glue.sd_models.checkpoints_list.values(),
                        key=lambda info: ('klein' not in info.filename.lower(), info.filename.lower()))
    for info in candidates:
        if glue.is_flux3_info(info):
            try:
                glue.components(info)
                return info
            except (OSError, ValueError):
                continue
    return None


def flux3_glue():
    """Active or complete installed FLUX 3 support; no checkpoint-selection prerequisite."""
    try:
        from flux3 import glue
        from modules import shared
        return glue if glue.active(shared.sd_model) or installed_flux3_checkpoint(glue) else None
    except Exception:
        return None


@frame_task
def draw_from_ingredients(prompt, pictures, aspect, seed, folder):
    """Ingredients to Video's first frame: FLUX 3 Klein draws the scene with the ingredient pictures as its
    references (its own editing, as Shai made his character sheet from a pose sheet). Klein keeps a character's
    face, clothes and style from a whole reference sheet, which Phantom does not (it turned a stylized 3D character
    into a different real person, 2026-11-09); Wan then animates the frame."""
    from modules import processing, shared
    glue = flux3_glue()
    if glue is None:
        raise RuntimeError('Install a complete FLUX 3 Klein model for first-frame references, or choose Automatic.')
    aw, ah = ASPECTS.get(aspect, (9, 16))
    w, h = fit_size(aw, ah, 1024 * 1024, 16)
    refs = []
    for path in pictures:
        with Image.open(path) as im:
            refs.append(im.convert("RGB"))
    which = "the reference picture" if len(refs) == 1 else "the reference pictures"
    text = (f"A single frame from a film, not a reference sheet: {prompt.strip()} Everyone and everything in it looks "
            f"exactly as in {which}: the same face, hair, body, clothes and style.")
    if not glue.active(shared.sd_model):
        image = draw_with_installed_flux(glue, text, refs, w, h, seed)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'first_frame_from_ingredients.png')
        image.save(path)
        return path
    p = processing.StableDiffusionProcessingImg2Img(
        sd_model=shared.sd_model, init_images=[refs[0]], denoising_strength=1.0, prompt=text, negative_prompt="",
        width=w, height=h, steps=FIRST_FRAME_STEPS, cfg_scale=1.0, sampler_name="Euler", seed=int(seed),
        do_not_save_samples=True, do_not_save_grid=True)
    p.flux3_edit_mode = glue.EDIT_MODES[0]
    p.flux3_references = refs
    try:
        res = processing.process_images(p)
    finally:
        p.close()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "first_frame_from_ingredients.png")
    res.images[0].save(path)
    return path


def draw_with_installed_flux(glue, prompt, references, width, height, seed):
    """Use the extension's own engine transiently; retain the user's image checkpoint and options."""
    import torch
    from modules import devices, shared
    info = installed_flux3_checkpoint(glue)
    if info is None:
        raise RuntimeError('The installed FLUX 3 Klein model is incomplete.')
    runner.free_forge_memory()
    engine = glue.feng.Flux3Engine(glue.components(info))
    try:
        engine.load(devices.device)
        with engine.lock, torch.inference_mode(), torch.autocast('cuda', enabled=False):
            clean = prompting.LORA_TAG.sub('', prompt)
            embedding = engine.encode(glue.clean_prompt(clean))
            reference_latents = glue.encode_references(engine, references)
            noise = torch.randn((1, 128, height // 16, width // 16),
                                generator=torch.Generator('cpu').manual_seed(int(seed)))
            def preview(step, total, latent):
                shared.state.sampling_steps, shared.state.sampling_step = total, step + 1
                if (step + 1) % 2 == 0:
                    shared.state.assign_current_image(glue.feng.latent_preview(latent[0]))
            latent = engine.sample(noise, embedding, FIRST_FRAME_STEPS, refs=reference_latents, callback=preview,
                                   should_stop=lambda: _FRAME_STOP.is_set() or shared.state.interrupted)
            if _FRAME_STOP.is_set() or shared.state.interrupted:
                raise FrameCancelled()
            return glue._to_pil(engine.decode(latent)[0])
    finally:
        engine.unload()


def frame_way(choice, is_ltx):
    """Who draws Text to Video's first frame: "flux", "selected" or "none" (LTX from the words alone). FLUX 3 is the
    default; without an installed Klein, Wan uses the selected checkpoint and LTX the words alone."""
    has_flux = flux3_glue() is not None
    if choice == FRAME_SELECTED:
        return "selected"
    if choice == FRAME_NONE and is_ltx:
        return "none"
    if has_flux:
        return "flux"
    return "none" if is_ltx else "selected"


def picture_prompt_from_video(prompt):
    """The opening picture's prompt, written from the video prompt by the 🌐 prompt writer (hebrew-translator):
    the subjects, their looks and starting pose, the place, the light and the framing, without motion or camera
    moves. Without the writer, the video prompt itself with a still-frame lead."""
    import sys
    import urllib.request
    writer = getattr(sys.modules.get("prompt_writer"), "write_in_job", None)
    if writer is not None:
        # here, in Generate's thread, which holds Forge's queue: over HTTP the writer waited for that same queue and
        # gave up as busy, and the picture showed every moment of the video at once (two cats, 2026-11-15)
        try:
            written = (writer(prompt, "vs_first_frame", "", random.randint(0, 10 ** 9)).get("prompt") or "").strip()
            if written:
                print(f"[Video Studio] the opening picture: {written}")
                return written
        except Exception as e:  # noqa: BLE001 - the picture is still drawn
            print(f"[Video Studio] the opening picture was not written ({type(e).__name__}: {e}); using the prompt")
        return "A single still frame, the opening moment of this shot: " + prompt
    try:
        shared = sys.modules.get("modules.shared")  # (imported fresh outside Forge, it parses argv and exits)
        port = getattr(getattr(shared, "cmd_opts", None), "port", None) or 7860
        body = json.dumps({"text": prompt, "field": "vs_first_frame", "video_mode": "",
                           "seed": random.randint(0, 10 ** 9)}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}/translator/write", body,
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            written = (json.load(r).get("prompt") or "").strip()
        if written:
            return written
    except Exception as e:  # noqa: BLE001 - the picture is still drawn
        print(f"[Video Studio] the opening picture was not written ({type(e).__name__}: {e}); using the prompt")
    return "A single still frame, the opening moment of this shot: " + prompt


@frame_task
def draw_flux_frame(prompt, aspect, seed, folder):
    """Text to Video's first frame by FLUX 3 Klein: the selected checkpoint when it is FLUX 3, else Klein's own
    engine for this one picture (the selected checkpoint and its options stay)."""
    from modules import processing, shared
    glue = flux3_glue()
    if glue is None:
        raise RuntimeError("FLUX 3 Klein is not installed: choose another way in Advanced.")
    aw, ah = ASPECTS.get(aspect, (9, 16))
    w, h = fit_size(aw, ah, 1024 * 1024, 16)
    clean = prompting.LORA_TAG.sub("", prompt).strip()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "first_frame_drawn.png")
    if not glue.active(shared.sd_model):
        draw_with_installed_flux(glue, clean, [], w, h, seed).save(path)
        return path
    p = processing.StableDiffusionProcessingTxt2Img(
        sd_model=shared.sd_model, prompt=clean, negative_prompt="", width=w, height=h, steps=FIRST_FRAME_STEPS,
        cfg_scale=1.0, sampler_name="Euler", seed=int(seed), do_not_save_samples=True, do_not_save_grid=True)
    p.flux3_writer = "Off"  # the picture's words are written already
    try:
        res = processing.process_images(p)
    finally:
        p.close()
    res.images[0].save(path)
    return path


def build_job(kind, start, end, prompt, negative, quality, seconds, seed, preset, steps, shift, cfg, sampler, int8,
              attention, width, height, smooth, upscale, loras, aspect, parts=None):
    """`kind`: t2v, i2v (one picture), flf (first and last frame) or multi (`parts`, one per pair of pictures)."""
    pr = models.PRESETS[preset]
    if start:
        with Image.open(start) as im:
            iw, ih = im.size
    else:
        iw, ih = ASPECTS.get(aspect, (9, 16))
    is_ltx, is_h3 = ltx.is_ltx(preset), h3.is_h3(preset)
    qualities = ltx.QUALITY if is_ltx else h3.QUALITY if is_h3 else QUALITY
    default_quality = ltx.default_quality(preset) if is_ltx else h3.DEFAULT_QUALITY if is_h3 else DEFAULT_QUALITY
    area = qualities.get(quality, qualities[default_quality])
    multiple = 32 if is_ltx or is_h3 else 16
    w, h = fit_size(iw, ih, area, multiple)
    if width and height:
        w, h = int(width) // multiple * multiple, int(height) // multiple * multiple
    day = time.strftime("%Y-%m-%d")
    out_dir = os.path.join(OUTPUT_DIR, day)
    os.makedirs(out_dir, exist_ok=True)
    base = f"{time.strftime('%H%M%S')}-{kind}-{seed}"
    ups = models.upscaler_models()
    job = {
        "mode": "t2v" if kind == "t2v" and not start else {"flf": "flf2v", "multi": "multi"}.get(kind, "i2v"),
        "prompt": prompt.strip(), "negative": (negative or "").strip(),
        "start_image": start, "end_image": end if kind in ("flf", "multi") else None,
        "width": w, "height": h, "frames": frames_for(seconds), "fps": 16,
        "steps": int(steps), "shift": float(shift), "cfg": float(cfg), "sampler": sampler, "seed": int(seed),
        "int8": bool(int8), "attention": attention,
        "text_encoder": models.file_path(pr["text_encoder"]), "vae": models.file_path(pr["vae"]),
        "experts": [{"path": models.file_path(k), "until_sigma": s, "label": label} for k, s, label in pr.get("experts", [])],
        "cache_dir": CACHE_DIR, "output_dir": out_dir, "basename": base, "model_label": preset,
        "interpolate": bool(smooth), "film_model": models.film_model(),
        "upscale": {"model": ups.get(upscale.split(" ", 1)[-1]), "scale": float(upscale.split(" ", 1)[0][1:])}
        if upscale != UPSCALE_OFF else None,
        "loras": loras,
    }
    if parts:
        job["parts"] = parts
    if is_ltx:
        job = ltx.adapt_job(job, preset, quality, seconds)
    elif is_h3:
        job = h3.adapt_job(job, preset, quality, seconds)
    return job


def _guarded(fn):
    """Gradio 3 shows a bare "Error" for an exception in a generator and logs nothing; print it and show it."""
    import functools
    import traceback

    @functools.wraps(fn)
    def wrapper(*args):
        try:
            yield from fn(*args)
        except Exception as e:  # noqa: BLE001 - every failure goes to the status box
            traceback.print_exc()
            yield (status_html("error", error=f"{type(e).__name__}: {e}\n\n{traceback.format_exc()[-1200:]}"),
                   gr.update(), gr.update(), gr.update(), gr.update())
    return wrapper


def _guarded_sound(fn):
    import functools
    import traceback

    @functools.wraps(fn)
    def wrapper(*args):
        try:
            yield from fn(*args)
        except Exception as e:  # noqa: BLE001 - every failure goes to the status box
            traceback.print_exc()
            yield (status_html("error", error=f"{type(e).__name__}: {e}"), gr.update(), gr.update(), gr.update())
    return wrapper


def generate(mode, count, *args, cancelled=None, on_job=None):
    """Generator: yields (status, preview, video, details, last frame path).
    args: the pictures of Image to Video, the description of each part, then the rest of the tab."""
    controls = {key:value for key,value in (("cancelled",cancelled),("on_job",on_job)) if value is not None}
    pictures = list(args[:MAX_PICTURES])
    part_texts = list(args[MAX_PICTURES:2 * MAX_PICTURES - 1])
    rest = args[2 * MAX_PICTURES - 1:]
    (t2v_aspect, t2v_picture_prompt, t2v_steps, t2v_cfg, t2v_sampler, prompt, negative, quality, seconds, seed, preset,
     steps, shift, cfg, sampler, int8, attention, width, height, smooth, upscale, lora1, lora1_w, lora2, lora2_w,
     styles, auto_sound, sound_words) = rest[:28]
    replaced = rest[28:42]
    ingredients = rest[42:42 + MAX_INGREDIENTS]
    method = rest[42 + MAX_INGREDIENTS] if len(rest) > 42 + MAX_INGREDIENTS else ING_AUTO
    ltx_inputs = rest[43 + MAX_INGREDIENTS:]
    audio_picture, audio_file, native_audio, frame_by = (list(ltx_inputs) + [None, None, True, None])[:4]
    more = list(ltx_inputs[4:4 + 3 * MORE_CHARACTERS])
    extra_characters = list(zip(more[0::3], more[1::3], more[2::3]))
    environment = list(ltx_inputs[4 + 3 * MORE_CHARACTERS:4 + 3 * MORE_CHARACTERS + 11])
    views_sent, match_views = (list(ltx_inputs[4 + 3 * MORE_CHARACTERS + 11:]) + ["", True])[:2]
    video_edit = list(ltx_inputs[4 + 3 * MORE_CHARACTERS + 13:])  # Replace video: engine, quality, speed, people, object
    if native_audio is None:
        native_audio = True
    mode = mode if mode in MODES else "i2v"
    nothing = gr.update()
    if mode == "object" or (mode in ("replace", "environment") and video_edit and video_edit[0] != replace.ENGINE_WAN):
        yield from generate_replacement(mode, prompt, seed, smooth, upscale, lora1, lora1_w, lora2, lora2_w, styles,
                                        auto_sound, sound_words, replaced, extra_characters,
                                        views_sent if match_views else "", environment, *video_edit[1:4], video_edit[4:13],
                                        sharpen=video_edit[13] if len(video_edit) > 13 else True, **controls)
        return
    if mode == "environment":
        yield from generate_environment(prompt, negative, seed, upscale, int8, attention, styles, auto_sound,
                                        sound_words, preset, *environment, **controls)
        return

    def out(status, preview=nothing, video=nothing, details=nothing, last=nothing):
        return status, preview, video, details, last

    audio_mode = mode == 'ltx_audio'
    if audio_mode:
        preset = audio_preset(preset)
        if not audio_picture or not audio_file:
            yield out(status_html('error', error='Choose an LTX model, add a picture and an audio file in Image + Audio to Video.'))
            return
        try:
            seconds = recording_seconds(audio_file)
            width, height = source_dimensions('ltx_audio', None, audio_picture, None, quality, preset, None)
        except (OSError, ValueError) as error:
            yield out(status_html('error', error=str(error)))
            return
        mode, count, pictures = 'i2v', 1, [audio_picture] + pictures[1:]
    is_ltx, is_h3 = ltx.is_ltx(preset), h3.is_h3(preset)
    route = ingredient_route(method, is_ltx or is_h3, flux3_glue() is not None) if mode == 'ingredients' else None
    if is_ltx and not ltx.runtime_ready() and mode != 'replace' and route != 'phantom':
        yield out(status_html('error', error='Set up the LTX engine in Models before generating with LTX.'))
        return
    if is_h3 and not h3.runtime_ready() and mode != 'replace' and route != 'phantom':
        yield out(status_html('error', error='Set up the MiniMax-H3 engine in Models before generating with MiniMax-H3.'))
        return

    # Ingredients by a first frame: FLUX 3 Klein draws it from the pictures, then it goes on as Image to Video
    from_ingredients = route == 'flux'
    ingredient_pictures = [p for p in ingredients if p]
    if from_ingredients:
        if not ingredient_pictures:
            yield out(status_html("error", error="Add at least one ingredient: a picture of who or what is in the video."))
            return
        if flux3_glue() is None:
            yield out(status_html('error', error='A complete FLUX 3 Klein model is not installed. Choose Automatic or Phantom, or get it with ⬇ Models, beside the checkpoint at the top of the page.'))
            return
    elif route == 'phantom':
        yield from generate_ingredients(prompt, negative, quality, seconds, seed, t2v_aspect, int8, attention, smooth,
                                        upscale, lora1, lora1_w, lora2, lora2_w, styles, auto_sound, sound_words,
                                        *ingredients)
        return
    if mode == "replace":
        yield from generate_replace(prompt, negative, seed, smooth, upscale, int8, attention, lora1, lora1_w, lora2,
                                    lora2_w, styles, auto_sound, sound_words, *replaced, extra=extra_characters,
                                    views=views_sent if match_views else "")
        return

    n = max(1, min(MAX_PICTURES, int(count or 1))) if mode == "i2v" else 0
    used = pictures[:n]
    kind = "t2v" if mode == "t2v" else ("i2v" if n == 1 or from_ingredients else "flf" if n == 2 else "multi")
    texts = [(t or "").strip() for t in part_texts[:max(0, n - 1)]] if kind == "multi" else []
    if not (prompt or "").strip() and not (texts and all(texts)):
        yield out(status_html("error", error="Write a prompt: what happens in the video."))
        return
    if mode == "i2v":
        empty = [k + 1 for k, picture in enumerate(used) if not picture]
        if empty:
            yield out(status_html("error", error="Image to Video needs a start picture." if n == 1 else
                                  f"Picture {empty[0]} is empty: add it, or take it away with ✕."))
            return
    if models.missing(preset):
        yield out(status_html("error", error=f"The model files of '{preset}' are not all downloaded yet (see Models)."))
        return
    if runner.busy():
        yield out(status_html("error", error="A video is already being made (it keeps going even if this page was "
                                             "reloaded). Wait for it, press Stop, or press Show the last video."))
        return
    seed = int(seed) if seed is not None and int(seed) >= 0 else random.randint(0, 2 ** 31 - 1)

    # Styles exactly as txt2img applies them; <lora:...> tags (typed or from a style) become Wan LoRAs and are
    # taken out of what Wan reads; the full styled prompt still goes to Forge for Text to Video's first picture.
    styled, wan_prompt, negative, loras, not_wan = video_loras((prompt or "").strip() or texts[0], negative, styles,
                                                              lora1, lora1_w, lora2, lora2_w, preset)
    if not wan_prompt.strip():
        yield out(status_html("error", error="After taking out the <lora:...> tags the prompt is empty: describe the video too."))
        return
    # each part's own description gets the same styles; an empty one is the prompt
    part_prompts = []
    for text in texts:
        part = prompting.split_loras(prompting.apply_styles(text, "", styles or [])[0])[0].strip() if text else ""
        part_prompts.append(part or wan_prompt)

    from modules.call_queue import queue_lock
    yield out(status_html("start", 0, note="waiting for Forge to be free"))
    with runner.generation_queue(queue_lock, cancelled):
        stage_dir = os.path.join(JOBS_DIR, "inputs", time.strftime("%Y%m%d-%H%M%S"))
        start, end, parts = None, None, None
        if mode == "i2v":
            staged = [_copy_input(picture, stage_dir, f"picture{k + 1}") for k, picture in enumerate(used)]
            start, end = staged[0], (staged[-1] if n > 1 else None)
            if kind == "multi":
                parts = [{"start_image": staged[k], "end_image": staged[k + 1], "prompt": part_prompts[k]}
                         for k in range(n - 1)]
        elif from_ingredients:
            yield out(status_html("picture", 0.5, note="FLUX 3 Klein draws the first frame from the ingredients"))
            try:
                start = draw_from_ingredients(styled, ingredient_pictures, t2v_aspect, seed, stage_dir)
            except FrameCancelled:
                yield out(status_html('cancelled', note='first-frame generation stopped'))
                return
            except Exception as e:
                yield out(status_html("error", error=f"Drawing the first frame failed: {type(e).__name__}: {e}"))
                return
            yield out(status_html("picture", 1.0), preview=start)
        else:
            how = frame_way(frame_by, is_ltx or is_h3)
            if how != "none":
                picture_words = (t2v_picture_prompt or "").strip()
                if not picture_words:
                    # the user wrote the video; its opening picture is written from it behind the scenes
                    yield out(status_html("picture", 0.2, note="writing the opening picture from the video prompt"))
                    picture_words = picture_prompt_from_video(styled)
                try:  # kept beside the picture: what it was drawn from
                    os.makedirs(stage_dir, exist_ok=True)
                    with open(os.path.join(stage_dir, "first_frame_prompt.txt"), "w", encoding="utf-8") as f:
                        f.write(picture_words)
                except OSError:
                    pass
                note = ("FLUX 3 Klein draws the first frame" if how == "flux"
                        else "Forge draws the first frame with the selected checkpoint")
                yield out(status_html("picture", 0.5, note=note))
                try:
                    if how == "flux":
                        start = draw_flux_frame(picture_words, t2v_aspect, seed, stage_dir)
                    else:
                        start = draw_first_frame(picture_words, negative, t2v_aspect, t2v_steps, t2v_cfg, t2v_sampler,
                                                 seed, stage_dir)
                except FrameCancelled:
                    yield out(status_html('cancelled', note='first-frame generation stopped'))
                    return
                except Exception as e:
                    yield out(status_html("error", error=f"Drawing the first frame failed: {type(e).__name__}: {e}"))
                    return
                yield out(status_html("picture", 1.0), preview=start)

        spec = build_job(kind, start, end, wan_prompt, negative, quality, min(8, seconds) if audio_mode else seconds, seed, preset, steps, shift, cfg,
                         sampler, int8, attention, width, height, smooth, upscale, loras, t2v_aspect, parts)
        if is_ltx:
            spec['native_audio'] = bool(native_audio) or audio_mode
            spec['source_audio'] = _copy_input(audio_file, stage_dir, 'source-audio') if audio_mode else None
            if audio_mode:
                parts = [dict(part, prompt=wan_prompt, start_image=start if i == 0 else None)
                         for i, part in enumerate(ltx.audio_parts(seconds))]
                spec.update(parts=parts, source_audio_seconds=seconds)
        label = {"flf": "Image to Video, first and last frame",
                 "multi": f"Image to Video, {n} pictures ({n - 1} parts)"}.get(kind, MODES[mode])
        if audio_mode:
            label = MODES['ltx_audio']
        frames = spec["frames"] if not parts else 1 + sum(p.get('requested_frames', spec['frames']) - 1 for p in parts)
        details = (f"{label} | {spec['width']}x{spec['height']} | {frames} frames at {spec['fps']} fps "
                   f"({(frames - 1) / spec['fps']:.1f} s) | seed {seed} | {preset}")
        if from_ingredients:
            details += (f"\nFirst frame: FLUX 3 Klein from {len(ingredient_pictures)} ingredient"
                        f"{'s' if len(ingredient_pictures) > 1 else ''}")
        if parts:
            details += "\nParts: " + " | ".join(f"{k + 1}. {part['prompt'][:70]}" for k, part in enumerate(parts))
        if loras:
            details += "\nLoRA: " + ", ".join(f"{os.path.splitext(os.path.basename(l['path']))[0]} {l['strength']:g}" for l in loras)
        if not_wan:
            details += ('\nImage-only LoRAs omitted from the selected video model: ' if is_ltx or is_h3 else
                        '\nNot Wan LoRAs (used for the first picture only): ') + ', '.join(not_wan)
        made = yield from _run_job(spec, details, out, nothing, **controls)
    # The sound job takes Forge's queue itself, so it starts after this one has let it go.
    if made and auto_sound and not (is_ltx and spec.get('native_audio')):
        words = (sound_words or "").strip() or wan_prompt
        yield from _sound_after(made, words, out, nothing, details, **controls)


def video_loras(prompt, negative, styles, lora1, lora1_w, lora2, lora2_w, preset):
    """(styled prompt, the video model's prompt, negative, its LoRAs, the names that are not its own)."""
    is_h3 = h3.is_h3(preset)
    if not is_h3 and not ltx.is_ltx(preset):
        return _wan_loras(prompt, negative, styles, lora1, lora1_w, lora2, lora2_w)
    family, label, files = ('h3', 'MiniMax-H3', h3.loras()) if is_h3 else ('ltx', 'LTX', ltx.loras())
    styled, neg = prompting.apply_styles(prompt, negative or '', styles or [])
    available = {prompting._norm(os.path.basename(p)): p for p in files}
    requested = [(m.group(1), float(m.group(2) or 1)) for m in prompting.LORA_TAG.finditer(styled)]
    for name, strength in [(lora1, lora1_w), (lora2, lora2_w)]:
        if name and name != NO_LORA:
            if prompting._norm(name) not in available:
                raise ValueError(f'This LoRA is not in the {label} folder. Clear the slot or choose a LoRA for {label}: '
                                 + name)
            requested.append((name, float(strength)))
    adapters, image_only = [], []
    for name, strength in requested:
        path = available.get(prompting._norm(name))
        if path:
            if strength and not any(item['path'] == path for item in adapters):
                adapters.append(dict(path=path, strength=strength, family=family))
        else:
            image_only.append(name)
    clean = prompting.LORA_TAG.sub('', styled).strip(' ,')
    return styled, clean, prompting.LORA_TAG.sub('', neg).strip(' ,'), adapters, image_only


def _wan_loras(prompt, negative, styles, lora1, lora1_w, lora2, lora2_w):
    """Styles applied, `<lora:...>` tags taken out: (styled prompt, Wan prompt, negative, loras, not Wan LoRAs)."""
    styled, negative = prompting.apply_styles(prompt or "", negative or "", styles or [])
    wan_prompt, tag_loras, not_wan = prompting.split_loras(styled)
    negative = prompting.split_loras(negative)[0]
    loras = []
    lora_files = prompting.lora_files()
    for name, weight in ((lora1, lora1_w), (lora2, lora2_w)):
        if name and name != NO_LORA and name in lora_files and float(weight) != 0:
            loras.append({"path": lora_files[name], "strength": float(weight)})
    loras += [{"path": path, "strength": weight} for path, weight in tag_loras if weight != 0]
    return styled, wan_prompt, negative, prompting.with_partners(loras), not_wan


def video_info(path):
    """(width, height, seconds, has sound) of a video file."""
    import cv2
    cap = cv2.VideoCapture(path)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    probe = subprocess.run([sound.ffmpeg(), "-hide_banner", "-i", path], capture_output=True, text=True,
                           encoding="utf-8", errors="replace").stderr
    return w, h, sound.duration(path), "Audio:" in probe


def audio_preset(name):
    """Keep an LTX choice, otherwise prefer the installed low-VRAM LTX profile."""
    if ltx.is_ltx(name):
        return name
    installed = [p for p in models.installed_presets() if ltx.is_ltx(p)]
    return ltx.DEFAULT_PRESET if ltx.DEFAULT_PRESET in installed or not installed else installed[0]


def source_dimensions(mode, picture, audio_picture, video, quality, preset, replace_quality):
    """Preserve source shape without upscaling small inputs or exceeding the quality's memory budget."""
    if mode == 'replace' and video:
        w, h, _, _ = video_info(video)
        area, multiple = REPLACE_QUALITY.get(replace_quality, 480 * 832), 16
    elif mode in ('i2v', 'ltx_audio') and (audio_picture if mode == 'ltx_audio' else picture):
        with Image.open(audio_picture if mode == 'ltx_audio' else picture) as im:
            w, h = im.size
        preset = audio_preset(preset) if mode == 'ltx_audio' else preset
        qualities = ltx.QUALITY if ltx.is_ltx(preset) else h3.QUALITY if h3.is_h3(preset) else QUALITY
        default = ltx.default_quality(preset) if ltx.is_ltx(preset) else h3.DEFAULT_QUALITY if h3.is_h3(preset) else DEFAULT_QUALITY
        area, multiple = qualities.get(quality, qualities[default]), 32 if ltx.is_ltx(preset) or h3.is_h3(preset) else 16
    else:
        # no source picture (Text to Video, Ingredients): the Shape and the Quality give the size. MiniMax-H3 used to
        # get a fixed 608x352 here, which overrode a 9:16 Shape (his 2026-11-26 report: 9:16 came out 16:9)
        return (0, 0)
    if w <= 0 or h <= 0:
        raise ValueError('The source has no readable picture dimensions.')
    return fit_size(w, h, min(w * h, area), multiple)


def recording_seconds(path):
    seconds = sound.duration(path)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError('The recording has no readable duration.')
    if seconds > 240:
        raise ValueError('Use an audio recording of up to four minutes per video.')
    return seconds


def source_length(mode, recording, current):
    if mode == 'ltx_audio' and recording:
        seconds = recording_seconds(recording)
        return gr.update(value=seconds, minimum=.001, maximum=max(8, seconds), step=.001,
                         interactive=False, label='Length (from audio)')
    return gr.update(value=max(1, min(7.5, float(current or 5))), minimum=1, maximum=7.5,
                     step=.25, interactive=True, label='Length (seconds)')


def replacement_length(video, start=0):
    if not video:
        return gr.update(value=5, minimum=.001, maximum=30, step=.001)
    _, _, total, _ = video_info(video)
    remaining = max(.001, total - max(0, float(start or 0)))
    return gr.update(value=remaining, minimum=.001, maximum=max(.001, total), step=.001)


def environment_length(video, start=0):
    if not video:
        return gr.update(value=10, minimum=1, maximum=ENV_MAX_SECONDS, step=.001)
    _, _, total, _ = video_info(video)
    remaining = max(1.0, total - max(0, float(start or 0)))
    return gr.update(value=min(remaining, ENV_MAX_SECONDS), minimum=1, maximum=max(1.0, min(total, ENV_MAX_SECONDS)),
                     step=.001)


def _guarded_preview(fn):
    import functools
    import traceback

    @functools.wraps(fn)
    def wrapper(*args):
        try:
            return fn(*args)
        except Exception as e:  # noqa: BLE001 - shown in the status box
            traceback.print_exc()
            return gr.update(), status_html("error", error=f"{type(e).__name__}: {e}")
    return wrapper


def find_people(video, start, character=None):
    """The frame at `start` (and the character picture) with every person numbered, and the choices for 'Person to
    replace' and 'Person in the picture'."""
    if not video:
        return (None, gr.update(choices=["1"], value="1"), gr.update(),
                status_html("error", error="Upload the video first."))
    w, h, _, _ = video_info(video)
    pw, ph = fit_size(w, h, 640 * 640)
    folder = os.path.join(JOBS_DIR, "people")
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, time.strftime("%Y%m%d-%H%M%S") + ".png")
    worker = os.path.join(os.path.dirname(runner.WORKER), "find_people.py")
    cmd = [runner.engine_python(), worker, video, str(float(start or 0)), str(pw), str(ph), out,
           models.file_path("dw_det"), models.file_path("dw_pose")] + ([character] if character else [])
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not os.path.isfile(out):
        return None, gr.update(), gr.update(), status_html("error", error="Finding the people failed: "
                                                                         + (r.stderr or r.stdout)[-600:])
    found = json.loads(r.stdout.strip().splitlines()[-1])
    n, m = found["people"], found.get("picture_people", 0)
    if n > 1:
        note = f"{n} people in the video, numbered from the left: choose the one to replace"
    else:
        note = "one person in the video" if n == 1 else "nobody found on this frame: try another start time"
    if m > 1:
        note += f"; {m} people in the picture: choose one, or 'Everyone in the picture'"
    if found.get("character_sheet"):
        note += "; character sheet: one identity, using its front view"
    return (out, gr.update(choices=[str(i + 1) for i in range(max(1, n))], value="1"),
            gr.update(choices=[str(i + 1) for i in range(max(1, m))], value="1"), status_html("idle", note=note))


def generate_ingredients(prompt, negative, quality, seconds, seed, aspect, int8, attention, smooth, upscale, lora1,
                         lora1_w, lora2, lora2_w, styles, auto_sound, sound_words, *pictures):
    """Ingredients to Video (Phantom-Wan 14B): up to four pictures of who and what is in the video (people, an object,
    a place) and the words for what happens; the video keeps their looks. The shape is the Shape at the top. A
    character sheet (many views of one person on a plain background) is split into the views that carry the likeness
    (sheet_views)."""
    nothing = gr.update()

    def out(status, preview=nothing, video=nothing, details=nothing, last=nothing):
        return status, preview, video, details, last

    refs = [p for p in pictures if p]
    if not refs:
        yield out(status_html("error", error="Add at least one ingredient: a picture of who or what is in the video."))
        return
    if not (prompt or "").strip():
        yield out(status_html("error", error="Write what happens in the video, naming the ingredients "
                                             "(\"the woman from picture 1 holds the cup from picture 2...\")."))
        return
    gone = models.ingredients_missing()
    if gone:
        yield out(status_html("error", error="The ingredients model is not downloaded yet (the button in this tab)."))
        return
    if runner.busy():
        yield out(status_html("error", error="A video is already being made (it keeps going even if this page was "
                                             "reloaded). Wait for it, press Stop, or press Show the last video."))
        return
    seed = int(seed) if seed is not None and int(seed) >= 0 else random.randint(0, 2 ** 31 - 1)
    _, wan_prompt, negative, loras, not_wan = _wan_loras(prompt, negative, styles, lora1, lora1_w, lora2, lora2_w)
    # Wan 2.2 LoRAs (high/low pairs) are for another model; Wan 2.1 14B LoRAs fit Phantom
    loras = [l for l in loras if not re.search(r"(^|[^a-z])(high|low)([^a-z]|$)", os.path.basename(l["path"]).lower())]

    stage_dir = os.path.join(JOBS_DIR, "inputs", time.strftime("%Y%m%d-%H%M%S"))
    yield out(status_html("start", 0, note="looking at the ingredients"))
    staged, sheet_notes = sheet_views(refs, stage_dir)
    from modules.call_queue import queue_lock
    yield out(status_html("start", 0, note="waiting for Forge to be free"))
    with queue_lock:
        preset = next(iter(models.PRESETS))
        spec = build_job("t2v", None, None, wan_prompt, negative, quality, seconds, seed, preset, 8, 5.0, 1.0, "euler",
                         int8, attention, 0, 0, smooth, upscale, loras, aspect)
        spec.update(mode="ingredients", references=staged, model_label="Phantom-Wan 14B FusionX Q3",
                    basename=f"{time.strftime('%H%M%S')}-ingredients-{seed}",
                    experts=[{"path": models.file_path("phantom_q3"), "until_sigma": 0.0, "label": "phantom"}])
        details = (f"{MODES['ingredients']} | {len(staged)} ingredient{'s' if len(staged) > 1 else ''} | "
                   f"{spec['width']}x{spec['height']} | {spec['frames']} frames at 16 fps "
                   f"({(spec['frames'] - 1) / 16:.1f} s) | seed {seed} | Phantom-Wan 14B FusionX")
        if loras:
            details += "\nLoRA: " + ", ".join(f"{os.path.splitext(os.path.basename(l['path']))[0]} {l['strength']:g}" for l in loras)
        for note in sheet_notes:
            details += "\n" + note
        made = yield from _run_job(spec, details, out, nothing)
    if made and auto_sound:
        yield from _sound_after(made, (sound_words or "").strip() or wan_prompt, out, nothing, details)


def sheet_views(refs, stage_dir):
    """The ingredient pictures as staged for the engine. A character sheet shows one person many times and small;
    given whole, Phantom reads a crowd and the video person comes out a stranger. So a sheet becomes the views of
    it that carry the likeness (its front full body, and its close-up when it has one), within MAX_INGREDIENTS
    pictures in all."""
    staged, notes = [], []
    matte = sheets.matte_file(os.path.join(WEBUI_DIR, "models"))
    for k, path in enumerate(refs):
        room = MAX_INGREDIENTS - len(staged) - (len(refs) - k - 1)
        views = []
        try:
            views = sheets.split(path, matte)[:max(1, room)]
        except Exception as e:  # never stop a video over this: the picture is used whole
            print(f"[Video Studio] could not read ingredient {k + 1} as a character sheet: {e}")
        if not views:
            staged.append(_copy_input(path, stage_dir, f"ingredient{k + 1}"))
            continue
        os.makedirs(stage_dir, exist_ok=True)
        for name, picture in views:
            dest = os.path.join(stage_dir, f"ingredient{k + 1}-{name}.png")
            picture.save(dest)
            staged.append(dest)
        notes.append(f"Ingredient {k + 1} is a character sheet: used its {' and '.join(n for n, _ in views)} "
                     f"view{'s' if len(views) > 1 else ''}.")
    return staged, notes


def ingredients_models_markdown(preset=None):
    """What each way of Ingredients needs. The first-frame way needs only an installed FLUX 3 Klein (it is used
    for that one picture even when another checkpoint is selected) and the chosen video model; Phantom needs its own
    model, whichever video model is chosen."""
    flux = ("First frame: FLUX 3 Klein is installed." if flux3_glue() is not None else
            "First frame: FLUX 3 Klein is not installed (Phantom is used instead).")
    if not models.ingredients_missing():
        return flux + " Phantom-Wan 14B FusionX Q3 (7.2 GB): here."
    return flux + " Phantom-Wan 14B FusionX Q3 (7.2 GB): not downloaded yet."


def generate_replace(prompt, negative, seed, smooth, upscale, int8, attention, lora1, lora1_w, lora2, lora2_w, styles,
                     auto_sound, sound_words, video, character, person, start, seconds, rquality, fps, mask_shape,
                     keep_sound, steps, relight, char_person="1", who=None, faces=False, extra=(), views=""):
    """Replace a character: the person in a video becomes the one in a picture (Wan 2.2 Animate). With 'Everyone in
    the picture', each person of the picture replaces one person of the video, a pass each, every pass working on
    the one before. `extra` holds (picture, person in the video[, description]) for More characters: one pass each
    too, every pass on the original video, then put together (compose). `views`: the character's views sent from
    Characters (character_views()): each part of the video then gets the one that matches the way the person faces."""
    nothing = gr.update()

    def out(status, preview=nothing, video=nothing, details=nothing, last=nothing):
        return status, preview, video, details, last

    if not video:
        yield out(status_html("error", error="Replace a character needs the video."))
        return
    if not character:
        yield out(status_html("error", error="Replace a character needs a picture of the new character."))
        return
    gone = models.replace_missing()
    if gone:
        yield out(status_html("error", error="Some model files are missing (download them in this tab): "
                                             + ", ".join(os.path.basename(models.file_path(k)) for k in gone)))
        return
    if runner.busy():
        yield out(status_html("error", error="A video is already being made (it keeps going even if this page was "
                                             "reloaded). Wait for it, press Stop, or press Show the last video."))
        return
    seed = int(seed) if seed is not None and int(seed) >= 0 else random.randint(0, 2 ** 31 - 1)
    _, wan_prompt, negative, loras, not_wan = _wan_loras(prompt, negative, styles, lora1, lora1_w, lora2, lora2_w)
    w, h, total, has_sound = video_info(video)
    frame = 1 / int(fps)
    start = max(0.0, min(float(start or 0), max(0.0, total - frame)))
    seconds = max(frame, min(float(seconds), total - start)) if total else float(seconds)
    width, height = fit_size(w, h, min(w * h, REPLACE_QUALITY.get(rquality, 480 * 832)))
    base_loras = [{"path": models.file_path("lightx2v_i2v"), "strength": 1.0}]
    if relight:
        base_loras.append({"path": models.file_path("animate_relight"), "strength": 1.0})

    # (picture, person in the picture, person in the video) per pass, 0-based; words: a pass's own prompt
    passes = [(character, max(0, int(char_person or 1) - 1), max(0, int(person or 1) - 1))]
    words = {}
    chosen = more_characters(extra, person)
    if chosen:
        if who in WHO[1:]:
            yield out(status_html("error", error="Use either 'Everyone in the picture' or More characters, not both."))
            return
        for pic, v, text in chosen:
            if text:
                words[len(passes)] = text
            passes.append((pic, 0, v))
        taken = [v for _, _, v in passes]
        if len(set(taken)) < len(taken):
            yield out(status_html("error", error="Each character needs a different person in the video (press Find "
                                                 "the people to see their numbers)."))
            return
    if who in WHO[1:]:
        m = _count_picture_people(character)
        if m < 2:
            yield out(status_html("error", error="'Everyone in the picture' needs a picture with two or more people "
                                                 "(press Find the people to see who is found)."))
            return
        order = list(range(m)) if who == WHO[1] else list(range(m))[::-1]
        passes = [(character, c, v) for v, c in enumerate(order)]

    from modules.call_queue import queue_lock
    yield out(status_html("start", 0, note="waiting for Forge to be free"))
    with queue_lock:
        stage_dir = os.path.join(JOBS_DIR, "inputs", time.strftime("%Y%m%d-%H%M%S"))
        out_dir = os.path.join(OUTPUT_DIR, time.strftime("%Y-%m-%d"))
        os.makedirs(out_dir, exist_ok=True)
        ups = models.upscaler_models()
        spec = {
            "mode": "replace", "prompt": wan_prompt.strip(), "negative": (negative or "").strip(),
            "driving_video": _copy_input(video, stage_dir, "video"),
            "character_image": _copy_input(character, stage_dir, "character"),
            "character_views": {k: _copy_input(p, stage_dir, f"character-{k}")
                                for k, p in character_views(views).items()} if who not in WHO[1:] else {},
            "person": passes[0][2], "character_person": passes[0][1], "start": start, "seconds": seconds,
            "width": width, "height": height, "fps": int(fps), "steps": int(steps), "shift": 5.0, "cfg": 1.0,
            "seed": seed, "int8": bool(int8), "attention": attention, "mask_shape": MASK_SHAPES.get(mask_shape, "box"),
            "keep_sound": bool(keep_sound),
            "model": models.file_path("animate_q3"), "clip_vision": models.file_path("clip_h"),
            "vae": models.file_path("vae21"), "text_encoder": models.file_path("umt5"),
            "pose_detector": models.file_path("dw_det"), "pose_model": models.file_path("dw_pose"),
            "sam_model": os.path.dirname(models.file_path("sam2")),
            "loras": base_loras + loras, "cache_dir": CACHE_DIR, "output_dir": out_dir,
            "basename": f"{time.strftime('%H%M%S')}-replace-{seed}", "model_label": "Wan 2.2 Animate 14B Q3",
            "interpolate": bool(smooth), "film_model": models.film_model(),
            "upscale": {"model": ups.get(upscale.split(" ", 1)[-1]), "scale": float(upscale.split(" ", 1)[0][1:])}
            if upscale != UPSCALE_OFF else None,
        }
        frames = int(seconds * int(fps))
        parts = max(1, -(-(frames - 5) // 72))
        details = (f"{MODES['replace']} | person {int(person or 1)} | {width}x{height} | {frames} frames at {int(fps)} fps "
                   f"({seconds:.1f} s from {start:.1f} s, {parts} part{'s' if parts > 1 else ''}) | seed {seed}")
        if loras:
            details += "\nLoRA: " + ", ".join(f"{os.path.splitext(os.path.basename(l['path']))[0]} {l['strength']:g}" for l in loras)
        if not_wan:
            details += "\nNot Wan LoRAs (not used): " + ", ".join(not_wan)
        if spec["character_views"]:
            details += "\nThe character's views: " + ", ".join(spec["character_views"]) + " (each part: the one that " \
                       "matches the way the person faces)"
        if len(passes) > 1:
            details += "\n" + ", ".join(f"picture {n + 1} -> person {v + 1}" if picture != character else
                                        f"picture person {c + 1} -> person {v + 1}" for n, (picture, c, v) in enumerate(passes))
        made, first_base = None, spec["basename"]
        several = len(passes) > 1
        layers = []
        for i, (picture, pic, vid) in enumerate(passes):
            name = f"{first_base}-pass{i + 1}" if several else first_base
            step = dict(spec, person=vid, character_person=pic, basename=name)
            if picture != character:
                step["character_image"] = _copy_input(picture, stage_dir, f"character{i + 1}")
                step["character_views"] = {}  # the views are the first character's
            if words.get(i):
                # the character's own words: with only the scene's prompt a wizard came out as another dancer
                step["prompt"] = words[i]
            if several:
                # Every pass replaces its person in the ORIGINAL video and leaves its layer for the compose job:
                # chained on the previous pass's picture, the model copied the character it already saw there
                # (a wizard came out as a second girl, 2026-11-17).
                layers.append(os.path.join(stage_dir, f"layer{i + 1}.npz"))
                step.update(interpolate=False, upscale=None, keep_sound=False, layer_out=layers[-1])
            note = details + (f"\nPass {i + 1} of {len(passes)}: " + (f"picture person {pic + 1}" if picture == character else f"character {i + 1}") + f" -> video person {vid + 1}"
                              if several else "")
            made = yield from _run_job(step, note, out, nothing)
            if not made:
                return
        if several:
            whole = dict(spec, mode="compose", layers=layers, basename=first_base)
            made = yield from _run_job(whole, details + "\nPutting the characters together", out, nothing)
            for path in layers:
                try:
                    os.remove(path)
                except OSError:
                    pass
            if not made:
                return
        if faces and faceswap.available():
            pictures = [os.path.join(out_dir, (f"{first_base}-pass{i + 1}" if several else first_base) + ".character.png")
                        for i in range(len(passes))]
            pictures = [p.replace(".character.png", ".character-face.png")
                        if os.path.isfile(p.replace(".character.png", ".character-face.png")) else p for p in pictures]
            made = yield from _match_faces(made, [(pic, vid) for pic, (_, _, vid) in zip(pictures, passes)], out, details)
    # With the video's own sound kept, MMAudio is only asked when the video had none.
    if made and auto_sound and not (keep_sound and has_sound):
        words = (sound_words or "").strip() or wan_prompt or "ambient sound of the scene"
        yield from _sound_after(made, words, out, nothing, details)


def missing_markdown(kind):
    """The MiniMax-H3 files of Replace video: here, or which are missing and how big they are."""
    gone = replace.missing(kind)
    # its own line, without numbers: the Hebrew UI translates each line whole
    later = ("\n\nA sharper new place needs files that are not here yet (SeedVR2, LaMa): Download the missing files gets them."
             if replace.finish_missing() else "")
    if not gone and h3.runtime_ready():
        return "MiniMax-H3 files: all here." + later
    size = sum(models.FILES[k]["size"] for k in gone) / 1e9
    return (f"MiniMax-H3: {len(gone)} files missing ({size:.1f} GB)" if gone else "MiniMax-H3: its engine is not set up") + (
        ". **Download the missing files** gets them and sets up the engine.")


def download_shown():
    """Whether Replace video shows its download button: also when only the files of a sharper new place are missing, as
    after an update of an installation that already has MiniMax-H3."""
    return bool(replace.missing("swap") or replace.finish_missing()) or not h3.runtime_ready()


def finished_size(width, height, upscale):
    """The size of the finished video for a drawing of width x height and the Enlarge choice ("x2 RTX ...")."""
    from .engine.place_comp import finished_size as size
    scale = 1.0
    if upscale and upscale != UPSCALE_OFF:
        try:
            scale = float(upscale.split(" ", 1)[0][1:])
        except ValueError:
            scale = 1.0
        if not models.upscaler_models().get(upscale.split(" ", 1)[-1]):
            scale = 1.0
    return size(width, height, scale)


def default_engine():
    """MiniMax-H3 where it is already set up. Otherwise Wan 2.2, which may be used everywhere (see replace.LICENSE)."""
    return replace.ENGINE_WAN if replace.missing("swap") or not h3.runtime_ready() else replace.ENGINE_H3


_PREPARED = {}  # the last preparation: {fingerprint: (its folder, the worker's answer)}; another seed starts from it


def _prepared(job, inputs):
    """(fingerprint, the answer kept from the last run or None) for a preparation of these `inputs` (files)."""
    stamp = [(os.path.getsize(p), os.path.getmtime(p)) if p and os.path.isfile(p) else None for p in inputs]
    same = {k: v for k, v in job.items() if k not in ("prepared_out", "output_dir", "driving_video", "marks", "swaps")}
    key = json.dumps([same, inputs, stamp, [s["person"] for s in job.get("swaps", [])],
                      [s["character_person"] for s in job.get("swaps", [])]], sort_keys=True)
    folder, answer = _PREPARED.get(key, (None, None))
    return key, answer if answer and os.path.isfile(answer["prepared"]) else None


def forget_preparations(keep, hours=6):
    """Drops the frames of earlier preparations (50 MB for every second at 480p): this run's, and those a Forge that
    was closed left behind. `keep`: the folder of the one just made."""
    ours = {os.path.abspath(folder) for folder, _ in _PREPARED.values()}
    _PREPARED.clear()
    for file in glob.glob(os.path.join(JOBS_DIR, "inputs", "*", "shot.npz")):
        folder = os.path.abspath(os.path.dirname(file))
        try:
            if folder != os.path.abspath(keep) and (folder in ours or time.time() - os.path.getmtime(file) > hours * 3600):
                os.remove(file)
        except OSError:
            pass    # another Forge is reading it


def generate_h3(kind, prompt, styles, seed, smooth, upscale, loras, auto_sound, sound_words, video, start, seconds,
                quality, speed, keep_sound, swaps=(), words=None, faces=False, place=None, far="", people=None,
                marks=None, action="replace", take="auto", picture=None, old="", relight=1.0, sharpen=False,
                cancelled=None, on_job=None):
    """Replace video with MiniMax-H3 (Ref2VA with the Turbo Fusion LoRA). `kind` "swap": `swaps` is [{person,
    character_image, character_person, views, words}], all drawn in one run; "place": everything but the people;
    "object": the thing painted over in `marks`. `sharpen`: SeedVR2 draws a new place again at the finished size (when
    its files are here). The video is prepared first (who and what is where, engine/animate.py
    prepare_edit), then drawn (engine/h3_edit.py)."""
    nothing = gr.update()

    def out(status, preview=nothing, video=nothing, details=nothing, last=nothing):
        return status, preview, video, details, last

    gone = replace.missing(kind)
    if gone or not h3.runtime_ready():
        yield out(status_html("error", error="MiniMax-H3 is not ready for this (press Download the missing files in "
                                             "this tab): " + (", ".join(os.path.basename(models.file_path(k)) for k in gone)
                                                              or "its engine is not set up")))
        return
    if kind == "place":
        error = env_fetch_helpers()
        if error:
            yield out(status_html("error", error=error))
            return
    if runner.busy():
        yield out(status_html("error", error="A video is already being made (it keeps going even if this page was "
                                             "reloaded). Wait for it, press Stop, or press Show the last video."))
        return
    seed = int(seed) if seed is not None and int(seed) >= 0 else random.randint(0, 2 ** 31 - 1)
    w, h, total, has_sound = video_info(video)
    start = max(0.0, min(float(start or 0), max(0.0, total - 1 / replace.FPS)))
    seconds = max(5 / replace.FPS, min(float(seconds or total), total - start if total else 30, 30))
    area = replace.QUALITY.get(quality, next(iter(replace.QUALITY.values())))
    width, height = fit_size(w, h, min(w * h, area), 32)
    steps = replace.SPEED.get(speed, 4)

    from modules.call_queue import queue_lock
    yield out(status_html("start", 0, note="waiting for Forge to be free"))
    with runner.generation_queue(queue_lock, cancelled):
        stage_dir = os.path.join(JOBS_DIR, "inputs", time.strftime("%Y%m%d-%H%M%S"))
        out_dir = os.path.join(OUTPUT_DIR, time.strftime("%Y-%m-%d"))
        os.makedirs(out_dir, exist_ok=True)
        extra, files = {}, [video]
        if kind == "swap":
            extra["swaps"] = []
            for i, swap in enumerate(swaps):
                files += [swap["character_image"]] + list((swap.get("views") or {}).values())
                extra["swaps"].append(dict(
                    person=swap["person"], character_person=swap.get("character_person") or 0,
                    character_image=_copy_input(swap["character_image"], stage_dir, f"character{i + 1}"),
                    views={k: _copy_input(p, stage_dir, f"character{i + 1}-{k}") for k, p in (swap.get("views") or {}).items()}))
        elif kind == "place":
            extra.update(rvm_model=comp.rvm_file(WEBUI_DIR), keep_people=people != "drawn")
            if people != "drawn":   # the people's edge at the finished size, for engine/place_comp.py
                extra["matte_size"] = list(finished_size(width, height, upscale))
                extra["second_matte"] = sheets.matte_file(os.path.join(WEBUI_DIR, "models"))
        else:
            os.makedirs(stage_dir, exist_ok=True)
            marked = os.path.join(stage_dir, "marks.png")
            marks.save(marked)
            extra.update(marks=marked, action=action, take=take)
            files.append(hashlib.sha256(marks.tobytes()).hexdigest())
        film = _copy_input(video, stage_dir, "video")
        job = replace.prepare_job(kind, film, width, height, start, seconds, stage_dir, **extra)
        name = {"swap": "replace", "place": "environment", "object": "object"}[kind]
        count = h3_frames(seconds)
        details = (f"{MODES[name]} | MiniMax-H3, {steps} steps | {width}x{height} | {count} frames at {replace.FPS} fps "
                   f"({seconds:.1f} s from {start:.1f} s) | seed {seed}")
        if loras:
            details += "\nLoRA: " + ", ".join(f"{os.path.splitext(os.path.basename(l['path']))[0]} {l['strength']:g}" for l in loras)
        began = time.time()
        key, ready = _prepared(job, files)
        if not ready:
            ready = yield from _run_job(job, details, out, nothing, cancelled=cancelled, on_job=on_job, share=(0, 0.2, began))
            if not ready:
                return
            forget_preparations(stage_dir)
            _PREPARED[key] = (stage_dir, ready)
        pictures = []
        if kind == "swap":
            shown = ready["characters"]
            pictures = [p for c in shown for p in c["pictures"]]
            text = replace.swap_prompt([dict(person=s["person"], views=c["views"], words=s.get("words", ""))
                                        for s, c in zip(swaps, shown)], ready["people"])
            details += "\n" + ", ".join(f"character {i + 1} -> person {s['person'] + 1}" + (
                " (also from the " + " and the ".join(c["views"]) + ")" if c["views"] else "") for i, (s, c) in enumerate(zip(swaps, shown)))
            if ready.get("lost"):
                details += f"\nOn {ready['lost']} frames the person was not found (the last pose was held there)"
        elif kind == "place":
            pictures = [_copy_input(place, stage_dir, "place")] if place else []
            text = replace.place_prompt(words, far, bool(pictures))
            if sharpen and people != "drawn":
                sharp = replace.sharpen_files()
                details += ("\nThe new place drawn again at the finished size (SeedVR2)" if sharp else
                            "\nSeedVR2's files are not here (Download the missing files): the place is enlarged")
        else:
            pictures = [_copy_input(picture, stage_dir, "object")] if picture and action != "remove" else []
            text = replace.object_prompt(action, words, bool(pictures), old)
        ups = models.upscaler_models()
        spec = replace.edit_job(
            kind, ready["prepared"], text, pictures, steps, seed, loras, people=people or "lit", driving_video=film,
            relight=float(relight if relight is not None else 1.0),
            start=start, seconds=seconds, width=width, height=height, keep_sound=bool(keep_sound), cache_dir=CACHE_DIR,
            output_dir=out_dir, basename=f"{time.strftime('%H%M%S')}-{name}-{seed}", interpolate=bool(smooth),
            film_model=models.film_model(),
            upscale={"model": ups.get(upscale.split(" ", 1)[-1]), "scale": float(upscale.split(" ", 1)[0][1:])}
            if upscale != UPSCALE_OFF else None)
        if kind == "place" and people != "drawn":
            spec["lama"] = replace.lama_file()
            spec["sam"] = os.path.dirname(models.file_path("sam2"))
            spec["seedvr2"] = replace.sharpen_files() if sharpen else None
        made = yield from _run_job(spec, details + "\nPrompt: " + text, out, nothing, cancelled=cancelled, on_job=on_job,
                                   share=(0.2, 1, began))
        if made and kind == "swap" and faces and faceswap.available():
            made = yield from _match_faces(made, [(c["pictures"][0], s["person"]) for s, c in zip(swaps, ready["characters"])],
                                           out, details)
    if made and auto_sound and not (keep_sound and has_sound):
        yield from _sound_after(made, (sound_words or "").strip() or prompt or "ambient sound of the scene", out, nothing,
                                details)


def more_characters(extra, person):
    """[(picture, person from the left counting from 0, words)] of More characters. A picture whose person was not chosen
    takes the next one from the left: left out, its character was missing from the video without a word."""
    items = [(tuple(item) + ("", ""))[:3] for item in extra or ()]
    items = [(pic, int(v) if str(v or "").isdigit() else 0, (text or "").strip()) for pic, v, text in items if pic]
    taken = {int(person or 1)} | {v for _, v, _ in items if v}
    chosen = []
    for pic, v, text in items:
        if not v:
            v = next(n for n in range(1, 99) if n not in taken)
            taken.add(v)
        chosen.append((pic, v - 1, text))
    return chosen


def h3_frames(seconds):
    return max(5, int(seconds * replace.FPS))


def own_loras(prompt, styles, lora1, lora1_w, lora2, lora2_w):
    """(the words, MiniMax LoRAs) of the prompt, the styles and the two slots. The slots list the LoRAs of the model
    chosen on the right, which Replace video does not use: one of another model is left out."""
    ours = {prompting._norm(os.path.basename(p)) for p in h3.loras()}
    slots = [(n, s) if n and prompting._norm(n) in ours else (NO_LORA, 0) for n, s in ((lora1, lora1_w), (lora2, lora2_w))]
    _, words, _, loras, _ = video_loras(prompt or "", "", styles, *slots[0], *slots[1], h3.DEFAULT_PRESET)
    return words.strip(), [l for l in loras if l["path"] not in (h3.path("h3_fusion"), h3.path("h3_swap"), h3.path("h3_turbo"))]


def generate_replacement(mode, prompt, seed, smooth, upscale, lora1, lora1_w, lora2, lora2_w, styles, auto_sound,
                         sound_words, replaced, extra, views, environment, quality, speed, people, thing,
                         sharpen=True, cancelled=None, on_job=None):
    """Replace video with MiniMax-H3, from the tab's inputs: a character, the environment or an object."""
    nothing = gr.update()

    def wrong(text):
        return status_html("error", error=text), nothing, nothing, nothing, nothing

    words, loras = own_loras(prompt, styles, lora1, lora1_w, lora2, lora2_w)
    common = dict(prompt=words, styles=styles, seed=seed, smooth=smooth, upscale=upscale, loras=loras,
                  auto_sound=auto_sound, sound_words=sound_words, quality=quality, speed=speed, cancelled=cancelled,
                  on_job=on_job)
    if mode == "replace":
        (video, character, person, start, seconds, _, _, _, keep_sound, _, _, char_person, who, faces) = replaced
        if not video or not character:
            yield wrong("Replace a character needs the video." if not video else
                        "Replace a character needs a picture of the new character.")
            return
        chosen = more_characters(extra, person)
        swaps = [dict(person=max(0, int(person or 1) - 1), character_image=character, words=words,
                      character_person=max(0, int(char_person or 1) - 1), views=character_views(views))]
        if who in WHO[1:]:
            if chosen:
                yield wrong("Use either 'Everyone in the picture' or More characters, not both.")
                return
            m = _count_picture_people(character)
            if m < 2:
                yield wrong("'Everyone in the picture' needs a picture with two or more people (press Find the people "
                            "to see who is found).")
                return
            order = list(range(m)) if who == WHO[1] else list(range(m))[::-1]
            swaps = [dict(person=v, character_image=character, character_person=c) for v, c in enumerate(order)]
        swaps += [dict(person=v, character_image=pic, words=text) for pic, v, text in chosen]
        if len({s["person"] for s in swaps}) < len(swaps):
            yield wrong("Each character needs a different person in the video (press Find the people to see their "
                        "numbers).")
            return
        yield from generate_h3("swap", video=video, start=start, seconds=seconds, keep_sound=keep_sound, swaps=swaps,
                               faces=faces, **common)
    elif mode == "environment":
        video, place, start, seconds, _, _, _, relight, keep_sound, far = environment[:10]
        if not video or not (words or place):
            yield wrong("Replace the environment needs the video." if not video else
                        "Describe the new place in the prompt (for example: a sunny beach with palm trees), or add a "
                        "picture of it.")
            return
        yield from generate_h3("place", video=video, start=start, seconds=seconds, keep_sound=keep_sound, words=words,
                               place=place, far=far, people=replace.PEOPLE.get(people, "lit"), relight=relight,
                               sharpen=bool(sharpen), **common)
    else:
        video, frame, start, seconds, action, picture, old, keep_sound, take = (list(thing) + ["Automatic"])[:9]
        action = replace.ACTIONS.get(action, "replace")
        marks = frame.get("mask") if isinstance(frame, dict) else None
        if not video or marks is None or not marks.convert("L").getbbox():
            yield wrong("Add the video first." if not video else
                        "Paint over the object on the frame (or over the place for a new one).")
            return
        if action != "remove" and not (words or picture):
            yield wrong("Say what comes there in the prompt (for example: a red umbrella), or add a picture of it.")
            return
        yield from generate_h3("object", video=video, start=start, seconds=seconds, keep_sound=keep_sound, words=words,
                               marks=marks.convert("L"), action=action, take=replace.TAKE.get(take, "auto"),
                               picture=picture, old=old, **common)


def frame_to_mark(video, start=0):
    """The frame at `start`, for painting over the object."""
    import cv2
    if not video:
        return None
    cap = cv2.VideoCapture(video)
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(start or 0)) * 1000)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        return None
    side = max(frame.shape[:2])
    if side > 1024:
        frame = cv2.resize(frame, None, fx=1024 / side, fy=1024 / side, interpolation=cv2.INTER_AREA)
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))


def find_object(video, start, frame, action):
    """What is under the paint: the frame once per choice, numbered, and the choices of 'Take'."""
    marks = frame.get("mask") if isinstance(frame, dict) else None
    if not video or marks is None or not marks.convert("L").getbbox():
        return gr.update(), gr.update(), status_html("error", error="Add the video and paint over the object first.")
    if replace.ACTIONS.get(action) == "add":
        return gr.update(), gr.update(), status_html("idle", note="something new covers exactly what you painted")
    if replace.missing("object"):
        return gr.update(), gr.update(), status_html("error", error="Press Download the missing files first.")
    w, h, _, _ = video_info(video)
    w, h = fit_size(w, h, min(w * h, 480 * 864), 32)
    folder = os.path.join(JOBS_DIR, "people")
    os.makedirs(folder, exist_ok=True)
    marked, out = os.path.join(folder, "marks.png"), os.path.join(folder, time.strftime("%Y%m%d-%H%M%S") + "-object.png")
    marks.convert("L").save(marked)
    r = subprocess.run([runner.engine_python(), os.path.join(os.path.dirname(runner.WORKER), "find_object.py"), video,
                        str(float(start or 0)), str(w), str(h), marked, out, os.path.dirname(models.file_path("sam2"))],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not os.path.isfile(out):
        return gr.update(), gr.update(), status_html("error", error="Finding the object failed: " + (r.stderr or r.stdout)[-600:])
    found = json.loads(r.stdout.strip().splitlines()[-1])
    n = found["found"]
    choices = ["Automatic"] + [str(i + 1) for i in range(n)] + ["Only what I painted"]
    note = (f"{n} possible things under the paint: Automatic takes number {found['auto']}" if n > 1 else
            "found (the tinted area)" if n else "nothing clear under the paint: the painted area itself is used")
    return gr.update(value=out, visible=True), gr.update(choices=choices, value="Automatic"), status_html("idle", note=note)


def object_length(video, start=0):
    """Any length up to 30 s (a longer film is drawn in windows that hand over to each other)."""
    if not video:
        return gr.update(value=5, minimum=.5, maximum=30, step=.001)
    _, _, total, _ = video_info(video)
    remaining = max(.5, total - max(0, float(start or 0)))
    return gr.update(value=min(5, remaining), minimum=.5, maximum=max(.5, min(total, 30)), step=.001)


ENV_QUALITY = {"480p - fast (10-15 min per 5 s, tested on 8 GB)": 480 * 832,
               "576p - sharper (about 1.5x as long)": 576 * 1024}
ENV_MAX_SECONDS = 30
_ENV_LOOK = {}  # the last "Preview a frame": {fingerprint: (seed, keyframe 1 as Klein drew it)}


def env_wan_preset(preset):
    """The Wan 2.2 model for Replace the environment: the selected one when it is Wan and complete, else the first
    complete Wan model."""
    wan = [p for p in models.PRESETS if not ltx.is_ltx(p) and not h3.is_h3(p) and models.PRESETS[p].get("experts")]
    if preset in wan and not models.missing(preset):
        return preset
    return next((p for p in wan if not models.missing(p)), wan[0])


def env_missing(preset):
    keys = models.preset_files(env_wan_preset(preset)) + ["sam2", "sam2_config", "sam2_pre", "sam2_proc",
                                                           "sam2_video", "dw_det", "dw_pose"]
    return [k for k in keys if not models.present(k)]


def env_fetch_helpers():
    """Fetches YOLO 11-seg and RVM when missing (Preview and Generate both use them). An error text, or None."""
    for key in models.env_helpers_missing():
        name = os.path.basename(models.file_path(key))
        print(f"[Video Studio] downloading {name} for Replace the environment")
        try:
            models.fetch_one(key)
        except Exception as e:  # noqa: BLE001 - shown to the user
            return f"Could not download {name} ({type(e).__name__}: {e}). Check the connection and press again."
    return None


def env_plan(video, start, seconds, quality):
    """What the job will do with this video: sizes, frame rate, plate step, parts and their keyframes."""
    import cv2
    w, h, total, has_sound = video_info(video)
    cap = cv2.VideoCapture(video)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0) or 30.0
    cap.release()
    start = max(0.0, min(float(start or 0), max(0.0, total - 1)))
    seconds = max(1.0, min(float(seconds or total), total - start, ENV_MAX_SECONDS))
    gw, gh = fit_size(w, h, min(w * h, ENV_QUALITY.get(quality, 480 * 832)))
    every = places.every_for(fps)
    plate_n, bounds = places.plan_parts(-(-int(seconds * fps) // every))
    return dict(width=gw, height=gh, source_width=w - w % 2, source_height=h - h % 2, fps=fps, start=start,
                seconds=seconds, every=every, plate=plate_n, bounds=bounds, has_sound=has_sound)


def klein_edit(text, refs, width, height, seed):
    """A FLUX 3 Klein edit with reference pictures: the selected checkpoint when it is FLUX 3, else Klein's own
    engine for this one picture (the selected checkpoint and its options stay)."""
    from modules import processing, shared
    glue = flux3_glue()
    if glue is None:
        raise RuntimeError("Replace the environment needs FLUX 3 Klein (it draws the new place on the keyframes).")
    if not glue.active(shared.sd_model):
        return draw_with_installed_flux(glue, text, refs, width, height, seed)
    p = processing.StableDiffusionProcessingImg2Img(
        sd_model=shared.sd_model, init_images=[refs[0]], denoising_strength=1.0, prompt=text, negative_prompt="",
        width=width, height=height, steps=places.KEY_STEPS, cfg_scale=1.0, sampler_name="Euler", seed=int(seed),
        do_not_save_samples=True, do_not_save_grid=True)
    p.flux3_edit_mode = glue.EDIT_MODES[0]
    p.flux3_references = refs
    try:
        res = processing.process_images(p)
    finally:
        p.close()
    return res.images[0]


def klein_fill_top(picture, band, text, seed):
    """Klein redraws only the top `band` of the picture (0..1 of its height, a soft lower edge): the far distance
    drawn into the haze above the ground, the rest left exactly as it is (it holds the masked rows in place).
    Klein's own engine for this one picture (the selected checkpoint and its options stay)."""
    import numpy as np
    import torch
    from modules import devices, shared
    glue = flux3_glue()
    info = installed_flux3_checkpoint(glue) if glue else None
    if info is None:
        raise RuntimeError("The far distance needs an installed FLUX 3 Klein model.")
    runner.free_forge_memory()
    engine = glue.feng.Flux3Engine(glue.components(info))
    try:
        engine.load(devices.device)
        with engine.lock, torch.inference_mode(), torch.autocast("cuda", enabled=False):
            embedding = engine.encode(glue.clean_prompt(prompting.LORA_TAG.sub("", text)))
            a = np.asarray(picture.convert("RGB")).astype(np.float32) / 127.5 - 1
            init = engine.encode_image(torch.from_numpy(a).permute(2, 0, 1)[None])
            lh, lw = init.shape[-2:]
            mask = torch.zeros((1, 1, lh, lw))
            rows = max(1, int(round(band * lh)))
            mask[..., :rows, :] = 1
            for k in range(3):  # a soft lower edge, three latent rows
                if rows + k < lh:
                    mask[..., rows + k, :] = 1 - (k + 1) / 4
            noise = torch.randn(init.shape, generator=torch.Generator("cpu").manual_seed(int(seed)))
            latent = engine.sample(noise, embedding, places.KEY_STEPS, init=init, mask=mask, refs=None,
                                   should_stop=lambda: _FRAME_STOP.is_set() or shared.state.interrupted)
            if _FRAME_STOP.is_set() or shared.state.interrupted:
                raise FrameCancelled()
            return glue._to_pil(engine.decode(latent)[0])
    finally:
        engine.unload()


def shot_feet(plate, bounds, cuts, track):
    """Where the people stand over each shot (YOLO's people on every fourth plate frame and every keyframe's).
    Returns (reach, feet, shot_pts): reach {a shot's first plate frame: the highest point anyone stands on during the
    shot, in that first frame's picture, 0..1 of its height, below 0 above its top edge}; feet {a keyframe's plate
    frame: [N, 2] feet points there, in plate pixels}; shot_pts {a shot's first plate frame: every feet point of the
    shot carried back to that frame}. Empty without the model."""
    import cv2
    import numpy as np
    from . import camera
    finder = places.people_model(WEBUI_DIR)
    if finder is None or not len(plate):
        return {}, {}, {}
    h = plate.shape[1]
    cuts = set(int(c) for c in cuts or ())
    starts = [bounds[0]] + [b for b in bounds[1:] if b in cuts]
    ends = starts[1:] + [bounds[-1] + 1]
    keyset = set(bounds)
    reach, feet, shot_pts = {}, {}, {}
    try:
        for s, e in zip(starts, ends):
            top, every_pt = 1.0, []
            for i in range(s, min(e, len(plate))):
                if (i - s) % 4 and i not in keyset:
                    continue
                pts = places.feet_points(finder(plate[i]))
                if i in keyset:
                    feet[i] = pts
                if len(pts):
                    p = cv2.perspectiveTransform(pts[None].astype(np.float64), camera.between(track, s, i))[0]
                    top = min(top, float(p[:, 1].min()) / h)
                    every_pt.append(p.astype(np.float32))
            reach[s] = top
            shot_pts[s] = np.concatenate(every_pt) if every_pt else np.zeros((0, 2), np.float32)
    finally:
        del finder
        import gc
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass
    return reach, feet, shot_pts


_FEET_CHECK = {}  # keyframe number -> (share of the feet on sky or haze as drawn, after the fix)


def ground_where_floating(picture, pts, words, seed, k, folder):
    """A keyframe whose people stand on its sky: the picture above and around those feet (from the top edge to a
    little below the highest of them, a fifth of the width either side) is dropped and Klein repairs it with the
    ground going on up there and the horizon above the highest of them; the rest stays exactly as carried.
    Returns (picture, share of the feet still on sky)."""
    import numpy as np
    from . import camera
    if not len(pts):
        return picture, 0.0
    top = places.open_top(picture)
    h, w = top.shape
    xs = np.clip(pts[:, 0].round().astype(int), 0, w - 1)
    ys = np.clip(pts[:, 1].round().astype(int), 0, h - 1)
    bad = top[ys, xs]
    if not bad.any():
        return picture, 0.0
    cut = min(h, int(ys[bad].max() + 0.05 * h))
    x0, x1 = max(0, int(xs[bad].min() - 0.2 * w)), min(w, int(xs[bad].max() + 0.2 * w))
    valid = np.ones((h, w), np.float32)
    valid[:cut, x0:x1] = 0
    horizon = max(0.0, float(ys[bad].min()) / h - 0.08)
    repaired = klein_edit(places.repair_prompt(words, horizon), [Image.fromarray(camera.soften_new(picture, valid))],
                          w, h, seed + 7)
    rep = np.asarray(repaired.convert("RGB").resize((w, h), Image.LANCZOS))
    Image.fromarray(rep).save(os.path.join(folder, f"key{k}-ground.png"))
    out = camera.edge_guard(camera.merge_repair(picture, valid, rep, extend=False))[0]
    return out, places.floating(out, pts)


def redraw_green(picture, words, seed, k, folder):
    """A keyframe that kept the filmed place's plants (a green bush; v7's first keyframe did, and the video model
    then animated a dark bush in a lava field) while the words do not ask for green: those areas are greyed,
    softened and drawn again by Klein as the ground around them; the rest stays exactly as it is. The finish's
    green-to-ash pass is the second guard. Returns the picture."""
    import numpy as np
    from . import camera, look
    if any(word in (words or "").lower() for word in look.GREEN_WORDS):
        return picture
    mask = places.green_mask(picture)
    share = float(mask.mean())
    if share < 0.004:
        return picture
    h, w = mask.shape
    valid = 1.0 - mask.astype(np.float32)
    # filled from the ground around it first: greyed, the bush's dark shape stayed and Klein drew a soft dark patch
    import cv2
    given = cv2.inpaint(np.ascontiguousarray(picture), mask.astype(np.uint8), max(3, w // 60), cv2.INPAINT_TELEA)
    repaired = klein_edit(places.GROUND_REPAIR.format(words=places._words(words)),
                          [Image.fromarray(camera.soften_new(given, valid))], w, h, seed + 11)
    rep = np.asarray(repaired.convert("RGB").resize((w, h), Image.LANCZOS))
    out = camera.edge_guard(camera.merge_repair(picture, valid, rep, extend=False))[0]
    after = float(places.green_mask(out).mean())
    print(f"[Video Studio] keyframe {k + 1}: {share:.1%} green (plants kept from the video), drawn again ({after:.1%})",
          flush=True)
    if after >= share:
        return picture
    Image.fromarray(out).save(os.path.join(folder, f"key{k}-green.png"))
    return out


def _key_points(points, plan, kw, kh):
    import numpy as np
    if points is None or not len(points):
        return np.zeros((0, 2), np.float32)
    return points * np.array([kw / plan["width"], kh / plan["height"]], np.float32)


@frame_task
def draw_first_key(video, plan, words, place, seed, folder, far="", frame=0, k=0, reach=None, feet=None,
                   shot_pts=None):
    """Keyframe 1 (or the first keyframe of a later shot of an edited video: `frame`, at the video's own rate, and
    `k`, the keyframe's number): Klein's edit of that frame into the new place, without the people (a clean plate),
    then the far distance (`far`, when given) drawn into the haze above its ground. Returns Klein's own picture
    (its size, the video's shape).

    reach: the highest point anyone stands on during the shot (shot_feet), 0..1 of the height: the horizon and the
    far distance stay above it, or people walking up there later stand in the sky. feet: the people's feet on this
    frame (plate pixels): a keyframe that leaves them standing on sky or haze is drawn again."""
    os.makedirs(folder, exist_ok=True)
    src = places.frame_at(video, frame, plan["fps"], plan["start"], plan["source_width"], plan["source_height"],
                          os.path.join(folder, f"frame{int(frame):05d}.png"))
    import numpy as np
    from . import camera
    with Image.open(src) as im:
        refs = [im.convert("RGB")]
    sky = filmed = places.sky_line(np.asarray(refs[0]))
    if reach is not None and reach < sky + 0.02:
        sky = max(0.0, reach - 0.03)  # someone walks up past the filmed horizon later in the shot
    if place:
        with Image.open(place) as im:
            refs.append(im.convert("RGB"))
    kw, kh = places.key_size(plan["source_width"], plan["source_height"])
    path = os.path.join(folder, f"key{k}-flux.png")
    # the feet on this frame and every foot of the shot carried back here: the later keyframes carry this one
    pts = _key_points(feet, plan, kw, kh)
    later = _key_points(shot_pts, plan, kw, kh)
    if len(later):
        later = later[(later[:, 1] >= 0) & (later[:, 1] < kh) & (later[:, 0] >= 0) & (later[:, 0] < kw)]
        pts = np.concatenate([pts, later]) if len(pts) else later

    def draw(seed, sky, with_far):
        clean = klein_edit(places.clean_prompt(words, place, sky), refs, kw, kh, seed)
        if with_far:
            clean.save(os.path.join(folder, f"key{k}-clean.png"))
            # the haze or sky above the ground, and at least FAR_MIN (a camera looking down still sees its haze),
            # but never down to where people will stand
            own = places.far_band(np.asarray(clean.convert("RGB")))
            band = min(0.45, max(places.FAR_MIN, own + 0.01))
            if reach is not None:
                band = min(band, reach - 0.05)
            # a camera looking down (no filmed sky, a thin strip of far land over the ground): Klein's own ridge stays
            drawn = (own >= places.FAR_SEEN or filmed >= places.SKY_SEEN) and band >= 0.08
            if drawn:
                clean = klein_fill_top(clean.convert("RGB").resize((kw, kh), Image.LANCZOS), band,
                                       places.far_prompt(far), seed)
            # how far down the far distance reaches, for the finishing passes (its haze, sky and crater light)
            with open(os.path.join(folder, f"key{k}-far.json"), "w", encoding="utf-8") as fh:
                json.dump({"band": round(float(band if drawn else own + 0.01), 3), "drawn": bool(drawn)}, fh)
        # Klein sometimes darkens a side edge like a vignette; carried along the camera it became a dark strip
        out = camera.edge_guard(np.asarray(clean.convert("RGB").resize((kw, kh), Image.LANCZOS)))[0]
        return out, places.floating(out, pts)

    out, lost = draw(seed, sky, bool((far or "").strip()))
    after = lost
    if lost > 0.05:
        # people standing on sky or haze: the ground goes on up there
        Image.fromarray(out).save(os.path.join(folder, f"key{k}-floating.png"))
        fixed, after = ground_where_floating(out, pts, words, seed, k, folder)
        print(f"[Video Studio] keyframe {k + 1}: {lost:.0%} of the feet on sky or haze, ground drawn there ({after:.0%})")
        if after < lost:
            out = fixed
        after = min(after, lost)
    _FEET_CHECK[k] = (lost, after)
    out = redraw_green(out, words, seed, k, folder)
    # and a softer, textured darkening toward a side (edge_guard takes only dark and flat bands): carried in as the
    # camera panned, it stood beside the side strip as a dark vertical band under a cairn
    out = camera.lift_edges(out)
    Image.fromarray(out).save(path)
    return path


@frame_task
def draw_next_key(previous, M, plan, k, words, seed, folder, first=None, M0=None, feet=None):
    """Keyframe k+1: what the camera already saw is carried along the camera track (from keyframe 1 directly where
    it can see there, M0; else from keyframe k, M: camera.between, in the plate's pixels); Klein repairs a copy and
    only the new areas past the edges are taken from it, colour-matched. Taking Klein's whole picture every time
    drifted: each edit re-encodes it, and by keyframe 6 the place had turned blue, soft and noisy.

    feet: the people's feet on this frame (plate pixels). Where someone stands above the old top edge, the ground
    goes on up there (Klein's repair, told so) instead of the smoke extend_up continues; a keyframe that leaves
    them on sky or haze is drawn again that way."""
    import numpy as np
    from . import camera
    with Image.open(previous) as im:
        prev = np.asarray(im.convert("RGB"))
    kh, kw = prev.shape[:2]
    S = np.diag([kw / plan["width"], kh / plan["height"], 1.0])
    to_key = lambda m: S @ m @ np.linalg.inv(S)  # noqa: E731
    base = None
    if first is not None and M0 is not None:
        with Image.open(first) as im:
            base = np.asarray(im.convert("RGB").resize((kw, kh), Image.LANCZOS))
    carried, valid = camera.next_key(prev, base, to_key(M), None if M0 is None else to_key(M0))
    Image.fromarray(carried).save(os.path.join(folder, f"key{k}-carried.png"))
    pts = _key_points(feet, plan, kw, kh)
    up = camera.extend_up(carried, valid)[1]
    on_top = False
    if up is not None and len(pts):
        xs = np.clip(pts[:, 0].astype(int), 0, kw - 1)
        ys = np.clip(pts[:, 1].astype(int), 0, kh - 1)
        on_top = bool((up[ys, xs] > 0.3).any())

    def draw(seed, ground):
        repaired = klein_edit(places.repair_prompt(words, 0.0 if ground else None),
                              [Image.fromarray(camera.soften_new(carried, valid))], kw, kh, seed)
        rep = np.asarray(repaired.convert("RGB").resize((kw, kh), Image.LANCZOS))
        Image.fromarray(rep).save(os.path.join(folder, f"key{k}-repair.png"))
        out = camera.edge_guard(camera.merge_repair(carried, valid, rep, extend=not ground))[0]
        return out, places.floating(out, pts)

    out, lost = draw(seed, on_top)
    after = lost
    if lost > 0.05:
        # what stands under them was carried from a keyframe that has sky there: dropped and drawn as ground (the
        # next keyframes carry from this one, not from the shot's first)
        Image.fromarray(out).save(os.path.join(folder, f"key{k}-floating.png"))
        fixed, after = ground_where_floating(out, pts, words, seed, k, folder)
        print(f"[Video Studio] keyframe {k + 1}: {lost:.0%} of the feet on sky or haze, ground drawn there ({after:.0%})")
        if after < lost:
            out = fixed
            Image.fromarray(out).save(os.path.join(folder, f"key{k}-grounded.png"))
        after = min(after, lost)
    _FEET_CHECK[k] = (lost, after)
    out = redraw_green(out, words, seed, k, folder)
    path = os.path.join(folder, f"key{k}-flux.png")
    Image.fromarray(out).save(path)
    return path


def quick_comp(video, plan, key_raw, relight, folder, words=""):
    """Preview a frame's picture: the filmed people of the first frame (RVM on the CPU, a few frames to settle it)
    over keyframe 1, lit and finished as the engine does it (without what needs time: stones, flow, embers)."""
    import numpy as np
    from . import comp, look
    rvm_path = comp.rvm_file(WEBUI_DIR)
    if not rvm_path:
        return key_raw
    frames = places.read_frames(video, plan["fps"], plan["start"], 0.5, plan["width"], plan["height"])
    if not len(frames):
        return key_raw
    matte = comp.RVM(rvm_path, gpu=False)
    for f in list(frames[:8][::-1]):
        alpha = matte(f)
    with Image.open(key_raw) as im:
        bg = np.asarray(im.convert("RGB").resize((plan["width"], plan["height"]), Image.LANCZOS))
    alpha = comp.soft((alpha >= 0.5).astype(np.uint8))
    fin = look.Finish((plan["height"], plan["width"]), plan["fps"], np.eye(3)[None], None, ("lava", "grade"), words)
    if not fin.glowing(bg[None]):
        fin.opts &= {"grade"}
    bg = fin.plate(bg, 0, people=alpha)
    out = comp.Comp(plan["height"], relight=float(relight))(frames[0], alpha, bg, light=fin.light)
    out = fin.final(out, 0, people=alpha)
    path = os.path.join(folder, "preview-comp.png")
    Image.fromarray(out).save(path)
    return path


def env_fingerprint(video, place, start, words, quality, far=""):
    return places.fingerprint(video, place, round(float(start or 0), 3), (words or "").strip(), quality,
                              (far or "").strip())


def env_words(prompt, styles):
    """The new place's words (styles applied, LoRA tags out: Klein and Wan read plain words)."""
    styled, _ = prompting.apply_styles(prompt or "", "", styles or [])
    return prompting.split_loras(styled)[0].strip()


def env_wan_prompt(words, far=""):
    # the clean plate: Wan draws the place alone (the people go back on top after)
    far = (far or "").strip().rstrip(".")
    return (f"A handheld video moving through an empty place, with no people: {words.rstrip('.')}." +
            (f" Far away: {far}." if far else "") +
            " Everything in it moves naturally while the camera moves as in the video.")


ENV_FINISH = {"Stones under the feet": "stones", "Lava crust and flow": "lava", "Heat shimmer and embers": "heat",
              "One final grade (grain, vignette)": "grade"}


def comp_rvm_file():
    from . import comp
    return comp.rvm_file(WEBUI_DIR)


def first_shot_feet(video, plan):
    """shot_feet for the first shot only (Preview a frame draws its keyframe 1 as Generate would)."""
    import numpy as np
    from . import camera
    try:
        plate = places.read_frames(video, plan["fps"], plan["start"], plan["seconds"], plan["width"], plan["height"],
                                   plan["every"])
        cuts = camera.find_cuts(plate)
        plate_n, bounds = places.plan_parts(len(plate), cuts=cuts)
        end = next((c for c in cuts if c < plate_n), plate_n)
        first = [b for b in bounds if b < end]
        track = camera.track(plate[:end])
        reach, feet, shot_pts = shot_feet(plate[:end], first, (), track)
        return reach.get(0), feet.get(0), shot_pts.get(0)
    except Exception as e:  # noqa: BLE001 - the preview still draws, as before
        print(f"[Video Studio] where the people stand: {type(e).__name__}: {e}")
        return None, None, None


def preview_environment(video, place, start, seconds, quality, prompt, styles, seed, relight=1.0, far=""):
    """Preview a frame: Klein draws the new place on the video's first frame (without the people) and the filmed
    people of that frame are put on it. Generate keeps this keyframe when the video, the words, the picture and the
    seed have not changed."""
    if not video:
        return None, status_html("error", error="Upload the video first.")
    words = env_words(prompt, styles)
    if not words:
        return None, status_html("error", error="Describe the new place in the prompt (for example: a volcano "
                                                "landscape, the stream is a river of lava).")
    if runner.busy():
        return None, status_html("error", error="A video is being made: preview after it ends.")
    err = env_fetch_helpers()
    if err:
        return None, status_html("error", error=err)
    seed = int(seed) if seed is not None and int(seed) >= 0 else random.randint(0, 2 ** 31 - 1)
    plan = env_plan(video, start, seconds, quality)
    folder = os.path.join(JOBS_DIR, "inputs", time.strftime("%Y%m%d-%H%M%S") + "-look")
    from modules.call_queue import queue_lock
    t0 = time.time()
    reach, feet, shot_pts = first_shot_feet(video, plan)
    with queue_lock:
        try:
            raw = draw_first_key(video, plan, words, place, seed, folder, far, reach=reach, feet=feet,
                                 shot_pts=shot_pts)
        except FrameCancelled:
            return None, status_html("cancelled", note="preview stopped")
    shown = quick_comp(video, plan, raw, relight, folder, words)
    _ENV_LOOK.clear()
    _ENV_LOOK[env_fingerprint(video, place, plan["start"], words, quality, far)] = (seed, raw)
    return shown, status_html("done", 1.0, elapsed=time.time() - t0,
                              note=f"the new place on the first frame (seed {seed}); Generate keeps this look")


def generate_environment(prompt, negative, seed, upscale, int8, attention, styles, auto_sound, sound_words, preset,
                         video, place, start, seconds, quality, strength, keep_people, relight, keep_sound,
                         far="", finish=None, cancelled=None, on_job=None):
    """Replace the environment: FLUX 3 Klein draws the new place on keyframes of the video, Wan 2.2 draws the clips
    between them over the video's own motion, and the filmed people go back on top (see engine/environment.py)."""
    nothing = gr.update()

    def out(status, preview=nothing, video=nothing, details=nothing, last=nothing):
        return status, preview, video, details, last

    if not video:
        yield out(status_html("error", error="Replace the environment needs the video."))
        return
    words = env_words(prompt, styles)
    if not words:
        yield out(status_html("error", error="Describe the new place in the prompt (for example: a volcano "
                                             "landscape, the stream is a river of lava)."))
        return
    if flux3_glue() is None:
        yield out(status_html("error", error="Replace the environment needs FLUX 3 Klein: it draws the new place on "
                                             "the keyframes. Get it with ⬇ Models, beside the checkpoint at the top "
                                             "of the page."))
        return
    gone = env_missing(preset)
    if gone:
        yield out(status_html("error", error="Some model files are missing: " +
                              ", ".join(os.path.basename(models.file_path(k)) for k in gone) +
                              " (download the Wan model in Models and the Replace a character files in that tab)."))
        return
    if runner.busy():
        yield out(status_html("error", error="A video is already being made (it keeps going even if this page was "
                                             "reloaded). Wait for it, press Stop, or press Show the last video."))
        return
    if models.env_helpers_missing():
        yield out(status_html("start", 0, note="downloading the people finder and matte (150 MB, once)"))
        err = env_fetch_helpers()
        if err:
            yield out(status_html("error", error=err))
            return
    plan = env_plan(video, start, seconds, quality)
    look = _ENV_LOOK.get(env_fingerprint(video, place, plan["start"], words, quality, far))
    if look and (seed is None or int(seed) < 0 or int(seed) == look[0]):
        seed = look[0]
    else:
        look = None
        seed = int(seed) if seed is not None and int(seed) >= 0 else random.randint(0, 2 ** 31 - 1)
    wan = env_wan_preset(preset)
    pr = models.PRESETS[wan]

    from modules.call_queue import queue_lock
    from . import camera
    import numpy as np
    yield out(status_html("start", 0, note="waiting for Forge to be free"))
    with runner.generation_queue(queue_lock, cancelled):
        stage_dir = os.path.join(JOBS_DIR, "inputs", time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(stage_dir, exist_ok=True)
        source = _copy_input(video, stage_dir, "video")
        place_copy = _copy_input(place, stage_dir, "place") if place else None
        t0 = time.time()
        yield out(status_html("picture", 0, note="following the camera through the video"))
        plate = places.read_frames(source, plan["fps"], plan["start"], plan["seconds"], plan["width"], plan["height"],
                                   plan["every"])
        # an edited video: each shot gets a place of its own (carried across a cut, the place stayed while the
        # filmed people jumped to the next shot, and the comp showed)
        cuts = camera.find_cuts(plate)
        plate_n, bounds = places.plan_parts(len(plate), cuts=cuts)
        cuts = [c for c in cuts if c < plate_n]
        track = camera.track(plate[:plate_n])
        for c in cuts:
            track[c] = np.eye(3)  # no camera motion across a cut
        track_path = os.path.join(stage_dir, "track.npz")
        np.savez(track_path, H=track)
        yield out(status_html("picture", 0, elapsed=time.time() - t0, note="finding where the people stand"))
        reach, feet, shot_pts = shot_feet(plate[:plate_n], bounds, cuts, track)
        _FEET_CHECK.clear()
        del plate
        count = len(bounds) - 1
        used = ((plate_n - 1) * plan["every"] + 1) / plan["fps"]
        details = (f"{MODES['environment']} | {plan['width']}x{plan['height']} | {used:.1f} s at {plan['fps']:.2f} "
                   f"fps from {plan['start']:.1f} s | " + (f"{len(cuts) + 1} shots, " if cuts else "") +
                   f"{count} part{'s' if count > 1 else ''}, {len(bounds)} keyframes (FLUX 3 Klein) | seed {seed} | {wan}")
        raws, shot = [], 0  # shot: the keyframe that starts the current shot
        for k in range(len(bounds)):
            if k == 0 and look:
                # the previewed keyframe, if no one of the shot stands on its sky (Preview checked the same feet)
                with Image.open(look[1]) as im:
                    seen = np.asarray(im.convert("RGB"))
                pts = [p for p in (feet.get(bounds[0]), shot_pts.get(bounds[0])) if p is not None and len(p)]
                pts = _key_points(np.concatenate(pts) if pts else None, plan, seen.shape[1], seen.shape[0])
                pts = pts[(pts[:, 1] >= 0) & (pts[:, 1] < seen.shape[0])]
                lost = places.floating(seen, pts)
                if lost > 0.05:
                    look = None
                else:
                    _FEET_CHECK[0] = (lost, lost)
            if k == 0 and look:
                raws.append(look[1])
                yield out(status_html("picture", 1 / len(bounds), note="keyframe 1: the previewed look"),
                          preview=look[1], details=details)
                continue
            new_shot = k > 0 and bounds[k] in cuts
            note = ("FLUX 3 Klein draws the new place on the first frame" if k == 0 else
                    f"keyframe {k + 1} of {len(bounds)}: a new shot, FLUX 3 Klein draws the place on its first frame"
                    if new_shot else
                    f"keyframe {k + 1} of {len(bounds)}: the place carried with the camera, repaired by FLUX 3 Klein")
            yield out(status_html("picture", k / len(bounds), elapsed=time.time() - t0, note=note), details=details)
            try:
                if k == 0:
                    raws.append(draw_first_key(source, plan, words, place_copy, seed, stage_dir, far,
                                               reach=reach.get(bounds[0]), feet=feet.get(bounds[0]),
                                               shot_pts=shot_pts.get(bounds[0])))
                elif new_shot:
                    shot = k
                    raws.append(draw_first_key(source, plan, words, place_copy, seed, stage_dir, far,
                                               frame=bounds[k] * plan["every"], k=k, reach=reach.get(bounds[k]),
                                               feet=feet.get(bounds[k]), shot_pts=shot_pts.get(bounds[k])))
                else:
                    raws.append(draw_next_key(raws[-1], camera.between(track, bounds[k - 1], bounds[k]), plan, k,
                                              words, seed, stage_dir, first=raws[shot],
                                              M0=camera.between(track, bounds[shot], bounds[k]),
                                              feet=feet.get(bounds[k])))
                    if os.path.isfile(os.path.join(stage_dir, f"key{k}-grounded.png")):
                        shot = k  # the ground drawn here goes on; the shot's first keyframe has sky there
            except FrameCancelled:
                yield out(status_html("cancelled", note="keyframes stopped"))
                return
            except Exception as e:  # noqa: BLE001 - shown on the page
                yield out(status_html("error", error=f"Drawing keyframe {k + 1} failed: {type(e).__name__}: {e}"))
                return
            yield out(status_html("picture", (k + 1) / len(bounds), elapsed=time.time() - t0,
                                  note=f"keyframe {k + 1} of {len(bounds)} drawn"), preview=raws[-1])
        fails = [f"keyframe {k + 1}: {a:.0%}" for k, (_, a) in sorted(_FEET_CHECK.items()) if a > 0.05]
        check = ("feet check: FAIL (" + ", ".join(fails) + " of the feet on sky)" if fails else
                 f"feet check: pass ({len(_FEET_CHECK)} keyframes" +
                 (f", {sum(1 for b, a in _FEET_CHECK.values() if b > 0.05)} grounded" if
                  any(b > 0.05 for b, _ in _FEET_CHECK.values()) else "") + ")") if _FEET_CHECK else ""
        if check:
            print(f"[Video Studio] {check}")
            details += f" | {check}"
        keys = [{"index": b, "path": places.fit_to(raw, plan["width"], plan["height"],
                                                   os.path.join(stage_dir, f"key{k}.png"))}
                for k, (b, raw) in enumerate(zip(bounds, raws))]
        ups = models.upscaler_models()
        far_info = {}  # each shot's far distance: plate frame of its first keyframe -> {band, drawn}
        for k, b in enumerate(bounds):
            f = os.path.join(stage_dir, f"key{k}-far.json")
            if (k == 0 or b in cuts) and os.path.isfile(f):
                with open(f, encoding="utf-8") as fh:
                    far_info[str(b)] = json.load(fh)
        spec = {
            "far": far_info,
            "mode": "environment", "prompt": env_wan_prompt(words, far), "negative": (negative or "").strip(),
            "words": words, "finish": [ENV_FINISH[k] for k in (finish if finish is not None else ENV_FINISH)
                                       if k in ENV_FINISH],
            "source_video": source, "source_fps": plan["fps"], "start": plan["start"], "seconds": plan["seconds"],
            "every": plan["every"], "part_frames": 40, "plate_frames": plate_n, "keyframes": keys, "cuts": cuts,
            "track": track_path, "rvm_model": comp_rvm_file(), "place_image": place_copy,
            "width": plan["width"], "height": plan["height"], "steps": int(pr["steps"]), "shift": float(pr["shift"]),
            "cfg": 1.0, "seed": seed, "int8": bool(int8), "attention": attention,
            "denoise_start_step": places.STRENGTHS.get(strength, 1), "keep_people": bool(keep_people),
            "relight": float(relight), "keep_sound": bool(keep_sound),
            "text_encoder": models.file_path(pr["text_encoder"]), "vae": models.file_path(pr["vae"]),
            "experts": [{"path": models.file_path(k), "until_sigma": s, "label": label} for k, s, label in pr["experts"]],
            "pose_detector": models.file_path("dw_det"), "pose_model": models.file_path("dw_pose"),
            "sam_model": os.path.dirname(models.file_path("sam2")),
            "cache_dir": CACHE_DIR, "output_dir": os.path.join(OUTPUT_DIR, time.strftime("%Y-%m-%d")),
            "basename": f"{time.strftime('%H%M%S')}-environment-{seed}", "model_label": wan,
            "film_model": models.film_model(), "interpolate": False,
            "upscale": {"model": ups.get(upscale.split(" ", 1)[-1]), "scale": float(upscale.split(" ", 1)[0][1:])}
            if upscale != UPSCALE_OFF else None,
        }
        os.makedirs(spec["output_dir"], exist_ok=True)
        controls = {k: v for k, v in (("cancelled", cancelled), ("on_job", on_job)) if v is not None}
        made = yield from _run_job(spec, details, out, nothing, **controls)
    if made and auto_sound and not (keep_sound and plan["has_sound"]):
        yield from _sound_after(made, (sound_words or "").strip() or words, out, nothing, details, **controls)


def step_base(base, i, count):
    return base if i == count - 1 else f"{base}-pass{i + 1}"


def _match_faces(video, faces, out, details):
    """FaceFusion puts each character's real face on their dancer, one face at a time; the video without it stays
    as -raw. Returns the video to show."""
    raw = video[:-4] + "-raw.mp4"
    os.replace(video, raw)
    for ext in (".first.png", ".last.png", ".json"):
        if os.path.isfile(video[:-4] + ext):
            shutil.copyfile(video[:-4] + ext, raw[:-4] + ext)
    work = os.path.join(JOBS_DIR, "faces-" + time.strftime("%Y%m%d-%H%M%S"))
    current, t0 = raw, time.time()
    for n, (source, position) in enumerate(faces):
        if not os.path.isfile(source):
            continue
        target = os.path.join(work, f"faces{n + 1}.mp4") if n < len(faces) - 1 else video
        proc = faceswap.start(source, current, target, position, work)
        while proc.poll() is None:
            yield out(status_html("writing", None, note=f"making face {n + 1} of {len(faces)} like the picture (FaceFusion)",
                                  elapsed=time.time() - t0))
            time.sleep(2)
        if proc.returncode != 0 or not os.path.isfile(target):
            with open(faceswap.log(work), encoding="utf-8", errors="replace") as f:
                tail = f.read()[-400:]
            if not os.path.isfile(video):
                os.replace(raw, video)
            yield out(status_html("done", 1.0, note="the faces could not be matched: " + tail), video=video)
            return video
        current = target
    yield out(status_html("done", 1.0, note="faces matched to the picture", elapsed=time.time() - t0), video=video,
              details=details + f"\nSaved: {video}\nWithout the face pass: {raw}")
    return video


def _count_picture_people(path):
    """How many people the character picture shows (the CPU, a second or two)."""
    worker = os.path.join(os.path.dirname(runner.WORKER), "find_people.py")
    with Image.open(path) as im:
        w, h = im.size
    folder = os.path.join(JOBS_DIR, "people")
    os.makedirs(folder, exist_ok=True)
    # a picture is a one-frame video to ffmpeg
    cmd = [runner.engine_python(), worker, path, "0", str(w // 2 * 2), str(h // 2 * 2),
           os.path.join(folder, "picture.png"), models.file_path("dw_det"), models.file_path("dw_pose"), path]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return int(json.loads(r.stdout.strip().splitlines()[-1])["picture_people"])
    except (ValueError, IndexError, KeyError):
        return 0


def _sound_after(video, words, out, nothing, details, cancelled=None, on_job=None):
    """Generate's own sound: MMAudio from the picture and the prompt, as a -sound copy beside the video."""
    have = sound.status()
    if not have["effects"]:
        yield out(status_html("done", 1.0, note="no sound: MMAudio is not installed"))
        return
    base = os.path.splitext(video)[0]
    target = base + "-sound.mp4"
    job = {"video": video, "out": target,
           "effects": {"on": True, "prompt": words[:300], "negative": "music, speech, talking", "seed": 0, "db": 0.0},
           "speech": {"mode": "none"}}
    try:
        if cancelled and cancelled():
            raise RuntimeError("cancelled")
        task = sound.start(job, JOBS_DIR)
        if on_job:
            on_job(task)
    except RuntimeError as e:
        yield out(status_html("done", 1.0, note=f"no sound: {e}"))
        return
    t0 = time.time()
    for ev in task.run():
        stage = ev.get("stage")
        if stage == "done":
            for ext in (".first.png", ".last.png", ".json"):
                if os.path.isfile(base + ext):
                    shutil.copyfile(base + ext, base + "-sound" + ext)
            yield out(status_html("done", 1.0, note="with AI sound", elapsed=time.time() - t0), video=target,
                      details=details + f"\nSaved with sound: {target}\nWithout sound: {video}", last=base + "-sound.last.png")
            return
        if stage in ("error", "cancelled"):
            yield out(status_html("done", 1.0, note="the video is saved; the sound failed: " + str(ev.get("error", ""))[:200]))
            return
        yield out(status_html(stage, ev.get("progress"), note="adding AI sound", elapsed=time.time() - t0, absolute=True))


def _run_job(spec, details, out, nothing, cancelled=None, on_job=None, share=None):
    """Runs a prepared job in the worker and yields UI updates until it ends. The caller holds Forge's queue.
    Returns the video, or for a preparation the worker's last event. `share`: (from, to, when the whole began), the part
    of the progress bar this job fills when several make one video."""
    runner.free_forge_memory()
    runner.make_room()
    if cancelled and cancelled():
        raise RuntimeError("cancelled")
    job = runner.start(spec)
    if on_job:
        on_job(job)
    yield out(status_html("start", 0, note=details), details=details)
    t0 = share[2] if share else time.time()
    last_preview = None
    try:
        for ev in job.run():
            stage = ev.get("stage", "")
            if stage == "done" and ev.get("prepared"):
                with job.cond:
                    while not job.ended:
                        job.cond.wait(1.0)
                runner.finish(job)
                return ev
            if stage == "done":
                video = ev.get("video")
                last = os.path.splitext(video)[0] + ".last.png"
                took = time.time() - t0
                text = details + f"\nSaved: {video}\nTook {int(took // 60)} min {int(took % 60)} s"
                yield out(status_html("done", 1.0, elapsed=took), video=video, details=text, last=last)
                # "done" arrives while the worker is still exiting (and giving its memory back); a job started in
                # that moment was refused as "already being made" (2026-10-25, the second pass of a chain)
                with job.cond:
                    while not job.ended:
                        job.cond.wait(1.0)
                runner.finish(job)
                return video
            if stage in ("error", "cancelled"):
                err = ev.get("error", "")
                if ev.get("oom"):
                    err += "\nThe card ran out of memory: choose a lower quality or a shorter video."
                trace = ev.get("trace", "")
                yield out(status_html(stage, error=(err + ("\n\n" + trace[-1500:] if trace and stage == "error" else "")) or None),
                          details=details + f"\nJob folder: {job.dir}")
                return
            p = ev.get("progress")
            frac = ev.get('overall_progress', overall(stage, p))
            if share:
                frac = share[0] + (share[1] - share[0]) * (float(p or 0) if stage == "prepare" else frac)
            elapsed = time.time() - t0
            eta = elapsed * (1 - frac) / frac if frac > 0.08 else None
            note = ev.get("note", "")
            if stage == "sampling" and ev.get("step"):
                note = f"step {ev['step']} of {ev['steps']}" + (f" | {note}" if note else "")
            preview = ev.get("preview")
            if preview and os.path.isfile(preview):
                snap = os.path.join(job.dir, f"preview_{ev.get('preview_key', ev.get('step', 0))}.png")
                if snap != last_preview:
                    try:
                        shutil.copyfile(preview, snap)
                        last_preview = snap
                    except OSError:
                        pass
            whole = bool(share) or 'overall_progress' in ev
            yield out(status_html(stage, frac if whole else p, note=note, elapsed=elapsed, eta=eta, absolute=whole),
                      preview=last_preview if preview else nothing)
    finally:
        # The page may be gone; the job keeps running in its own thread and saves its video either way. Keep Forge's
        # queue until then, so a txt2img started meanwhile does not land on a card the worker is using.
        if runner.current() is job:
            import threading
            threading.Thread(target=_hold_queue, args=(job,), daemon=True).start()


def _hold_queue(job):
    from modules.call_queue import queue_lock
    with queue_lock:
        with job.cond:
            while not job.ended:
                job.cond.wait(5.0)


def show_last():
    """The newest video in the output folder (or the one being made), for after a page reload."""
    job = runner.current()
    if job is not None:
        ev = job.latest() or {}
        return (status_html(ev.get("stage", "start"), ev.get("progress"), note="still being made; press again later"),
                gr.update(), gr.update(), gr.update())
    videos = []
    for root, _, files in os.walk(OUTPUT_DIR):
        videos += [os.path.join(root, f) for f in files if f.endswith(".mp4")]
    if not videos:
        return status_html("idle", 0, note="no video yet"), gr.update(), gr.update(), gr.update()
    video = max(videos, key=os.path.getmtime)
    last = os.path.splitext(video)[0] + ".last.png"
    return (status_html("done", 1.0, note=os.path.basename(video)), video, f"Saved: {video}",
            last if os.path.isfile(last) else "")


# Refine = a video Hires fix: the finished clip is encoded at a larger size and only the last 1 or 2 of the 4 steps
# run on it, so the motion and the composition stay and the detail is drawn again at the new resolution.
REFINE_STRENGTH = {"Light: same picture, finer detail (1 step)": 3, "Stronger: more new detail (2 steps)": 2}
REFINE_QUALITY = {"576p": 576 * 1024, "720p (clips up to 5 s)": 720 * 1280}


def refine(last_frame, rquality, rstrength, smooth, upscale, int8, attention, preset):
    nothing = gr.update()

    def out(status, preview=nothing, video=nothing, details=nothing, last=nothing):
        return status, preview, video, details, last

    if not last_frame or not last_frame.endswith(".last.png"):
        yield out(status_html("error", error="Make a video first: Refine works on the last video made here."))
        return
    base = last_frame[:-len(".last.png")]
    video, meta_path = base + ".mp4", base + ".json"
    if not (os.path.isfile(video) and os.path.isfile(meta_path)):
        yield out(status_html("error", error=f"The last video or its settings file is missing: {video}"))
        return
    if runner.busy():
        yield out(status_html("error", error="A video is already being made. Wait for it or press Stop."))
        return
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    if meta.get('backend') == 'h3':
        yield out(status_html('error', error='MiniMax-H3 Refine is not available in the linked FL2V workflow. '
                                             'Generate the shot directly with the sharper MiniMax-H3 quality instead.'))
        return
    if meta.get("parts"):
        # the whole joined video at a larger size does not fit an 8 GB card in one go
        yield out(status_html("error", error="Refine works on a single clip. A video made from several pictures is "
                                             "not refined: make it at 576p directly."))
        return
    if meta.get('backend') == 'ltx':
        chosen = preset if ltx.is_ltx(preset) else meta.get('model_label', ltx.DEFAULT_PRESET)
        if not ltx.is_ltx(chosen):
            chosen = ltx.DEFAULT_PRESET
        if models.missing(chosen) or not ltx.runtime_ready():
            yield out(status_html('error', error='Download the selected LTX model and set up its engine before refining.'))
            return
        w, h = fit_size(int(meta['width']), int(meta['height']), min(REFINE_QUALITY[rquality], 576 * 1024), 32)
        fps = int(meta.get('base_fps', 24))
        frame_count = int(meta.get('base_frames', meta['frames']))
        spec = build_job('i2v', None, None, meta.get('prompt', ''), meta.get('negative', ''),
            ltx.DEFAULT_QUALITY, (frame_count - 1) / fps, int(meta.get('seed', 0)), chosen,
            8, 2, 1, 'euler_ancestral', False, attention, w, h, smooth, upscale,
            [item for item in meta.get('loras', []) if item.get('family') == 'ltx' and os.path.isfile(item.get('path', ''))],
            next(iter(ASPECTS)))
        spec.update(init_video=video, source_audio=video if meta.get('native_audio') else None,
                    native_audio=bool(meta.get('native_audio')), denoise_start_step=6 if REFINE_STRENGTH[rstrength] == 3 else 5)
        from modules.call_queue import queue_lock
        yield out(status_html('start', 0, note='waiting for Forge to be free'))
        with queue_lock:
            yield from _run_job(spec, f'LTX refine | {w}x{h} | same motion and original audio', out, nothing)
        return
    if ltx.is_ltx(preset) or h3.is_h3(preset):
        preset = meta.get('model_label', models.DEFAULT_PRESET)
    pr = models.PRESETS[preset]
    w, h = fit_size(int(meta["width"]), int(meta["height"]), REFINE_QUALITY[rquality])
    first = meta.get("start_image") if meta.get("start_image") and os.path.isfile(meta["start_image"]) else base + ".first.png"
    last = meta.get("end_image") if meta.get("end_image") and os.path.isfile(meta["end_image"]) else base + ".last.png"
    mode = meta.get("mode", "flf2v")
    out_dir = os.path.join(OUTPUT_DIR, time.strftime("%Y-%m-%d"))
    os.makedirs(out_dir, exist_ok=True)
    ups = models.upscaler_models()
    spec = {
        "mode": mode, "prompt": meta.get("prompt", ""), "negative": meta.get("negative", ""),
        "start_image": first, "end_image": last if mode == "flf2v" else None,
        "width": w, "height": h, "frames": int(meta["frames"]), "fps": 16,
        "steps": 4, "shift": float(meta.get("shift", pr["shift"])), "cfg": 1.0, "sampler": "euler",
        "seed": int(meta.get("seed", 0)), "int8": bool(int8), "attention": attention,
        "text_encoder": models.file_path(pr["text_encoder"]), "vae": models.file_path(pr["vae"]),
        "experts": [{"path": models.file_path(k), "until_sigma": s, "label": label} for k, s, label in pr["experts"]],
        "cache_dir": CACHE_DIR, "output_dir": out_dir,
        "basename": f"{time.strftime('%H%M%S')}-refine-{os.path.basename(base)}",
        "model_label": preset, "init_video": video, "init_every": max(1, round(int(meta.get("fps", 16)) / 16)),
        "denoise_start_step": REFINE_STRENGTH[rstrength],
        "loras": [l for l in (meta.get("loras") or []) if os.path.isfile(l.get("path", ""))],
        "interpolate": bool(smooth), "film_model": models.film_model(),
        "upscale": {"model": ups.get(upscale.split(" ", 1)[-1]), "scale": float(upscale.split(" ", 1)[0][1:])}
        if upscale != UPSCALE_OFF else None,
    }
    from modules.call_queue import queue_lock
    yield out(status_html("start", 0, note="waiting for Forge to be free"))
    with queue_lock:
        details = (f"Refine of {os.path.basename(video)} | {w}x{h} | {spec['frames']} frames | "
                   f"{'1 step' if spec['denoise_start_step'] == 3 else '2 steps'}")
        yield from _run_job(spec, details, out, nothing)


SPEECH_MODES = ["No speech", "Text", "My recording"]


def add_sound(last_frame, fx_on, fx_prompt, fx_negative, fx_db, mode, text, language, voice, rec_file, rec_mic,
              start, exaggeration, speech_db, lips, seed):
    """Sound and speech on the last video: AI effects, a voice from text or a recording, lips, a mix."""
    nothing = gr.update()

    def out(status, video=nothing, details=nothing, last=nothing):
        return status, video, details, last

    if not last_frame or not last_frame.endswith(".last.png"):
        yield out(status_html("error", error="Make a video first (or press Show the last video): sound is added to the last video."))
        return
    base = last_frame[:-len(".last.png")]
    video = base + ".mp4"
    if not os.path.isfile(video):
        yield out(status_html("error", error=f"The last video is missing: {video}"))
        return
    speaking = mode != SPEECH_MODES[0]
    recording = rec_file or rec_mic
    if not fx_on and not speaking:
        yield out(status_html("error", error="Choose sound effects, speech, or both."))
        return
    if mode == "Text" and not (text or "").strip():
        yield out(status_html("error", error="Write what the character says."))
        return
    if mode == "My recording" and not recording:
        yield out(status_html("error", error="Choose a sound file or record with the microphone."))
        return
    if speaking and voice == sound.CLONE and mode == "Text" and not recording:
        yield out(status_html("error", error="To copy a voice, add a recording of it (5-15 seconds of clear speech)."))
        return
    if runner.busy() or sound.busy():
        yield out(status_html("error", error="Something is already being made. Wait for it or press Stop."))
        return
    have = sound.status()
    missing = [n for n, need in (("the voices", mode == "Text" and voice != sound.PIPER), ("the fast Hebrew voice", mode == "Text" and voice == sound.PIPER),
                                  ("MMAudio", fx_on), ("MuseTalk", speaking and lips))
               if need and not have[{"the voices": "voices", "the fast Hebrew voice": "piper", "MMAudio": "effects", "MuseTalk": "lips"}[n]]]
    if missing:
        yield out(status_html("error", error="Not installed: " + ", ".join(missing)))
        return
    stem = os.path.basename(base)
    target = os.path.join(os.path.dirname(video), f"{stem}-sound.mp4")
    n = 2
    while os.path.exists(target):
        target = os.path.join(os.path.dirname(video), f"{stem}-sound{n}.mp4")
        n += 1
    job = {"video": video, "out": target,
           "effects": {"on": bool(fx_on), "prompt": fx_prompt, "negative": fx_negative, "seed": int(seed or 0), "db": float(fx_db)},
           "speech": {"mode": {"Text": "text", "My recording": "recording"}.get(mode, "none"), "text": text, "language": language,
                      "voice": voice, "recording": recording, "exaggeration": float(exaggeration), "seed": int(seed or 0),
                      "start": float(start), "db": float(speech_db), "lips": bool(lips)}}
    task = sound.start(job, JOBS_DIR)
    t0 = time.time()
    for ev in task.run():
        stage = ev.get("stage")
        elapsed = time.time() - t0
        if stage == "done":
            made = ev["video"]
            new_base = os.path.splitext(made)[0]
            for ext in (".first.png", ".last.png", ".json"):
                if os.path.isfile(base + ext):
                    shutil.copyfile(base + ext, new_base + ext)
            yield out(status_html("done", 1.0, elapsed=elapsed, note=os.path.basename(made)), video=made,
                      details=f"Saved: {made}", last=new_base + ".last.png")
            return
        if stage in ("error", "cancelled"):
            yield out(status_html(stage, error=ev.get("error")))
            return
        yield out(status_html(stage, ev.get("progress"), note=ev.get("note", ""), elapsed=elapsed, absolute=True))


def cancel():
    if _FRAME_ACTIVE:
        from modules import shared
        _FRAME_STOP.set()
        shared.state.interrupt()
    runner.cancel_current()
    sound.cancel_current()
    return status_html("cancelled", note="stopping after the current block")


def open_folder():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    day = os.path.join(OUTPUT_DIR, time.strftime("%Y-%m-%d"))
    target = day if os.path.isdir(day) else OUTPUT_DIR
    if os.name == "nt":
        os.startfile(target)  # noqa: S606 - opens Explorer on the user's own output folder
    else:
        subprocess.Popen(["xdg-open", target])


def lora_choices(preset=None):
    paths = ltx.loras() if ltx.is_ltx(preset) else h3.loras() if h3.is_h3(preset) else models.loras()
    return [NO_LORA] + [os.path.basename(p) for p in paths]


def _preset_defaults(name):
    pr = models.PRESETS[name]
    is_ltx = ltx.is_ltx(name)
    is_h3 = h3.is_h3(name)
    fixed = is_ltx or is_h3
    qualities = ltx.QUALITY if is_ltx else h3.QUALITY if is_h3 else QUALITY
    quality_value = ltx.default_quality(name) if is_ltx else h3.DEFAULT_QUALITY if is_h3 else DEFAULT_QUALITY
    return (gr.update(value=pr['steps'], interactive=not fixed),
            gr.update(value=pr['shift'], interactive=not fixed),
            gr.update(value=pr['cfg'], interactive=not fixed), models_markdown(),
            gr.update(choices=list(qualities), value=quality_value),
            gr.update(value='euler_ancestral' if is_ltx else 'euler', interactive=not fixed),
            gr.update(visible=is_ltx), gr.update(visible=True),
            gr.update(choices=lora_choices(name), value=NO_LORA), gr.update(choices=lora_choices(name), value=NO_LORA),
            gr.update(label='Smooth motion: double the frame rate (FILM)'),
            gr.update(visible=not fixed), gr.update(visible=not fixed),
            gr.update(choices=ingredient_methods(is_ltx, is_h3), value=ING_AUTO, interactive=True),
            gr.update(visible=True, value=ingredients_models_markdown(name)), gr.update(visible=True),
            gr.update(choices=list(REFINE_QUALITY)[:1] if is_ltx else list(REFINE_QUALITY), value=next(iter(REFINE_QUALITY))),
            gr.update(visible=True), gr.update(value=0), gr.update(value=0))


def sampler_names():
    try:
        from modules import sd_samplers
        return [s.name for s in sd_samplers.visible_samplers()]
    except Exception:
        return ["Euler a", "DPM++ 2M Karras", "Euler"]


def audio_input(source, **kwargs):
    """Gradio 3 uses `source`; newer Gradio renamed it to the plural `sources`."""
    try:
        return gr.Audio(source=source, **kwargs)
    except TypeError as error:
        if "unexpected keyword argument 'source'" not in str(error):
            raise
        return gr.Audio(sources=[source], **kwargs)


def ui_event(method, *args, script=None, **kwargs):
    """Bind JavaScript on both Gradio 3 (`_js`) and newer Gradio (`js`)."""
    try:
        return method(*args, _js=script, **kwargs)
    except TypeError as error:
        if "unexpected keyword argument '_js'" not in str(error):
            raise
        return method(*args, js=script, **kwargs)


def build():
    presets = list(models.PRESETS)
    installed = models.installed_presets()
    default_preset = installed[0] if installed else models.DEFAULT_PRESET
    initial_ltx = ltx.is_ltx(default_preset)
    initial_h3 = h3.is_h3(default_preset)
    initial_settings = models.PRESETS[default_preset]
    # x1.5 turns 720x1280 into 1080x1920; the model enlarges x2 (or x4) and the frame is then scaled down.
    ups = [UPSCALE_OFF] + [f"x{s} {n}" for s in ("1.5", "2") for n in models.upscaler_models()]
    default_up = next((u for u in ups if u.startswith("x2 ") and (models.RTX_UPSCALER in u or "x2plus" in u)), UPSCALE_OFF)
    samplers = sampler_names()

    with gr.Blocks(analytics_enabled=False) as tab:
        mode = gr.Textbox(value="t2v", visible=False, elem_id="vs_mode")
        with gr.Row(elem_id="vs_main"):
            with gr.Column(scale=5, elem_id="vs_tabs_column"):
                # Quality and the kind of video on one line, the Shape card under them: video-studio.js moves both into
                # the sub-tab bar (Quality before the buttons, the card after them on a line of its own)
                quality = gr.Dropdown(list(ltx.QUALITY if initial_ltx else QUALITY),
                    value=ltx.default_quality(default_preset) if initial_ltx else DEFAULT_QUALITY, label="Quality",
                    elem_id="vs_quality", min_width=220)
                with gr.Group(elem_id="vs_create"):
                    t2v_aspect = gr.Radio(list(ASPECTS), value="9:16 portrait", label="Shape", elem_id="vs_shape")
                    seconds = gr.Slider(1, 7.5, value=5, step=0.25, label="Length (seconds)", elem_id="vs_seconds")
                    with gr.Row(elem_id="vs_toggles"):
                        smooth = gr.Checkbox(value=True, label='Smooth motion: double the frame rate (FILM)',
                                             elem_id="vs_smooth")
                        auto_sound = gr.Checkbox(value=True, label="Add AI sound automatically (MMAudio, about 1.5 min)",
                                                 elem_id="vs_auto_sound")
                # ids let javascript/video-studio.js open a sub-tab by name (the 🎬 button, Continue)
                with gr.Tabs(elem_id="vs_mode_tabs"):
                    with gr.Tab(MODES["t2v"], id="t2v", elem_id="vs_tab_t2v") as text_tab:
                        # its note and "the opening picture" are at the bottom of the column (#vs_t2v_extras)
                        gr.HTML("", elem_classes=["vs-empty-tab"])
                    with gr.Tab(MODES["i2v"], id="i2v", elem_id="vs_tab_i2v") as image_tab:
                        # One picture starts the video; ➕ adds a last frame, then more pictures for a longer video.
                        # All six exist from the start and are shown as they are added.
                        pictures, picture_rows = [], []
                        for row in range(MAX_PICTURES // 2):
                            with gr.Row(visible=row == 0) as picture_row:
                                for k in (2 * row, 2 * row + 1):
                                    pictures.append(gr.Image(label=picture_label(k, 1), type="filepath", height=360,
                                                             elem_id=f"vs_picture{k + 1}", visible=k == 0))
                            picture_rows.append(picture_row)
                        with gr.Row():
                            add_picture = gr.Button("➕ Last frame", size="sm", elem_id="vs_add_picture")
                            remove_picture = gr.Button("✕ Remove the last picture", size="sm", visible=False)
                            reverse_pictures = gr.Button("⇄ Reverse the order", size="sm", visible=False)
                        picture_count = gr.Number(value=1, precision=0, visible=False, label="Pictures in use",
                                                  elem_id="vs_picture_count")
                        pictures_md = gr.Markdown(pictures_note(1))
                        with gr.Column(visible=False) as parts_box:
                            part_prompts = [gr.Textbox(label=f"Part {k + 1}: from picture {k + 1} to picture {k + 2}",
                                                       lines=2, visible=False, elem_id=f"vs_part{k + 1}",
                                                       placeholder="What happens in this part (empty: the prompt below)")
                                            for k in range(MAX_PICTURES - 1)]
                        _take_over_send_to_video(pictures[0])
                    with gr.Tab(MODES["ingredients"], id="ingredients", elem_id="vs_tab_ingredients") as ingredients_tab:
                        gr.Markdown(elem_classes=["vs-hint"], value="Up to four pictures of who and what is in the video - people, a pet, an object, a "
                                    "place, or a whole character sheet - and the prompt says what happens; the video "
                                    "keeps their looks (like Flow's Ingredients). Name them in the prompt: \"the woman "
                                    "(picture 1) pours coffee into the red cup (picture 2) in the kitchen (picture 3)\". "
                                    "The shape is the Shape at the top.")
                        ing_method = gr.Radio(ingredient_methods(initial_ltx, initial_h3), value=ING_AUTO,
                                              interactive=True, label="How the ingredients are used",
                                              info='Automatic can use an installed FLUX 3 model without changing your checkpoint. Native LTX is slower and needs more RAM; describe the references and target scene separately.',
                                              elem_id="vs_ingredients_method")
                        ingredients = []
                        with gr.Row():
                            for k in range(MAX_INGREDIENTS):
                                ingredients.append(gr.Image(label=f"Ingredient {k + 1}", type="filepath", height=240,
                                                            elem_id=f"vs_ingredient{k + 1}"))
                        gr.HTML('<div class="fm-card" data-group="flux3" data-why="It draws the first frame from your '
                                'ingredients, the best way to keep them exact."></div>')  # filled by sd-forge-models
                        with gr.Row():
                            ing_models = gr.Markdown(ingredients_models_markdown(default_preset))
                            ing_download = gr.Button('Download missing Ingredients models', size="sm")
                    # everything that changes a filmed video, under one tab (2026-12-12)
                    with gr.Tab("Replace video", id="replace_video", elem_id="vs_tab_replace_video"):
                        with gr.Group(elem_id="vs_rv_setup"):
                            rv_engine = gr.Radio(list(replace.ENGINES), value=default_engine(), label="Made with",
                                                 elem_id="vs_rv_engine")
                            # ui-config.json would keep the first start's choice for good: it follows what is installed
                            rv_engine.do_not_save_to_config = True
                            gr.Markdown(replace.LICENSE, elem_id="vs_rv_license")
                            with gr.Row(elem_id="vs_rv_h3"):
                                rv_quality = gr.Radio(list(replace.QUALITY), value=next(iter(replace.QUALITY)),
                                                      label="Quality of the new video", elem_id="vs_rv_quality")
                                rv_speed = gr.Radio(list(replace.SPEED), value=next(iter(replace.SPEED)),
                                                    label="Speed (Turbo Fusion LoRA)", elem_id="vs_rv_speed")
                            with gr.Row(elem_id="vs_rv_files"):
                                rv_models = gr.Markdown(missing_markdown("swap"))
                                rv_download = gr.Button("Download the missing files", size="sm", elem_id="vs_rv_download",
                                                        visible=download_shown())
                        with gr.Tabs(elem_id="vs_replace_tabs"):
                            with gr.Tab(MODES["replace"], id="replace", elem_id="vs_tab_replace") as replace_tab:
                                gr.Markdown(elem_classes=["vs-hint"], value="The person in your video becomes the character in your picture: the motion, the "
                                            "face's expressions, the camera and the background stay. A picture "
                                            "of several people: choose one, or 'Everyone in the picture'. The prompt is optional: "
                                            "how the character looks (clothes, hair) helps; never a dance style or an "
                                            "occasion (waltz, wedding): the model dresses the character for it.")
                                with gr.Row():
                                    rep_video = gr.Video(label="Video", elem_id="vs_rep_video", height=360)
                                    rep_char = gr.Image(label="The new character (best: whole body, plain background)",
                                                        type="filepath", elem_id="vs_rep_char", height=360)
                                # the character's views, sent from Characters (its drawn views): front, side and back
                                rep_views = gr.Textbox(elem_id="vs_rep_views", elem_classes=["vs-hidden"], show_label=False)
                                with gr.Column(visible=False, elem_id="vs_rep_views_box") as rep_views_box:
                                    rep_views_html = gr.HTML(elem_id="vs_rep_views_html")
                                    with gr.Row():
                                        rep_match = gr.Checkbox(value=True, elem_id="vs_rep_match",
                                                                label="Each part of the video gets the view that matches the "
                                                                      "way the person faces (front, side, back)")
                                        rep_views_clear = gr.Button("✕ Don't use the views", size="sm", elem_id="vs_rep_views_clear")
                                with gr.Row():
                                    rep_start = gr.Number(value=0, label="Start at (seconds)", precision=3, elem_id='vs_rep_start')
                                    rep_seconds = gr.Slider(.001, 30, value=5, step=.001, label="Length to replace (seconds)", elem_id='vs_rep_seconds')
                                    rep_people = gr.Button("Find the people", size="sm")
                                with gr.Row():
                                    rep_marked = gr.Image(label="People found (numbered from the left): the video, then the picture",
                                                          interactive=False,
                                                          height=260)
                                    with gr.Column():
                                        rep_person = gr.Dropdown(["1"], value="1", label="Person to replace")
                                        rep_char_person = gr.Dropdown(["1"], value="1", label="Person in the picture")
                                        rep_quality = gr.Dropdown(list(REPLACE_QUALITY), value=next(iter(REPLACE_QUALITY)),
                                                                  label="Quality of the replacement",
                                                                  elem_id="vs_rep_quality")
                                        rep_fps = gr.Dropdown(["16", "24"], value="16", label="Frames per second",
                                                              elem_id="vs_rep_fps")
                                rep_who = gr.Radio(WHO, value=WHO[0], label="Who becomes whom")
                                # More characters (2026-11-16): a picture each, for another person of the video; one pass each,
                                # every pass working on the one before, like 'Everyone in the picture'.
                                rep_more = []
                                with gr.Accordion("More characters: replace several people of the video", open=False,
                                                  elem_id="vs_rep_more"):
                                    gr.Markdown("The picture above replaces *Person to replace*, described by the main prompt. "
                                                "Add a picture for each other person (press **Find the people** for their "
                                                "numbers) and **describe how it looks**: hair, face, clothes, colours. MiniMax-H3 "
                                                "draws them all in one run; Wan 2.2 takes one more pass for each.")
                                    with gr.Row():
                                        for k in range(MORE_CHARACTERS):
                                            with gr.Column(min_width=160):
                                                rep_more.append(gr.Image(label=f"Character {k + 2}", type="filepath", height=220,
                                                                         elem_id=f"vs_rep_char{k + 2}"))
                                                rep_more.append(gr.Dropdown(["-"] + [str(i) for i in range(1, 9)], value="-",
                                                                            label=f"Character {k + 2} becomes person",
                                                                            elem_id=f"vs_rep_char{k + 2}_person"))
                                                rep_more.append(gr.Textbox(label=f"Describe character {k + 2}", lines=3,
                                                                           elem_id=f"vs_rep_char{k + 2}_words",
                                                                           placeholder="e.g. a green furry wizard with a long "
                                                                                       "beard, a purple pointed hat and a brown robe"))
                                with gr.Row():
                                    rep_mask = gr.Radio(list(MASK_SHAPES), value=next(iter(MASK_SHAPES)), label="Area redrawn",
                                                    elem_id="vs_rep_mask")
                                with gr.Row():
                                    rep_keep = gr.Checkbox(value=True, label="Keep the video's own sound")
                                    rep_relight = gr.Checkbox(value=True, label="Light the character like the scene (relight LoRA)",
                                                          elem_id="vs_rep_relight")
                                    rep_steps = gr.Slider(4, 10, value=6, step=1, label="Steps of the replacement",
                                                      elem_id="vs_rep_steps")
                                rep_faces = gr.Checkbox(value=False, interactive=faceswap.available(), elem_id="vs_rep_faces",
                                                        label="Also swap in the face of the picture (FaceFusion, several minutes)",
                                                        info="Only for photographs whose face did not come out close enough. "
                                                             "Leave off for drawn or 3D characters.")
                                with gr.Row(elem_id="vs_rep_wan_files"):
                                    rep_models = gr.Markdown(replace_models_markdown())
                                    rep_download = gr.Button("Download the missing files", size="sm")
                            with gr.Tab(MODES["environment"], id="environment", elem_id="vs_tab_environment") as environment_tab:
                                gr.Markdown(elem_classes=["vs-hint"], value=(
                                    "The people in your video stay as filmed; the place around them becomes a new one. **Describe the "
                                    "new place in the prompt**: the ground, what is behind and the sky (*a sunny tropical beach, "
                                    "white sand, turquoise sea and palm trees behind*), or add a picture of it. MiniMax-H3 draws "
                                    "the place around the people and puts its light and shadows on them. **Wan 2.2** is the long "
                                    "way, for a glowing place such as lava: FLUX 3 Klein keyframes, finishing passes (stones under "
                                    "the feet, heat, embers) and **Preview a frame**."))
                                gr.HTML('<div class="fm-card" data-group="flux3" data-why="Only the Wan 2.2 way needs it: it draws '
                                        'the new place."></div>')  # filled by sd-forge-models
                                with gr.Row():
                                    env_video = gr.Video(label="Video", elem_id="vs_env_video", height=360)
                                    env_look = gr.Image(label="The new place on the first frame", interactive=False,
                                                        elem_id="vs_env_look", height=360)
                                with gr.Row(elem_id="vs_env_timing"):
                                    env_start = gr.Number(value=0, label="From (seconds)", precision=3, elem_id="vs_env_start")
                                    env_seconds = gr.Slider(1, ENV_MAX_SECONDS, value=10, step=.001,
                                                            label="Seconds of the video to change", elem_id="vs_env_seconds")
                                    env_preview = gr.Button("Preview a frame", size="sm", elem_id="vs_env_preview")
                                with gr.Row(elem_id="vs_env_options"):
                                    env_place = gr.Image(label="A picture of the new place (optional)", type="filepath",
                                                         elem_id="vs_env_place", height=220)
                                    with gr.Column():
                                        env_strength = gr.Radio(list(places.STRENGTHS), value=places.DEFAULT_STRENGTH,
                                                                label="How much of the place changes", elem_id="vs_env_strength")
                                        env_quality = gr.Dropdown(list(ENV_QUALITY), value=next(iter(ENV_QUALITY)),
                                                                  label="Quality of the new place", elem_id="vs_env_quality")
                                        env_relight = gr.Slider(0, 2, value=1, step=.1,
                                                                label="The new place's light on the people",
                                                                elem_id="vs_env_relight")
                                env_people = gr.Radio(list(replace.PEOPLE), value=next(iter(replace.PEOPLE)),
                                                      label="The people", elem_id="vs_env_people")
                                env_sharp = gr.Checkbox(value=True, elem_id="vs_env_sharp",
                                                        label="Draw the new place again, sharp (SeedVR2; MiniMax-H3 "
                                                              "only, +1.5 to 2 minutes per second of video)")
                                env_far = gr.Textbox(label="Far away (optional): what shows in the distance", lines=1,
                                                     elem_id="vs_env_far",
                                                     placeholder="a huge volcano erupting, glowing lava falls down its "
                                                                 "dark slopes")
                                env_finish = gr.CheckboxGroup(list(ENV_FINISH), value=list(ENV_FINISH),
                                                              label="Finishing (on a glowing place: lava, fire)",
                                                              elem_id="vs_env_finish")
                                with gr.Row():
                                    env_keep_people = gr.Checkbox(value=True, elem_id="vs_env_keep_people",
                                                                  label="Keep the filmed people (cut out and put back on top)")
                                    env_keep_sound = gr.Checkbox(value=True, label="Keep the filmed sound",
                                                                 elem_id="vs_env_keep_sound")
                            with gr.Tab(MODES["object"], id="object", elem_id="vs_tab_object") as object_tab:
                                gr.Markdown(elem_classes=["vs-hint"], value=(
                                    "Change one thing in your video: **replace** it (a coat, a cup, a car), **add** "
                                    "something new (a hat, a bicycle by the wall) or **remove** it. Add the video, paint "
                                    "over the thing on the frame, and describe the new one in the prompt or add its "
                                    "picture. The thing is followed through the video (SAM 2.1), and everything outside "
                                    "it stays as filmed."))
                                with gr.Row():
                                    obj_video = gr.Video(label="Video", elem_id="vs_obj_video", height=360)
                                    obj_frame = gr.Image(label="Paint over the object, or over the place for a new one",
                                                         tool="sketch", type="pil", source="upload", image_mode="RGB",
                                                         brush_radius=24, brush_color="#ff2d78", elem_id="vs_obj_frame", height=360)
                                obj_action = gr.Radio(list(replace.ACTIONS), value=next(iter(replace.ACTIONS)),
                                                      label="What to do", elem_id="vs_obj_action")
                                with gr.Row(elem_id="vs_obj_find_row"):
                                    obj_take = gr.Radio(["Automatic", "Only what I painted"], value="Automatic", label="Take",
                                                        elem_id="vs_obj_take")
                                    obj_find = gr.Button("Show what is found", size="sm", elem_id="vs_obj_find")
                                obj_found = gr.Image(label="Found under the paint (numbered: choose one in Take)", visible=False,
                                                     interactive=False, height=300, elem_id="vs_obj_found")
                                with gr.Row():
                                    obj_start = gr.Number(value=0, label="Start at (seconds)", precision=3, elem_id="vs_obj_start")
                                    obj_seconds = gr.Slider(.5, 30, value=5, step=.001, label="Length to change (seconds)",
                                                            elem_id="vs_obj_seconds")
                                with gr.Row():
                                    obj_picture = gr.Image(label="A picture of the new object (optional)", type="filepath",
                                                           elem_id="vs_obj_picture", height=220)
                                    with gr.Column():
                                        obj_old = gr.Textbox(label="What is painted over now (optional, helps)", lines=1,
                                                             elem_id="vs_obj_old", placeholder="the woman's brown coat")
                                        obj_keep = gr.Checkbox(value=True, label="Keep the video's own sound", elem_id="vs_obj_keep")
                    with gr.Tab(MODES['ltx_audio'], id='ltx_audio', elem_id='vs_tab_ltx_audio') as audio_tab:
                        gr.Markdown(elem_classes=['vs-hint'], value='LTX: animate a picture to your audio. Speech and singing drive the video. '
                                    'An LTX model is selected automatically. Add the picture and recording, then describe the scene. '
                                    'The recording sets the video length; longer recordings use consecutive short parts. '
                                    'The picture sets the shape within the selected quality. The original audio is preserved in the result.')
                        with gr.Row():
                            ltx_picture = gr.Image(label='Talking picture', type='filepath', height=320, elem_id='vs_ltx_picture')
                            ltx_recording = gr.Audio(label='Driving audio', type='filepath', elem_id='vs_ltx_audio')
                prompt = gr.Textbox(label="Prompt: what happens in the video", lines=4, elem_id="vs_prompt",
                                    placeholder="Describe the motion and the camera, in English, e.g. 'The man stands up, "
                                                "catches a suit thrown to him and walks into the next room.'")
                with gr.Row(elem_id="vs_styles_row"):
                    styles = gr.Dropdown(prompting.style_names(), value=[], multiselect=True, label="Styles",
                                         elem_id="vs_styles", scale=6)
                    styles_refresh = gr.Button("Refresh styles", size="sm", elem_id="vs_styles_refresh", scale=1, min_width=90)
                    styles_apply = gr.Button("Write into the prompt", size="sm", elem_id="vs_styles_apply", scale=1, min_width=90)
                # everything a creator does not need to see every time
                with gr.Accordion("Advanced settings", open=False, elem_id="vs_advanced"):
                    with gr.Row():
                        seed = gr.Number(value=-1, label="Seed (-1 random)", precision=0, elem_id="vs_seed")
                        t2v_sampler = gr.Dropdown(samplers, value=samplers[0] if samplers else None,
                                                  label="Sampler for the picture", elem_id="vs_picture_sampler")
                    with gr.Row():
                        upscale = gr.Dropdown(ups, value=default_up, label="Enlarge the video", elem_id="vs_upscale")
                        sound_words = gr.Textbox(label="Sound: what is heard (plain English; empty: the prompt and the picture)",
                                                 lines=1, scale=2, placeholder="explosions, fire roaring, debris falling")
                    native_audio = gr.Checkbox(value=True, visible=initial_ltx, label='LTX synchronized sound',
                        info='Generate sound together with the video. This takes priority over automatic MMAudio.', elem_id='vs_ltx_native_audio')
                    negative = gr.Textbox(label="Negative prompt (used only when CFG is above 1)", lines=2)
                    with gr.Row():
                        steps = gr.Slider(2, 12, value=initial_settings['steps'], step=1, label="Steps", interactive=not initial_ltx)
                        shift = gr.Slider(1, 12, value=initial_settings['shift'], step=0.5, label="Shift", interactive=not initial_ltx)
                        cfg = gr.Slider(1, 6, value=initial_settings['cfg'], step=0.1, label="CFG", interactive=not initial_ltx)
                    with gr.Row():
                        sampler = gr.Dropdown(["euler", "lcm", "euler_ancestral"], value='euler_ancestral' if initial_ltx else 'euler',
                                               label="Sampler", interactive=not initial_ltx)
                        attention = gr.Dropdown(["auto", "sage", "sdpa"], value="auto", label="Attention", visible=not initial_ltx)
                        int8 = gr.Checkbox(value=True, label="Fast int8 math (about 1.5x faster)", visible=not initial_ltx)
                    with gr.Row():
                        width = gr.Number(value=0, label="Width (0: from quality)", precision=0, elem_id='vs_width')
                        height = gr.Number(value=0, label="Height (0: from quality)", precision=0, elem_id='vs_height')
                    with gr.Accordion("LoRA", open=False):
                        with gr.Row():
                            lora1 = gr.Dropdown(lora_choices(default_preset), value=NO_LORA, label="LoRA 1")
                            lora1_w = gr.Slider(-2, 2, value=1.0, step=0.05, label="Strength 1")
                        with gr.Row():
                            lora2 = gr.Dropdown(lora_choices(default_preset), value=NO_LORA, label="LoRA 2")
                            lora2_w = gr.Slider(-2, 2, value=1.0, step=0.05, label="Strength 2")
                        gr.Markdown('LoRAs follow the selected video model. Wan: models/VideoStudio/loras or models/Lora/wan. '
                                    'LTX: models/VideoStudio/ltx/loras or models/Lora/ltx. '
                                    'Wan high/low pairs are loaded together. `<lora:name:1>` in a prompt or style also works.')
                        lora_refresh = gr.Button("Refresh list", size="sm")
                    with gr.Accordion("Save the prompt as a style", open=False):
                        style_name = gr.Textbox(label="Style name", lines=1, max_lines=1)
                        style_save = gr.Button("Save style", size="sm")
                        gr.Markdown("Saved in Forge's own styles list (the txt2img one too). A style can carry a LoRA: "
                                    "`<lora:file name:1>, trigger words`. In Video Studio a tag that names a Wan LoRA loads it "
                                    "(both halves of a high/low pair); the trigger words stay in the prompt.")
                with gr.Accordion("Models", open=not installed):
                    gr.Markdown('Choose Wan, LTX, or MiniMax-H3. Model selection loads efficient defaults automatically. '
                                'Replace video chooses between MiniMax-H3 and Wan 2.2 in its own tab, and Phantom uses its dedicated Wan model. '
                                'Ingredients draws one first frame of all the pictures with an installed FLUX 3 Klein (the image checkpoint '
                                'stays as chosen), then the chosen video model animates it; without FLUX 3 it uses Phantom.')
                    models_md = gr.Markdown(models_markdown())
                    with gr.Row():
                        download = gr.Button("Download and set up this model", size="sm", variant="primary",
                                             elem_id="vs_model_setup")
                        engine = gr.Button("Set up the fast engine", size="sm")
                        ltx_engine = gr.Button('Set up LTX engine', size='sm', elem_id='vs_ltx_setup')
                        h3_engine = gr.Button('Set up MiniMax-H3 engine', size='sm', elem_id='vs_h3_setup')
                        refresh = gr.Button("Refresh", size="sm")
                with gr.Group(elem_id="vs_t2v_extras"):
                    gr.Markdown(elem_classes=["vs-hint"], value="Write what happens in the prompt above and press Generate. Behind the scenes the "
                                "opening picture is written from your words and drawn by FLUX 3 Klein, then the "
                                "video model (Wan, LTX, or MiniMax-H3) animates it.")
                    with gr.Accordion("Advanced: the opening picture", open=False) as picture_controls:
                        frame_by = gr.Dropdown(list(FRAME_CHOICES), value=FRAME_FLUX, label="Who draws it",
                                               elem_id="vs_frame_by")
                        t2v_picture_prompt = gr.Textbox(label="Picture prompt (empty: written from the video prompt)",
                                                        lines=2, elem_id="vs_first_frame")
                        with gr.Row():
                            t2v_steps = gr.Slider(1, 60, value=25, step=1,
                                                  label="Picture steps (the selected checkpoint)")
                            t2v_cfg = gr.Slider(1, 15, value=6, step=0.5, label="Picture CFG (the selected checkpoint)")
            with gr.Column(scale=4, elem_id="vs_side"):
                # the video model as picture buttons (video-studio.js puts a picture and a short name on each choice;
                # data-installed tells it which ones are not downloaded yet)
                with gr.Group(elem_id="vs_models_box"):
                    preset = gr.Radio(presets, value=default_preset, label="Model", elem_id="vs_model")
                    gr.HTML(f"<div id='vs_installed' data-installed='{html.escape(json.dumps(installed))}'></div>",
                            elem_classes=["vs-installed"])
                # one window: the picture made so far while it works (with the frog and how long is left), the video
                # when it is done
                with gr.Group(elem_id="vs_stage"):
                    video = gr.Video(label="Video", elem_id="vs_video", interactive=False, height=460)
                    preview = gr.Image(label="Preview (middle frame while it is made)", interactive=False, height=460,
                                       elem_id="vs_preview", show_label=False)
                # one button: Generate, and Stop while a video is being made (video-studio.js swaps them)
                with gr.Row(elem_id="vs_go_row"):
                    go = gr.Button("Generate video", variant="primary", elem_id="vs_generate")
                    stop = gr.Button("Stop", variant="stop", elem_id="vs_stop")
                status = gr.HTML(status_html("idle", 0), elem_id="vs_status")
                with gr.Row(elem_id="vs_actions"):
                    cont = gr.Button("Continue from the last frame", size="sm", elem_id="vs_continue")
                    show = gr.Button("Show the last video", size="sm", elem_id="vs_show_last")
                    folder = gr.Button("Open the output folder", size="sm", elem_id="vs_open_folder")
                last_frame = gr.Textbox(visible=False)
                with gr.Accordion("Details", open=False, elem_id="vs_details_box"):
                    details = gr.Textbox(label="Details", lines=3, interactive=False, show_label=False)
                with gr.Accordion("Refine the last video: same motion, sharper", open=False):
                    with gr.Row():
                        rquality = gr.Dropdown(list(REFINE_QUALITY)[:1] if initial_ltx else list(REFINE_QUALITY),
                                              value=next(iter(REFINE_QUALITY)), label="Refine to")
                        rstrength = gr.Dropdown(list(REFINE_STRENGTH), value=next(iter(REFINE_STRENGTH)), label="Strength")
                    gr.Markdown("Make takes quickly at 480p; when you like one, refine it here. The clip is drawn again "
                                "at the larger size from its own frames, keeping the motion.")
                    rgo = gr.Button("Refine the last video", variant="primary", size="sm", elem_id="vs_refine_go")
                with gr.Accordion("Sound and speech for the last video", open=False):
                    with gr.Row():
                        fx_on = gr.Checkbox(value=True, label="AI sound effects from the picture (MMAudio)")
                        fx_db = gr.Slider(-24, 6, value=-6, step=1, label="Effects volume (dB)")
                    fx_prompt = gr.Textbox(label="What is heard (plain English words; empty: from the picture alone)",
                                           placeholder="waves on a beach, footsteps on sand", lines=1)
                    fx_negative = gr.Textbox(value="music, speech, talking", label="Sounds not wanted", lines=1)
                    speech_mode = gr.Radio(SPEECH_MODES, value=SPEECH_MODES[0], label="Speech")
                    speech_text = gr.Textbox(label="What the character says", lines=3, elem_id="vs_speech_text")
                    voices = sound.voice_choices()
                    with gr.Row():
                        speech_lang = gr.Dropdown(list(sound.LANGUAGES), value="Hebrew", label="Language")
                        speech_voice = gr.Dropdown(voices, value=voices[0] if voices else None, label="Voice")
                    with gr.Row():
                        rec_file = audio_input("upload", type="filepath", label="Recording: a sound file")
                        rec_mic = audio_input("microphone", type="filepath", label="Recording: the microphone")
                    gr.Markdown("A recording is either what the character says (Speech: My recording) or, with the "
                                "voice 'Copy the voice of my recording', the voice the text is spoken in.")
                    with gr.Row():
                        speech_start = gr.Slider(0, 30, value=0.5, step=0.1, label="Speech starts at (seconds)")
                        speech_exag = gr.Slider(0.25, 1.0, value=0.5, step=0.05, label="Expressiveness")
                        speech_db = gr.Slider(-12, 6, value=0, step=1, label="Voice volume (dB)")
                    with gr.Row():
                        lips = gr.Checkbox(value=True, label="Move the lips to the words (MuseTalk)")
                        sound_seed = gr.Number(value=0, label="Sound seed", precision=0)
                    sgo = gr.Button("Add sound", variant="primary", size="sm", elem_id="vs_sound_go")

        inputs = [mode, picture_count] + pictures + part_prompts + [
                  t2v_aspect, t2v_picture_prompt, t2v_steps, t2v_cfg, t2v_sampler,
                  prompt, negative, quality, seconds, seed, preset, steps, shift, cfg, sampler, int8, attention,
                  width, height, smooth, upscale, lora1, lora1_w, lora2, lora2_w, styles, auto_sound, sound_words,
                  rep_video, rep_char, rep_person, rep_start, rep_seconds, rep_quality, rep_fps, rep_mask, rep_keep,
                  rep_steps, rep_relight, rep_char_person, rep_who, rep_faces] + ingredients + [ing_method, ltx_picture, ltx_recording, native_audio, frame_by] + rep_more + [
                  env_video, env_place, env_start, env_seconds, env_quality, env_strength, env_keep_people, env_relight,
                  env_keep_sound, env_far, env_finish, rep_views, rep_match,
                  rv_engine, rv_quality, rv_speed, env_people, obj_video, obj_frame, obj_start, obj_seconds, obj_action,
                  obj_picture, obj_old, obj_keep, obj_take, env_sharp]

        def show_views(value):
            shown = character_views_html(value)
            return gr.update(visible=bool(shown)), shown

        rep_views.change(show_views, inputs=[rep_views], outputs=[rep_views_box, rep_views_html], queue=False)
        rep_views_clear.click(lambda: "", outputs=[rep_views], queue=False)
        rep_char.upload(lambda: "", outputs=[rep_views], queue=False)  # a new picture: the views were another's

        def start_ingredients_download(name):
            models.DOWNLOADS.start(models.ingredients_missing())
            error = models.DOWNLOADS.status().get('error')
            return ingredients_models_markdown(name) + (' ' + error if error else " Downloading…")

        ing_download.click(start_ingredients_download, inputs=[preset], outputs=[ing_models], queue=False)
        ui_event(go.click, _guarded(generate), inputs=inputs, outputs=[status, preview, video, details, last_frame],
                 script="videoStudioSubmit")
        rgo.click(_guarded(refine), inputs=[last_frame, rquality, rstrength, smooth, upscale, int8, attention, preset],
                  outputs=[status, preview, video, details, last_frame])
        stop.click(cancel, outputs=[status], queue=False)

        def refresh_styles():
            try:
                from modules import shared
                shared.prompt_styles.reload()
            except Exception:
                pass
            return gr.update(choices=prompting.style_names())

        def write_styles(text, chosen):
            styled, _ = prompting.apply_styles(text or "", "", chosen or [])
            return styled, []

        def save_style_click(name, text, neg):
            try:
                saved = prompting.save_style(name, text, neg)
            except Exception as e:  # noqa: BLE001 - shown on the page
                return gr.update(), status_html("error", error=str(e))
            return gr.update(choices=prompting.style_names()), status_html("done", 1.0, note=f"style saved: {saved}")

        styles_refresh.click(refresh_styles, outputs=[styles], queue=False)
        styles_apply.click(write_styles, inputs=[prompt, styles], outputs=[prompt, styles], queue=False)
        style_save.click(save_style_click, inputs=[style_name, prompt, negative], outputs=[styles, status], queue=False)
        sgo.click(_guarded_sound(add_sound),
                  inputs=[last_frame, fx_on, fx_prompt, fx_negative, fx_db, speech_mode, speech_text, speech_lang,
                          speech_voice, rec_file, rec_mic, speech_start, speech_exag, speech_db, lips, sound_seed],
                  outputs=[status, video, details, last_frame])
        show.click(show_last, outputs=[status, video, details, last_frame], queue=False)
        # The number of pictures is the one thing the buttons change, and what is shown follows it (a preset that sets
        # it shows the same). All of it runs in the page: Gradio skips an event that is still waiting for the server's
        # answer to its last run, so with server events a quick second click on ➕ was lost.
        ui_event(picture_count.change, fn=None, script="videoStudioPictureLayout", inputs=[picture_count],
                 outputs=pictures + picture_rows + [add_picture, remove_picture, reverse_pictures,
                                                    pictures_md, parts_box] + part_prompts + [seconds])
        ui_event(add_picture.click, fn=None, script="videoStudioAddPicture", inputs=[picture_count], outputs=[picture_count])
        ui_event(remove_picture.click, fn=None, script="videoStudioRemovePicture", inputs=[picture_count],
                 outputs=[picture_count] + pictures + part_prompts)
        ui_event(reverse_pictures.click, fn=None, script="videoStudioReversePictures",
                 inputs=[picture_count] + pictures + part_prompts, outputs=pictures + part_prompts)
        folder.click(open_folder, queue=False)
        # a new clip from the last frame: one picture, the others cleared
        ui_event(cont.click, lambda p: [p if p and os.path.isfile(p) else None] + [None] * (MAX_PICTURES - 1) + [1],
                 inputs=[last_frame], outputs=pictures + [picture_count], script="videoStudioToImageTab", queue=False)
        lora_refresh.click(lambda name: (gr.update(choices=lora_choices(name)), gr.update(choices=lora_choices(name))), inputs=[preset],
                           outputs=[lora1, lora2], queue=False)

        def preset_defaults(name):
            return _preset_defaults(name)

        preset_event = preset.change(preset_defaults, inputs=[preset], outputs=[steps, shift, cfg, models_md, quality, sampler,
                      native_audio, picture_controls, lora1, lora2, smooth, int8, attention,
                      ing_method, ing_models, ing_download, rquality, t2v_sampler, width, height], queue=False)
        dimensions_in = [mode, pictures[0], ltx_picture, rep_video, quality, preset, rep_quality]
        for event in [pictures[0].change, ltx_picture.change, rep_video.change, quality.change, rep_quality.change]:
            ui_event(event, source_dimensions, inputs=dimensions_in, outputs=[width, height],
                     script='videoStudioMediaInputs', queue=False)
        ui_event(preset_event.then, source_dimensions, inputs=dimensions_in, outputs=[width, height],
                 script='videoStudioMediaInputs', queue=False)
        length_in = [mode, ltx_recording, seconds]
        ui_event(ltx_recording.change, source_length, inputs=length_in, outputs=[seconds],
                 script='videoStudioMediaInputs', queue=False)
        # Uploading a different driving video starts at its beginning and covers its full duration.
        def next_person(k, first, *chosen):
            """The person a newly added character replaces, when none was chosen: the next one from the left."""
            if str(chosen[k]).isdigit():
                return gr.update()
            taken = {str(first), *map(str, chosen)}
            return next(str(n) for n in range(1, 9) if str(n) not in taken)

        for k in range(MORE_CHARACTERS):
            rep_more[3 * k].upload(functools.partial(next_person, k), inputs=[rep_person] + rep_more[1::3],
                                   outputs=[rep_more[3 * k + 1]], queue=False)
        rep_video.change(lambda video: (0, replacement_length(video)), inputs=[rep_video],
                         outputs=[rep_start, rep_seconds], queue=False)
        rep_start.change(replacement_length, inputs=[rep_video, rep_start], outputs=[rep_seconds], queue=False)
        env_video.change(lambda video: (0, environment_length(video)), inputs=[env_video],
                         outputs=[env_start, env_seconds], queue=False)
        env_start.change(environment_length, inputs=[env_video, env_start], outputs=[env_seconds], queue=False)
        env_preview.click(_guarded_preview(preview_environment),
                          inputs=[env_video, env_place, env_start, env_seconds, env_quality, prompt, styles, seed,
                                  env_relight, env_far],
                          outputs=[env_look, status])
        audio_tab.select(audio_preset, inputs=[preset], outputs=[preset], queue=False)
        for source_tab in [text_tab, image_tab, ingredients_tab, replace_tab, environment_tab, object_tab, audio_tab]:
            event = ui_event(source_tab.select, source_length, inputs=length_in, outputs=[seconds],
                             script='videoStudioMediaInputs', queue=False)
            ui_event(event.then, source_dimensions, inputs=dimensions_in, outputs=[width, height],
                     script='videoStudioMediaInputs', queue=False)
        refresh.click(models_markdown, outputs=[models_md], queue=False)
        refresh.click(ingredients_models_markdown, inputs=[preset], outputs=[ing_models], queue=False)

        def start_download(name):
            # one click: the files (aria2c, 8 connections, resume) and, beside them, the engine the model needs
            models.DOWNLOADS.start(models.missing(name))
            runner.start_setup(name)
            return models_markdown()

        download.click(start_download, inputs=[preset], outputs=[models_md], queue=False)
        rep_people.click(find_people, inputs=[rep_video, rep_start, rep_char],
                         outputs=[rep_marked, rep_person, rep_char_person, status])

        def start_replace_download():
            models.DOWNLOADS.start(models.replace_missing())
            return replace_models_markdown()

        rep_download.click(start_replace_download, outputs=[rep_models], queue=False)

        def start_h3_download():
            # one click: MiniMax's files and, beside them, its engine
            models.DOWNLOADS.start(replace.missing("swap") + replace.finish_missing())
            runner.start_setup(h3.DEFAULT_PRESET)
            error = models.DOWNLOADS.status().get("error")
            return missing_markdown("swap") + (" " + error if error else " Downloading…")

        rv_download.click(start_h3_download, outputs=[rv_models], queue=False)
        refresh.click(lambda: missing_markdown("swap"), outputs=[rv_models], queue=False)
        def new_frame(video, start):
            # another frame: what was found on the last one is not on it
            return frame_to_mark(video, start), gr.update(value=None, visible=False), gr.update(
                choices=["Automatic", "Only what I painted"], value="Automatic")

        for event in (obj_video.change, obj_start.change):
            event(new_frame, inputs=[obj_video, obj_start], outputs=[obj_frame, obj_found, obj_take], queue=False)
        obj_find.click(find_object, inputs=[obj_video, obj_start, obj_frame, obj_action], outputs=[obj_found, obj_take, status])
        obj_video.change(lambda video: (0, object_length(video)), inputs=[obj_video], outputs=[obj_start, obj_seconds], queue=False)
        ui_event(rv_engine.change, fn=None, script="videoStudioEngine", inputs=[rv_engine], outputs=[])
        refresh.click(replace_models_markdown, outputs=[rep_models], queue=False)
        engine.click(lambda: models_markdown() + "\n\n" + runner.setup_engine(), outputs=[models_md])
        def setup_ltx_click():
            try:
                return runner.setup_ltx_engine() + '\n\n' + models_markdown()
            except Exception as error:
                return models_markdown() + '\n\nLTX setup failed: ' + html.escape(str(error))
        ltx_engine.click(setup_ltx_click, outputs=[models_md])
        def setup_h3_click():
            try:
                return runner.setup_h3_engine() + '\n\n' + models_markdown()
            except Exception as error:
                return models_markdown() + '\n\nMiniMax-H3 setup failed: ' + html.escape(str(error))
        h3_engine.click(setup_h3_click, outputs=[models_md])
    return tab
