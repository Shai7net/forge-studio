#!/usr/bin/env bash
# More models for Forge Studio (the same menu as during setup). Also:
#   ./download-models.sh --models video
#   ./download-models.sh --models flux3 --hf-token hf_xxx
cd "$(dirname "$0")" && exec bash installer/install.sh --models-only "$@"
