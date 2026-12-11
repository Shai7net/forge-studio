"""Reproducible verification and gated aria2c downloads for Ideogram 4.6."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from forge_ideogram46 import (COMFY_DIR, DENO_NODE_DIR, DENO_NODE_REVISION, HOME_DIR,
                              IDEOGRAM_NODE_DIR, IDEOGRAM_NODE_REVISION, MODEL_REVISION,
                              MODELS_DIR, WEBUI_DIR, python_executable)
from forge_ideogram46.models import FILES

REPOS = (
    ("https://github.com/Silmas-Labs/ComfyUI-Ideogram46.git", IDEOGRAM_NODE_DIR, IDEOGRAM_NODE_REVISION),
    ("https://github.com/Deno2026/comfyui-deno-custom-nodes.git", DENO_NODE_DIR, DENO_NODE_REVISION),
)


def command(args, env=None, safe_display=None):
    print("Running:", safe_display or " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, env=env)


def install():
    if not python_executable().is_file() or not (COMFY_DIR / "comfy" / "sd.py").is_file():
        raise RuntimeError("Install the isolated FIBO runtime first; Ideogram reuses its modern Comfy/PyTorch environment")
    for url, folder, revision in REPOS:
        if not (folder / ".git").exists():
            folder.parent.mkdir(parents=True, exist_ok=True)
            command(["git", "clone", url, folder])
        actual = subprocess.check_output(["git", "-C", str(folder), "rev-parse", "HEAD"], text=True).strip()
        if actual != revision:
            command(["git", "-C", folder, "fetch", "origin", revision])
            command(["git", "-C", folder, "checkout", "--detach", revision])
    command([python_executable(), Path(__file__).with_name("worker.py"), "--check"])
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    (HOME_DIR / "runtime-ready.json").write_text(json.dumps({
        "ideogram_node_revision": IDEOGRAM_NODE_REVISION,
        "deno_node_revision": DENO_NODE_REVISION,
    }), encoding="utf-8")
    print("Ideogram 4.6 runtime verified. Forge's environment was not modified.", flush=True)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def token():
    value = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if value:
        return value.strip()
    hf_home = Path(os.environ.get("HF_HOME") or (Path.home() / ".cache" / "huggingface"))
    for path in (hf_home / "token", Path.home() / ".cache" / "huggingface" / "token",
                 Path.home() / ".huggingface" / "token"):
        if path.is_file():
            value = path.read_text(encoding="utf-8").strip()
            if value:
                return value
    raise RuntimeError("Hugging Face access is required: accept the Ideogram 4.6 license, run `hf auth login`, then retry")


def aria2():
    own = WEBUI_DIR.resolve().parent.parent / "system" / "aria2" / ("aria2c.exe" if os.name == "nt" else "aria2c")
    found = shutil.which("aria2c") or (str(own) if own.is_file() else None)
    if not found:
        raise RuntimeError("aria2c was not found")
    return found


def target_for(name):
    if name.startswith("ideogram_"):
        return MODELS_DIR / name, "diffusion_models"
    if name.startswith("qwen3vl_"):
        return WEBUI_DIR / "models" / "text_encoder" / name, "text_encoders"
    return WEBUI_DIR / "models" / "VAE" / name, "vae"


def verify_file(path, name):
    size, sha = FILES[name]
    return Path(path).is_file() and Path(path).stat().st_size == size and digest(path) == sha


def download():
    pending = []
    for name in FILES:
        path, remote = target_for(name)
        if path.is_file() and not Path(str(path) + ".aria2").exists():
            print(f"Verifying existing {path}", flush=True)
            if verify_file(path, name):
                continue
            raise RuntimeError(f"Existing file failed verification and was left untouched: {path}")
        pending.append((name, path, remote))
    remaining = sum(max(0, FILES[name][0] - (path.stat().st_size if path.exists() else 0))
                    for name, path, _ in pending)
    free = shutil.disk_usage(MODELS_DIR.parent).free
    if free < remaining + 2 * 1024**3:
        raise RuntimeError(f"Not enough free space: need {(remaining + 2 * 1024**3) / 2**30:.2f} GiB, "
                           f"have {free / 2**30:.2f} GiB. Nothing was downloaded.")
    access = token()
    executable = aria2()
    for name, path, remote in pending:
        path.parent.mkdir(parents=True, exist_ok=True)
        sha = FILES[name][1]
        url = f"https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy/resolve/{MODEL_REVISION}/{remote}/{name}"
        args = [executable, "--continue=true", "--max-connection-per-server=8", "--split=8",
                "--min-split-size=4M", "--file-allocation=none", "--auto-file-renaming=false",
                "--allow-overwrite=false", "--connect-timeout=15", "--timeout=30", "--max-tries=5",
                "--retry-wait=3", "--summary-interval=30", "--enable-color=false",
                "--show-console-readout=false", f"--checksum=sha-256={sha}",
                f"--header=Authorization: Bearer {access}", f"--dir={path.parent}", f"--out={path.name}", url]
        command(args, safe_display=f"aria2c [authenticated] --out={path.name} {url}")
        if not verify_file(path, name):
            raise RuntimeError(f"Downloaded file failed SHA256 verification: {path}")
    print("Ideogram 4.6 INT8 model, Qwen3-VL-8B and FLUX.2 VAE verified.", flush=True)


def verify():
    for name in FILES:
        path, _ = target_for(name)
        if not verify_file(path, name):
            raise RuntimeError(f"Verification failed: {path}")
        print(f"SHA256 verified: {name}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "download", "verify"])
    action = parser.parse_args().action
    {"install": install, "download": download, "verify": verify}[action]()
