#!/usr/bin/env bash
# Build the 2 bundles of the frontend: frontend/dist/media-tab.js and media-card.js.
#
#   bash ci/build-frontend.sh              # build
#   bash ci/build-frontend.sh --if-old     # build only if a source is newer
#
# No package needs an install script, so none runs.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../custom_components/home_keeper_media/frontend"
if [ "${1:-}" = "--if-old" ] && [ -f dist/media-tab.js ] && [ -f dist/media-card.js ] \
  && [ -z "$(find src ../const.py rollup.config.mjs package-lock.json -newer dist/media-card.js)" ]; then
  exit 0
fi
if [ ! -d node_modules ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then
  npm ci --ignore-scripts --no-audit --no-fund
fi
npm run --silent build
ls -l dist/media-tab.js dist/media-card.js
