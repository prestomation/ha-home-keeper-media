"""``scan_kit`` is a copy of Home Keeper Scanner, and nobody changes it here."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_copy_is_the_release() -> None:
    lock = json.loads((ROOT / "scanner.lock.json").read_text(encoding="utf-8"))
    found = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for folder in lock["folders"].values()
        for path in (ROOT / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    assert found
    assert found == lock["files"], "Change scan_kit in the repository of the scanner"
