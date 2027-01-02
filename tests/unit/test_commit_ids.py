"""Each script that reads a commit id of this repository accepts 64 digits, and 40.

This repository uses the SHA-256 object format of git, so its commit ids have 64 hex
digits. Most repositories use SHA-1 with 40. Each test runs the script in a small
repository of both formats. The tag step of ``release.yml`` has the same check in
``test_ci_release_publish_gate.py``.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

CI = Path(__file__).resolve().parents[2] / "ci"
DIGITS = {"sha1": 40, "sha256": 64}


def _load(name: str) -> ModuleType:
    """A new copy of a script, so a test can change its ROOT."""
    alias = "commit_ids_" + name.replace("-", "_")
    spec = importlib.util.spec_from_file_location(alias, CI / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)
    return module


class Repo:
    """A git repository in a temporary directory."""

    def __init__(self, path: Path, object_format: str) -> None:
        self.path = path
        self.git("init", "-q", "-b", "main", f"--object-format={object_format}")

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=self.path,
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def commit(self, files: dict[str, str], message: str = "change") -> str:
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")


@pytest.fixture(params=DIGITS)
def repo(tmp_path: Path, request: pytest.FixtureRequest) -> Repo:
    made = Repo(tmp_path, request.param)
    assert len(made.commit({"README.md": "x\n"})) == DIGITS[request.param]
    return made


def test_mutation_scope_reads_the_merge_base(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    scope = _load("mutation_scope")
    monkeypatch.setattr(scope, "ROOT", repo.path)
    base = repo.commit({"core.py": "def a():\n    return 1\n"})
    repo.commit({"core.py": "def a():\n    return 2\n"})
    assert scope.changed_hunks(base, ["core.py"]) == {"core.py": [(2, 2)]}


def test_the_changelog_check_reads_the_merge_base(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    gap = _load("check-changelog-release-gap")
    # The script loads its parser from its own directory, and reads git in ROOT.
    monkeypatch.setattr(gap, "_load_release_issues", lambda: _load("release-issues"))
    monkeypatch.setattr(gap, "ROOT", repo.path)
    section = "# Changelog\n\n## [1.0.0]\n\n- **One.**\n"
    base = repo.commit({"CHANGELOG.md": section})
    repo.git("tag", "v1.0.0")
    monkeypatch.setattr(sys, "argv", ["check", "--base", base])
    assert gap.main() == 0
    repo.commit({"CHANGELOG.md": section + "- **Two.**\n"})
    assert gap.main() == 1
    assert "1.0.0" in capsys.readouterr().err


def test_the_docs_drift_report_reads_the_last_commit(repo: Repo) -> None:
    docs = _load("docs")
    text = (
        "---\ntitle: T\nsummary: S\nimplements:\n  - code.py\n---\n\n"
        "# T\n\n## Goals\n\n- G.\n"
    )
    repo.commit({"design.md": text, "code.py": "a = 1\n"}, "first")
    repo.commit({"code.py": "a = 2\n"}, "second")
    doc = docs.Doc("design", "design.md", "design", text, {"implements": ["code.py"]})
    report = docs.drift_detail(repo.path, doc, ["code.py"])
    assert " second\n" in report
    assert "first" not in report
