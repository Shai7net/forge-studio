#!/usr/bin/env bash
# Forge Studio installer for Linux (x86-64, NVIDIA GPU). The same steps as installer/install.ps1 on Windows.
#
#   ./install.sh                                     interactive
#   ./install.sh --yes --models recommended          no questions (for scripts and AI agents)
#   ./install.sh --yes --models all --hf-token hf_…  everything, FLUX 3 included (gated on Hugging Face)
#   ./install.sh --models-only                       only the model menu (same as ./download-models.sh)
#   ./install.sh --choose-parts                      choose again which parts (tabs) are installed
#
# Options:
#   --yes                accept every default, never ask
#   --models <x>         minimal | recommended | video | all | none | group,group,...  (see installer/models.json)
#   --parts <x>          default | all | core | part,part,...  which tabs are installed (see installer/parts.json)
#   --choose-parts       show the parts menu again
#   --hf-token <t>       Hugging Face token for FLUX 3, the one gated model (or set HF_TOKEN)
#   --no-shortcut        no menu entry (~/.local/share/applications)
#   --no-deforumationqt  skip DeforumationQT (Deforum's live control panel)
#   --no-prompt-writer   skip llama.cpp (the prompt writer's engine)
#   --models-only        skip everything but the model download
#   --allow-no-gpu       go on without an NVIDIA card (for testing the setup itself; renders run on the CPU, slowly)
# Everything goes into this folder (Python, tools, caches included); nothing is installed system-wide.
# Needs from the system: git, curl, tar, a C/C++ compiler (build-essential: insightface is built from source).
# A log is written to installer/install.log.
set -uo pipefail

YES=0; MODELS=""; PARTS=""; CHOOSE=0; HF_TOKEN_ARG="${HF_TOKEN:-}"; NO_SHORTCUT=0; NO_DQT=0; NO_WRITER=0
MODELS_ONLY=0; ALLOW_NO_GPU=0
while [ $# -gt 0 ]; do
    case "$1" in
        --yes|-y|-Yes) YES=1 ;;
        --models|-Models) MODELS="${2:-}"; shift ;;
        --parts|-Parts) PARTS="${2:-}"; shift ;;
        --choose-parts|-ChooseParts) CHOOSE=1 ;;
        --hf-token|-HfToken) HF_TOKEN_ARG="${2:-}"; shift ;;
        --no-shortcut|-NoShortcut) NO_SHORTCUT=1 ;;
        --no-deforumationqt|-NoDeforumationQT) NO_DQT=1 ;;
        --no-prompt-writer|-NoPromptWriter) NO_WRITER=1 ;;
        --models-only|-ModelsOnly) MODELS_ONLY=1 ;;
        --allow-no-gpu|-AllowNoGpu) ALLOW_NO_GPU=1 ;;
        -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
        *) echo "unknown option: $1 (see --help)"; exit 1 ;;
    esac
    shift
done

INSTALLER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$INSTALLER")"
# A zip from GitHub keeps no execute bits: make the scripts runnable as ./install.sh and from the applications menu.
chmod +x "$ROOT"/install.sh "$ROOT"/forge-studio.sh "$ROOT"/update.sh "$ROOT"/download-models.sh "$INSTALLER"/install.sh 2>/dev/null || true
WEBUI="$ROOT/forge/webui"
SYSTEM="$ROOT/system"
VENV="$WEBUI/venv"
VENV_PY="$VENV/bin/python"
PYTHON_VERSION="3.10.11"
LLAMA_RELEASE="b9553"
UV_URL="https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-unknown-linux-gnu.tar.gz"
DQT_URL="https://github.com/Rakile/DeforumationQT.git"; DQT_COMMIT="ad69b619d2"
FF_URL="https://github.com/facefusion/facefusion.git"; FF_TAG="3.3.2"
# onnxruntime with CUDA + cuDNN from pip (the extras): on Linux they are found from the packages themselves
FF_ONNX="onnxruntime-gpu[cuda,cudnn]==1.22.0"
# a static ffmpeg + ffprobe (John Van Sickle's builds, checked against their md5) when the system has none
FFMPEG_URL="https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
TORCH_PINS="torch==2.6.0+cu126 torchvision==0.21.0+cu126 torchaudio==2.6.0+cu126 xformers==0.0.29.post3"
TORCH_INDEX="https://download.pytorch.org/whl/cu126"
# RTX 50 (Blackwell, compute capability 10+/12.0): PyTorch 2.6 + CUDA 12.6 has no kernels for it, nor do the xformers
# wheels; such cards get PyTorch 2.9.1 + CUDA 12.8 and PyTorch's own attention (Forge picks it when xformers is absent)
NEW_GPU=0
NEW_GPU_PINS="torch==2.9.1+cu128 torchvision==0.24.1+cu128 torchaudio==2.9.1+cu128"
# no onnxruntime-gpu for Python 3.10 has kernels for these cards (the first with sm_120 are the CUDA 13 builds, 3.11+):
# Forge's environment gets the CPU onnxruntime, FaceFusion its own Python 3.12 with a CUDA 13 onnxruntime
NEW_GPU_ONNX="onnxruntime==1.22.0"
NEW_GPU_FF_PYTHON="3.12"
NEW_GPU_FF_ONNX="onnxruntime-gpu[cuda,cudnn]==1.32.0"

mkdir -p "$SYSTEM"
LOG="$INSTALLER/install.log"
exec > >(tee -a "$LOG") 2>&1

# a repository that is gone must fail at once, not wait for a GitHub username nobody will type
export GIT_TERMINAL_PROMPT=0
# everything this installer runs finds our own tools first, and keeps its caches on this drive
export UV_CACHE_DIR="$SYSTEM/uv-cache"
export UV_PYTHON_INSTALL_DIR="$SYSTEM/python"
export UV_LINK_MODE=hardlink
# a slow or shaky line: wait up to 5 minutes for a download that stands still (uv gives up after 30 s), try more often,
# and fetch fewer files at once
export UV_HTTP_TIMEOUT="${UV_HTTP_TIMEOUT:-300}" UV_HTTP_RETRIES="${UV_HTTP_RETRIES:-5}"
export UV_CONCURRENT_DOWNLOADS="${UV_CONCURRENT_DOWNLOADS:-8}"
export PIP_CACHE_DIR="$SYSTEM/pip-cache"
export HF_HOME="${HF_HOME:-$ROOT/_cache/hf}"
export PATH="$SYSTEM/uv:$SYSTEM/llama.cpp:$SYSTEM/ffmpeg:$PATH"

c_cyan=$'\033[36m'; c_yel=$'\033[33m'; c_red=$'\033[31m'; c_grn=$'\033[32m'; c_off=$'\033[0m'
step() { echo; echo "${c_cyan}== $*${c_off}"; }
info() { echo "   $*"; }
warn() { echo "${c_yel}   ! $*${c_off}"; }
fail() { echo; echo "${c_red}ERROR: $*${c_off}"; exit 1; }
ask() {  # ask "question" default(1/0)
    [ "$YES" = 1 ] && return $((1 - $2))
    local hint="y/N"; [ "$2" = 1 ] && hint="Y/n"
    local a; read -r -p "   $1 [$hint] " a || a=""
    [ -z "$a" ] && return $((1 - $2))
    case "${a,,}" in y*) return 0 ;; *) return 1 ;; esac
}
get() {  # get URL FILE: 4 tries
    for i in 1 2 3 4; do
        curl -fL --retry 2 -A "ForgeStudio-installer" -o "$2" "$1" && return 0
        warn "download failed, try $i of 4"; sleep $((3 * i))
    done
    fail "could not download $1"
}
run() {  # run "what" command...
    local what="$1"; shift
    "$@" || fail "$what failed (exit code $?). See installer/install.log"
}
steps() { "$VENV_PY" "$INSTALLER/install_steps.py" "$@"; }

echo
echo "${c_grn}  Forge Studio - setup (Linux)${c_off}"
echo "  folder: $ROOT"

if [ "$MODELS_ONLY" = 0 ]; then
    # -------------------------------------------------------------------------------------------- checks
    step "Checking this PC"
    [ "$(uname -s)" = "Linux" ] || fail "this is the Linux installer; on Windows use install.bat."
    [ "$(uname -m)" = "x86_64" ] || fail "Forge Studio needs a 64-bit x86 PC (found $(uname -m))."
    [ -r /etc/os-release ] && . /etc/os-release && info "${PRETTY_NAME:-Linux}, kernel $(uname -r)"
    if grep -qi microsoft /proc/version 2>/dev/null; then info "running inside WSL"; fi
    for tool in git curl tar; do
        command -v "$tool" >/dev/null || fail "$tool is missing. Install it (Ubuntu/Debian: sudo apt install $tool) and run ./install.sh again."
    done
    if ! command -v g++ >/dev/null || ! command -v make >/dev/null; then
        fail "a C/C++ compiler is missing (insightface, the face tool, is built from source). Ubuntu/Debian: sudo apt install build-essential   Fedora: sudo dnf install gcc-c++ make   Arch: sudo pacman -S base-devel"
    fi
    if ! command -v nvidia-smi >/dev/null; then
        warn "No NVIDIA GPU / driver found (nvidia-smi). Forge Studio needs an NVIDIA card with 8 GB or more and a recent driver."
        if [ "$ALLOW_NO_GPU" = 0 ] && ! ask "Continue anyway?" 0; then exit 1; fi
    else
        IFS=',' read -r gname gvram gdriver < <(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits | head -1)
        gvram="${gvram// /}"; gdriver="${gdriver// /}"
        info "GPU:${gname}, $(awk "BEGIN{printf \"%.1f\", $gvram/1024}") GB, driver $gdriver"
        [ "${gvram%%.*}" -lt 7500 ] && warn "Less than 8 GB of video memory: SD 1.5 works; video, FLUX 3 and FIBO may not."
        gcap=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | tr -d ' ')
        if awk -v c="${gcap:-0}" 'BEGIN{exit !(c + 0 >= 10)}' || [[ "$gname" =~ RTX\ ?50[0-9][0-9]|RTX\ PRO\ [0-9]+\ Blackwell ]]; then
            NEW_GPU=1
            info "This card needs a newer PyTorch: PyTorch 2.9.1 + CUDA 12.8 will be installed (PyTorch attention instead of xformers)"
            info "ONNX helpers in Forge (face detection, pose, background cut) run on the processor on this card; FaceFusion gets its own CUDA 13 build"
            [ "${gdriver%%.*}" -lt 580 ] && warn "RTX 50 cards need driver 580 or newer (570 for Forge itself, 580 for FaceFusion's CUDA 13)."
        fi
        if [ "${gdriver%%.*}" -lt 560 ]; then
            warn "The driver is older than 560: PyTorch with CUDA 12.6 needs 560 or newer."
            ask "Continue anyway?" 0 || exit 1
        fi
    fi
    # an RTX 50 card the check above did not recognise (or a test of this path): FORGE_STUDIO_RTX50=1
    if [ "${FORGE_STUDIO_RTX50:-}" = 1 ] && [ "$NEW_GPU" = 0 ]; then
        NEW_GPU=1
        info "FORGE_STUDIO_RTX50=1: setting up for an RTX 50 card (PyTorch 2.9.1 + CUDA 12.8)"
    fi
    free_gb=$(df -Pk "$ROOT" | awk 'NR==2{printf "%.1f", $4/1048576}')
    info "Free here: $free_gb GB (Forge Studio itself takes ~15 GB; models come on top)"
    need=20; [ -x "$VENV_PY" ] && need=3
    if awk "BEGIN{exit !($free_gb < $need)}"; then
        warn "Less than $need GB free here."
        ask "Continue anyway?" 0 || exit 1
    fi
    case "$ROOT" in *[![:print:]]*|*" "*) warn "The folder path has spaces or non-English letters; some tools break on such paths. A path like ~/ForgeStudio is safest." ;; esac

    # --------------------------------------------------------------------------------------------- tools
    step "Tools (kept inside this folder)"
    if [ ! -x "$SYSTEM/uv/uv" ]; then
        info "uv (Python and package manager)"
        get "$UV_URL" "$SYSTEM/uv.tar.gz"
        mkdir -p "$SYSTEM/uv" && tar -xzf "$SYSTEM/uv.tar.gz" -C "$SYSTEM/uv" --strip-components=1 && rm -f "$SYSTEM/uv.tar.gz"
    fi
    info "$("$SYSTEM/uv/uv" --version)"
    info "$(git --version)"

    step "Python $PYTHON_VERSION"
    # --no-bin: no python in the user's ~/.local/bin; it stays in system/python
    run "Installing Python" "$SYSTEM/uv/uv" python install "$PYTHON_VERSION" --no-bin

    # -------------------------------------------------------------------------------------- environment
    if [ "$NEW_GPU" = 1 ]; then
        step "Forge's Python environment (PyTorch 2.9.1 + CUDA 12.8 for this RTX 50 card, and ~240 packages at the exact versions Forge Studio was built with)"
    else
        step "Forge's Python environment (PyTorch 2.6 + CUDA 12.6 and ~240 packages, the exact versions Forge Studio was built with)"
    fi
    if [ ! -x "$VENV_PY" ]; then
        run "Creating the environment" "$SYSTEM/uv/uv" venv "$VENV" --python "$PYTHON_VERSION" --seed
    fi
    # --no-deps: the lock is the complete, working environment, installed exactly as it is (re-resolving refuses it:
    # A1111/Forge pin protobuf 3.20.3, pillow 9.5 and opencv 4.8, which some packages declare too old)
    LOCK="$INSTALLER/requirements-lock-linux.txt"
    PIN_ARGS=()
    if [ "$NEW_GPU" = 1 ]; then
        # the lock without its PyTorch, xformers and sympy (PyTorch 2.9 needs a newer sympy), so an update does not
        # put PyTorch 2.6 back; the rest of the lock pins everything PyTorch 2.9 pulls in, so nothing else moves
        # (onnxruntime-gpu becomes the CPU onnxruntime of the same version)
        grep -Ev '^(torch|torchvision|torchaudio|xformers|sympy)==' "$LOCK" | sed "s/^onnxruntime-gpu==.*/$NEW_GPU_ONNX/" \
            > "$SYSTEM/requirements-lock-rtx50.txt"
        grep -E '^[A-Za-z0-9_.-]+==' "$SYSTEM/requirements-lock-rtx50.txt" > "$SYSTEM/constraints-rtx50.txt"
        LOCK="$SYSTEM/requirements-lock-rtx50.txt"; PIN_ARGS=(-c "$SYSTEM/constraints-rtx50.txt")
        TORCH_PINS="$NEW_GPU_PINS"; TORCH_INDEX="https://download.pytorch.org/whl/cu128"
        # both packages are the same 'onnxruntime' folder: the GPU one goes first, or removing it later would take the
        # CPU one's files with it
        HAS='import importlib.metadata as m, sys; sys.exit(0 if any((d.metadata["Name"] or "").lower() == sys.argv[1] for d in m.distributions()) else 1)'
        if [ -x "$VENV_PY" ] && "$VENV_PY" -c "$HAS" onnxruntime-gpu; then
            run "Removing onnxruntime-gpu (no kernels for RTX 50 in Python 3.10)" "$SYSTEM/uv/uv" pip uninstall --python "$VENV_PY" onnxruntime-gpu
            if "$VENV_PY" -c "$HAS" onnxruntime; then
                run "Restoring onnxruntime" "$SYSTEM/uv/uv" pip install --python "$VENV_PY" --reinstall --no-deps "$NEW_GPU_ONNX"
            fi
        fi
    fi
    # nvidia-vfx (RTX Video Super Resolution, 435 MB) comes alone from NVIDIA's own server: when pypi.nvidia.com cannot
    # be reached everything else still installs, and the next ./update.sh tries it again (Forge Studio works without it)
    VFX=$(grep -E '^nvidia-vfx==' "$LOCK" | head -1)
    grep -Ev '^nvidia-vfx==' "$LOCK" > "$SYSTEM/requirements-lock-main.txt"
    run "Installing packages" "$SYSTEM/uv/uv" pip install --python "$VENV_PY" -r "$SYSTEM/requirements-lock-main.txt" \
        --no-deps --index-strategy unsafe-best-match --build-constraints "$INSTALLER/build-constraints.txt"
    if [ -n "$VFX" ] && ! "$SYSTEM/uv/uv" pip install --python "$VENV_PY" --no-deps --extra-index-url https://pypi.nvidia.com \
            --index-strategy unsafe-best-match "$VFX"; then
        warn "NVIDIA's RTX video upscaler (nvidia-vfx, from pypi.nvidia.com) did not download. Everything else is installed; run ./update.sh later to add it."
    fi
    # on Linux PyTorch's CUDA libraries are packages of their own (nvidia-*, triton): installed with PyTorch's own pins
    run "Installing PyTorch's CUDA libraries" "$SYSTEM/uv/uv" pip install --python "$VENV_PY" $TORCH_PINS "${PIN_ARGS[@]}" \
        --extra-index-url "$TORCH_INDEX" --index-strategy unsafe-best-match
    if [ "$NEW_GPU" = 1 ] && "$VENV_PY" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('xformers') else 1)"; then
        run "Removing xformers (no kernels for RTX 50)" "$SYSTEM/uv/uv" pip uninstall --python "$VENV_PY" xformers
    fi

    if command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null && [ ! -x "$SYSTEM/ffmpeg/ffmpeg" ]; then
        FFMPEG="$(command -v ffmpeg)"
        info "ffmpeg + ffprobe: the system's ($FFMPEG)"
    else
        if [ ! -x "$SYSTEM/ffmpeg/ffmpeg" ] || [ ! -x "$SYSTEM/ffmpeg/ffprobe" ]; then
            get "$FFMPEG_URL" "$SYSTEM/ffmpeg.tar.xz"
            get "$FFMPEG_URL.md5" "$SYSTEM/ffmpeg.tar.xz.md5"
            want=$(awk '{print $1}' "$SYSTEM/ffmpeg.tar.xz.md5"); got=$(md5sum "$SYSTEM/ffmpeg.tar.xz" | awk '{print $1}')
            [ "$want" = "$got" ] || { rm -f "$SYSTEM"/ffmpeg.tar.xz*; fail "the ffmpeg download is damaged (md5 differs); run ./install.sh again"; }
            rm -rf "$SYSTEM/ffmpeg.tmp" && mkdir -p "$SYSTEM/ffmpeg.tmp" "$SYSTEM/ffmpeg"
            tar -xJf "$SYSTEM/ffmpeg.tar.xz" -C "$SYSTEM/ffmpeg.tmp" --strip-components=1
            cp "$SYSTEM/ffmpeg.tmp/ffmpeg" "$SYSTEM/ffmpeg.tmp/ffprobe" "$SYSTEM/ffmpeg/"
            [ -f "$SYSTEM/ffmpeg.tmp/GPLv3.txt" ] && cp "$SYSTEM/ffmpeg.tmp/GPLv3.txt" "$SYSTEM/ffmpeg/LICENSE.txt"
            rm -rf "$SYSTEM/ffmpeg.tmp" "$SYSTEM"/ffmpeg.tar.xz*
        fi
        FFMPEG="$SYSTEM/ffmpeg/ffmpeg"
        info "ffmpeg + ffprobe: $SYSTEM/ffmpeg"
    fi
    if command -v aria2c >/dev/null; then info "aria2c (fast model downloads): $(command -v aria2c)"
    else info "no aria2c: models come in one stream (faster and resumable with it: sudo apt install aria2)"; fi

    pargs=(parts); [ "$YES" = 1 ] && pargs+=(--yes); [ -n "$PARTS" ] && pargs+=(--parts "$PARTS"); [ "$CHOOSE" = 1 ] && pargs+=(--choose)
    steps "${pargs[@]}" || fail "choosing the parts failed"
    CHOSEN_LIST=$("$VENV_PY" -c "import json,sys; print(' '.join(json.load(open(sys.argv[1]))['chosen']))" "$SYSTEM/chosen-parts.json")
    has_part() { case " $CHOSEN_LIST " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }

    steps extensions || exit 1
    steps settings --ffmpeg "$FFMPEG" || fail "writing the first settings failed"

    # ------------------------------------------------------------------------------------- DeforumationQT
    if [ "$NO_DQT" = 0 ] && has_part deforum; then
        step "DeforumationQT (live control panel for Deforum: camera, prompts, audio, joystick)"
        DQT="$ROOT/DeforumationQT"
        if [ ! -f "$DQT/mediator.py" ]; then
            run "Fetching DeforumationQT" git clone --quiet "$DQT_URL" "$DQT"
            run "Checking out DeforumationQT" git -C "$DQT" -c advice.detachedHead=false checkout --quiet "$DQT_COMMIT"
        fi
        [ -x "$DQT/venv/bin/python" ] || run "DeforumationQT environment" "$SYSTEM/uv/uv" venv "$DQT/venv" --python "$PYTHON_VERSION" --seed
        # its Linux list names the apt package python3-pyaudio, which pip does not have: the rest from pip, then PyAudio
        # (the microphone) on its own, built only where the system has PortAudio (sudo apt install portaudio19-dev)
        grep -viE '^(python3-)?pyaudio' "$DQT/requirements_linux.txt" > "$SYSTEM/deforumationqt-requirements.txt"
        run "DeforumationQT packages" "$SYSTEM/uv/uv" pip install --python "$DQT/venv/bin/python" -r "$SYSTEM/deforumationqt-requirements.txt"
        "$SYSTEM/uv/uv" pip install --python "$DQT/venv/bin/python" pyaudio >/dev/null 2>&1 \
            || info "no PyAudio (DeforumationQT's microphone): sudo apt install portaudio19-dev, then ./install.sh again"
        info "ready: Deforum tab > 'Open DeforumationQT'"
    fi

    # ------------------------------------------------------------------------------------------ FaceFusion
    if has_part facefusion; then
        step "FaceFusion $FF_TAG (sharp lips in Dialogue, face swap in Video Studio; its own Python environment)"
        FFH="$ROOT/facefusion"; FF="$FFH/facefusion"
        if [ -f "$FF/facefusion.py" ] && [ ! -f "$FF/.forge-studio" ]; then
            info "a FaceFusion of your own is already there; left as it is"
        else
            if [ ! -f "$FF/facefusion.py" ]; then
                rm -rf "$FF.part"; mkdir -p "$FFH"
                run "Fetching FaceFusion" git clone --quiet "$FF_URL" "$FF.part"
                run "Checking out FaceFusion" git -C "$FF.part" -c advice.detachedHead=false checkout --quiet -B forge-studio "$FF_TAG"
                printf '/.forge-studio\n/venv/\n' >> "$FF.part/.git/info/exclude"
                mv "$FF.part" "$FF"
            fi
            FF_PY_VERSION="$PYTHON_VERSION"; FF_ONNX_NOW="$FF_ONNX"
            if [ "$NEW_GPU" = 1 ]; then
                # RTX 50: onnxruntime with kernels for these cards needs Python 3.11+; an environment made for an
                # older card is made again
                FF_PY_VERSION="$NEW_GPU_FF_PYTHON"; FF_ONNX_NOW="$NEW_GPU_FF_ONNX"
                if [ -f "$FF/venv/pyvenv.cfg" ] && ! grep -Eq "^version(_info)? *= *${FF_PY_VERSION//./\\.}\." "$FF/venv/pyvenv.cfg"; then
                    info "FaceFusion's environment is made again with Python $FF_PY_VERSION (for this RTX 50 card)"
                    rm -rf "$FF/venv"
                fi
                run "Installing Python $FF_PY_VERSION" "$SYSTEM/uv/uv" python install "$FF_PY_VERSION" --no-bin
            fi
            [ -x "$FF/venv/bin/python" ] || run "FaceFusion environment" "$SYSTEM/uv/uv" venv "$FF/venv" --python "$FF_PY_VERSION" --seed
            grep -v '^onnxruntime' "$FF/requirements.txt" > "$SYSTEM/facefusion-requirements.txt"
            echo "$FF_ONNX_NOW" >> "$SYSTEM/facefusion-requirements.txt"
            run "FaceFusion packages" "$SYSTEM/uv/uv" pip install --python "$FF/venv/bin/python" -r "$SYSTEM/facefusion-requirements.txt"
            # onnxruntime finds its pip CUDA/cuDNN only once they are loaded: a .pth line loads them when this Python
            # starts (cheap when there is no NVIDIA driver: it fails quietly and FaceFusion runs on the CPU)
            site=$("$FF/venv/bin/python" -c "import site; print(site.getsitepackages()[0])")
            echo "import os; exec(\"try:\\n import onnxruntime\\n onnxruntime.preload_dlls()\\nexcept Exception:\\n pass\") if os.environ.get('FORGE_STUDIO_NO_PRELOAD') is None else None" > "$site/forge-studio-cuda.pth"
            printf '%s' "$FF_TAG" > "$FF/.forge-studio"
            info "ready: $FF (its models come the first time they are used)"
        fi
    fi

    # --------------------------------------------------------------------------------- prompt writer engine
    if [ "$NO_WRITER" = 0 ] && [ ! -x "$SYSTEM/llama.cpp/llama-server" ]; then
        # Vulkan (the GPU) when the system has its loader; else the CPU build (slower, the same results)
        kind="vulkan-x64"
        ldconfig -p 2>/dev/null | grep -q 'libvulkan\.so\.1' || kind="x64"
        step "llama.cpp $LLAMA_RELEASE ($kind: runs the prompt writer's language model)"
        [ "$kind" = "x64" ] && info "no Vulkan loader found (sudo apt install libvulkan1 gives the GPU build): the CPU build is used"
        get "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_RELEASE/llama-$LLAMA_RELEASE-bin-ubuntu-$kind.tar.gz" "$SYSTEM/llama.tar.gz"
        rm -rf "$SYSTEM/llama.tmp" && mkdir -p "$SYSTEM/llama.tmp"
        tar -xzf "$SYSTEM/llama.tar.gz" -C "$SYSTEM/llama.tmp"
        server=$(find "$SYSTEM/llama.tmp" -name llama-server -type f | head -1)
        [ -n "$server" ] || fail "llama-server is not in the llama.cpp download"
        rm -rf "$SYSTEM/llama.cpp" && mv "$(dirname "$server")" "$SYSTEM/llama.cpp"
        rm -rf "$SYSTEM/llama.tmp" "$SYSTEM/llama.tar.gz"
    fi

    # ------------------------------------------------------------------------- first start of Forge (offline part)
    step "Preparing Forge (its own repositories and the extensions' first-run setup)"
    ( cd "$WEBUI" && SD_WEBUI_RESTARTING=1 "$VENV_PY" launch.py --exit --skip-torch-cuda-test ) \
        || fail "Forge's first-run preparation failed."
fi

# ------------------------------------------------------------------------------------------------- models
[ -x "$VENV_PY" ] || fail "Forge Studio is not installed yet: run ./install.sh first."
if [ -z "$MODELS" ]; then
    if [ "$YES" = 1 ]; then MODELS="recommended"
    else
        step "Models"
        sizes=$(steps preset-sizes)
        gb() { echo "$sizes" | awk -F= -v k="$1" '$1==k{print $2}'; }
        echo "   Which models should be downloaded now? (./download-models.sh brings more later)"
        echo "     1) Minimal      ~$(gb minimal) GB   only the LCM + panorama LoRAs (bring your own checkpoints)"
        echo "     2) Recommended  ~$(gb recommended) GB   SD 1.5 + AnimateDiff + ControlNet + upscalers + prompt writer"
        echo "     3) Video        ~$(gb video) GB   Recommended + Wan 2.2 video + character replacement"
        echo "     4) Everything   ~$(gb all) GB  + SDXL + FIBO 2.0 + FLUX 3 (FLUX 3 needs a Hugging Face token)"
        echo "     5) Choose group by group"
        echo "     0) None now"
        read -r -p "   Your choice [2] " choice || choice=""
        case "${choice// /}" in
            1) MODELS=minimal ;; 3) MODELS=video ;; 4) MODELS=all ;; 0) MODELS=none ;;
            5) picked=""
               while IFS='=' read -r key size title; do
                   ask "$title (~$size GB)?" 0 && picked="$picked,${key#group:}"
               done < <(echo "$sizes" | grep '^group:')
               MODELS="${picked#,}"; [ -z "$MODELS" ] && MODELS=minimal ;;
            *) MODELS=recommended ;;
        esac
    fi
fi

if [ "$MODELS" != "none" ]; then
    if [ "$MODELS" = "all" ] || [[ "$MODELS" == *flux3* ]]; then
        step "Hugging Face (FLUX 3's license)"
        check() { HF_TOKEN="$1" "$VENV_PY" "$INSTALLER/download_models.py" --check-token 2>/dev/null | tail -1; return "${PIPESTATUS[0]}"; }
        token=""
        for t in "$HF_TOKEN_ARG" "$(cat "$HF_HOME/token" 2>/dev/null)" "$(cat "$HOME/.cache/huggingface/token" 2>/dev/null)"; do
            [ -z "$t" ] && continue
            who=$(check "$t"); code=$?
            if [ $code = 0 ] || [ $code = 4 ]; then token="$t"; info "Hugging Face: ${who:-not reachable, the saved token is tried}"; break; fi
            [ $code = 3 ] && warn "the token works ($who) but FLUX 3's license is not accepted yet: https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy"
        done
        if [ -z "$token" ] && [ "$YES" = 0 ]; then
            echo "   FLUX 3 Klein is free, but its maker asks every user to accept its license once on Hugging Face:"
            echo "     1. https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy : sign in, 'Agree and access repository'."
            echo "     2. https://huggingface.co/settings/tokens/new?tokenType=read : 'Create token', then 'Copy'."
            echo "     3. Paste it here (it is not shown). It is kept in this folder, _cache/hf/token."
            command -v xdg-open >/dev/null && xdg-open "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy" >/dev/null 2>&1 || true
            for try in 1 2 3 4 5; do
                read -r -s -p "   Paste the token (Enter = skip FLUX 3) " t || t=""; echo
                [ -z "$t" ] && break
                who=$(check "$t"); code=$?
                if [ $code = 0 ] || [ $code = 4 ]; then token="$t"; mkdir -p "$HF_HOME"; printf '%s' "$t" > "$HF_HOME/token"; chmod 600 "$HF_HOME/token"; info "Hugging Face: $who. Saved."; break; fi
                [ $code = 3 ] && warn "The token works ($who), but the license is not accepted yet." || warn "Hugging Face did not accept this token."
            done
        fi
        [ -z "$token" ] && warn "No token that may fetch FLUX 3: it is skipped (./download-models.sh --models flux3 brings it later)"
        [ -n "$token" ] && export HF_TOKEN="$token"
    fi
    step "Downloading models ($MODELS)"
    if "$VENV_PY" -c "import json,sys; sys.exit(0 if sys.argv[2] in json.load(open(sys.argv[1]))['presets'] else 1)" "$INSTALLER/models.json" "$MODELS"; then
        "$VENV_PY" "$INSTALLER/download_models.py" --preset "$MODELS" || warn "Some models did not finish. Run ./download-models.sh to resume them."
    else
        "$VENV_PY" "$INSTALLER/download_models.py" --groups "$MODELS" || warn "Some models did not finish. Run ./download-models.sh to resume them."
    fi
    if { [ "$MODELS" = "all" ] || [[ "$MODELS" == *fibo* ]]; } && [ "$MODELS_ONLY" = 0 ]; then
        step "FIBO 2.0 runtime (its own ComfyUI-based environment, Python 3.11 + PyTorch 2.9; ~4 GB)"
        run "Installing Python 3.11" "$SYSTEM/uv/uv" python install 3.11 --no-bin
        py311=$("$SYSTEM/uv/uv" python find 3.11)
        "$py311" "$WEBUI/extensions/sd-forge-fibo2/fibo2/setup_runtime.py" install \
            || warn "The FIBO runtime did not install; the FIBO panel's 'Install/verify' button retries it."
    fi
fi
steps checkpoint || true

# ------------------------------------------------------------------------------------------- menu entry
if [ "$MODELS_ONLY" = 0 ] && [ "$NO_SHORTCUT" = 0 ]; then
    step "Menu entry"
    apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$apps"
    cat > "$apps/forge-studio.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Forge Studio
Comment=Stable Diffusion Forge with a video editor, Video Studio, Characters and more
Exec="$ROOT/forge-studio.sh"
Path=$ROOT
Icon=$ROOT/forge-studio.png
Terminal=true
Categories=Graphics;AudioVideo;
EOF
    info "Forge Studio in the applications menu ($apps/forge-studio.desktop)"
fi

echo
echo "${c_grn}  Forge Studio is installed.${c_off}"
echo "  Start it with ./forge-studio.sh (or from the applications menu)."
echo "  More models any time: ./download-models.sh"
if [ "$YES" = 0 ] && [ "$MODELS_ONLY" = 0 ] && ask "Start Forge Studio now?" 1; then exec "$ROOT/forge-studio.sh"; fi
exit 0
