"""Set-up of the pure unit tier: no Home Assistant, only pytest and Hypothesis.

``custom_components.home_keeper_media.__init__`` imports Home Assistant. This file puts
stub parent packages in ``sys.modules``, so a test can import the pure modules under
their real names, for example ``custom_components.home_keeper_media.core.models``.
Mutation testing needs the real name, because mutmut finds a mutant by it.

The stubs would hide the real integration from the component tier, so the 2 tiers never
run in the same pytest call.

``HKM_HYPOTHESIS_PROFILE`` selects 1 of 4 profiles:

* ``dev`` (default): shrinks a failure and keeps the example database.
* ``ci``: the same inputs in each run, so a red run is a defect and not chance.
* ``nightly``: other inputs in each run, and 20 times as many. ``ci/test-models.sh``.
* ``mutmut``: no shrinking, because a mutant only has to make the test fail.

The database is off in all but ``dev``. mutmut runs its mutants at the same time
in 1 directory, so an input that breaks 1 mutant would fail the next clean run.
"""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path

from hypothesis import HealthCheck, Phase, settings

ROOT = Path(__file__).resolve().parents[2]


def _stub_package(name: str, path: Path) -> None:
    """Register an empty package, so its ``__init__.py`` never runs."""
    package = types.ModuleType(name)
    package.__path__ = [str(path)]
    sys.modules[name] = package


_COMPONENTS = ROOT / "custom_components"
_stub_package("custom_components", _COMPONENTS)
_stub_package("custom_components.home_keeper_media", _COMPONENTS / "home_keeper_media")

settings.register_profile("dev", max_examples=100, deadline=None, print_blob=True)
settings.register_profile(
    "ci",
    max_examples=100,
    deadline=None,
    derandomize=True,
    database=None,
    print_blob=True,
)
settings.register_profile(
    "nightly", max_examples=2000, deadline=None, database=None, print_blob=True
)
settings.register_profile(
    "mutmut",
    max_examples=25,
    deadline=None,
    derandomize=True,
    database=None,
    phases=(Phase.explicit, Phase.reuse, Phase.generate),
    suppress_health_check=[
        HealthCheck.too_slow,
        HealthCheck.filter_too_much,
        HealthCheck.data_too_large,
    ],
)
settings.load_profile(os.environ.get("HKM_HYPOTHESIS_PROFILE", "dev"))
