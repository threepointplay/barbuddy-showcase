"""Contract tests for batching, instructions, and bartender assignment."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta

import pytest

from barbuddy.domain import Bartender, Batch, Instruction, InstructionState, InstructionType

START = datetime(2026, 11, 17, 15, 0, tzinfo=UTC)
LATER = START + timedelta(seconds=30)


def make_instruction() -> Instruction:
    return Instruction(
        id="i-1",
        kind=InstructionType.PREPARE_AND_STAGE,
        drink_ids=("d-101", "d-201", "d-202"),
        description="Make 3 Margaritas; stage by ticket zone",
        batch_id="b-1",
    )


def test_batch_can_group_drinks_from_multiple_tickets() -> None:
    batch = Batch(id="b-1", drink_ids=("d-101", "d-201", "d-202"))
    assert len(batch.drink_ids) == 3


def test_batch_rejects_duplicates_and_empty_membership() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        Batch(id="b", drink_ids=("d-1", "d-1"))
    with pytest.raises(ValueError, match="at least one"):
        Batch(id="b", drink_ids=())


def test_instruction_can_reference_multiple_drinks_and_batch() -> None:
    instruction = make_instruction()
    assert instruction.drink_ids == ("d-101", "d-201", "d-202")
    assert instruction.batch_id == "b-1"
    assert instruction.state is InstructionState.NOT_STARTED


def test_display_commits_instruction_to_one_bartender() -> None:
    planned = make_instruction()
    displayed = planned.display_to("bartender-a", at=START)
    assert planned.state is InstructionState.NOT_STARTED
    assert displayed.state is InstructionState.STARTED
    assert displayed.bartender_id == "bartender-a"
    assert displayed.displayed_at == START
    with pytest.raises(ValueError, match="Only NOT STARTED"):
        displayed.display_to("bartender-b", at=LATER)


def test_displayed_instruction_content_is_immutable() -> None:
    displayed = make_instruction().display_to("bartender-a", at=START)
    with pytest.raises(FrozenInstanceError):
        displayed.description = "Make 4 Margaritas"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        displayed.drink_ids = ("d-999",)  # type: ignore[misc]
    assert displayed.drink_ids == ("d-101", "d-201", "d-202")


def test_instruction_completion_and_skip_are_distinct_terminal_states() -> None:
    active = make_instruction().display_to("bartender-a", at=START)
    completed = active.complete(at=LATER)
    skipped = active.skip(at=LATER)
    assert completed.state is InstructionState.DONE
    assert skipped.state is InstructionState.SKIPPED
    assert active.state is InstructionState.STARTED
    with pytest.raises(ValueError, match="Only STARTED"):
        completed.skip(at=LATER)
    with pytest.raises(ValueError, match="Only STARTED"):
        skipped.complete(at=LATER)


def test_cannot_complete_unshown_instruction() -> None:
    with pytest.raises(ValueError, match="Only STARTED"):
        make_instruction().complete(at=LATER)


def test_instruction_cannot_finish_before_display() -> None:
    active = make_instruction().display_to("bartender-a", at=START)
    with pytest.raises(ValueError, match="before it was displayed"):
        active.complete(at=START - timedelta(seconds=1))


def test_bartender_clock_in_assign_complete_release_and_clock_out() -> None:
    bartender = Bartender(id="bartender-a")
    assert not bartender.available
    bartender = bartender.clock_in()
    assert bartender.available
    active = make_instruction().display_to("bartender-a", at=START)
    bartender = bartender.begin(active)
    assert not bartender.available
    with pytest.raises(ValueError, match="not available"):
        bartender.begin(active)
    with pytest.raises(ValueError, match="Resolve active"):
        bartender.clock_out()
    bartender = bartender.release(active.complete(at=LATER))
    assert bartender.available
    bartender = bartender.clock_out()
    assert not bartender.clocked_in


def test_skipped_instruction_releases_bartender() -> None:
    active = make_instruction().display_to("bartender-a", at=START)
    bartender = Bartender(id="bartender-a").clock_in().begin(active)
    assert bartender.release(active.skip(at=LATER)).available


def test_cannot_begin_instruction_assigned_to_another_bartender() -> None:
    active = make_instruction().display_to("bartender-b", at=START)
    with pytest.raises(ValueError, match="assigned to this bartender"):
        Bartender(id="bartender-a").clock_in().begin(active)


def test_cannot_release_unresolved_instruction_or_wrong_id() -> None:
    active = make_instruction().display_to("bartender-a", at=START)
    bartender = Bartender(id="bartender-a").clock_in().begin(active)
    with pytest.raises(ValueError, match="terminal"):
        bartender.release(active)
    other = replace(active.complete(at=LATER), id="i-other")
    with pytest.raises(ValueError, match="does not match"):
        bartender.release(other)


def test_constructor_rejects_illegal_state_combinations() -> None:
    with pytest.raises(ValueError, match="STARTED instruction"):
        replace(make_instruction(), state=InstructionState.STARTED)
    with pytest.raises(ValueError, match="clocked-out bartender"):
        Bartender(id="bartender-a", active_instruction_id="i-1")


def test_one_drink_can_require_multiple_instructions() -> None:
    start = Instruction(
        id="i-start",
        kind=InstructionType.START_EQUIPMENT,
        drink_ids=("pina-1", "pina-2"),
        description="Start blending 2 Piña Coladas",
    )
    retrieve = Instruction(
        id="i-retrieve",
        kind=InstructionType.RETRIEVE_AND_STAGE,
        drink_ids=("pina-1", "pina-2"),
        description="Retrieve and stage 2 Piña Coladas",
    )
    assert set(start.drink_ids) == set(retrieve.drink_ids)
    assert start.id != retrieve.id
