#!/usr/bin/env bash
# The Docker integration tier. Start Home Assistant first: bash ci/ha.sh up
#
# The tests use real HTTP. pytest-socket (its plugin name is `socket`) and the harness of
# the component tier both block the network, so both stay off. Arguments go to pytest.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python -m pytest tests/integration --confcutdir=tests/integration -v --tb=short \
  -p no:socket -p no:pytest_socket -p no:pytest_homeassistant "$@"
