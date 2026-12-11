"""Model discovery and file verification without touching native Forge checkpoints."""

from pathlib import Path

from . import COMFY_DIR, DENO_NODE_DIR, IDEOGRAM_NODE_DIR, MODELS_DIR, WEBUI_DIR, python_executable

FILES = {
    "ideogram_4.6_int8_convrot.safetensors": (9588217306, "065b12b2ccd96cf7a79a89d8bb8bd932e7fd756b24ed249c980d1a712042d5af"),
    "qwen3vl_8b_int8_convrot.safetensors": (9350798360, "8bfd0f6e12abf2d2d697ecc888e5e90b0d6741d6708f05799f53afa560452e8f"),
    "flux2-vae.safetensors": (336211292, "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3"),
}


def complete_file(path, name):
    path = Path(path)
    return (path.is_file() and not Path(str(path) + ".aria2").exists()
            and path.stat().st_size == FILES[name][0])


def _first(candidates, name):
    return next((Path(p) for p in candidates if complete_file(p, name)), None)


def components():
    model_name = "ideogram_4.6_int8_convrot.safetensors"
    text_name = "qwen3vl_8b_int8_convrot.safetensors"
    vae_name = "flux2-vae.safetensors"
    model = _first([
        MODELS_DIR / model_name,
        WEBUI_DIR / "models" / "diffusion_models" / model_name,
    ], model_name)
    text = _first([
        WEBUI_DIR / "models" / "text_encoder" / text_name,
        WEBUI_DIR / "models" / "text_encoders" / text_name,
    ], text_name)
    vae = _first([
        WEBUI_DIR / "models" / "VAE" / vae_name,
        WEBUI_DIR / "models" / "vae" / vae_name,
    ], vae_name)
    missing = []
    if model is None:
        missing.append(f"models/Ideogram46/{model_name} ({FILES[model_name][0] / 2**30:.2f} GiB)")
    if text is None:
        missing.append(f"models/text_encoder/{text_name} ({FILES[text_name][0] / 2**30:.2f} GiB)")
    if vae is None:
        missing.append(f"models/VAE/{vae_name}")
    if missing:
        raise FileNotFoundError("Missing Ideogram 4.6 components: " + "; ".join(missing))
    return {"model": str(model.resolve()), "text_encoder": str(text.resolve()), "vae": str(vae.resolve())}


def status():
    try:
        found = components()
    except FileNotFoundError as exc:
        found, error = {}, str(exc)
    else:
        error = ""
    runtime = (python_executable().is_file() and (COMFY_DIR / "comfy_extras" / "nodes_ideogram4.py").is_file()
               and (IDEOGRAM_NODE_DIR / "ideogram46" / "nodes.py").is_file()
               and (DENO_NODE_DIR / "deno_ideogram_director.py").is_file())
    return {"runtime_installed": runtime, "model_ready": bool(found), "components": found,
            "missing": error, "model_directory": str(MODELS_DIR),
            "license_gate": "Accept ideogram-ai/Ideogram-4.6-dev-Comfy and configure HF_TOKEN before downloading."}
