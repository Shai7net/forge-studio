# Sourced by Forge Studio's Linux scripts: the tools Forge Studio installed into its own folder come first on PATH,
# and caches stay on this drive.
FS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$FS_ROOT/system/uv:$FS_ROOT/system/llama.cpp:$FS_ROOT/system/ffmpeg:$PATH"
export UV_CACHE_DIR="$FS_ROOT/system/uv-cache"
export UV_PYTHON_INSTALL_DIR="$FS_ROOT/system/python"
export PIP_CACHE_DIR="$FS_ROOT/system/pip-cache"
export HF_HOME="${HF_HOME:-$FS_ROOT/_cache/hf}"
