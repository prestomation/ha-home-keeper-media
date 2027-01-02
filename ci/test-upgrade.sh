#!/usr/bin/env bash
# The upgrade tier: the oldest supported Home Assistant, then HA_TAG (default: stable), on
# 1 config directory. It starts and stops its own containers. Arguments go to pytest.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python -m pytest tests/upgrade --confcutdir=tests/upgrade -v --tb=short \
  -p no:socket -p no:pytest_socket -p no:pytest_homeassistant "$@"
