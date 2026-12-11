"""Cross-entity execution invariants across the full bar snapshot."""

from datetime import UTC, datetime, timedelta
from threading import Barrier, Thread

import pytest

from barbuddy.domain import (
    BarState,
    Bartender,
    Drink,
    DrinkState,
    Equipment,
    EquipmentJob,
    EquipmentJobState,
    Instruction,
    InstructionState,
    InstructionType,
    Ticket,
    TicketState,
    Zone,
    ZoneState,
)
from barbuddy.execution import ExecutionController

NOW = datetime(2026, 11, 17, tzinfo=UTC)
LATER = NOW + timedelta(seconds=60)


def ticket(ticket_id: str, *drink_ids: str) -> Ticket:
    return Ticket(
        id=ticket_id,
        arrived_at=NOW,
        drinks=tuple(
            Drink(id=d, ticket_id=ticket_id, definition_id="margarita") for d in drink_ids
        ),
    )


def task(
    task_id: str,
    *drink_ids: str,
    final: tuple[str, ...] = (),
    kind: InstructionType = InstructionType.PREPARE_AND_STAGE,
    job: str | None = None,
    predecessors: tuple[str, ...] = (),
) -> Instruction:
    return Instruction(
        id=task_id,
        kind=kind,
        drink_ids=drink_ids,
        final_drink_ids=final,
        equipment_job_id=job,
        predecessor_instruction_ids=predecessors,
        description=task_id,
    )


def controller(
    *,
    instructions: tuple[Instruction, ...],
    tickets: tuple[Ticket, ...] | None = None,
    jobs: tuple[EquipmentJob, ...] = (),
    equipment: tuple[Equipment, ...] = (),
) -> ExecutionController:
    return ExecutionController(
        BarState(
            tickets=tickets or (ticket("t1", "d1"),),
            bartenders=(Bartender("a"), Bartender("b")),
            instructions=instructions,
            equipment_jobs=jobs,
            equipment=equipment,
            zones=(Zone("A"), Zone("B")),
        )
    )


def get_instruction(state: BarState, task_id: str) -> Instruction:
    return next(i for i in state.instructions if i.id == task_id)


def get_drink(state: BarState, ticket_id: str, drink_id: str) -> Drink:
    return next(d for d in state.get_ticket(ticket_id).drinks if d.id == drink_id)


def test_ordinary_ticket_start_finish_pickup() -> None:
    ctl = controller(instructions=(task("i1", "d1", final=("d1",)),))
    ctl.clock_in("a")
    ctl.reserve_zone("t1", "A")
    before = ctl.state
    ctl.display("i1", "a", at=NOW)
    assert before.tickets[0].state is TicketState.NOT_STARTED
    assert ctl.state.tickets[0].state is TicketState.STARTED
    assert ctl.state.bartenders[0].active_instruction_id == "i1"
    ctl.complete("i1", at=LATER)
    assert ctl.state.tickets[0].state is TicketState.READY
    assert ctl.state.zones[0].state is ZoneState.READY
    assert ctl.state.bartenders[0].available
    assert get_instruction(ctl.state, "i1").state is InstructionState.DONE
    ctl.collect("t1")
    assert ctl.state.zones[0].state is ZoneState.AVAILABLE
    assert ctl.state.active_tickets == ()
    assert ctl.state.get_ticket("t1").state is TicketState.READY
    with pytest.raises(ValueError, match="collected"):
        ctl.collect("t1")


def test_multi_instruction_drink_not_ready_until_final_pedal() -> None:
    ctl = controller(
        instructions=(
            task("start", "d1"),
            task("finish", "d1", final=("d1",), predecessors=("start",)),
        )
    )
    ctl.clock_in("a")
    ctl.reserve_zone("t1", "A")
    ctl.display("start", "a", at=NOW)
    ctl.complete("start", at=NOW + timedelta(seconds=10))
    assert get_drink(ctl.state, "t1", "d1").state is DrinkState.STARTED
    ctl.display("finish", "a", at=NOW + timedelta(seconds=11))
    ctl.complete("finish", at=LATER)
    assert get_drink(ctl.state, "t1", "d1").state is DrinkState.READY


def test_cannot_finalize_before_other_required_steps() -> None:
    ctl = controller(
        instructions=(
            task("first", "d1"),
            task("last", "d1", final=("d1",), predecessors=("first",)),
        )
    )
    ctl.clock_in("a")
    ctl.reserve_zone("t1", "A")
    before = ctl.state
    with pytest.raises(ValueError, match="Prerequisite"):
        ctl.display("last", "a", at=NOW)
    assert ctl.state is before
    assert ctl.state.bartenders[0].active_instruction_id is None


def test_skip_releases_worker_does_not_complete_drink() -> None:
    ctl = controller(instructions=(task("i1", "d1", final=("d1",)),))
    ctl.clock_in("a")
    ctl.reserve_zone("t1", "A")
    ctl.display("i1", "a", at=NOW)
    ctl.skip("i1", at=LATER)
    assert ctl.state.bartenders[0].available
    assert ctl.state.tickets[0].state is TicketState.STARTED
    assert ctl.state.zones[0].state is ZoneState.ASSIGNED
    assert get_instruction(ctl.state, "i1").state is InstructionState.SKIPPED
    with pytest.raises(ValueError, match="STARTED"):
        ctl.complete("i1", at=LATER)


def test_skipped_prior_step_blocks_final_until_manual_resolution() -> None:
    ctl = controller(
        instructions=(task("i1", "d1"), task("i2", "d1", final=("d1",), predecessors=("i1",)))
    )
    ctl.clock_in("a")
    ctl.reserve_zone("t1", "A")
    ctl.display("i1", "a", at=NOW)
    ctl.skip("i1", at=NOW + timedelta(seconds=5))
    with pytest.raises(ValueError, match="Prerequisite"):
        ctl.display("i2", "a", at=NOW + timedelta(seconds=6))
    assert get_instruction(ctl.state, "i2").state is InstructionState.NOT_STARTED


def test_two_bartenders_cannot_claim_same_drink_work() -> None:
    ctl = controller(instructions=(task("i1", "d1"), task("i2", "d1")))
    ctl.clock_in("a")
    ctl.clock_in("b")
    ctl.display("i1", "a", at=NOW)
    before = ctl.state
    with pytest.raises(ValueError, match="multiple STARTED"):
        ctl.display("i2", "b", at=NOW)
    assert ctl.state is before
    assert ctl.state.bartenders[1].available


def test_cross_ticket_batch_completion_updates_zones_together() -> None:
    ctl = controller(
        instructions=(task("batch", "d1", "d2", final=("d1", "d2")),),
        tickets=(ticket("t1", "d1"), ticket("t2", "d2")),
    )
    ctl.clock_in("a")
    ctl.reserve_zone("t1", "A")
    ctl.reserve_zone("t2", "B")
    ctl.display("batch", "a", at=NOW)
    ctl.complete("batch", at=LATER)
    assert all(t.state is TicketState.READY for t in ctl.state.tickets)
    assert all(z.state is ZoneState.READY for z in ctl.state.zones)
    ctl.collect("t1")
    assert ctl.state.zones[0].state is ZoneState.AVAILABLE
    assert ctl.state.zones[1].state is ZoneState.READY
    assert ctl.state.active_tickets == (ctl.state.get_ticket("t2"),)
    assert get_instruction(ctl.state, "batch").state is InstructionState.DONE


def test_final_instruction_without_zone_is_rejected_atomically() -> None:
    ctl = controller(instructions=(task("finish", "d1", final=("d1",)),))
    ctl.clock_in("a")
    before = ctl.state
    with pytest.raises(ValueError, match="reserved zone"):
        ctl.display("finish", "a", at=NOW)
    assert ctl.state is before


def test_equipment_start_timer_retrieval_and_ready() -> None:
    job = EquipmentJob(
        id="j1", equipment_id="blender", drink_ids=("d1",), estimated_duration=timedelta(seconds=40)
    )
    ctl = controller(
        instructions=(
            task("start", "d1", kind=InstructionType.START_EQUIPMENT, job="j1"),
            task(
                "retrieve",
                "d1",
                final=("d1",),
                predecessors=("start",),
                kind=InstructionType.RETRIEVE_AND_STAGE,
                job="j1",
            ),
        ),
        equipment=(Equipment(id="blender", kind="blender"),),
        jobs=(job,),
    )
    ctl.clock_in("a")
    ctl.reserve_zone("t1", "A")
    ctl.display("start", "a", at=NOW)
    assert ctl.state.equipment_jobs[0].state is EquipmentJobState.NOT_STARTED
    ctl.complete("start", at=NOW + timedelta(seconds=10))
    assert ctl.state.equipment_jobs[0].state is EquipmentJobState.STARTED
    with pytest.raises(ValueError, match="estimated DONE"):
        ctl.display("retrieve", "a", at=NOW + timedelta(seconds=11))
    with pytest.raises(ValueError, match="not elapsed"):
        ctl.mark_job_estimated_done("j1", at=NOW + timedelta(seconds=30))
    ctl.mark_job_estimated_done("j1", at=NOW + timedelta(seconds=50))
    assert get_drink(ctl.state, "t1", "d1").state is DrinkState.STARTED
    ctl.display("retrieve", "a", at=NOW + timedelta(seconds=51))
    ctl.complete("retrieve", at=LATER)
    assert get_drink(ctl.state, "t1", "d1").state is DrinkState.READY


def test_busy_equipment_prevents_next_start_without_changing_previous_work() -> None:
    jobs = tuple(
        EquipmentJob(
            id=f"j{n}",
            equipment_id="blender",
            drink_ids=(f"d{n}",),
            estimated_duration=timedelta(seconds=40),
        )
        for n in (1, 2)
    )
    ctl = controller(
        instructions=(
            task("a-start", "d1", kind=InstructionType.START_EQUIPMENT, job="j1"),
            task("b-start", "d2", kind=InstructionType.START_EQUIPMENT, job="j2"),
            task(
                "retrieve", "d1", kind=InstructionType.RETRIEVE_AND_STAGE, job="j1", final=("d1",)
            ),
        ),
        tickets=(ticket("t1", "d1"), ticket("t2", "d2")),
        jobs=jobs,
        equipment=(Equipment(id="blender", kind="blender", capacity=1),),
    )
    ctl.clock_in("a")
    ctl.clock_in("b")
    ctl.display("a-start", "a", at=NOW)
    with pytest.raises(ValueError, match="capacity"):
        ctl.display("b-start", "b", at=NOW)
    ctl.complete("a-start", at=NOW + timedelta(seconds=10))
    with pytest.raises(ValueError, match="capacity"):
        ctl.display("b-start", "b", at=NOW + timedelta(seconds=11))
    ctl.mark_job_estimated_done("j1", at=NOW + timedelta(seconds=50))
    with pytest.raises(ValueError, match="capacity"):
        ctl.display("b-start", "b", at=NOW + timedelta(seconds=51))
    ctl.reserve_zone("t1", "A")
    ctl.display("retrieve", "a", at=NOW + timedelta(seconds=51))
    with pytest.raises(ValueError, match="capacity"):
        ctl.display("b-start", "b", at=NOW + timedelta(seconds=52))
    ctl.complete("retrieve", at=NOW + timedelta(seconds=53))
    ctl.display("b-start", "b", at=NOW + timedelta(seconds=54))
    assert ctl.state.bartenders[1].active_instruction_id == "b-start"


def test_simultaneous_claims_serialized() -> None:
    ctl = controller(instructions=(task("i1", "d1"), task("i2", "d1")))
    ctl.clock_in("a")
    ctl.clock_in("b")
    gate = Barrier(3)
    results: list[str] = []

    def claim(i: str, bartender: str) -> None:
        gate.wait()
        try:
            ctl.display(i, bartender, at=NOW)
            results.append("ok")
        except ValueError:
            results.append("rejected")

    threads = [Thread(target=claim, args=("i1", "a")), Thread(target=claim, args=("i2", "b"))]
    for thread in threads:
        thread.start()
    gate.wait()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["ok", "rejected"]
    assert sum(i.state is InstructionState.STARTED for i in ctl.state.instructions) == 1
