"""A user updates Home Assistant from the oldest supported version to the newest.

The test starts the oldest Home Assistant on a copy of the fixture, stops it, and starts
``HA_TAG`` on the same config directory. Home Assistant runs its own storage migrations
between, and the integration must load with no repair issue.

The code of the integration is the same in both runs. The first release adds a run that
starts with the code of the last release.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ha_client import HOME_KEEPER_ENTRY, MEDIA_ENTRY, Client

ROOT = Path(__file__).resolve().parents[2]
POSTER = ROOT / "tests" / "fake_tmdb" / "posters" / "plain.jpg"
FIXTURE = ROOT / "tests" / "integration" / "ha_config"


def _oldest() -> str:
    for line in (ROOT / "ci" / "oldest-ha.env").read_text().splitlines():
        if line.startswith("OLDEST_HA="):
            return line.partition("=")[2]
    raise AssertionError("ci/oldest-ha.env has no OLDEST_HA")


def _script(command: str, config: Path, tag: str) -> str:
    env = {
        **os.environ,
        "HA_CONFIG": str(config),
        "HA_TAG": tag,
        "HA_PROJECT": "hkm-upgrade",
    }
    done = subprocess.run(
        ["bash", str(ROOT / "ci" / "ha.sh"), command],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@contextmanager
def _home_assistant(config: Path, tag: str) -> Iterator[Client]:
    try:
        _script("up", config, tag)
        yield Client()
        # The log gate reads the log of the run on the new version.
        (ROOT / "ha.log").write_text(_script("logs", config, tag), encoding="utf-8")
    finally:
        _script("down", config, tag)


def _check(ha: Client) -> str:
    entries = ha.entries()
    assert entries[HOME_KEEPER_ENTRY]["state"] == "loaded"
    assert entries[MEDIA_ENTRY]["state"] == "loaded"
    assert ha.issues() == set()
    return str(ha.get("/api/config").json()["version"])


def test_the_entry_survives_the_update(tmp_path: Path) -> None:
    config = tmp_path / "config"
    shutil.copytree(FIXTURE, config)
    with _home_assistant(config, _oldest()) as ha:
        old = _check(ha)
        item = ha.media("add_item", title="Night Ferry", copy={"format": "dvd"})["item"]
        path = f"/api/home_keeper_media/posters/{item['id']}"
        item = ha.upload(path, POSTER.read_bytes()).json()["item"]
    with _home_assistant(config, os.environ.get("HA_TAG", "stable")) as ha:
        new = _check(ha)
        found = ha.media("get_item", item_id=item["id"])["item"]
        assert found["copies"]
        assert found["poster"] == item["poster"]
        assert ha.get(found["poster"]).content.startswith(b"\xff\xd8\xff")
    assert old == _oldest() and new != old
