"""Virtual checkpoint plus txt2img/img2img routing for Ideogram 4.6."""

import json
import os
from pathlib import Path
import sys
import threading

from PIL import Image, ImageOps

from . import EXT_DIR
from .contracts import Generation
from . import director, service

_lock = threading.RLock()
_installed = False
_orig = {}
_info = None
_last_native = None

DISPLAY_NAME = "Ideogram 4.6 Dev (INT8)"
MODEL_SHA256 = "065b12b2ccd96cf7a79a89d8bb8bd932e7fd756b24ed249c980d1a712042d5af"
DEFAULTS = {"sampler": "Euler", "steps": 12, "cfg": 1.0, "width": 1024, "height": 1024,
            "denoise": 1.0, "vae": "flux2-vae.safetensors"}


def _key(path):
    return os.path.normcase(os.path.abspath(str(path)))


def register_model():
    global _info
    from modules import sd_models
    with _lock:
        marker = EXT_DIR / "assets" / "ideogram46-int8.virtual"
        if _info is None:
            info = sd_models.CheckpointInfo(str(marker))
            info.sha256 = MODEL_SHA256
            info.shorthash = MODEL_SHA256[:10]
            info.title = f"{DISPLAY_NAME} [{info.shorthash}]"
            info.short_title = info.title
            info.ideogram46 = True
            info.ideogram46_display_name = DISPLAY_NAME
            for alias in (DISPLAY_NAME, info.title, "ideogram46", "ideogram_4.6_int8_convrot.safetensors"):
                if alias not in info.ids:
                    info.ids.append(alias)
            _info = info
        _info.register()
    return _info


def is_ideogram_info(info):
    return info is not None and (_info is info or bool(getattr(info, "ideogram46", False)))


def info_from_value(value):
    from modules import sd_models
    if not value:
        return None
    info = sd_models.checkpoint_aliases.get(value)
    if is_ideogram_info(info):
        return info
    base = str(value).split(" [", 1)[0]
    info = register_model()
    return info if base in {DISPLAY_NAME, "ideogram46", "ideogram_4.6_int8_convrot.safetensors"} else None


def selected_info(p=None):
    from modules import shared
    override = getattr(p, "override_settings", {}).get("sd_model_checkpoint") if p is not None else None
    if override is not None:
        return info_from_value(override)
    return info_from_value(shared.opts.sd_model_checkpoint)


def checkpoint_payload():
    info = register_model()
    return {"models": [{"title": info.title, "name": DISPLAY_NAME, "sha256": MODEL_SHA256,
                         "defaults": DEFAULTS}], "vae": DEFAULTS["vae"]}


def list_models(*args, **kwargs):
    result = _orig["list_models"](*args, **kwargs)
    register_model()
    return result


def _placeholder():
    from modules import sd_models
    fibo = sys.modules.get("fibo2.glue")
    flux = sys.modules.get("flux3.glue")
    usable = [item for item in sd_models.checkpoints_list.values()
              if not is_ideogram_info(item)
              and not (fibo is not None and fibo.is_fibo_info(item))
              and not (flux is not None and flux.is_flux3_info(item))]
    if _last_native is not None and _last_native in usable:
        return _last_native

    def size(item):
        try:
            return os.path.getsize(item.filename)
        except OSError:
            return float("inf")
    return min(usable, key=size) if usable else None


def load_model(checkpoint_info=None, already_loaded_state_dict=None):
    global _last_native
    from modules import sd_models, shared
    info = checkpoint_info or sd_models.select_checkpoint()
    if not is_ideogram_info(info):
        model = _orig["load_model"](checkpoint_info, already_loaded_state_dict)
        if info is not None and not getattr(info, "fibo2_variant", None) and not getattr(info, "flux3_variant", None):
            _last_native = info
        return model
    current = sd_models.model_data.sd_model
    if current is None:
        fallback = _placeholder()
        if fallback is None:
            raise RuntimeError("Ideogram 4.6 needs one native Forge checkpoint as a lightweight UI placeholder")
        selected = info.title
        current = _orig["load_model"](fallback, already_loaded_state_dict)
        shared.opts.data["sd_model_checkpoint"] = selected
    return current


def _clean(image, mode="RGB"):
    return ImageOps.exif_transpose(image).convert(mode) if image is not None else None


def _ignored(p):
    found = []
    runner = getattr(p, "scripts", None)
    args = getattr(p, "script_args", None) or []
    for script in getattr(runner, "alwayson_scripts", None) or []:
        title = script.title()
        values = args[script.args_from:script.args_to]
        if title == "AnimateDiff" and any(bool(getattr(v, "enable", False) if not isinstance(v, dict)
                                                 else v.get("enable")) for v in values):
            found.append(title)
        elif title == "ControlNet" and any(bool(getattr(v, "enabled", False) if not isinstance(v, dict)
                                                  else v.get("enabled")) for v in values):
            found.append(title)
    if getattr(p, "enable_hr", False):
        found.append("Hires. fix")
    return found


def resolve_loras(tags):
    """[{"path", "weight"}] for the <lora:name:weight> tags, found the way Forge's LoRA gallery finds them (any
    folder under models/Lora). A tag Forge does not know is an error, not silently dropped."""
    if not tags:
        return []
    networks = sys.modules.get("networks")
    if networks is None:
        raise RuntimeError("Forge's LoRA support is not loaded: <lora:...> tags cannot be read")
    found = []
    for name, weight in tags:
        item = networks.available_network_aliases.get(name)
        if item is None:
            networks.list_available_networks()
            item = networks.available_network_aliases.get(name)
        if item is None:
            raise ValueError(f"LoRA not found: {name}")
        found.append({"path": item.filename, "weight": float(weight)})
    return found


def _request(p):
    is_img2img = hasattr(p, "init_images")
    settings = dict(getattr(p, "ideogram46_settings", {}) or {})
    extras = [_clean(image) for image in getattr(p, "ideogram46_references", []) if image is not None]
    references = extras
    if is_img2img:
        source = next((image for image in (getattr(p, "init_images", None) or []) if image is not None), None)
        if source is None:
            raise ValueError("Ideogram 4.6 img2img needs a source image")
        references = [_clean(source)] + extras
    mode = "edit" if references else "generate"
    mask = _clean(getattr(p, "ideogram46_mask", None), "L")
    if mask is None and is_img2img:
        mask = getattr(p, "image_mask", None)
        if mask is not None and getattr(p, "inpainting_mask_invert", 0):
            mask = ImageOps.invert(mask.convert("L"))
        mask = _clean(mask, "L")

    width = max(256, min(8192, int(round(int(p.width) / 16) * 16)))
    height = max(256, min(8192, int(round(int(p.height) / 16) * 16)))
    source_prompt = p.prompt or ""
    # the prompt box: plain words or the JSON caption 🌐 wrote; <lora:...> tags from the LoRA gallery come out
    text, lora_tags = director.split_loras(source_prompt)
    prompt, caption = director.render(text)
    from modules import shared
    style_bridge = getattr(shared.prompt_styles, "apply_styles_for_model", None)
    chosen = getattr(p, "styles", []) or []
    if style_bridge and chosen:
        if caption is None:
            prompt, _ = style_bridge(prompt, "", chosen, "ideogram")
        else:
            # a style must not be glued after the JSON: its words go inside the caption
            words, _ = style_bridge("", "", chosen, "ideogram")
            words = words.replace("Visual treatment:", "").strip()
            prompt, caption = director.render(json.dumps(director.add_treatment(caption, words),
                                                         ensure_ascii=False))

    denoise = float(getattr(p, "denoising_strength", 1.0)) if is_img2img else 1.0
    request = Generation(
        mode=mode, prompt=prompt, source_prompt=source_prompt, width=width, height=height,
        steps=int(p.steps), seed=int(p.seed), count=int(p.batch_size) * int(p.n_iter),
        # the picture is always the size set in Width / Height, as with every other model, never a reference's
        size_from="width/height", denoise=denoise,
        prompt_strength=float(settings.get("prompt_strength", 1.0)),
        reference_strength=float(settings.get("reference_strength", 1.0)),
        snapback=bool(settings.get("snapback", True)),
        change_threshold=float(settings.get("change_threshold", 15.0)),
        blur=float(settings.get("blur", 8.0)), feather=float(settings.get("feather", 60.0)),
        shade_match=bool(settings.get("shade_match", True)),
        director_mode="json" if caption is not None else "plain",
    )
    return request, references, mask, director.boxes(caption), resolve_loras(lora_tags)


def process_images(p):
    info = selected_info(p)
    if info is None:
        return _orig["process_images"](p)
    if not getattr(p, "scripts_setup_complete", False):
        p.setup_scripts()
    ignored = _ignored(p)
    if "AnimateDiff" in ignored:
        raise RuntimeError("Ideogram 4.6 makes images, not video. Turn AnimateDiff off or select an SD checkpoint.")
    request, references, mask, bboxes, loras = _request(p)
    response = service.generate(request, references, mask, loras, manage_forge_job=False, p=p)
    outputs, infotexts, seeds = [], [], []
    for item in response["images"]:
        with Image.open(item["path"]) as opened:
            image = opened.copy()
            image.info.update(opened.info)
        image.already_saved_as = item["path"]
        outputs.append(image)
        infotexts.append(image.info.get("parameters", ""))
        seeds.append(int(item["metadata"]["seed"]))

    from modules import processing
    if outputs:
        p.width, p.height = outputs[0].size
    p.steps, p.cfg_scale, p.sampler_name = request.steps, 1.0, "Euler"
    p.sd_model_name, p.sd_model_hash = DISPLAY_NAME, MODEL_SHA256[:10]
    p.sd_vae_name, p.sd_vae_hash = "flux2-vae", "868fe7b343"
    p.extra_generation_params.update({
        "Ideogram version": "4.6 Dev INT8", "Ideogram task": request.mode,
        "Ideogram references": len(references), "Ideogram caption": request.director_mode,
        "Ideogram bboxes": bboxes, "Ideogram prompt strength": request.prompt_strength,
        "Ideogram reference strength": request.reference_strength,
        "Ideogram Snapback": request.snapback, "Ideogram scheduler": "V4_6_TURBO_12",
        "Ideogram VAE": "flux2-vae", "Ideogram CFG": 1,
    })
    if loras:
        p.extra_generation_params["Ideogram LoRAs"] = ", ".join(
            f"{Path(x['path']).stem}:{x['weight']:g}" for x in loras)
    if ignored:
        p.extra_generation_params["Ideogram ignored"] = ", ".join(ignored)
    return processing.Processed(
        p, outputs, seed=seeds[0] if seeds else -1, info=infotexts[0] if infotexts else "",
        all_prompts=[p.prompt] * len(outputs), all_negative_prompts=[""] * len(outputs),
        all_seeds=seeds, all_subseeds=[-1] * len(outputs), infotexts=infotexts)


def route_callers():
    for name in ("modules.img2img", "modules.api.api"):
        module = sys.modules.get(name)
        if module is not None and getattr(module, "process_images", None) is _orig.get("process_images"):
            module.process_images = process_images


def install():
    global _installed
    with _lock:
        if _installed:
            register_model()
            route_callers()
            return
        from modules import processing, sd_models
        _orig.update(list_models=sd_models.list_models, load_model=sd_models.load_model,
                     process_images=processing.process_images)
        sd_models.list_models = list_models
        sd_models.load_model = load_model
        processing.process_images = process_images
        route_callers()
        register_model()
        _installed = True
        print("[Ideogram 4.6] ready in Stable Diffusion checkpoint, txt2img and img2img")
