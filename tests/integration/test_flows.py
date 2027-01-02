"""The main flows with the real Home Keeper and a real to-do list."""

from __future__ import annotations

import pytest
from ha_client import MEDIA_ENTRY, Client


@pytest.fixture(scope="module")
def home(ha: Client) -> dict[str, str]:
    """1 shelf and 1 movie on it."""
    room = ha.media("add_room", name="Den")["room"]["id"]
    case = ha.media("add_bookcase", room_id=room, name="Case")["bookcase"]["id"]
    shelf = ha.media("add_shelf", bookcase_id=case, name="Top")["shelf"]["id"]
    copy = {"shelf_id": shelf, "format": "dvd"}
    item = ha.media("add_item", title="Night Ferry", year=1999, copy=copy)["item"]
    return {"shelf": shelf, "item": item["id"], "copy": item["copies"][0]["id"]}


def _tasks(ha: Client, loan_id: str) -> list[dict]:
    """The open tasks of a loan in Home Keeper."""
    source = {"home_keeper_media": {"loan_id": loan_id}}
    rows = ha.call("home_keeper", "list_tasks")["tasks"]
    return [row for row in rows if row["source"] == source and row["next_due"]]


def test_an_item_stays_after_a_reload(ha: Client, home: dict[str, str]) -> None:
    ha.post(f"/api/config/config_entries/entry/{MEDIA_ENTRY}/reload", {})
    (row,) = ha.media("list_items", query="ferry")["items"]
    assert row["id"] == home["item"]
    (copy,) = row["copies"]
    assert copy["place"] == ["Den", "Case", "Top"]
    ha.wait_for(lambda: ha.state(ha.entity_id("items"))["state"] == "1")


def test_a_loan_is_a_task_in_home_keeper(ha: Client, home: dict[str, str]) -> None:
    data = {"copy_id": home["copy"], "party": "Robin", "due": "2035-05-01"}
    loan = ha.media("lend_copy", **data)["loan"]["id"]
    ha.wait_for(lambda: len(_tasks(ha, loan)) == 1)
    (task,) = _tasks(ha, loan)
    assert task["name"] == "Get Night Ferry back from Robin"
    assert task["next_due"].startswith("2035-05-01")

    ha.media("update_loan", loan_id=loan, due="2035-06-02")
    ha.wait_for(lambda: _tasks(ha, loan)[0]["next_due"].startswith("2035-06-02"))
    ha.call("home_keeper", "update_task", task_id=task["id"], due="2035-06-09")
    ha.wait_for(
        lambda: ha.media("list_loans", open=True)["loans"][0]["due"] == "2035-06-09"
    )

    ha.call("home_keeper", "complete_task", task_id=task["id"])
    ha.wait_for(lambda: ha.media("list_loans", open=True)["loans"] == [])
    assert _tasks(ha, loan) == []


def test_a_returned_loan_completes_its_task(ha: Client, home: dict[str, str]) -> None:
    data = {"copy_id": home["copy"], "party": "Kim", "due": "2035-05-01"}
    loan = ha.media("lend_copy", **data)["loan"]["id"]
    ha.wait_for(lambda: len(_tasks(ha, loan)) == 1)
    ha.media("return_loan", loan_id=loan)
    ha.wait_for(lambda: _tasks(ha, loan) == [])


def test_a_deleted_task_does_not_come_back(ha: Client, home: dict[str, str]) -> None:
    data = {"copy_id": home["copy"], "party": "Lee", "due": "2035-05-01"}
    loan = ha.media("lend_copy", **data)["loan"]["id"]
    second = ha.media("add_copy", item_id=home["item"])["copy"]["id"]
    other = ha.media("lend_copy", **data | {"copy_id": second})["loan"]["id"]
    ha.wait_for(lambda: len(_tasks(ha, loan)) == len(_tasks(ha, other)) == 1)
    (task,) = _tasks(ha, loan)
    ha.call("home_keeper", "delete_task", task_id=task["id"], force=True)
    ha.post(f"/api/config/config_entries/entry/{MEDIA_ENTRY}/reload", {})
    for key in (loan, other):
        ha.media("update_loan", loan_id=key, due="2035-07-01")
    # The other task has the new date, so the link ran for both loans.
    ha.wait_for(lambda: _tasks(ha, other)[0]["next_due"].startswith("2035-07-01"))
    assert _tasks(ha, loan) == []
    for key in (loan, other):
        ha.media("delete_loan", loan_id=key)
    ha.media("delete_copy", copy_id=second)


def test_the_old_task_of_a_loan_that_opens_again(
    ha: Client, home: dict[str, str]
) -> None:
    """The event of Home Keeper says that the deleted task was done."""
    data = {"copy_id": home["copy"], "party": "Lee", "due": "2035-05-01"}
    loan = ha.media("lend_copy", **data)["loan"]["id"]
    ha.wait_for(lambda: len(_tasks(ha, loan)) == 1)
    (old,) = _tasks(ha, loan)
    ha.call("home_keeper", "complete_task", task_id=old["id"])
    ha.wait_for(lambda: _tasks(ha, loan) == [])
    ha.wait_for(lambda: ha.media("list_loans", open=True)["loans"] == [])
    ha.media("update_loan", loan_id=loan, returned=None)
    ha.wait_for(lambda: len(_tasks(ha, loan)) == 1)
    ha.call("home_keeper", "delete_task", task_id=old["id"], force=True)
    ha.media("update_loan", loan_id=loan, due="2035-07-01")
    ha.wait_for(
        lambda: [t["next_due"][:10] for t in _tasks(ha, loan)] == ["2035-07-01"]
    )
    ha.media("delete_loan", loan_id=loan)
    ha.wait_for(lambda: _tasks(ha, loan) == [])


def test_the_wishlist_and_a_local_to_do_list(ha: Client) -> None:
    flow = ha.post("/api/config/config_entries/flow", {"handler": "local_todo"}).json()
    done = ha.post(
        f"/api/config/config_entries/flow/{flow['flow_id']}", {"todo_list_name": "Shop"}
    )
    assert done.json()["type"] == "create_entry"
    ha.wait_for(lambda: ha.get("/api/states/todo.shop").status_code == 200)
    person = ha.media("list_people")["people"][0]["person_id"]
    ha.media("set_person_settings", person_id=person, wishlist_todo="todo.shop")
    item = ha.media("add_item", title="Dusk")["item"]["id"]
    ha.media("add_to_wishlist", item_id=item, person_id=person, buy=True)

    def rows() -> list[dict]:
        reply = ha.call("todo", "get_items", entity_id="todo.shop")
        return reply["todo.shop"]["items"]

    ha.wait_for(lambda: [row["summary"] for row in rows()] == ["Dusk"])
    ha.call(
        "todo",
        "update_item",
        entity_id="todo.shop",
        item=rows()[0]["uid"],
        status="completed",
    )

    def bought() -> bool:
        return ha.media("get_item", item_id=item)["item"]["wishlist"]["bought"]

    ha.wait_for(bought)
    ha.media("remove_from_wishlist", item_id=item)


def test_the_list_of_a_person(ha: Client, home: dict[str, str]) -> None:
    todo = ha.entity_id("_up_next")
    ha.call("todo", "add_item", entity_id=todo, item="Night Ferry")
    assert ha.state(todo)["state"] == "1"
    ha.call(
        "todo",
        "update_item",
        entity_id=todo,
        item="Night Ferry (1999)",
        status="completed",
    )
    assert ha.state(todo)["state"] == "0"
    assert ha.state(ha.entity_id("_finished_this_year"))["state"] == "1"


def test_an_export_goes_in_again(ha: Client, home: dict[str, str]) -> None:
    export = ha.media("export_data")
    ha.media("delete_item", item_id=home["item"])
    reply = ha.media("import_data", document=export)
    assert reply["ok"] and reply["counts"]["items"]["created"] == 1
    item = ha.media("get_item", item_id=home["item"])["item"]
    assert item["copies"][0]["shelf_id"] == home["shelf"]
