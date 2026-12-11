"""Immutable, cross-entity validated operational snapshot for planning.

This is a snapshot validator, NOT a database or resource reservation service.
The execution controller commits cross-entity changes under one in-process lock.
Speculative candidate instructions must stay OUTSIDE this authoritative snapshot.
"""

from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime

from .bartenders import Bartender
from .batches import Batch
from .enums import DrinkState, EquipmentJobState, InstructionState, TicketState, ZoneState
from .equipment import Equipment, EquipmentJob
from .instructions import Instruction, InstructionType
from .tickets import Ticket
from .zones import Zone


def _index_unique(items: tuple, label: str) -> dict[str, object]:
    result = {}
    for item in items:
        if item.id in result:
            raise ValueError(f"Duplicate {label} ID: {item.id}")
        result[item.id] = item
    return result


@dataclass(frozen=True, slots=True)
class BarState:
    tickets: tuple[Ticket, ...] = ()
    bartenders: tuple[Bartender, ...] = ()
    instructions: tuple[Instruction, ...] = ()
    batches: tuple[Batch, ...] = ()
    equipment: tuple[Equipment, ...] = ()
    equipment_jobs: tuple[EquipmentJob, ...] = ()
    zones: tuple[Zone, ...] = ()
    collected_ticket_ids: tuple[str, ...] = ()

    reconciled_equipment_starts: tuple[tuple[str, datetime], ...] = ()
    collected_ticket_times: tuple[tuple[str, datetime], ...] = ()

    def __post_init__(self) -> None:
        fields = (
            ("tickets", Ticket),
            ("bartenders", Bartender),
            ("instructions", Instruction),
            ("batches", Batch),
            ("equipment", Equipment),
            ("equipment_jobs", EquipmentJob),
            ("zones", Zone),
        )
        for name, cls in fields:
            items = getattr(self, name)
            if not isinstance(items, tuple) or not all(isinstance(item, cls) for item in items):
                raise TypeError(f"{name} must be a tuple of {cls.__name__}")

        tickets = _index_unique(self.tickets, "ticket")
        if not isinstance(self.collected_ticket_ids, tuple) or len(
            self.collected_ticket_ids
        ) != len(set(self.collected_ticket_ids)):
            raise ValueError("collected_ticket_ids must be a unique tuple")
        if any(ticket_id not in tickets for ticket_id in self.collected_ticket_ids):
            raise ValueError("Collection references unknown ticket")
        collected = set(self.collected_ticket_ids)
        if any(tickets[ticket_id].state is not TicketState.READY for ticket_id in collected):
            raise ValueError("Collected tickets must be READY")
        if not isinstance(self.collected_ticket_times, tuple) or any(
            not isinstance(entry, tuple)
            or len(entry) != 2
            or entry[0] not in collected
            or not isinstance(entry[1], datetime)
            for entry in self.collected_ticket_times
        ):
            raise ValueError("Pickup timestamps require confirmed collection")
        if len(dict(self.collected_ticket_times)) != len(self.collected_ticket_times):
            raise ValueError("Pickup timestamps must be unique per ticket")
        bartenders = _index_unique(self.bartenders, "bartender")
        instructions = _index_unique(self.instructions, "instruction")
        batches = _index_unique(self.batches, "batch")
        equipment = _index_unique(self.equipment, "equipment")
        jobs = _index_unique(self.equipment_jobs, "equipment job")
        _index_unique(self.zones, "zone")

        drinks = {}
        for ticket in self.tickets:
            for drink in ticket.drinks:
                if drink.id in drinks:
                    raise ValueError(f"Duplicate drink ID across tickets: {drink.id}")
                drinks[drink.id] = drink

        for batch in self.batches:
            if any(drink_id not in drinks for drink_id in batch.drink_ids):
                raise ValueError(f"Batch {batch.id} references unknown drink")

        # Only issued work belongs here. CandidatePlan holds speculative work
        # separately, so unused alternative instructions cannot obstruct completion.
        for instruction in self.instructions:
            for predecessor_id in instruction.predecessor_instruction_ids:
                predecessor = instructions.get(predecessor_id)
                if predecessor is None:
                    raise ValueError(f"Unknown prerequisite instruction: {predecessor_id}")
                if instruction.state is not InstructionState.NOT_STARTED and (
                    predecessor.state is not InstructionState.DONE
                ):
                    # A predecessor may have been DONE at display time; it cannot
                    # regress because instruction terminal states are immutable.
                    raise ValueError("Issued instruction has incomplete prerequisite")
        # Reject cycles, including those involving only unstarted instructions.
        visited: set[str] = set()
        visiting: set[str] = set()

        def walk(instruction_id: str) -> None:
            if instruction_id in visiting:
                raise ValueError("Cyclic instruction dependencies")
            if instruction_id in visited:
                return
            visiting.add(instruction_id)
            for predecessor_id in instructions[instruction_id].predecessor_instruction_ids:
                walk(predecessor_id)
            visiting.remove(instruction_id)
            visited.add(instruction_id)

        for instruction_id in instructions:
            walk(instruction_id)

        active_drink_work: set[str] = set()
        for instruction in self.instructions:
            if any(drink_id not in drinks for drink_id in instruction.drink_ids):
                raise ValueError(f"Instruction {instruction.id} references unknown drink")
            if instruction.batch_id is not None:
                batch = batches.get(instruction.batch_id)
                if batch is None:
                    raise ValueError(f"Instruction {instruction.id} references unknown batch")
                if not set(instruction.drink_ids).issubset(batch.drink_ids):
                    raise ValueError("Instruction drinks must belong to its referenced batch")
            if instruction.state is InstructionState.STARTED:
                bartender = bartenders.get(instruction.bartender_id)
                if bartender is None or bartender.active_instruction_id != instruction.id:
                    raise ValueError("STARTED instruction and bartender must agree")
                overlap = active_drink_work.intersection(instruction.drink_ids)
                if overlap:
                    raise ValueError("Drink work assigned to multiple STARTED instructions")
                active_drink_work.update(instruction.drink_ids)

        for bartender in self.bartenders:
            if bartender.active_instruction_id is not None:
                instruction = instructions.get(bartender.active_instruction_id)
                if (
                    instruction is None
                    or instruction.state is not InstructionState.STARTED
                    or instruction.bartender_id != bartender.id
                ):
                    raise ValueError("Bartender has no matching STARTED instruction")

        for instruction in self.instructions:
            if instruction.state is InstructionState.NOT_STARTED or instruction.kind not in (
                InstructionType.START_EQUIPMENT,
                InstructionType.RETRIEVE_AND_STAGE,
            ):
                continue
            job = jobs.get(instruction.equipment_job_id)
            if job is None or set(instruction.drink_ids) != set(job.drink_ids):
                raise ValueError("Issued equipment instruction must match its job")
            if (
                instruction.kind is InstructionType.RETRIEVE_AND_STAGE
                and job.estimated_finish_at is None
            ):
                raise ValueError("Issued retrieval requires a processing estimate")
        if not isinstance(self.reconciled_equipment_starts, tuple) or any(
            not isinstance(entry, tuple) or len(entry) != 2
            for entry in self.reconciled_equipment_starts
        ):
            raise TypeError("Equipment start reconciliations must be an immutable tuple")

        for job in self.equipment_jobs:
            if job.equipment_id not in equipment:
                raise ValueError(f"Equipment job {job.id} references unknown equipment")
            if any(drink_id not in drinks for drink_id in job.drink_ids):
                raise ValueError(f"Equipment job {job.id} references unknown drink")
            # Multiple estimated-DONE jobs may exist on one unit. Neither
            # DONE nor its estimated completion implies physically free.

        reconciled = dict(self.reconciled_equipment_starts)
        if len(reconciled) != len(self.reconciled_equipment_starts):
            raise ValueError("Duplicate equipment start reconciliation")
        for iid, at in reconciled.items():
            instruction = instructions.get(iid)
            if (
                instruction is None
                or instruction.kind is not InstructionType.START_EQUIPMENT
                or instruction.state is not InstructionState.SKIPPED
                or not isinstance(at, datetime)
                or at < instruction.resolved_at
            ):
                raise ValueError("Equipment reconciliation requires a previously skipped start")
        occupied_jobs = self.occupied_equipment_jobs
        occupied_ids = {job.id for job in occupied_jobs}
        if any(
            i.state is InstructionState.STARTED
            and i.kind in (InstructionType.START_EQUIPMENT, InstructionType.RETRIEVE_AND_STAGE)
            and i.equipment_job_id not in occupied_ids
            for i in self.instructions
        ):
            raise ValueError("Active equipment instruction requires a reservation")
        occupied = Counter(job.equipment_id for job in occupied_jobs)
        if any(occupied[e.id] > e.capacity for e in self.equipment):
            raise ValueError("Equipment reservations exceed capacity")

        reservations: dict[str, str] = {}
        owners = Counter(z.ticket_id for z in self.zones if z.ticket_id is not None)
        normalized_zones = []
        for zone in self.zones:
            if zone.ticket_id is None:
                normalized_zones.append(zone)
                continue
            ticket = tickets.get(zone.ticket_id)
            if ticket is None:
                raise ValueError(f"Zone {zone.id} references unknown ticket")
            if zone.ticket_id in collected:
                raise ValueError("Collected ticket cannot occupy a zone")
            if not zone.drink_ids:
                if owners[zone.ticket_id] != 1:
                    raise ValueError("Multi-zone reservations require explicit drink positions")
                # Legacy snapshots assigned the entire ticket to its sole zone.
                zone = replace(zone, drink_ids=tuple(d.id for d in ticket.drinks))
            for did in zone.drink_ids:
                if did not in drinks or drinks[did].ticket_id != zone.ticket_id:
                    raise ValueError("Reserved drink must belong to the zone's ticket")
                if did in reservations:
                    raise ValueError("Drink has multiple reserved staging destinations")
                reservations[did] = zone.id
            normalized_zones.append(zone)
            if zone.state is ZoneState.READY and ticket.state is not TicketState.READY:
                raise ValueError("READY zone requires READY ticket")
            if zone.state is ZoneState.ASSIGNED and ticket.state is TicketState.READY:
                raise ValueError("READY ticket must have READY assigned zone")

        for drink in drinks.values():
            if (
                drink.state is DrinkState.READY
                and drink.ticket_id not in collected
                and drink.id not in reservations
            ):
                raise ValueError("READY drink requires a physical zone")
        normalized_instructions = []
        for instruction in self.instructions:
            if instruction.state is InstructionState.STARTED and instruction.final_drink_ids:
                if not set(instruction.final_drink_ids) <= reservations.keys():
                    raise ValueError("Active staging instruction requires reserved zone positions")
                destinations = tuple(
                    (did, reservations[did]) for did in instruction.final_drink_ids
                )
                if not instruction.staging_destinations:
                    instruction = replace(instruction, staging_destinations=destinations)
                elif dict(instruction.staging_destinations) != dict(destinations):
                    raise ValueError("Active instruction must preserve its staging destinations")
            normalized_instructions.append(instruction)
        object.__setattr__(self, "zones", tuple(normalized_zones))
        object.__setattr__(self, "instructions", tuple(normalized_instructions))

    @property
    def staging_destinations(self) -> dict[str, str]:
        """Current physical reservations keyed by individual drink ID."""
        return {did: zone.id for zone in self.zones for did in zone.drink_ids}

    @property
    def uncertain_equipment_job_ids(self) -> frozenset[str]:
        """Jobs whose skipped start still requires confirmed physical clearance."""
        reconciled = dict(self.reconciled_equipment_starts)
        return frozenset(
            i.equipment_job_id
            for i in self.instructions
            if i.kind is InstructionType.START_EQUIPMENT
            and i.state is InstructionState.SKIPPED
            and i.id not in reconciled
            and i.equipment_job_id is not None
        )

    @property
    def occupied_equipment_jobs(self) -> tuple[EquipmentJob, ...]:
        """One reservation per job, from committed start through retrieval DONE."""
        released = {
            i.equipment_job_id
            for i in self.instructions
            if i.kind is InstructionType.RETRIEVE_AND_STAGE and i.state is InstructionState.DONE
        }
        reserved = self.uncertain_equipment_job_ids | {
            i.equipment_job_id
            for i in self.instructions
            if i.kind is InstructionType.START_EQUIPMENT and i.state is InstructionState.STARTED
        }
        return tuple(
            j
            for j in self.equipment_jobs
            if j.id not in released
            and (j.id in reserved or j.state is not EquipmentJobState.NOT_STARTED)
        )

    @property
    def active_tickets(self) -> tuple[Ticket, ...]:
        """Tickets eligible for display/optimization (not collected history)."""
        collected = set(self.collected_ticket_ids)
        return tuple(ticket for ticket in self.tickets if ticket.id not in collected)

    def get_ticket(self, ticket_id: str) -> Ticket:
        for ticket in self.tickets:
            if ticket.id == ticket_id:
                return ticket
        raise KeyError(ticket_id)
