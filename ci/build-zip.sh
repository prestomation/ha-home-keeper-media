#!/usr/bin/env bash
# Build home_keeper_media.zip, the file that HACS installs (hacs.json).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../custom_components/home_keeper_media"
zip -q -r ../../home_keeper_media.zip . \
  -x "*/__pycache__/*" "__pycache__/*" "*.pyc" ".*" "*/.*"
