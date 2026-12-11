"""Commit selected cached actions against concurrent operational changes."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier

import pytest
from test_execution_controller import LATER, NOW, task, ticket
from test_live_planning import equipment_bar, start

from barbuddy.catalog import sample_catalog
from barbuddy.domain import BarState, Bartender, Batch, InstructionType, Zone
from barbuddy.execution import ExecutionController


def bar() -> ExecutionController:
    return ExecutionController(
        BarState(
            tickets=(ticket("t1", "d1", "d2"), ticket("t2", "d3"), ticket("t3", "d4")),
            bartenders=(Bartender("a", True), Bartender("b", True)),
            zones=tuple(Zone(zid) for zid in ("A", "B", "C", "D")),
        )
    )


def test_atomic_cross_ticket_commit_uses_current_state_and_preserves_active_work() -> None:
    ctl = bar()
    snapshot = ctl.state
    action = replace(task("group", "d1", "d3", final=("d1", "d3")), batch_id="batch")
    ctl.issue(task("active", "d4", final=("d4",)), "b", at=NOW, staging_destinations={"d4": "D"})
    active = ctl.state.instructions[0]
    result = ctl.issue(
        action,
        "a",
        at=NOW,
        batch=Batch("batch", ("d1", "d3")),
        planned_from=snapshot,
        staging_destinations={"d1": "A", "d2": "B", "d3": "C"},
    )
    assert result.instructions[0] is active
    assert active.staging_destinations == (("d4", "D"),)
    assert result.instructions[-1].staging_destinations == (("d1", "A"), ("d3", "C"))
    assert result.staging_destinations == {"d1": "A", "d2": "B", "d3": "C", "d4": "D"}
    assert result.batches == (Batch("batch", ("d1", "d3")),)


def test_projected_pickup_cannot_reserve_any_positions_until_pickup_is_confirmed() -> None:
    ctl = bar()
    ctl.issue(task("old", "d4", final=("d4",)), "b", at=NOW, staging_destinations={"d4": "C"})
    ready = ctl.complete("old", at=NOW)
    action = replace(task("group", "d1", "d3", final=("d1", "d3")), batch_id="batch")
    options = {
        "at": LATER,
        "batch": Batch("batch", ("d1", "d3")),
        "staging_destinations": {"d1": "A", "d2": "B", "d3": "C"},
        "planned_from": ready,
    }
    with pytest.raises(ValueError, match="zone C is owned"):
        ctl.issue(action, "a", **options)
    assert ctl.state is ready
    ctl.collect("t3")
    state = ctl.issue(action, "a", **options)
    assert state.instructions[0] is ready.instructions[0]
    assert state.instructions[0].resolved_at == NOW
    assert state.collected_ticket_ids == ("t3",)


@pytest.mark.parametrize(
    ("resource", "message"),
    [
        ("bartender", "active instruction"),
        ("equipment", "no free capacity"),
        ("drink", "multiple STARTED"),
        ("zone", "owned by another ticket"),
    ],
)
def test_concurrent_cached_submissions_only_publish_one_claim(resource: str, message: str) -> None:
    ctl = equipment_bar() if resource == "equipment" else bar()
    snapshot = ctl.state
    if resource == "equipment":
        requests = ((start(0), "a", None), (start(1), "b", None))
    elif resource == "drink":
        requests = ((task("first", "d1"), "a", None), (task("second", "d1"), "b", None))
    else:
        requests = (
            (task("first", "d3", final=("d3",)), "a", {"d3": "C"}),
            (
                task("second", "d4", final=("d4",)),
                "a" if resource == "bartender" else "b",
                {"d4": "D" if resource == "bartender" else "C"},
            ),
        )
    gate = Barrier(2)

    def submit(request):
        instruction, worker, destinations = request
        gate.wait(timeout=5)
        try:
            return ctl.issue(
                instruction,
                worker,
                at=NOW,
                staging_destinations=destinations,
                planned_from=snapshot,
            )
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(submit, requests))
    assert len(ctl.state.instructions) == 1
    assert sum(outcome is ctl.state for outcome in outcomes) == 1
    assert any(isinstance(outcome, str) and message in outcome for outcome in outcomes)
    if resource in {"zone", "bartender"}:
        assert ctl.state.staging_destinations == dict(
            ctl.state.instructions[0].staging_destinations
        )


def test_bartender_forecast_and_clock_out_do_not_authorize_cached_assignment() -> None:
    ctl = bar()
    active = ctl.issue(task("current", "d1"), "a", at=NOW)
    action = task("next", "d3", final=("d3",))
    options = {"at": LATER, "planned_from": active, "staging_destinations": {"d3": "C"}}
    with pytest.raises(ValueError, match="active instruction"):
        ctl.issue(action, "a", **options)
    assert ctl.state is active
    ctl.complete("current", at=LATER)
    clocked_out = ctl.clock_out("a")
    with pytest.raises(ValueError, match="clocked out"):
        ctl.issue(action, "a", **options)
    assert ctl.state is clocked_out
    ctl.clock_in("a")
    result = ctl.issue(action, "a", **options)
    assert result.instructions[0] is clocked_out.instructions[0]


@pytest.mark.parametrize("event", ["pickup", "clock-out"])
def test_commit_and_operational_event_are_serialized(event: str) -> None:
    ctl = bar()
    if event == "pickup":
        ctl.issue(task("old", "d4", final=("d4",)), "b", at=NOW, staging_destinations={"d4": "C"})
        ctl.complete("old", at=NOW)
    snapshot = ctl.state
    gate = Barrier(2)

    def commit() -> str:
        gate.wait(timeout=5)
        try:
            ctl.issue(
                task("cached", "d3", final=("d3",)),
                "a",
                at=LATER,
                planned_from=snapshot,
                staging_destinations={"d3": "C"},
            )
        except ValueError as exc:
            return str(exc)
        return "committed"

    def change_state() -> str:
        gate.wait(timeout=5)
        try:
            if event == "pickup":
                ctl.collect("t3")
            else:
                ctl.clock_out("a")
        except ValueError as exc:
            return str(exc)
        return "changed"

    with ThreadPoolExecutor(max_workers=2) as executor:
        issue_future = executor.submit(commit)
        event_future = executor.submit(change_state)
        issued, changed = issue_future.result(), event_future.result()
    if event == "pickup":
        assert changed == "changed"
        assert ctl.state.collected_ticket_ids == ("t3",)
        assert issued == "committed" or "owned by another ticket" in issued
    elif issued == "committed":
        assert "Resolve active instruction" in changed
    else:
        assert changed == "changed"
        assert "clocked out" in issued
    assert ctl.state.staging_destinations == ({"d3": "C"} if issued == "committed" else {})


def test_intervening_preparation_invalidates_duplicate_and_outdated_successor() -> None:
    ctl = bar()
    snapshot = ctl.state
    prep = task("rim", "d1")
    duplicate = replace(prep, id="cached-copy")
    final = task("finish", "d1", final=("d1",))
    ctl.issue(prep, "a", at=NOW)
    done = ctl.complete("rim", at=LATER)
    with pytest.raises(ValueError, match="operation already DONE"):
        ctl.issue(duplicate, "b", at=LATER, planned_from=snapshot)
    with pytest.raises(ValueError, match="Prerequisite missing"):
        ctl.issue(
            final, "b", at=LATER, planned_from=snapshot, staging_destinations={"d1": "A", "d2": "B"}
        )
    assert ctl.state is done
    options = {"at": LATER, "staging_destinations": {"d1": "A", "d2": "B"}}
    final = replace(final, predecessor_instruction_ids=("rim",))
    with pytest.raises(ValueError, match="Prerequisite instruction changed"):
        ctl.issue(
            final, "b", expected_predecessors={"rim": replace(prep, description="other")}, **options
        )
    assert ctl.state is done
    result = ctl.issue(final, "b", expected_predecessors={"rim": prep}, **options)
    assert result.instructions[0] is done.instructions[0]


def test_estimate_expiry_does_not_authorize_equipment_reuse_or_final_staging() -> None:
    ctl = ExecutionController(equipment_bar().state, catalog=sample_catalog())
    snapshot = ctl.state
    bypass = task("bypass", "d0", final=("d0",))
    with pytest.raises(ValueError, match="Required equipment retrieval is outstanding"):
        ctl.issue(bypass, "a", at=NOW)
    assert ctl.state is snapshot
    ctl.issue(start(0), "a", at=NOW)
    ctl.complete("start0", at=NOW)
    expired = ctl.mark_job_estimated_done("j0", at=LATER)
    with pytest.raises(ValueError, match="no free capacity"):
        ctl.issue(start(1), "b", at=LATER, planned_from=snapshot)
    with pytest.raises(ValueError, match="occupied equipment"):
        ctl.issue(replace(bypass, predecessor_instruction_ids=("start0",)), "a", at=LATER)
    assert ctl.state is expired
    retrieve = task("get", "d0", kind=InstructionType.RETRIEVE_AND_STAGE, job="j0", final=("d0",))
    ctl.issue(retrieve, "a", at=LATER)
    done = ctl.complete("get", at=LATER + timedelta(seconds=1))
    result = ctl.issue(start(1), "b", at=LATER + timedelta(seconds=1), planned_from=snapshot)
    assert result.equipment_jobs[0] is done.equipment_jobs[0]
    assert result.instructions[:2] == done.instructions
