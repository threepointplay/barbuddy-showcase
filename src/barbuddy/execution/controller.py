"""Atomic in-memory execution transitions, distinct from scheduling optimization.

One controller instance protects one authoritative BarState with a lock. This is
*not* a transaction manager across processes or a persistent event store.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from threading import RLock

from barbuddy.catalog import DrinkCatalog
from barbuddy.domain import (
    BarState,
    Batch,
    Drink,
    DrinkState,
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
from barbuddy.domain.tickets import ServerTransfer
from barbuddy.domain.zones import check_ticket_capacity, reserve_positions


def _replace_id(items: tuple, replacement: object) -> tuple:
    return tuple(replacement if item.id == replacement.id else item for item in items)


class ExecutionController:
    """Serialize and validate bartender, equipment, and pickup actions.

    Supply the planner's catalog for recipe-level equipment validation.
    Legacy callers derive equipment requirements from registered jobs.
    """

    def __init__(self, initial: BarState, *, catalog: DrinkCatalog | None = None) -> None:
        self._state = initial
        self._lock = RLock()
        self._catalog = catalog

    @property
    def state(self) -> BarState:
        with self._lock:
            return self._state

    def _commit(self, **changes: object) -> BarState:
        # Validate the complete replacement snapshot before publishing it.
        # Construction validates the *entire* proposed state before publication.
        candidate = replace(self._state, **changes)
        self._state = candidate
        return candidate

    def clock_in(self, bartender_id: str) -> BarState:
        with self._lock:
            bartender = self._find(self._state.bartenders, bartender_id)
            return self._commit(
                bartenders=_replace_id(self._state.bartenders, bartender.clock_in())
            )

    def admit(self, ticket: Ticket, *, equipment_jobs: tuple[EquipmentJob, ...] = ()) -> BarState:
        """Atomically record a new order and its unstarted equipment jobs."""
        with self._lock:
            if ticket.state is not TicketState.NOT_STARTED:
                raise ValueError("Intake requires a new ticket")
            if ticket.pending_server_transfer is not None:
                raise ValueError("Intake cannot include a pending server transfer")
            drink_ids = {d.id for d in ticket.drinks}
            if any(
                job.state is not EquipmentJobState.NOT_STARTED
                or not set(job.drink_ids) <= drink_ids
                for job in equipment_jobs
            ):
                raise ValueError("Intake jobs must be unstarted and belong to the new ticket")
            if self._catalog is not None:
                self._catalog.validate_drinks(ticket.drinks)
            return self._commit(
                tickets=(*self._state.tickets, ticket),
                equipment_jobs=(*self._state.equipment_jobs, *equipment_jobs),
            )

    def clock_out(self, bartender_id: str) -> BarState:
        with self._lock:
            bartender = self._find(self._state.bartenders, bartender_id)
            return self._commit(
                bartenders=_replace_id(self._state.bartenders, bartender.clock_out())
            )

    def reserve_zone(self, ticket_id: str, zone_id: str) -> BarState:
        """Reserve positions in one explicitly selected zone."""
        with self._lock:
            ticket = self._active_ticket(ticket_id)
            check_ticket_capacity(ticket_id, len(ticket.drinks), self._state.zones)
            zone = self._find(self._state.zones, zone_id)
            reserved = self._state.staging_destinations
            pending = tuple(d.id for d in ticket.drinks if d.id not in reserved)
            if not pending:
                raise ValueError("Ticket already has all staging positions reserved")
            assigned = zone.assign(ticket_id, pending[: zone.capacity])
            return self._commit(zones=_replace_id(self._state.zones, assigned))

    def reserve_ticket(self, ticket_id: str, *, destinations: Mapping[str, str]) -> BarState:
        """Reserve the entire ticket using supplied destinations."""
        with self._lock:
            zones = self._state.zones
            # Automatic zone destination selection is withheld.
            return self._commit(
                zones=self._reserve_ticket_positions(ticket_id, zones, destinations)
            )

    def _reserve_ticket_positions(
        self, ticket_id: str, zones: tuple[Zone, ...], destinations: Mapping[str, str]
    ) -> tuple[Zone, ...]:
        ticket = self._active_ticket(ticket_id)
        check_ticket_capacity(ticket_id, len(ticket.drinks), zones)
        if {d.id for d in ticket.drinks} != destinations.keys():
            raise ValueError("Staging reservation must cover every ticket drink")
        return reserve_positions(zones, ticket_id, destinations)

    def display(self, instruction_id: str, bartender_id: str, *, at: datetime) -> BarState:
        """Display an already issued instruction (legacy/preloaded workflow)."""
        with self._lock:
            instruction = self._find(self._state.instructions, instruction_id)
            return self._display_candidate(self._state, instruction, bartender_id, at=at)

    def issue(
        self,
        instruction: Instruction,
        bartender_id: str,
        *,
        at: datetime,
        batch: Batch | None = None,
        staging_destinations: Mapping[str, str] | None = None,
        reserve_on_equipment_start: bool = False,
        planned_from: BarState | None = None,
        expected_predecessors: Mapping[str, Instruction] | None = None,
    ) -> BarState:
        """Atomically issue ONE selected action from a speculative candidate plan.

        Neither the candidate's other instructions nor its alternate batches enter
        authoritative BarState. An optional plan supplies all drink destinations
        for tickets touched by placement work. Equipment starts can opt into
        the same atomic reservation. Reservations for other tickets are ignored.
        For cached work, pass the planning snapshot to check order
        and job identity. Supply predecessor templates when predecessor IDs came
        from the speculative plan so a reused ID cannot satisfy a different step.
        Snapshot age alone does not cause rejection. Operational conflicts raise
        ValueError with a reason, leaving the authoritative snapshot untouched.
        """
        with self._lock:
            if not isinstance(instruction, Instruction):
                raise TypeError("instruction must be an Instruction")
            if batch is not None and not isinstance(batch, Batch):
                raise TypeError("batch must be a Batch or None")
            issued = {i.id: i for i in self._state.instructions}
            if instruction.id in issued:
                raise ValueError("Instruction ID already issued")
            if planned_from is not None and planned_from is not self._state:
                self._check_planning_snapshot(instruction, planned_from)
            if expected_predecessors is not None:
                for iid in instruction.predecessor_instruction_ids:
                    expected = expected_predecessors.get(iid)
                    if expected is None:
                        raise ValueError(f"Missing expected prerequisite instruction: {iid}")
                    actual = issued.get(iid)
                    if actual is None or not self._matches_predecessor(expected, actual):
                        raise ValueError(f"Prerequisite instruction changed: {iid}")
            if batch is not None:
                if instruction.batch_id != batch.id:
                    raise ValueError("Selected batch does not match instruction")
                existing = next((b for b in self._state.batches if b.id == batch.id), None)
                if existing is not None:
                    if existing != batch:
                        raise ValueError("Batch ID already issued for different drinks")
                    batch = None
            zones = self._state.zones
            reservation_ids = (
                instruction.drink_ids
                if reserve_on_equipment_start
                and instruction.kind is InstructionType.START_EQUIPMENT
                else instruction.final_drink_ids
            )
            if staging_destinations is not None and reservation_ids:
                destinations = dict(staging_destinations)
                drinks = self._drink_index()
                if any(did not in drinks for did in reservation_ids):
                    raise ValueError("Instruction references unknown staging drink")
                for tid in dict.fromkeys(drinks[did].ticket_id for did in reservation_ids):
                    ticket = self._active_ticket(tid)
                    zones = self._reserve_ticket_positions(
                        tid,
                        zones,
                        {d.id: destinations[d.id] for d in ticket.drinks if d.id in destinations},
                    )
            candidate = replace(
                self._state,
                instructions=(*self._state.instructions, instruction),
                zones=zones,
                batches=(
                    (*self._state.batches, batch) if batch is not None else self._state.batches
                ),
            )
            return self._display_candidate(candidate, instruction, bartender_id, at=at)

    @staticmethod
    def _matches_predecessor(expected: Instruction, actual: Instruction) -> bool:
        return (
            replace(
                actual,
                state=expected.state,
                displayed_at=expected.displayed_at,
                resolved_at=expected.resolved_at,
                bartender_id=expected.bartender_id,
                staging_destinations=expected.staging_destinations,
            )
            == expected
            and dict(expected.staging_destinations).items()
            <= dict(actual.staging_destinations).items()
        )

    def _check_planning_snapshot(self, instruction: Instruction, snapshot: BarState) -> None:
        before = {d.id: d for ticket in snapshot.tickets for d in ticket.drinks}
        current = self._drink_index()
        for did in instruction.drink_ids:
            old, new = before.get(did), current.get(did)
            if old is None or new is None or replace(new, state=old.state) != old:
                raise ValueError(f"Ordered drink changed since planning: {did}")
        if instruction.equipment_job_id is not None:
            jid = instruction.equipment_job_id
            old = next((j for j in snapshot.equipment_jobs if j.id == jid), None)
            new = next((j for j in self._state.equipment_jobs if j.id == jid), None)
            if (
                old is None
                or new is None
                or (old.equipment_id, old.drink_ids) != (new.equipment_id, new.drink_ids)
            ):
                raise ValueError(f"Equipment job changed since planning: {jid}")

    def _display_candidate(
        self, source: BarState, instruction: Instruction, bartender_id: str, *, at: datetime
    ) -> BarState:
        """Validate on a snapshot; publish only after the whole transition succeeds."""
        bartender = next((b for b in source.bartenders if b.id == bartender_id), None)
        if bartender is None:
            raise ValueError(f"Unknown bartender: {bartender_id}")
        if not bartender.available:
            reason = "active instruction" if bartender.clocked_in else "clocked out"
            raise ValueError(f"Bartender is unavailable: {bartender_id} ({reason})")
        if instruction.state is not InstructionState.NOT_STARTED:
            raise ValueError("Instruction must be NOT STARTED")
        for predecessor_id in instruction.predecessor_instruction_ids:
            predecessor = self._find(source.instructions, predecessor_id)
            if predecessor.state is not InstructionState.DONE:
                raise ValueError("Prerequisite instruction must be DONE before display")
        drinks = {d.id: d for t in source.tickets for d in t.drinks}
        if any(drinks[d].state is DrinkState.READY for d in instruction.drink_ids):
            raise ValueError("Cannot display work for a READY drink")
        if any(drinks[d].ticket_id in source.collected_ticket_ids for d in instruction.drink_ids):
            raise ValueError("Cannot display work for collected ticket")
        self._check_outstanding_work(source, instruction, drinks)
        reserved = source.staging_destinations
        staging_tickets = {drinks[did].ticket_id for did in instruction.final_drink_ids}
        for ticket_id in dict.fromkeys(drinks[did].ticket_id for did in instruction.drink_ids):
            ticket = source.get_ticket(ticket_id)
            check_ticket_capacity(ticket_id, len(ticket.drinks), source.zones)
            if ticket_id in staging_tickets and any(d.id not in reserved for d in ticket.drinks):
                raise ValueError("Final staging instruction requires reserved zone positions")
        if any(reserved.get(did) != zid for did, zid in instruction.staging_destinations):
            raise ValueError("Instruction staging destinations must match reserved positions")
        if instruction.final_drink_ids:
            instruction = replace(
                instruction,
                staging_destinations=tuple(
                    (did, reserved[did]) for did in instruction.final_drink_ids
                ),
            )
        if instruction.kind is InstructionType.START_EQUIPMENT:
            self._check_start_equipment(source, instruction)
        elif instruction.kind is InstructionType.RETRIEVE_AND_STAGE:
            self._check_retrieval(source, instruction, at=at)
        elif instruction.equipment_job_id is not None:
            raise ValueError("Equipment job reference invalid for instruction type")
        next_instruction = instruction.display_to(bartender_id, at=at)
        next_bartender = bartender.begin(next_instruction)
        tickets = source.tickets
        for drink_id in instruction.drink_ids:
            drink = drinks[drink_id]
            if drink.state is DrinkState.NOT_STARTED:
                ticket = self._find(tickets, drink.ticket_id)
                tickets = _replace_id(tickets, ticket.with_drink(drink.start()))
        proposed = replace(
            source,
            instructions=_replace_id(source.instructions, next_instruction),
            bartenders=_replace_id(source.bartenders, next_bartender),
            tickets=tickets,
        )
        self._state = proposed
        return proposed

    def _check_outstanding_work(
        self, source: BarState, instruction: Instruction, drinks: Mapping[str, Drink]
    ) -> None:
        targets = set(instruction.drink_ids)
        completed = {i.id: i for i in source.instructions if i.state is InstructionState.DONE}
        starts = {
            i.equipment_job_id: i.id
            for i in completed.values()
            if i.kind is InstructionType.START_EQUIPMENT
        }
        covered: set[str] = set()
        pending = [instruction]
        while pending:
            step = pending.pop()
            if step.id in covered:
                continue
            covered.add(step.id)
            pending.extend(completed[iid] for iid in step.predecessor_instruction_ids)
            if step.kind is InstructionType.RETRIEVE_AND_STAGE:
                start = starts.get(step.equipment_job_id)
                if start is not None:
                    pending.append(completed[start])

        retrieved_kinds: dict[str, set[str]] = {did: set() for did in targets}
        jobs = {j.id: j for j in source.equipment_jobs}
        equipment = {e.id: e for e in source.equipment}
        for previous in source.instructions:
            overlap = targets.intersection(previous.drink_ids)
            if not overlap:
                continue
            if previous.state is InstructionState.STARTED:
                raise ValueError("Drink work assigned to multiple STARTED instructions")
            if previous.state is not InstructionState.DONE:
                continue
            if previous.kind is InstructionType.RETRIEVE_AND_STAGE:
                kind = equipment[jobs[previous.equipment_job_id].equipment_id].kind
                for did in overlap:
                    retrieved_kinds[did].add(kind)
            # Manual preparation has no stage ID. Match named intermediate
            # steps per drink, including regrouped versions of the same step.
            if (
                instruction.kind
                in (InstructionType.PREPARE_AND_STAGE, InstructionType.GROUPED_PREPARATION)
                and previous.kind
                in (InstructionType.PREPARE_AND_STAGE, InstructionType.GROUPED_PREPARATION)
                and instruction.description == previous.description
                and overlap.difference(instruction.final_drink_ids, previous.final_drink_ids)
            ):
                raise ValueError(f"Preparation operation already DONE: {previous.id}")
            if previous.id not in covered:
                raise ValueError(f"Prerequisite missing for completed preparation: {previous.id}")

        for job in source.occupied_equipment_jobs:
            if targets.intersection(job.drink_ids) and not (
                instruction.kind is InstructionType.RETRIEVE_AND_STAGE
                and instruction.equipment_job_id == job.id
            ):
                raise ValueError(f"Drink work reserved by occupied equipment job: {job.id}")

        for did in targets:
            if self._catalog is None:
                required = {
                    equipment[job.equipment_id].kind
                    for job in jobs.values()
                    if did in job.drink_ids
                }
            else:
                try:
                    definition = self._catalog.resolve(drinks[did])
                except KeyError as exc:
                    raise ValueError(f"Unknown drink definition for ordered drink: {did}") from exc
                required = definition.preparation.required_equipment_kinds
            if instruction.kind is InstructionType.START_EQUIPMENT:
                job = jobs.get(instruction.equipment_job_id)
                if job is not None:
                    kind = equipment[job.equipment_id].kind
                    if kind not in required or kind in retrieved_kinds[did]:
                        raise ValueError(f"Equipment operation is not outstanding for drink: {did}")
            if did in instruction.final_drink_ids:
                satisfied = retrieved_kinds[did]
                if instruction.kind is InstructionType.RETRIEVE_AND_STAGE:
                    job = jobs.get(instruction.equipment_job_id)
                    if job is not None:
                        satisfied.add(equipment[job.equipment_id].kind)
                if required and not satisfied.intersection(required):
                    raise ValueError(
                        f"Required equipment retrieval is outstanding for drink: {did}"
                    )

    def complete(self, instruction_id: str, *, at: datetime) -> BarState:
        """Pedal completion: release worker and apply drink/equipment effects atomically."""
        with self._lock:
            instruction = self._find(self._state.instructions, instruction_id)
            if instruction.state is not InstructionState.STARTED:
                raise ValueError("Only a STARTED instruction can be completed")
            bartender = self._find(self._state.bartenders, instruction.bartender_id)
            next_instruction = instruction.complete(at=at)
            next_bartender = bartender.release(next_instruction)
            jobs = self._state.equipment_jobs
            if instruction.kind is InstructionType.START_EQUIPMENT:
                job = self._find(jobs, instruction.equipment_job_id)
                jobs = _replace_id(jobs, job.start(at=at))
            if instruction.kind is InstructionType.RETRIEVE_AND_STAGE:
                self._check_retrieval(self._state, instruction, at=at)
                job = self._find(jobs, instruction.equipment_job_id)
                if job.state is EquipmentJobState.STARTED:
                    jobs = _replace_id(jobs, job.mark_estimated_done())
            tickets = self._state.tickets
            drinks = self._drink_index()
            # Only explicitly declared prerequisites are required. Merely
            # mentioning the same drink in another instruction (e.g. a skipped
            # earlier attempt) is not evidence of a required dependency.
            for predecessor_id in instruction.predecessor_instruction_ids:
                predecessor = self._find(self._state.instructions, predecessor_id)
                if predecessor.state is not InstructionState.DONE:
                    raise ValueError("Final work requires prerequisite instructions DONE")
            for drink_id in instruction.final_drink_ids:
                drink = drinks[drink_id]
                ticket = self._find(tickets, drink.ticket_id)
                tickets = _replace_id(tickets, ticket.with_drink(drink.mark_ready()))
            zones = self._state.zones
            for ticket in tickets:
                if ticket.state is TicketState.READY:
                    for zone in zones:
                        if zone.ticket_id == ticket.id and zone.state is ZoneState.ASSIGNED:
                            zones = _replace_id(zones, zone.mark_ready())
            return self._commit(
                instructions=_replace_id(self._state.instructions, next_instruction),
                bartenders=_replace_id(self._state.bartenders, next_bartender),
                equipment_jobs=jobs,
                tickets=tickets,
                zones=zones,
            )

    def skip(self, instruction_id: str, *, at: datetime) -> BarState:
        with self._lock:
            instruction = self._find(self._state.instructions, instruction_id)
            if instruction.state is not InstructionState.STARTED:
                raise ValueError("Only a STARTED instruction can be skipped")
            next_instruction = instruction.skip(at=at)
            bartender = self._find(self._state.bartenders, instruction.bartender_id)
            return self._commit(
                instructions=_replace_id(self._state.instructions, next_instruction),
                bartenders=_replace_id(self._state.bartenders, bartender.release(next_instruction)),
            )

    def mark_job_estimated_done(self, job_id: str, *, at: datetime) -> BarState:
        """Timer estimate, never direct evidence that the blender is physically free."""
        with self._lock:
            job = self._find(self._state.equipment_jobs, job_id)
            if job.estimated_finish_at is None or at < job.estimated_finish_at:
                raise ValueError("Equipment estimate has not elapsed")
            return self._commit(
                equipment_jobs=_replace_id(self._state.equipment_jobs, job.mark_estimated_done())
            )

    def collect(self, ticket_id: str, *, at: datetime | None = None) -> BarState:
        """One-tap server pickup, retaining ticket/instruction history in the snapshot."""
        with self._lock:
            ticket = self._active_ticket(ticket_id)
            if ticket.state is not TicketState.READY:
                raise ValueError("Ticket is not READY")
            tickets = self._state.tickets
            if ticket.pending_server_transfer is not None:
                tickets = _replace_id(tickets, replace(ticket, pending_server_transfer=None))
            times = self._state.collected_ticket_times
            if at is not None:
                times = (*times, (ticket_id, at))
            return self._commit(
                tickets=tickets,
                zones=tuple(
                    zone.collect() if zone.ticket_id == ticket_id else zone
                    for zone in self._state.zones
                ),
                collected_ticket_ids=(*self._state.collected_ticket_ids, ticket_id),
                collected_ticket_times=times,
            )

    def request_server_transfer(
        self, ticket_id: str, *, server_id: str, transfer: ServerTransfer
    ) -> BarState:
        with self._lock:
            ticket = self._active_ticket(ticket_id)
            if ticket.server_id != server_id:
                raise ValueError("Only the responsible server can request a transfer")
            if ticket.pending_server_transfer is not None:
                raise ValueError("Ticket already has a pending server transfer")
            if transfer.receiving_server_id == server_id:
                raise ValueError("Transfer requires a different receiving server")
            return self._commit(
                tickets=_replace_id(
                    self._state.tickets, replace(ticket, pending_server_transfer=transfer)
                )
            )

    def accept_server_transfer(
        self, ticket_id: str, *, transfer_id: str, server_id: str
    ) -> BarState:
        with self._lock:
            ticket = self._active_ticket(ticket_id)
            if ticket.pending_server_transfer != ServerTransfer(transfer_id, server_id):
                raise ValueError("No matching pending transfer for this receiving server")
            return self._commit(
                tickets=_replace_id(
                    self._state.tickets,
                    replace(ticket, server_id=server_id, pending_server_transfer=None),
                )
            )

    def _drink_index(self) -> dict[str, Drink]:
        return {drink.id: drink for ticket in self._state.tickets for drink in ticket.drinks}

    def _active_ticket(self, ticket_id: str):
        ticket = self._state.get_ticket(ticket_id)
        if ticket_id in self._state.collected_ticket_ids:
            raise ValueError("Ticket has already been collected")
        return ticket

    def confirm_skipped_start_cleared(self, instruction_id: str, *, at: datetime) -> BarState:
        """Record explicit physical clearance after an uncertain skipped start."""
        with self._lock:
            return self._commit(
                reconciled_equipment_starts=(
                    *self._state.reconciled_equipment_starts,
                    (instruction_id, at),
                )
            )

    def _check_retrieval(self, source: BarState, instruction: Instruction, *, at: datetime) -> None:
        if instruction.equipment_job_id is None:
            raise ValueError("Retrieval requires equipment_job_id")
        job = next((j for j in source.equipment_jobs if j.id == instruction.equipment_job_id), None)
        if job is None:
            raise ValueError(f"Unknown equipment job: {instruction.equipment_job_id}")
        if set(instruction.drink_ids) != set(job.drink_ids):
            raise ValueError("Retrieval drinks must match equipment job")
        if job not in source.occupied_equipment_jobs:
            raise ValueError("Retrieval requires an occupied equipment job")
        if job.estimated_finish_at is None or at < job.estimated_finish_at:
            raise ValueError("Equipment job must be estimated DONE before retrieval")

    def _check_start_equipment(self, source: BarState, instruction: Instruction) -> None:
        if instruction.equipment_job_id is None:
            raise ValueError("Equipment start requires equipment_job_id")
        job = next((j for j in source.equipment_jobs if j.id == instruction.equipment_job_id), None)
        if job is None:
            raise ValueError(f"Unknown equipment job: {instruction.equipment_job_id}")
        equipment = self._find(source.equipment, job.equipment_id)
        if set(job.drink_ids) != set(instruction.drink_ids):
            raise ValueError("Equipment start must match job drinks")
        if job.state is not EquipmentJobState.NOT_STARTED:
            raise ValueError("Equipment job already started")
        occupied = source.occupied_equipment_jobs
        if (
            job in occupied
            or sum(j.equipment_id == equipment.id for j in occupied) >= equipment.capacity
        ):
            raise ValueError("Equipment has no free capacity")

    @staticmethod
    def _find(items: tuple, item_id: str):
        for item in items:
            if item.id == item_id:
                return item
        raise KeyError(item_id)
