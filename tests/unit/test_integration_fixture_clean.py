"""The committed Docker fixture is the seed, and holds no state of a local run.

``ci/ha.sh`` mounts a copy of ``tests/integration/ha_config``, so a run does not write
here. Somebody can still mount it by hand, and Home Assistant then adds its own keys to
``.storage/core.config_entries`` and raises the ``minor_version``. The seed must stay
small, so that it loads on the oldest and on the newest Home Assistant.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

HA_CONFIG = ROOT / "tests" / "integration" / "ha_config"
CONFIG_ENTRIES = HA_CONFIG / ".storage" / "core.config_entries"

RESTORE = (
    "Restore it with `git checkout -- tests/integration/ha_config/` and re-commit."
)

#: Exactly the keys the seed is meant to carry. Anything else is Home Assistant's
#: runtime bookkeeping (``created_at``, ``modified_at``, ``discovery_keys``,
#: ``subentries``, …) written by a local container run. Widening this set is a
#: deliberate edit, do it when a new Home Assistant needs a key to load the entry,
#: never to make a dirty fixture pass.
SEEDED_ENTRY_KEYS = {
    "entry_id",
    "version",
    "minor_version",
    "domain",
    "title",
    "data",
    "options",
    "pref_disable_new_entities",
    "pref_disable_polling",
    "source",
    "unique_id",
    "disabled_by",
}


def _payload() -> dict:
    return json.loads(CONFIG_ENTRIES.read_text(encoding="utf-8"))


def test_seeded_config_entry_carries_no_runtime_state() -> None:
    entries = _payload()["data"]["entries"]
    domains = [entry.get("domain") for entry in entries]
    assert domains == ["home_keeper", "home_keeper_media", "marketplace"], (
        f"the seed holds 3 entries, in this order, and has {domains}. "
        f"A local container run adds its own. {RESTORE}"
    )
    for entry in entries:
        extra = sorted(set(entry) - SEEDED_ENTRY_KEYS)
        assert not extra, (
            f"the committed config-entry fixture carries key(s) Home Assistant writes "
            f"at runtime: {extra}. That means a local run was committed. {RESTORE}"
        )


def test_only_marketplace_is_off() -> None:
    """Marketplace downloads its catalogs at start, and that work is not ours.

    It makes a full garbage collection run during the tests, which stops the event loop
    for 0.2 to 0.3 s, and the log gate can then blame this integration. A disabled entry
    is how a user turns it off. With no entry, Home Assistant adds one.
    """
    disabled = [e["disabled_by"] for e in _payload()["data"]["entries"]]
    assert disabled == [None, None, "user"]


def test_seeded_config_entry_still_loads_the_integration() -> None:
    """A restore by hand that drops a required key breaks the start."""
    entry = _payload()["data"]["entries"][1]
    missing = sorted(SEEDED_ENTRY_KEYS - set(entry))
    assert not missing, f"the seeded config entry is missing key(s): {missing}."
    assert entry["domain"] == "home_keeper_media"
    assert entry["entry_id"], "the seeded entry needs a stable entry_id"


def test_storage_envelope_is_the_seed_not_a_migrated_copy() -> None:
    """Home Assistant bumps ``minor_version`` when it rewrites the store."""
    payload = _payload()
    assert payload["key"] == "core.config_entries"
    assert (payload["version"], payload["minor_version"]) == (1, 1), (
        "the config-entry store's version envelope changed, which is what Home "
        f"Assistant does when it rewrites the file. {RESTORE}"
    )
