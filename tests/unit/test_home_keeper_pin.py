"""The companions of the Docker tiers are in 1 file, each one at a place that stays."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_the_pin_is_a_stable_release() -> None:
    text = (ROOT / "ci" / "companions.env").read_text(encoding="utf-8")
    assert re.search(r"^HOME_KEEPER_REF=v\d+\.\d+\.\d+$", text, re.M)


def test_the_library_is_a_stable_release_or_a_commit() -> None:
    """The tag of a preview goes away when its pull request closes."""
    text = (ROOT / "ci" / "companions.env").read_text(encoding="utf-8")
    place = r"v\d+\.\d+\.\d+|[0-9a-f]{40}|[0-9a-f]{64}"
    assert re.search(rf"^LIBRARY_REF=({place})$", text, re.M)


@pytest.mark.parametrize("digest", ["sha1", "sha256"])
def test_a_companion_comes_from_the_id_of_a_commit(tmp_path: Path, digest: str) -> None:
    """With the script and a repository on the disk."""

    def git(*args: str) -> str:
        who = ["-c", "user.name=a", "-c", "user.email=a@example.com"]
        command = ["git", "-C", str(source), *who, *args]
        done = subprocess.run(command, check=True, capture_output=True, text=True)
        return done.stdout.strip()

    source = tmp_path / "ha-thing"
    source.mkdir()
    git("init", "--quiet", f"--object-format={digest}")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    (source / "a.txt").write_text("old")
    git("add", ".")
    git("commit", "--quiet", "--no-gpg-sign", "-m", "old")
    commit = git("rev-parse", "HEAD")
    (source / "a.txt").write_text("new")
    git("commit", "--quiet", "--no-gpg-sign", "-am", "new")
    (tmp_path / "ci").mkdir()
    script = (ROOT / "ci" / "fetch-companion.sh").read_text(encoding="utf-8")
    here = script.replace("https://github.com/prestomation", tmp_path.as_uri())
    assert here != script
    (tmp_path / "ci" / "fetch.sh").write_text(here)
    for ref, text in ((commit, "old"), (git("rev-parse", "HEAD"), "new")):
        out = subprocess.run(
            ["bash", str(tmp_path / "ci" / "fetch.sh"), "thing", ref],
            check=True,
            capture_output=True,
            text=True,
        )
        assert (Path(out.stdout.strip()) / "a.txt").read_text() == text
