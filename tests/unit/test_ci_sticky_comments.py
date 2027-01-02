"""A workflow that looks for its own comment finds it, and only its own.

An issue can have more comments than 1 page of the API, and another user can write the
same marker. A workflow that takes the wrong comment changes the text of that user.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
FILES = sorted(
    path
    for path in WORKFLOWS.glob("*.yml")
    if "listComments" in path.read_text("utf-8")
)
SEARCH = re.compile(r"\bcomments\.(?:find|some)\(.*?marker\)", re.S)


def test_there_are_such_workflows() -> None:
    assert len(FILES) >= 4


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_the_search_reads_each_page_and_only_the_bot(path: Path) -> None:
    text = path.read_text("utf-8")
    pages = text.count("github.paginate(github.rest.issues.listComments")
    assert text.count("listComments") == pages
    found = SEARCH.findall(text)
    assert len(found) == pages
    for search in found:
        assert "login === 'github-actions[bot]'" in search
