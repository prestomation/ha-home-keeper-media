#!/usr/bin/env bash
# The component tier: the integration in Home Assistant's own test harness.
#
# --confcutdir keeps the conftest.py files of other tiers out. Arguments go to pytest.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export HKM_HYPOTHESIS_PROFILE="${HKM_HYPOTHESIS_PROFILE:-ci}"
python -m pytest tests/component --confcutdir=tests/component \
  -o asyncio_mode=auto -p no:cacheprovider "$@"
