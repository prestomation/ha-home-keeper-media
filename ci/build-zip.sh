#!/usr/bin/env bash
# Build home_keeper_media.zip, the file that HACS installs (hacs.json). Of the frontend
# it has only the 2 bundles.
set -euo pipefail
bash "$(dirname "${BASH_SOURCE[0]}")/build-frontend.sh"
cd "$(dirname "${BASH_SOURCE[0]}")/../custom_components/home_keeper_media"
zip -q -r ../../home_keeper_media.zip . \
  -x "*/__pycache__/*" "__pycache__/*" "*.pyc" ".*" "*/.*" "frontend/*"
zip -q ../../home_keeper_media.zip frontend/dist/media-tab.js frontend/dist/media-card.js
