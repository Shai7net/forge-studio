"""Coordinate Ideogram with Forge's queue, GPU manager, LoRAs and output paths."""

import gc
import math
from pathlib import Path
import shutil
import sys

from . import HOME_DIR
from .runner import runner


def resolve_loras(loras=()):
    """The LoRAs of a job, [{"path", "weight"}], checked: an existing .safetensors file and a weight in -4..4.
    They come from the <lora:...> tags in the prompt (glue.resolve_loras), so any LoRA folder is fine."""
    result = []
    for item in loras or ():
        path, weight = Path(item["path"]), float(item["weight"])
        if not math.isfinite(weight) or not -4 <= weight <= 4:
            raise ValueError(f"LoRA strength must be between -4 and 4: {path.name}")
        if path.suffix.lower() != ".safetensors" or not path.is_file():
            raise ValueError(f"Ideogram LoRAs must be .safetensors files: {path.name}")
        result.append({"path": str(path.resolve()), "weight": weight})
    return result


def release_forge_gpu():
    from ldm_patched.modules import model_management
    from modules import devices
    model_management.unload_all_models()
    flux = sys.modules.get("flux3.glue")
    engine = getattr(flux, "ENGINE", None)
    if engine is not None:
        with engine.lock:
            engine.offload_all()
    gc.collect()
    devices.torch_gc()


def keep_like_forge(response, request, p=None):
    from PIL import Image
    try:
        from modules import images, shared
    except ImportError:
        return response
    if (p is not None and getattr(p, "do_not_save_samples", False)) or not shared.opts.samples_save:
        return response
    if p is not None and getattr(p, "outpath_samples", None):
        folder = p.outpath_samples
    else:
        own = shared.opts.outdir_img2img_samples if request.mode == "edit" else shared.opts.outdir_txt2img_samples
        folder = shared.opts.outdir_samples or own
    for item in response.get("images", []):
        with Image.open(item["path"]) as opened:
            image, info = opened.copy(), dict(opened.info)
        parameters = info.pop("parameters", "")
        extra = {k: v for k, v in info.items() if isinstance(v, str)}
        seed = item.get("metadata", {}).get("seed")
        saved, _ = images.save_image(image, folder, "", seed, request.source_prompt, shared.opts.samples_format,
                                     info=parameters, p=p, existing_info=extra)
        item["worker_path"], item["path"] = item["path"], saved
    return response


def tidy_jobs(keep=30):
    jobs = HOME_DIR / "jobs"
    if not jobs.is_dir():
        return
    folders = sorted((p for p in jobs.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in folders[keep:]:
        shutil.rmtree(old, ignore_errors=True)


def generate(request, references=(), mask=None, loras=(), manage_forge_job=True, p=None, items=None):
    from modules.call_queue import queue_lock
    from modules import shared
    request = request.validated(references, mask)
    resolved_loras = resolve_loras(loras)

    def run():
        count = len(items) if items else request.count
        shared.state.job_count = count
        shared.state.job_no = 0
        shared.state.sampling_step = 0
        shared.state.sampling_steps = request.steps
        release_forge_gpu()

        def update(progress):
            shared.state.textinfo = "Ideogram 4.6: " + progress.get("stage", "starting")
            if "image" in progress:
                shared.state.job_no = max(0, min(count - 1, int(progress["image"]) - 1))
            if "step" in progress:
                shared.state.sampling_step = int(progress["step"])
            if shared.state.interrupted or shared.state.skipped or shared.state.stopping_generation:
                runner.cancel()

        response = runner.run(request, references, mask, resolved_loras, update, items=items)
        try:
            return keep_like_forge(response, request, p)
        finally:
            tidy_jobs()

    if not manage_forge_job:
        return run()
    with queue_lock:
        shared.state.begin(job="Ideogram 4.6")
        try:
            return run()
        finally:
            shared.state.end()
