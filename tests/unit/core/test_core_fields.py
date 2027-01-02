"""The checks of the input fields."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from core_support import examples
from hypothesis import example, given, settings
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import fields as f


def key_of(call, *args, **kwargs) -> tuple[str, dict[str, str]]:
    with pytest.raises(f.MediaError) as info:
        call(*args, **kwargs)
    assert str(info.value) == info.value.key
    return info.value.key, info.value.placeholders


def test_text():
    assert f.text("  a ", "x", 1) == "a"
    assert f.text(None, "x", 5) == ""
    assert key_of(f.text, 3, "x", 5) == ("invalid_field", {"field": "x"})
    assert key_of(f.text, " ", "x", 5, required=True) == (
        "field_required",
        {"field": "x"},
    )
    assert key_of(f.text, "abc", "x", 2) == (
        "field_too_long",
        {"field": "x", "max": "2"},
    )


def test_str_list():
    assert f.str_list([" a", "b", "a", ""], "x") == ["a", "b"]
    assert f.str_list(None, "x") == []
    assert f.str_list([str(n) for n in range(50)], "x")[49] == "49"
    assert key_of(f.str_list, "abc", "x") == ("invalid_field", {"field": "x"})
    assert key_of(f.str_list, [str(n) for n in range(51)], "x") == (
        "field_too_long",
        {"field": "x", "max": "50"},
    )
    assert key_of(f.str_list, ["y" * 201], "x")[1] == {"field": "x", "max": "200"}


def test_boolean():
    assert f.boolean(True, "x") is True
    assert key_of(f.boolean, 1, "x") == ("invalid_field", {"field": "x"})


def test_integer():
    assert f.integer(1, "x", low=1, high=3) == 1
    assert f.integer(3.0, "x", low=1, high=3) == 3
    assert isinstance(f.integer(3.0, "x", low=1, high=3), int)
    for bad in (True, 1.5, "1", None):
        assert key_of(f.integer, bad, "x", low=0, high=3) == (
            "invalid_field",
            {"field": "x"},
        )
    for bad in (0, 4):
        assert key_of(f.integer, bad, "x", low=1, high=3) == (
            "out_of_range",
            {"field": "x", "low": "1", "high": "3"},
        )


def test_money():
    assert f.money(None, "x") is None
    assert f.money(0, "x") == 0
    assert f.money(f.MAX_MONEY, "x") == f.MAX_MONEY
    assert f.money(2.5, "x") == 2.5
    assert isinstance(f.money(2.0, "x"), int)
    for bad in (True, "1", float("nan"), float("inf")):
        assert key_of(f.money, bad, "x") == ("invalid_field", {"field": "x"})
    for bad in (-1, f.MAX_MONEY + 1):
        assert key_of(f.money, bad, "x") == (
            "out_of_range",
            {"field": "x", "low": "0", "high": str(f.MAX_MONEY)},
        )


def test_iso_date():
    assert f.iso_date(" 2026-02-28 ", "x") == "2026-02-28"
    assert f.iso_date(date(2026, 1, 2), "x") == "2026-01-02"
    assert f.iso_date("", "x") is None
    assert f.iso_date(None, "x") is None
    for bad in ("2026-02-30", "20260201", "2026-W01-1", 5):
        assert key_of(f.iso_date, bad, "x") == ("invalid_date", {"field": "x"})


def test_timestamp():
    assert f.timestamp("2026-01-02T03:04:05+00:00", "x") == "2026-01-02T03:04:05+00:00"
    for other in ("2026-01-02T08:04:05+05:00", "2026-01-01T22:04:05-05:00"):
        assert f.timestamp(other, "x") == "2026-01-02T03:04:05+00:00"
    early = "0001-01-01T00:00:00+05:00"
    for bad in ("2026-01-02T03:04:05", "no", None, 3, early):
        assert key_of(f.timestamp, bad, "x") == ("invalid_date", {"field": "x"})


def test_choice():
    assert f.choice("a", "x", ("a", "b")) == "a"
    for bad in ("c", None, ["a"]):
        assert key_of(f.choice, bad, "x", ("a", "b")) == (
            "invalid_choice",
            {"field": "x", "options": "a, b"},
        )


@pytest.mark.parametrize(
    "code", ["4006381333931", "036000291452", "96385074", "10614141000415"]
)
def test_barcode_takes_a_correct_code(code):
    assert f.barcode(code, "x") == code
    wrong = code[:-1] + str((int(code[-1]) + 1) % 10)
    assert key_of(f.barcode, wrong, "x") == ("invalid_barcode", {})


def test_barcode_form():
    assert f.barcode("4-006381 333931", "x") == "4006381333931"
    assert f.barcode("", "x") == ""
    for bad in ("123456789", "abc", "00000000000", "٤٠٠٦٣٨١٣٣٣٩٣١"):
        assert key_of(f.barcode, bad, "x")[0] == "invalid_barcode"


FOLD_CASES = json.loads(Path(__file__).with_name("fold_cases.json").read_text("utf-8"))


@pytest.mark.parametrize("case", FOLD_CASES, ids=lambda case: case["case"])
def test_fold_gives_the_key_of_each_title(case):
    """With other keys, the links of an old document find nothing."""
    assert f.fold(case["title"]) == case["key"]


def test_fold():
    assert f.fold("  Amélie: The   Movie!") == "amelie the movie"
    assert f.fold("STRASSE") == f.fold("Straße")
    assert f.fold("电影") == "电影"
    assert f.fold("★") == ""
    assert f.fold(None) == ""


@settings(max_examples=examples(1000))
@example("\u03d3")
@example("\u1fbe\u0345")
@given(st.text())
def test_fold_twice_is_fold(value):
    assert f.fold(f.fold(value)) == f.fold(value)


def test_checks_with_a_limit():
    assert f.text_of(3)("abc", "x") == "abc"
    assert key_of(f.text_of(3), "abcd", "x")[0] == "field_too_long"
    assert f.text_of(3)("", "x") == ""
    assert key_of(f.text_of(3, required=True), "", "x")[0] == "field_required"
    assert f.id_or_none("", "x") is None
    assert f.id_or_none("a", "x") == "a"
    assert key_of(f.id_or_none, "a" * 201, "x")[0] == "field_too_long"
    assert f.int_of(1, 2)(None, "x") is None
    assert f.int_of(1, 2)(2, "x") == 2
    assert key_of(f.int_of(1, 2), 0, "x")[1] == {"field": "x", "low": "1", "high": "2"}
    assert f.count_of(2)(0, "x") == 0
    assert key_of(f.count_of(2), 3, "x")[1] == {"field": "x", "low": "0", "high": "2"}
    assert key_of(f.choice_of(("a",)), None, "x")[1] == {"field": "x", "options": "a"}
    assert f.choice_or_none(("a",))("", "x") is None
    assert f.choice_or_none(("a",))(None, "x") is None
    assert key_of(f.choice_or_none(("a",)), "b", "x")[1]["field"] == "x"
