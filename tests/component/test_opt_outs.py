"""The autouse checks of the component tier work, and every opt-out has a reason.

A check that cannot fail checks nothing, so the first tests make each one fire.
The last test lists each test that opts out of a check: a new opt-out is a change of
this list, so it shows in review.
"""

from __future__ import annotations

import ast
import asyncio
import gc
import logging
import time
from pathlib import Path

import pytest
from conftest import LOOP_STEP_BUDGET, LoopSteps

HERE = Path(__file__).parent

#: Every test that opts out of the loop-step budget, as ``file::test``.
LOOP_STEP_OPT_OUTS = {
    "test_opt_outs.py::test_the_loop_step_monitor_sees_a_long_step",
    "test_opt_outs.py::test_a_collection_of_new_objects_counts",
}
#: Every test that allows a warning log, as ``file::test``.
ALLOWED_LOGS = {
    "test_frontend.py::test_a_refused_tab_stops_nothing",
    "test_frontend.py::test_the_card_is_a_module_when_the_resource_fails",
    "test_library_link.py::test_a_library_that_fails_gets_a_new_try",
    "test_library_link.py::test_a_reply_with_another_shape_changes_nothing",
    "test_library_link.py::test_a_slow_library_stops_nothing",
    "test_library_link.py::test_an_import_that_adds_nothing_ends",
    "test_library_link.py::test_the_last_room_that_the_library_deletes",
    "test_loan_sync.py::test_a_task_that_home_keeper_does_not_complete",
    "test_loan_sync.py::test_an_error_of_home_keeper_stops_no_loan",
    "test_loan_sync.py::test_remove_works_when_home_keeper_fails",
    "test_scans.py::test_a_full_disk_adds_nothing",
    "test_scans.py::test_a_full_disk_leaves_no_request",
    "test_scans.py::test_an_ai_that_fails",
    "test_scans.py::test_an_event_when_the_ai_ends",
    "test_scans.py::test_an_item_and_its_scan_are_1_save",
    "test_scans.py::test_the_ai_ends_during_the_save_of_a_confirm",
    "test_scans.py::test_the_ai_ends_while_a_confirm_waits_for_another_save",
    "test_scans.py::test_the_ai_ends_with_no_answer_after_a_confirm",
    "test_loan_sync.py::test_1_step_that_fails_stops_no_other_step",
    "test_loan_sync.py::test_a_step_that_fails_gets_a_new_try",
    "test_loan_sync.py::test_a_home_keeper_that_hangs",
    "test_loan_sync.py::test_a_refusal_that_waits_for_the_disk",
    "test_loan_sync.py::test_the_own_deletion_of_a_task_is_no_refusal",
    "test_loan_sync.py::test_the_user_deletes_a_task_that_has_no_link",
    "test_store.py::test_a_failed_save_changes_nothing",
    "test_store.py::test_a_file_that_is_gone_is_no_new_start",
    "test_store_file.py::test_a_file_that_is_no_storage_file",
    "test_store_file.py::test_a_file_that_is_not_json_is_no_new_start",
    "test_store.py::test_a_first_save_that_fails_gets_a_new_try",
    "test_store_file.py::test_the_photos_stay_with_data_that_cannot_be_read",
    "test_store_file.py::test_a_removal_keeps_a_file_that_cannot_be_read",
    "test_loan_sync.py::test_a_done_task_goes_while_a_call_adds_one",
    "test_wishlist_sync.py::test_the_disk_fails_after_an_add_that_needs_long",
    "test_wishlist_sync.py::test_the_disk_fails_before_an_add",
    "test_wishlist_sync.py::test_the_disk_fails_while_a_list_gets_another_entity_id",
    "test_wishlist_sync.py::test_a_step_that_fails_gets_a_new_try",
    "test_wishlist_sync.py::test_a_list_that_refuses_an_item",
    "test_wishlist_sync.py::test_an_item_leaves_before_its_to_do_item_comes",
    "test_wishlist_sync.py::test_a_to_do_item_that_never_comes",
    "test_wishlist_sync.py::test_an_item_is_back_before_its_to_do_item_comes",
    "test_wishlist_sync.py::test_a_list_that_refuses_each_try_gives_1_warning",
    "test_wishlist_sync.py::test_a_second_add_that_needs_long",
    "test_wishlist_sync.py::test_an_add_that_needs_long",
    "test_opt_outs.py::test_the_log_check_sees_an_allowed_warning",
    "test_posters.py::test_a_delete_that_fails_stops_nothing",
    "test_posters.py::test_a_removal_that_keeps_the_document_keeps_the_own_posters",
    "test_posters.py::test_an_error_has_a_key_and_a_text",
}


def _long_work() -> None:
    end = time.thread_time() + LOOP_STEP_BUDGET + 0.05
    while time.thread_time() < end:
        pass


@pytest.mark.loop_steps_opt_out(reason="it makes a long step to test the monitor")
async def test_the_loop_step_monitor_sees_a_long_step(loop_steps: LoopSteps) -> None:
    # A step is timed when it ends, so the long step is a callback of its own.
    done = asyncio.get_running_loop().create_future()

    def long_step() -> None:
        _long_work()
        done.set_result(None)

    asyncio.get_running_loop().call_soon(long_step)
    await done
    assert loop_steps.longest > LOOP_STEP_BUDGET
    assert loop_steps.where.endswith("long_step")


@pytest.mark.loop_steps_opt_out(reason="it makes a long step to test the monitor")
async def test_a_collection_of_new_objects_counts(loop_steps: LoopSteps) -> None:
    done = asyncio.get_running_loop().create_future()

    def collect() -> None:
        # No full collection comes between.
        gc.disable()
        end = time.thread_time() + LOOP_STEP_BUDGET + 0.05
        while time.thread_time() < end:
            new = [[] for _ in range(100_000)]
            gc.collect(0)
        gc.enable()
        done.set_result(len(new))

    asyncio.get_running_loop().call_soon(collect)
    await done
    assert loop_steps.longest > LOOP_STEP_BUDGET


async def test_the_garbage_collection_does_not_count(loop_steps: LoopSteps) -> None:
    heap = [[] for _ in range(1_000_000)]
    done = asyncio.get_running_loop().create_future()

    def collect() -> None:
        start = time.thread_time()
        while time.thread_time() < start + LOOP_STEP_BUDGET + 0.05:
            gc.collect()
        done.set_result(len(heap))

    await loop_steps.start_over()
    asyncio.get_running_loop().call_soon(collect)
    await done
    assert 0 < loop_steps.longest <= LOOP_STEP_BUDGET


async def test_a_long_preparation_does_not_count(loop_steps: LoopSteps) -> None:
    _long_work()
    await loop_steps.start_over()
    await asyncio.sleep(0)
    assert 0 < loop_steps.longest <= LOOP_STEP_BUDGET


@pytest.mark.allowed_log("on purpose", reason="it tests the log check")
async def test_the_log_check_sees_an_allowed_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    logging.getLogger("custom_components.home_keeper_media.test").warning("on purpose")
    assert "on purpose" in caplog.text


def _marked(marker: str) -> set[str]:
    """``file::test`` for each test function under a mark with a ``reason``."""
    found: set[str] = set()
    for path in sorted(HERE.rglob("test_*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for deco in node.decorator_list:
                if not (
                    isinstance(deco, ast.Call)
                    and isinstance(deco.func, ast.Attribute)
                    and deco.func.attr == marker
                ):
                    continue
                reason = {kw.arg: kw.value for kw in deco.keywords}.get("reason")
                assert isinstance(reason, ast.Constant) and str(reason.value).strip(), (
                    f"{path.name}::{node.name}: {marker} needs a reason"
                )
                found.add(f"{path.name}::{node.name}")
    return found


def test_every_opt_out_is_listed() -> None:
    assert _marked("loop_steps_opt_out") == LOOP_STEP_OPT_OUTS
    assert _marked("allowed_log") == ALLOWED_LOGS
