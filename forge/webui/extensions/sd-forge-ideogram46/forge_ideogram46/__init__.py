"""Ideogram 4.6 integration; inference runs outside Forge's Python process."""

import os
from pathlib import Path

EXT_DIR = Path(__file__).resolve().parent.parent
WEBUI_DIR = EXT_DIR.parent.parent
HOME_DIR = WEBUI_DIR / "ideogram46"
OUTPUT_DIR = WEBUI_DIR / "outputs" / "ideogram46"
MODELS_DIR = WEBUI_DIR / "models" / "Ideogram46"
LORAS_DIR = WEBUI_DIR / "models" / "Lora" / "Ideogram46"

# Reuse the already isolated, modern Comfy/PyTorch runtime installed for FIBO.
# The code and the two Ideogram node packs remain separate and read-only.
COMFY_DIR = WEBUI_DIR / "fibo2" / "runtime" / "ComfyUI"
ENV_DIR = WEBUI_DIR / "fibo2" / "env"
CUSTOM_NODES_DIR = HOME_DIR / "runtime" / "custom_nodes"
IDEOGRAM_NODE_DIR = CUSTOM_NODES_DIR / "ComfyUI-Ideogram46"
DENO_NODE_DIR = CUSTOM_NODES_DIR / "comfyui-deno-custom-nodes"

COMFY_REVISION = "8a98ecf5864433064809ac1f2b52ccbf8b444471"
IDEOGRAM_NODE_REVISION = "4bb8d556e8d748f3079895055bd5f6d68aab0c66"
DENO_NODE_REVISION = "0baa7ab7949020bc92cb664cf42f89d19850ce9a"
MODEL_REVISION = "d93b2476272e07ca999f8931ed950b7d8691c2ac"


def python_executable():
    return ENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
