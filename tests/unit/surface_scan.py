"""Reads the surfaces of the integration from its source, with no Home Assistant.

It reads names that are a literal or an ``f"{DOMAIN}/…"`` string. It also knows the 2
loops that register each row of ``api_surface.SERVICES``, and the 1 place that fires an
event of the core. A name of any other shape raises ``ValueError``, so a surface cannot
hide from the checks.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

DOMAIN = "home_keeper_media"
COMPONENT = Path(__file__).resolve().parents[2] / "custom_components" / DOMAIN
FILES = sorted(COMPONENT.rglob("*.py"))

#: The places, which share their transitions.
PLACES = ("room", "bookcase", "shelf")

#: A call to one of these in the handler is the admin gate of a service.
SERVICE_GATES = {"async_register_admin_service"}


def _name(node: ast.expr) -> str:
    """The run-time string of *node*."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id == "DOMAIN":
        return DOMAIN
    if isinstance(node, ast.JoinedStr):
        return "".join(
            _name(part.value if isinstance(part, ast.FormattedValue) else part)
            for part in node.values
        )
    raise ValueError(f"line {node.lineno}: use a literal name, not {ast.unparse(node)}")


def _called(node: ast.Call) -> str:
    return ast.unparse(node.func).split(".")[-1]


def _calls(source: str) -> Iterator[ast.Call]:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            yield node


def table_loops(source: str) -> list[ast.For]:
    """Each ``for spec in SERVICES:`` loop."""
    return [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.For)
        and (ast.unparse(node.target), ast.unparse(node.iter)) == ("spec", "SERVICES")
    ]


def _in_table_loop(source: str) -> set[int]:
    """The line of each call in a loop that registers ``spec.name`` of the table."""
    return {
        call.lineno
        for loop in table_loops(source)
        for call in ast.walk(loop)
        if isinstance(call, ast.Call)
        and len(call.args) > 1
        and ast.unparse(call.args[1]) == "spec.name"
    }


def services(source: str) -> dict[str, bool]:
    """``{service: admin only}`` for each registration outside the table."""
    found: dict[str, bool] = {}
    table = _in_table_loop(source)
    for call in _calls(source):
        if call.lineno in table:
            continue
        admin = _called(call) in SERVICE_GATES
        if admin:
            found[_name(call.args[2])] = True
        elif ast.unparse(call.func).endswith("services.async_register"):
            found[_name(call.args[1])] = False
    return found


def websocket_commands(source: str) -> dict[str, bool]:
    """``{command: admin only}``, from the decorators of each handler."""
    found: dict[str, bool] = {}
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        decorators = [ast.unparse(d) for d in node.decorator_list]
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            if _called(decorator) != "websocket_command":
                continue
            schema = decorator.args[0]
            if not isinstance(schema, ast.Dict):
                raise ValueError(f"line {schema.lineno}: use a dict literal")
            for key, value in zip(schema.keys, schema.values, strict=True):
                if key is not None and "'type'" in ast.unparse(key):
                    admin = any(d.endswith("require_admin") for d in decorators)
                    found[_name(value)] = admin
    return found


#: The store fires each event of a change of the core with this name.
CORE_EVENT = "f'{DOMAIN}_{event.name}'"


def events(source: str) -> set[str]:
    """The name of each bus event that the source fires, without those of the core."""
    return {
        _name(call.args[0])
        for call in _calls(source)
        if ast.unparse(call.func).endswith(("bus.async_fire", "bus.fire"))
        and ast.unparse(call.args[0]) != CORE_EVENT
    }


def core_events(source: str) -> set[str]:
    """The name of each event that a transition or the store makes."""
    found: set[str] = set()
    for call in _calls(source):
        if ast.unparse(call.func) not in ("draft.fire", "Event"):
            continue
        name = ast.unparse(call.args[0])
        if name.startswith("f'{NOUNS[section]}_"):
            verb = name.removeprefix("f'{NOUNS[section]}_").removesuffix("'")
            found |= {f"{DOMAIN}_{noun}_{verb}" for noun in PLACES}
        elif name != "name":  # `Draft.fire` itself
            found.add(f"{DOMAIN}_{_name(call.args[0])}")
    return found


def sources() -> list[str]:
    return [path.read_text(encoding="utf-8") for path in FILES]
