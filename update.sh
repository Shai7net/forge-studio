#!/usr/bin/env bash
# Updates Forge Studio: the newest code from GitHub, then the setup again (it keeps your settings, models and the
# extensions' data, and only adds what changed).
cd "$(dirname "$0")" || exit 1
. installer/env.sh
if ! git pull --ff-only; then
    echo
    echo "The update could not be pulled. If you changed files of Forge Studio itself, see README, \"Updating\"."
    exit 1
fi
exec bash installer/install.sh --models none "$@"
