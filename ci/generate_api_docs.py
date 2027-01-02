#!/usr/bin/env python3
"""Write the API reference of the docs site from the integration.

The names come from ``api_surface.py``. The labels and descriptions come from
``services.yaml`` and ``strings.json``, which Home Assistant shows in its own dialogs.
So the page and the dialogs have the same text. ``npm run sync`` in ``website/`` runs
this after ``sync-docs.mjs``, and the page is not in git.

    python3 ci/generate_api_docs.py            # write website/developer/api.md
    python3 ci/generate_api_docs.py --stdout   # print the page
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "home_keeper_media"
#: The name that the integration has in this script only.
PACKAGE = "hkm_docs"
OUT = ROOT / "website" / "developer" / "api.md"
#: website/scripts/doc-map.mjs has the same title and position.
TITLE = "API reference"
POSITION = 2

HEAD = f"""---
title: {TITLE}
sidebar_position: {POSITION}
format: md
---

<!-- ci/generate_api_docs.py writes this file. Do not edit it. -->

Each service, websocket command and event of Home Keeper Media. The labels and the
descriptions are the text that Home Assistant shows in its dialogs. To start, read the
[integration guide](/developer/integrating).

"""


def load_surface() -> ModuleType:
    """Load ``api_surface.py`` with no Home Assistant.

    The ``__init__.py`` of the integration imports Home Assistant. An empty package with
    the same folder takes its place, so the imports from ``core`` work.
    """
    package = ModuleType(PACKAGE)
    package.__path__ = [str(COMPONENT)]
    sys.modules[PACKAGE] = package
    return importlib.import_module(f"{PACKAGE}.api_surface")


def cell(text: object) -> str:
    """Text for 1 cell of a table."""
    return " ".join(str(text or "").split()).replace("|", r"\|")


def selector(config: dict[str, Any] | None) -> str:
    """The type of a field, with the limits that a caller must know."""
    if not config:
        return ""
    kind, options = next(iter(config.items()))
    options = options or {}
    if kind == "select":
        values = [o["value"] if isinstance(o, dict) else o for o in options["options"]]
        return f"select ({', '.join(map(str, values))})"
    limits = [f"{key} {options[key]}" for key in ("min", "max") if key in options]
    return f"{kind} ({', '.join(limits)})" if limits else str(kind)


def table(head: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    lines = [head, ("---",) * len(head), *rows]
    return "".join(f"| {' | '.join(line)} |\n" for line in lines) + "\n"


def _gate(admin_only: bool) -> str:
    return "Admin only" if admin_only else "All users"


def render(surface: Any, described: dict[str, Any], strings: dict[str, Any]) -> str:
    """The full page."""
    page = HEAD + "## Services\n\n"
    for call in surface.SERVICES:
        text = strings["services"][call.name]
        note = ". Ask for the reply, because the service changes nothing."
        page += (
            f"### `home_keeper_media.{call.name}`\n\n{cell(text['description'])}\n\n"
        )
        page += f"**{_gate(call.admin_only)}**{note if call.only_reply else '.'}\n\n"
        fields = (described.get(call.name) or {}).get("fields") or {}
        rows = [
            (
                f"`{name}`" + (" (required)" if (field or {}).get("required") else ""),
                cell(text["fields"][name]["name"]),
                cell(selector((field or {}).get("selector"))),
                cell(text["fields"][name]["description"]),
            )
            for name, field in fields.items()
        ]
        if rows:
            page += table(("Field", "Label", "Type", "Description"), rows)
    page += "## Websocket commands\n\n"
    page += "A command with the name of a service has the same fields and rule.\n\n"
    page += table(
        ("Command", "Who"),
        [(f"`{c.name}`", _gate(c.admin_only)) for c in surface.WEBSOCKET_COMMANDS],
    )
    page += "## Events\n\n[Events](/developer/events) says when each event fires.\n\n"
    page += table(
        ("Event", "Data"),
        [
            (f"`{event.name}`", ", ".join(f"`{field}`" for field in event.fields))
            for event in surface.EVENTS
        ],
    )
    page += "## Errors\n\nThe key of an error stays the same in each language.\n\n"
    page += table(
        ("Key", "Message"),
        [
            (f"`{key}`", cell(value["message"]))
            for key, value in sorted(strings["exceptions"].items())
        ],
    )
    return page.rstrip() + "\n"


def main(argv: list[str]) -> int:
    import yaml

    described = yaml.safe_load((COMPONENT / "services.yaml").read_text("utf-8"))
    strings = json.loads((COMPONENT / "strings.json").read_text("utf-8"))
    page = render(load_surface(), described, strings)
    if "--stdout" in argv:
        sys.stdout.write(page)
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    print(f"[generate-api-docs] wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
