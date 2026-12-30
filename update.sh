#!/usr/bin/env bash
# Updates Forge Studio: the newest code from GitHub, then the setup again (it keeps your settings, models and the
# extensions' data, and only adds what changed).
cd "$(dirname "$0")" || exit 1
. installer/env.sh
if [ ! -e .git ]; then
    # a copy from "Download ZIP" has no git folder yet
    if [ ! -x forge/webui/venv/bin/python ]; then
        echo "Forge Studio is not installed in this folder yet: run ./install.sh first."
        exit 1
    fi
    forge/webui/venv/bin/python installer/connect_github.py || exit 1
elif ! git pull --ff-only; then
    echo
    echo "The update could not be pulled. If you changed files of Forge Studio itself, see README, \"Updating\"."
    exit 1
fi
exec bash installer/install.sh --models none "$@"
