"""Virtual-clock execution and paired benchmarking."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from enum import IntEnum
from heapq import heappop, heappush
from math import isfinite
from statistics import mean
from time import perf_counter

from barbuddy.catalog import DrinkCatalog
from barbuddy.domain import (
    BarState,
    Bartender,
    DrinkState,
    Equipment,
    EquipmentJob,
    InstructionState,
    InstructionType,
    Ticket,
    TicketState,
    Zone,
)
from barbuddy.estimation import (
    DurationConfig,
    PreparationContext,
    QualityConfig,
    estimate_instruction_duration,
)
from barbuddy.execution import ExecutionController

from .metrics import BenchmarkMetrics, collect_metrics
from .policies import Dispatch, SchedulingContext, SchedulingPolicy
from .workload import DurationVariation


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    bartenders: tuple[Bartender, ...]
    equipment: tuple[Equipment, ...]
    zones: tuple[Zone, ...]
    estimated_pickup_seconds: float = 15
    preparation: DurationVariation = field(default_factory=DurationVariation)
    processing: DurationVariation = field(default_factory=DurationVariation)
    pickup: DurationVariation = field(default_factory=DurationVariation)
    duration_config: DurationConfig = field(
        default_factory=lambda: DurationConfig(retrieval_first_drink_seconds=12)
    )
    quality_config: QualityConfig = field(default_factory=QualityConfig)
    max_dispatches: int = 100_000

    def __post_init__(self) -> None:
        if not isfinite(self.estimated_pickup_seconds) or self.estimated_pickup_seconds < 0:
            raise ValueError("Estimated pickup delay must be finite and nonnegative")
        if self.max_dispatches < 1:
            raise ValueError("Dispatch limit must be positive")
        if any(z.ticket_id is not None for z in self.zones):
            raise ValueError("Simulation starts with empty staging zones")


class _Event(IntEnum):
    DONE = 0
    PROCESSING_FINISHED = 1
    ELIGIBLE = 2
    PICKUP = 3
    ARRIVAL = 4


@dataclass(frozen=True, slots=True)
class SimulationEvent:
    at: datetime
    kind: str
    subject_id: str


@dataclass(frozen=True, slots=True)
class SimulationResult:
    trace: tuple[Ticket, ...]
    final_state: BarState
    stopped_at: datetime
    termination: str
    events: tuple[SimulationEvent, ...]
    infeasible_tickets: tuple[tuple[str, str], ...]
    rejections: tuple[str, ...]
    violations: tuple[str, ...]
    metrics: BenchmarkMetrics
    scheduling_seconds: float = field(compare=False)
    decision_latency_seconds: tuple[float, ...] = field(compare=False)
    stale_plan_rejections: int = 0


def simulate(
    trace: tuple[Ticket, ...],
    config: SimulationConfig,
    catalog: DrinkCatalog,
    policy: SchedulingPolicy,
    *,
    origin: datetime,
    seed: int,
) -> SimulationResult:
    """Drain arrivals, work and pickups, or stop at quiescence or the dispatch limit."""
    if origin.tzinfo is None or origin.utcoffset() is None:
        raise ValueError("Simulation origin must be timezone-aware")
    origin = origin.astimezone(UTC)
    for t in trace:
        if (
            t.arrived_at.tzinfo is None
            or t.arrived_at.utcoffset() is None
            or t.arrived_at.astimezone(UTC) < origin
        ):
            raise ValueError("Arrivals must be timezone-aware and at or after the origin")
    trace = tuple(
        sorted(
            (replace(t, arrived_at=t.arrived_at.astimezone(UTC)) for t in trace),
            key=lambda t: (t.arrived_at, t.id),
        )
    )
    if len({t.id for t in trace}) != len(trace):
        raise ValueError("Arrival trace contains duplicate ticket IDs")
    if len({d.id for t in trace for d in t.drinks}) != sum(len(t.drinks) for t in trace):
        raise ValueError("Arrival trace contains duplicate drink IDs")
    for ticket in trace:
        catalog.validate_drinks(ticket.drinks)
        if ticket.state is not TicketState.NOT_STARTED:
            raise ValueError("Arrival trace must contain new tickets")
    return _Simulation(trace, config, catalog, policy, origin, seed).run()


def benchmark(
    trace: tuple[Ticket, ...],
    config: SimulationConfig,
    catalog: DrinkCatalog,
    policies: Mapping[str, SchedulingPolicy],
    *,
    origin: datetime,
    seed: int,
) -> dict[str, SimulationResult]:
    """Replay the same immutable trace and per-entity random draws for each policy."""
    return {
        name: simulate(trace, config, catalog, policy, origin=origin, seed=seed)
        for name, policy in policies.items()
    }


class _Simulation:
    def __init__(
        self,
        trace: tuple[Ticket, ...],
        config: SimulationConfig,
        catalog: DrinkCatalog,
        policy: SchedulingPolicy,
        origin: datetime,
        seed: int,
    ) -> None:
        self.trace = trace
        self.config = config
        self.catalog = catalog
        self.policy = policy
        self.now = self.origin = origin
        self.seed = seed
        self.controller = ExecutionController(
            BarState(bartenders=config.bartenders, equipment=config.equipment, zones=config.zones),
            catalog=catalog,
        )
        self.queue: list[tuple[datetime, _Event, str]] = []
        self.orders = {ticket.id: ticket for ticket in trace}
        for ticket in trace:
            self._push(ticket.arrived_at, _Event.ARRIVAL, ticket.id)
        self.events: list[SimulationEvent] = []
        self.actual_finish: dict[str, datetime] = {}
        self.processing_milestones: dict[str, tuple[datetime, datetime]] = {}
        self.pickups: dict[str, datetime] = {}
        self.infeasible: dict[str, str] = {}
        self.rejections: list[str] = []
        self.stale_plan_rejections = 0
        self.violations: list[str] = []
        self.equipment_assigned: Counter[str] = Counter()
        self.bartender_seconds: Counter[str] = Counter()
        self.retrieval_wait_seconds = 0.0
        self.wait_until: dict[str, datetime] = {}
        self.equipment_seconds: Counter[str] = Counter()
        self.zone_seconds: Counter[str] = Counter()
        self.staged_position_seconds = 0.0
        self.reserved_position_seconds = 0.0
        self.peak_zones = 0
        self.scheduling_seconds = 0.0
        self.decision_latency: list[float] = []
        self.dispatches = 0

    def _push(self, at: datetime, event: _Event, subject: str) -> None:
        heappush(self.queue, (at, event, subject))

    def _arrive(self, tid: str) -> None:
        ticket = self.orders[tid]
        jobs = []
        if len(ticket.drinks) > sum(z.capacity for z in self.config.zones):
            self.infeasible[tid] = "Ticket exceeds total configured staging positions"
        for drink in ticket.drinks:
            prep = self.catalog.resolve(drink).preparation
            if not prep.required_equipment_kinds:
                continue
            if prep.estimated_unattended_seconds is None:
                self.infeasible.setdefault(tid, f"Missing equipment duration for {drink.id}")
                continue
            if not self.config.duration_config.retrieval_first_drink_seconds:
                self.infeasible.setdefault(tid, f"Missing retrieval duration for {drink.id}")
                continue
            eligible = [e for e in self.config.equipment if e.kind in prep.required_equipment_kinds]
            if not eligible:
                self.infeasible.setdefault(tid, f"No compatible equipment for {drink.id}")
                continue
            equipment = min(
                eligible, key=lambda e: (self.equipment_assigned[e.id] / e.capacity, e.id)
            )
            self.equipment_assigned[equipment.id] += 1
            jobs.append(
                EquipmentJob(
                    f"job/{drink.id}",
                    equipment.id,
                    (drink.id,),
                    timedelta(seconds=prep.estimated_unattended_seconds),
                )
            )
        self.controller.admit(ticket, equipment_jobs=tuple(jobs))

    def _complete(self, iid: str) -> None:
        before = self.controller.state
        instruction = next(i for i in before.instructions if i.id == iid)
        after = self.controller.complete(iid, at=self.now)
        if instruction.kind is InstructionType.START_EQUIPMENT:
            job = next(j for j in after.equipment_jobs if j.id == instruction.equipment_job_id)
            scale = self.config.processing.sample(self.seed, "processing", job.drink_ids[0])
            self.actual_finish[job.id] = self.now + job.estimated_duration * scale
            self._push(self.actual_finish[job.id], _Event.PROCESSING_FINISHED, job.id)
            self._push(job.estimated_finish_at, _Event.ELIGIBLE, job.id)
        elif instruction.kind is InstructionType.RETRIEVE_AND_STAGE:
            finish = self.actual_finish.pop(instruction.equipment_job_id)
            retrieval = self.wait_until.pop(iid, instruction.displayed_at)
            for did in instruction.drink_ids:
                self.processing_milestones[did] = (finish, retrieval)
        ready_before = {t.id for t in before.active_tickets if t.state is TicketState.READY}
        for ticket in after.active_tickets:
            if ticket.state is TicketState.READY and ticket.id not in ready_before:
                delay = self.config.estimated_pickup_seconds * self.config.pickup.sample(
                    self.seed, "pickup", ticket.id
                )
                self._push(self.now + timedelta(seconds=delay), _Event.PICKUP, ticket.id)

    def _advance(self, at: datetime) -> None:
        elapsed = (at - self.now).total_seconds()
        state = self.controller.state
        for b in state.bartenders:
            if b.active_instruction_id is not None:
                self.bartender_seconds[b.id] += elapsed
                wait = self.wait_until.get(b.active_instruction_id)
                if wait is not None:
                    self.retrieval_wait_seconds += max(
                        0.0, (min(wait, at) - self.now).total_seconds()
                    )
        for job in state.occupied_equipment_jobs:
            self.equipment_seconds[job.equipment_id] += elapsed
        occupied = [z for z in state.zones if z.ticket_id is not None]
        self.reserved_position_seconds += elapsed * sum(len(z.drink_ids) for z in occupied)
        self.staged_position_seconds += elapsed * sum(
            d.state is DrinkState.READY for t in state.active_tickets for d in t.drinks
        )
        for z in occupied:
            self.zone_seconds[z.id] += elapsed
        self.peak_zones = max(self.peak_zones, len(occupied))
        self.now = at

    def _issue(self, proposal: Dispatch, state: BarState) -> None:
        instruction = proposal.instruction
        drinks = {d.id: d for t in state.tickets for d in t.drinks}
        members = tuple(drinks[did] for did in instruction.drink_ids)
        prior = max(
            (
                i
                for i in state.instructions
                if i.bartender_id == proposal.bartender_id and i.state is InstructionState.DONE
            ),
            key=lambda i: (i.resolved_at, i.displayed_at, i.id),
            default=None,
        )
        family = None
        context = None
        if prior is not None:
            previous = tuple(drinks[d] for d in prior.drink_ids)
            family = (
                "mixed-preparation"
                if prior.kind is InstructionType.GROUPED_PREPARATION
                else self.catalog.resolve(previous[0]).preparation.family
            )
            if prior.kind in (
                InstructionType.PREPARE_AND_STAGE,
                InstructionType.GROUPED_PREPARATION,
            ):
                context = PreparationContext.from_drinks(previous, self.catalog)
        destinations = dict(proposal.destinations)
        estimate = estimate_instruction_duration(
            instruction,
            members,
            self.catalog,
            config=self.config.duration_config,
            previous_preparation_family=family,
            previous_preparation_context=context,
            zone_by_drink=state.staging_destinations | destinations,
        )
        stage = (
            "preparation"
            if instruction.kind
            in (InstructionType.PREPARE_AND_STAGE, InstructionType.GROUPED_PREPARATION)
            else instruction.kind.value
        )
        scale = mean(
            self.config.preparation.sample(self.seed, stage, did) for did in instruction.drink_ids
        )
        start = self.now
        if instruction.kind is InstructionType.RETRIEVE_AND_STAGE:
            # A bartender who reaches equipment early waits before retrieval work.
            start = max(start, self.actual_finish[instruction.equipment_job_id])
        done = start + timedelta(seconds=estimate.human_seconds * scale)
        done = max(done, self.now + timedelta(microseconds=1))
        planned_from = proposal.planned_from or state
        self.controller.issue(
            instruction,
            proposal.bartender_id,
            at=self.now,
            batch=proposal.batch,
            staging_destinations=destinations or None,
            reserve_on_equipment_start=True,
            planned_from=planned_from,
            expected_predecessors={
                i.id: i
                for i in (
                    planned_from.instructions
                    if proposal.expected_predecessors is None
                    else proposal.expected_predecessors
                )
                if i.id in instruction.predecessor_instruction_ids
            },
        )
        if start > self.now:
            self.wait_until[instruction.id] = start
        self._push(done, _Event.DONE, instruction.id)
        self.events.append(SimulationEvent(self.now, "ISSUE", instruction.id))
        self.dispatches += 1

    def _dispatch(self) -> None:
        started = perf_counter()
        while self.dispatches < self.config.max_dispatches:
            state = self.controller.state
            if not any(b.available for b in state.bartenders) or not any(
                t.state is not TicketState.READY for t in state.active_tickets
            ):
                return
            context = SchedulingContext(
                state,
                self.now,
                self.catalog,
                self.config.duration_config,
                self.config.estimated_pickup_seconds,
                frozenset(self.infeasible),
                self.config.quality_config,
            )
            before = perf_counter()
            proposal = self.policy.choose(context)
            self.scheduling_seconds += perf_counter() - before
            if proposal is None:
                return
            for attempt in range(2):
                try:
                    self._issue(proposal, state)
                    break
                except (ValueError, KeyError, TypeError, OverflowError) as error:
                    self.rejections.append(
                        f"{self.now.isoformat()} {proposal.instruction.id}: {error}"
                    )
                    state = self.controller.state
                    if proposal.planned_from is not None and proposal.planned_from is not state:
                        self.stale_plan_rejections += 1
                    on_rejection = getattr(self.policy, "on_rejection", None)
                    if on_rejection is None:
                        return
                    before = perf_counter()
                    proposal = on_rejection(
                        replace(context, state=state), proposal, retry=attempt == 0
                    )
                    self.scheduling_seconds += perf_counter() - before
                    if proposal is None:
                        return
            else:
                return
            self.decision_latency.append(perf_counter() - started)

    def run(self) -> SimulationResult:
        termination = "drained"
        while self.queue:
            self._advance(self.queue[0][0])
            observable = False
            while self.queue and self.queue[0][0] == self.now:
                _, event, subject = heappop(self.queue)
                if event is _Event.PROCESSING_FINISHED:
                    self.events.append(SimulationEvent(self.now, event.name, subject))
                    continue
                observable = True
                try:
                    if event is _Event.ARRIVAL:
                        self._arrive(subject)
                    elif event is _Event.DONE:
                        self._complete(subject)
                    elif event is _Event.ELIGIBLE:
                        self.controller.mark_job_estimated_done(subject, at=self.now)
                    else:
                        self.controller.collect(subject)
                        self.pickups[subject] = self.now
                except (ValueError, KeyError) as error:
                    self.violations.append(
                        f"{self.now.isoformat()} {event.name} {subject}: {error}"
                    )
                    break
                self.events.append(SimulationEvent(self.now, event.name, subject))
            if self.violations:
                termination = "operational_error"
                break
            if observable:
                self._dispatch()
            if self.dispatches >= self.config.max_dispatches:
                termination = "dispatch_limit"
                break
        state = self.controller.state
        if termination == "drained" and state.active_tickets:
            termination = (
                "infeasible"
                if all(t.id in self.infeasible for t in state.active_tickets)
                else "deadlock"
            )
        return SimulationResult(
            self.trace,
            state,
            self.now,
            termination,
            tuple(self.events),
            tuple(self.infeasible.items()),
            tuple(self.rejections),
            tuple(self.violations),
            collect_metrics(
                self.trace,
                state,
                self.catalog,
                self.config.quality_config,
                self.origin,
                self.now,
                self.pickups,
                self.processing_milestones,
                self.bartender_seconds,
                self.retrieval_wait_seconds,
                self.equipment_seconds,
                self.zone_seconds,
                self.reserved_position_seconds,
                self.staged_position_seconds,
                self.peak_zones,
            ),
            self.scheduling_seconds,
            tuple(self.decision_latency),
            self.stale_plan_rejections,
        )
