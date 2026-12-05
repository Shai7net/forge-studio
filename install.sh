#!/usr/bin/env bash
# Forge Studio setup on Linux. Options are passed on to installer/install.sh, for example:
#   ./install.sh --yes --models recommended
cd "$(dirname "$0")" && exec bash installer/install.sh "$@"
