"""Equipment estimates, physical zone lifecycle, and whole-bar invariants."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from barbuddy.domain import (
    BarState,
    Bartender,
    Batch,
    Drink,
    Equipment,
    EquipmentJob,
    EquipmentJobState,
    Instruction,
    InstructionType,
    Ticket,
    Zone,
    ZoneState,
)

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


def make_ticket(ticket_id: str = "t1", drink_id: str = "d1") -> Ticket:
    return Ticket(
        id=ticket_id,
        arrived_at=NOW,
        drinks=(Drink(id=drink_id, ticket_id=ticket_id, definition_id="margarita"),),
    )


def make_job() -> EquipmentJob:
    return EquipmentJob(
        id="j1",
        equipment_id="blender",
        drink_ids=("d1",),
        estimated_duration=timedelta(seconds=40),
    )


def test_equipment_capacity_validation() -> None:
    assert Equipment(id="blender", kind="blender", capacity=1).capacity == 1
    with pytest.raises(ValueError, match="positive"):
        Equipment(id="blender", kind="blender", capacity=0)
    with pytest.raises(TypeError, match="integer"):
        Equipment(id="blender", kind="blender", capacity=True)


def test_equipment_job_uses_estimated_completion_not_observation() -> None:
    original = make_job()
    started = original.start(at=NOW)
    assert original.state is EquipmentJobState.NOT_STARTED
    assert started.state is EquipmentJobState.STARTED
    assert started.estimated_finish_at == NOW + timedelta(seconds=40)
    done = started.mark_estimated_done()
    assert done.state is EquipmentJobState.DONE
    assert done.equipment_id == "blender"
    assert not hasattr(done, "physically_available")


def test_equipment_job_estimate_can_change_only_while_started() -> None:
    with pytest.raises(ValueError, match="STARTED"):
        make_job().revise_estimate(estimated_finish_at=NOW + timedelta(seconds=60))
    started = make_job().start(at=NOW)
    updated = started.revise_estimate(estimated_finish_at=NOW + timedelta(seconds=60))
    assert updated.estimated_finish_at == NOW + timedelta(seconds=60)
    assert started.estimated_finish_at == NOW + timedelta(seconds=40)
    with pytest.raises(ValueError, match="Only NOT STARTED"):
        started.start(at=NOW)
    with pytest.raises(ValueError, match="Only STARTED"):
        updated.mark_estimated_done().mark_estimated_done()


def test_equipment_job_rejects_invalid_drinks_and_durations() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        replace(make_job(), drink_ids=("d1", "d1"))
    with pytest.raises(ValueError, match="positive"):
        replace(make_job(), estimated_duration=timedelta(0))


def test_zone_normal_lifecycle() -> None:
    original = Zone(id="A", capacity=4)
    assigned = original.assign("t1")
    ready = assigned.mark_ready()
    collected = ready.collect()
    assert original.state is ZoneState.AVAILABLE
    assert assigned.state is ZoneState.ASSIGNED
    assert ready.state is ZoneState.READY
    assert ready.ticket_id == "t1"
    assert collected.state is ZoneState.AVAILABLE
    assert collected.ticket_id is None


def test_zone_prevents_double_assignment_and_premature_pickup() -> None:
    zone = Zone(id="A").assign("t1")
    with pytest.raises(ValueError, match="AVAILABLE"):
        zone.assign("t2")
    with pytest.raises(ValueError, match="READY"):
        zone.collect()
    with pytest.raises(ValueError, match="ticket"):
        Zone(id="A", state=ZoneState.READY)


def test_zone_manual_cancel_only_before_ready() -> None:
    assigned = Zone(id="A").assign("t1")
    assert assigned.cancel_assignment().state is ZoneState.AVAILABLE
    with pytest.raises(ValueError, match="ASSIGNED"):
        assigned.mark_ready().cancel_assignment()


def test_bar_state_accepts_consistent_active_instruction() -> None:
    instruction = Instruction(
        id="i1",
        kind=InstructionType.PREPARE_AND_STAGE,
        drink_ids=("d1",),
        description="Make margarita",
    ).display_to("a1", at=NOW)
    bartender = Bartender(id="a1").clock_in().begin(instruction)
    ticket = make_ticket()
    ticket = ticket.with_drink(ticket.drinks[0].start())
    state = BarState(
        tickets=(ticket,),
        bartenders=(bartender,),
        instructions=(instruction,),
        batches=(Batch(id="b1", drink_ids=("d1",)),),
        equipment=(Equipment(id="blender", kind="blender"),),
        equipment_jobs=(make_job(),),
        zones=(Zone(id="A").assign("t1"),),
    )
    assert state.get_ticket("t1") == ticket
    with pytest.raises(KeyError):
        state.get_ticket("nonexistent")


def test_bar_state_rejects_duplicate_drinks_across_tickets() -> None:
    with pytest.raises(ValueError, match="Duplicate drink ID"):
        BarState(tickets=(make_ticket(), make_ticket("t2", "d1")))


def test_bar_state_rejects_unknown_references() -> None:
    with pytest.raises(ValueError, match="unknown drink"):
        BarState(tickets=(make_ticket(),), batches=(Batch(id="b1", drink_ids=("missing",)),))
    with pytest.raises(ValueError, match="unknown equipment"):
        BarState(tickets=(make_ticket(),), equipment_jobs=(make_job(),))
    with pytest.raises(ValueError, match="unknown ticket"):
        BarState(tickets=(make_ticket(),), zones=(Zone(id="A").assign("missing"),))


def test_bar_state_requires_matching_active_bartender() -> None:
    instruction = Instruction(
        id="i1",
        kind=InstructionType.PREPARE_AND_STAGE,
        drink_ids=("d1",),
        description="Make margarita",
    ).display_to("a1", at=NOW)
    with pytest.raises(ValueError, match="must agree"):
        BarState(tickets=(make_ticket(),), instructions=(instruction,))
    with pytest.raises(ValueError, match="matching STARTED"):
        BarState(
            tickets=(make_ticket(),),
            bartenders=(Bartender(id="a1", clocked_in=True, active_instruction_id="missing"),),
        )


def test_bar_state_rejects_two_active_instructions_on_same_drink() -> None:
    instruction1 = Instruction(
        id="i1",
        kind=InstructionType.PREPARE_AND_STAGE,
        drink_ids=("d1",),
        description="Make margarita",
    ).display_to("a1", at=NOW)
    instruction2 = Instruction(
        id="i2",
        kind=InstructionType.RETRIEVE_AND_STAGE,
        drink_ids=("d1",),
        description="Retrieve margarita",
    ).display_to("a2", at=NOW)
    a1 = Bartender(id="a1").clock_in().begin(instruction1)
    a2 = Bartender(id="a2").clock_in().begin(instruction2)
    with pytest.raises(ValueError, match="multiple STARTED"):
        BarState(
            tickets=(make_ticket(),), instructions=(instruction1, instruction2), bartenders=(a1, a2)
        )


def test_bar_state_enforces_zone_uniqueness() -> None:
    with pytest.raises(ValueError, match="multiple reserved staging destinations"):
        BarState(
            tickets=(make_ticket(),),
            zones=(Zone("A").assign("t1", ("d1",)), Zone("B").assign("t1", ("d1",))),
        )


def test_ready_ticket_requires_ready_zone() -> None:
    ticket = make_ticket()
    ticket = ticket.with_drink(ticket.drinks[0].start())
    ticket = ticket.with_drink(ticket.drinks[0].mark_ready())
    with pytest.raises(ValueError, match="requires a physical zone"):
        BarState(tickets=(ticket,))
    with pytest.raises(ValueError, match="READY assigned zone"):
        BarState(tickets=(ticket,), zones=(Zone(id="A").assign("t1"),))
    state = BarState(tickets=(ticket,), zones=(Zone(id="A").assign("t1").mark_ready(),))
    assert state.zones[0].state is ZoneState.READY


def test_ready_zone_requires_ready_ticket() -> None:
    with pytest.raises(ValueError, match="READY zone requires READY ticket"):
        BarState(tickets=(make_ticket(),), zones=(Zone(id="A").assign("t1").mark_ready(),))
