#!/usr/bin/env bash
# Starts Forge Studio and opens it in its own app window (Chrome/Chromium/Edge app mode; else the default browser).
# This terminal is the server: closing it (or Ctrl+C) stops Forge Studio. Options go on to Forge (e.g. --port 7870,
# --listen to open it to your network, --medvram for cards under 8 GB).
cd "$(dirname "$0")" || exit 1
. installer/env.sh
PORT=7860
prev=""; for a in "$@"; do [ "$prev" = "--port" ] && PORT="$a"; case "$a" in --port=*) PORT="${a#--port=}" ;; esac; prev="$a"; done
URL="http://127.0.0.1:$PORT/"
PY="forge/webui/venv/bin/python"
if [ ! -x "$PY" ]; then
    echo "Forge Studio is not installed yet: run ./install.sh first."
    exit 1
fi
APP=""
for b in google-chrome google-chrome-stable chromium chromium-browser microsoft-edge brave-browser; do
    if command -v "$b" >/dev/null; then APP="$(command -v "$b")"; break; fi
done
open_window() {
    if [ -n "$APP" ]; then "$APP" --app="$URL" >/dev/null 2>&1 &
    elif command -v xdg-open >/dev/null; then xdg-open "$URL" >/dev/null 2>&1 &
    else echo "Open $URL in your browser."; fi
}
# already running: only open the window
if curl -s -o /dev/null -m 2 "$URL"; then open_window; exit 0; fi
# Forge opens the window itself as soon as it is ready (webui.py, SD_WEBUI_STARTUP_APP); not on a headless server
if [ -z "${SD_WEBUI_RESTARTING:-}" ] && { [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; }; then
    if [ -n "$APP" ]; then
        export SD_WEBUI_STARTUP_APP="$APP" SD_WEBUI_STARTUP_APP_ARGS="--app=$URL --new-window"
    elif command -v xdg-open >/dev/null; then
        export SD_WEBUI_STARTUP_APP="$(command -v xdg-open)" SD_WEBUI_STARTUP_APP_ARGS="$URL"
    fi
fi
# no NVIDIA card: Forge runs on the CPU (slow, for trying the interface)
EXTRA=()
command -v nvidia-smi >/dev/null || EXTRA=(--always-cpu --skip-torch-cuda-test)
cd forge/webui || exit 1
export SD_WEBUI_RESTART=tmp/restart ERROR_REPORTING=FALSE
mkdir -p tmp
while true; do
    "../../$PY" launch.py --api --no-download-sd-model "${EXTRA[@]}" "$@"
    [ -f tmp/restart ] || break
done
