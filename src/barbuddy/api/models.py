"""Typed wire views of operational state, commands, and observed outcomes."""

from collections import Counter
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from barbuddy.domain import (
    BarState,
    Bartender,
    Batch,
    Drink,
    DrinkState,
    Equipment,
    EquipmentJob,
    Instruction,
    InstructionState,
    Ticket,
    TicketState,
    Zone,
    ZoneState,
)
from barbuddy.domain.tickets import ServerTransfer
from barbuddy.estimation import DurationConfig
from barbuddy.evaluation import EvaluationConfig
from barbuddy.execution.service import Snapshot
from barbuddy.execution.telemetry import BacklogPoint, SessionTelemetry, Utilization
from barbuddy.optimization.hybrid import HybridConfig
from barbuddy.simulation.metrics import WaitStatistics

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Modifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderLine(Input):
    definition_id: Identifier
    quantity: Annotated[int, Field(strict=True, ge=1, le=100)] = 1
    modifiers: tuple[Modifier, ...] = Field(default=(), max_length=30)


class TicketIntake(Input):
    id: Identifier
    server_id: Identifier | None = None
    display_number: Modifier | None = None
    pos_reference: Modifier | None = None
    drinks: tuple[OrderLine, ...] = Field(min_length=1, max_length=100)


class TransferRequest(Input):
    server_id: Identifier
    receiving_server_id: Identifier


class TransferAcceptance(Input):
    server_id: Identifier


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class ErrorDetail(BaseModel):
    code: str
    message: str
    issues: list[dict[str, object]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class TicketView(BaseModel):
    id: str
    display_number: str
    pos_reference: str | None
    arrived_at: datetime
    ready_at: datetime | None
    collected_at: datetime | None
    completed_drinks: int
    drinks: tuple[Drink, ...]
    state: TicketState
    collected: bool
    zone_ids: tuple[str, ...]
    server_id: str | None
    server_name: str | None
    pending_server_transfer: ServerTransfer | None

    @classmethod
    def from_ticket(
        cls,
        ticket: Ticket,
        collected: set[str],
        zones: tuple[str, ...],
        servers: dict[str, str],
        finishes: dict[str, datetime],
        pickup_times: dict[str, datetime],
    ) -> "TicketView":
        return cls(
            id=ticket.id,
            display_number=ticket.display_number or ticket.id,
            pos_reference=ticket.pos_reference,
            arrived_at=ticket.arrived_at,
            ready_at=max(finishes[d.id] for d in ticket.drinks)
            if ticket.state is TicketState.READY and all(d.id in finishes for d in ticket.drinks)
            else None,
            collected_at=pickup_times.get(ticket.id),
            completed_drinks=sum(d.state is DrinkState.READY for d in ticket.drinks),
            drinks=ticket.drinks,
            state=ticket.state,
            collected=ticket.id in collected,
            zone_ids=zones,
            server_id=ticket.server_id,
            server_name=servers.get(ticket.server_id, ticket.server_id)
            if ticket.server_id is not None
            else None,
            pending_server_transfer=ticket.pending_server_transfer,
        )


def tickets_view(snapshot: Snapshot) -> tuple[TicketView, ...]:
    state = snapshot.state
    zones: dict[str, list[str]] = {}
    for zone in state.zones:
        if zone.ticket_id is not None:
            zones.setdefault(zone.ticket_id, []).append(zone.id)
    collected = set(state.collected_ticket_ids)
    servers = dict(snapshot.servers)
    pickup_times = dict(state.collected_ticket_times)
    finishes = {
        did: i.resolved_at
        for i in state.instructions
        if i.state is InstructionState.DONE and i.resolved_at is not None
        for did in i.final_drink_ids
    }
    return tuple(
        TicketView.from_ticket(
            ticket, collected, tuple(zones.get(ticket.id, ())), servers, finishes, pickup_times
        )
        for ticket in state.tickets
    )


class EquipmentView(BaseModel):
    units: tuple[Equipment, ...]
    jobs: tuple[EquipmentJob, ...]
    occupied_job_ids: tuple[str, ...]
    uncertain_job_ids: tuple[str, ...]
    free_slots_by_equipment_id: dict[str, int]

    @classmethod
    def from_state(cls, state: BarState) -> "EquipmentView":
        occupied = state.occupied_equipment_jobs
        counts = Counter(job.equipment_id for job in occupied)
        return cls(
            units=state.equipment,
            jobs=state.equipment_jobs,
            occupied_job_ids=tuple(job.id for job in occupied),
            uncertain_job_ids=tuple(sorted(state.uncertain_equipment_job_ids)),
            free_slots_by_equipment_id={e.id: e.capacity - counts[e.id] for e in state.equipment},
        )


class SnapshotView(BaseModel):
    session_id: str
    revision: int
    published_at: datetime
    tickets: tuple[TicketView, ...]
    ready_for_pickup_ticket_ids: tuple[str, ...]
    bartenders: tuple[Bartender, ...]
    instructions: tuple[Instruction, ...]
    batches: tuple[Batch, ...]
    equipment: EquipmentView
    zones: tuple[Zone, ...]
    zone_order: tuple[str, ...]
    servers: dict[str, str]
    recipe_names: dict[str, str]
    reconciled_equipment_starts: tuple[tuple[str, datetime], ...]

    @classmethod
    def from_snapshot(cls, snapshot: Snapshot) -> "SnapshotView":
        state = snapshot.state
        return cls(
            session_id=snapshot.session_id,
            revision=snapshot.revision,
            published_at=snapshot.published_at,
            tickets=tickets_view(snapshot),
            ready_for_pickup_ticket_ids=tuple(
                t.id for t in state.active_tickets if t.state is TicketState.READY
            ),
            bartenders=state.bartenders,
            instructions=state.instructions,
            batches=state.batches,
            equipment=EquipmentView.from_state(state),
            zones=state.zones,
            zone_order=tuple(zone.id for zone in state.zones),
            servers=dict(snapshot.servers),
            recipe_names=dict(snapshot.recipe_names),
            reconciled_equipment_starts=state.reconciled_equipment_starts,
        )


class CurrentInstruction(BaseModel):
    session_id: str
    revision: int
    instruction: Instruction | None
    drinks: tuple[Drink, ...]


class OperationalMetrics(BaseModel):
    session_id: str
    revision: int
    tickets_received: int
    tickets_ready: int
    tickets_ready_for_pickup: int
    tickets_collected: int
    drinks_ready: int
    instructions_done: int
    instructions_skipped: int
    total_ready_wait_seconds: float
    ready_wait_seconds: WaitStatistics | None
    reserved_zones: int
    reserved_drink_positions: int
    occupied_equipment_slots: int
    started_at: datetime
    measured_at: datetime
    ready_to_pickup_seconds: WaitStatistics | None
    recorded_ready_waits: int
    recorded_pickup_waits: int
    backlog: tuple[BacklogPoint, ...]
    bartender_utilization: Utilization
    equipment_utilization: Utilization
    staging_utilization: Utilization

    @classmethod
    def from_snapshot(
        cls, snapshot: Snapshot, telemetry: SessionTelemetry, at: datetime
    ) -> "OperationalMetrics":
        state = snapshot.state
        ready = [t for t in tickets_view(snapshot) if t.state is TicketState.READY]
        waits = [
            (ticket.ready_at - ticket.arrived_at).total_seconds()
            for ticket in ready
            if ticket.ready_at is not None
        ]
        pickup = [
            (ticket.collected_at - ticket.ready_at).total_seconds()
            for ticket in ready
            if ticket.collected_at is not None and ticket.ready_at is not None
        ]
        bartender, equipment, staging = telemetry.utilization(
            state, (at - snapshot.published_at).total_seconds()
        )
        return cls(
            session_id=snapshot.session_id,
            revision=snapshot.revision,
            tickets_received=len(state.tickets),
            tickets_ready=len(ready),
            tickets_ready_for_pickup=len(ready) - len(state.collected_ticket_ids),
            tickets_collected=len(state.collected_ticket_ids),
            drinks_ready=sum(d.state is DrinkState.READY for t in state.tickets for d in t.drinks),
            instructions_done=sum(i.state is InstructionState.DONE for i in state.instructions),
            instructions_skipped=sum(
                i.state is InstructionState.SKIPPED for i in state.instructions
            ),
            total_ready_wait_seconds=sum(waits),
            ready_wait_seconds=WaitStatistics.from_seconds(waits),
            reserved_zones=sum(z.state is not ZoneState.AVAILABLE for z in state.zones),
            reserved_drink_positions=len(state.staging_destinations),
            occupied_equipment_slots=len(state.occupied_equipment_jobs),
            started_at=telemetry.started_at,
            measured_at=at,
            ready_to_pickup_seconds=WaitStatistics.from_seconds(pickup),
            recorded_ready_waits=len(waits),
            recorded_pickup_waits=len(pickup),
            backlog=tuple(telemetry.backlog),
            bartender_utilization=bartender,
            equipment_utilization=equipment,
            staging_utilization=staging,
        )


class Configuration(BaseModel):
    mode: Literal["unauthenticated_local_demo"] = "unauthenticated_local_demo"
    demo_reset_enabled: bool
    optimizer: HybridConfig
    objective: EvaluationConfig
    duration: DurationConfig
    estimated_pickup_seconds: float
