#!/usr/bin/env bash
# The pure unit tier: requirements-test.txt is enough, with no Home Assistant.
#
# `-p no:pytest_homeassistant` turns off the plugin of the component tier, which loads
# into every pytest run where it is installed. Arguments go to pytest.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export HKM_HYPOTHESIS_PROFILE="${HKM_HYPOTHESIS_PROFILE:-ci}"
python -m pytest tests/unit -p no:pytest_homeassistant "$@"
