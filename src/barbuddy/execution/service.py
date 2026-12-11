"""Single-event-loop coordination of authoritative commands and live dispatch."""

import asyncio
import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from math import isfinite
from time import perf_counter
from uuid import uuid4

from barbuddy.catalog import DrinkCatalog
from barbuddy.domain import (
    BarState,
    Drink,
    EquipmentJob,
    EquipmentJobState,
    Instruction,
    InstructionState,
    Ticket,
    TicketState,
)
from barbuddy.domain.zones import check_ticket_capacity
from barbuddy.estimation import DurationConfig
from barbuddy.optimization.hybrid import HybridDiagnostics
from barbuddy.optimization.milp import MilpDiagnostics
from barbuddy.simulation.policies import (
    Dispatch,
    HybridPolicy,
    ImmediateCheck,
    LiveFifo,
    SchedulingContext,
)

from .controller import ExecutionController
from .planning_telemetry import (
    Commitment,
    DispatchAction,
    DispatchDiagnostics,
    DispatchReason,
    FallbackTrigger,
    FifoFallback,
    ObjectiveWeights,
    PlanComparison,
    PlanningDecision,
    PlanningOutcome,
    compare_dispatches,
)
from .telemetry import SessionTelemetry

logger = logging.getLogger(__name__)


class CommandError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True, slots=True)
class Snapshot:
    session_id: str
    revision: int
    published_at: datetime
    state: BarState
    servers: tuple[tuple[str, str], ...] = ()
    recipe_names: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class OptimizerReport(PlanningDecision):
    planning: HybridDiagnostics | None
    milp: MilpDiagnostics | None
    predicted_score: float | None
    predicted_time_cost: float | None
    predicted_quality_cost: float | None


def _finite(value: float) -> float | None:
    return value if isfinite(value) else None


def _describe(proposal: Dispatch | None) -> DispatchAction | None:
    if proposal is None or not isinstance(proposal.instruction, Instruction):
        return None
    return DispatchAction.describe(proposal.instruction, proposal.bartender_id, proposal)


class ApplicationService:
    """Run on one ASGI loop. Only the planning policy runs in a worker thread."""

    def __init__(
        self,
        initial: BarState,
        catalog: DrinkCatalog,
        *,
        policy: HybridPolicy | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        demo_reset: bool = False,
        estimated_pickup_seconds: float = 30.0,
        servers: tuple[tuple[str, str], ...] = (),
    ) -> None:
        self.initial = initial
        self.catalog = catalog
        self.policy = policy or HybridPolicy()
        if self.policy.config.budget.max_seconds is None:
            raise ValueError("Live dispatch requires an elapsed planning budget")
        self.duration_config = DurationConfig(retrieval_first_drink_seconds=12)
        self.estimated_pickup_seconds = estimated_pickup_seconds
        self.demo_reset = demo_reset
        self.controller = ExecutionController(initial, catalog=catalog)
        self._clock = clock
        self._last_now = self._clock()
        self._snapshot = Snapshot(
            uuid4().hex,
            0,
            self._last_now,
            initial,
            servers,
            tuple((definition.id, definition.name) for definition in catalog.definitions),
        )
        self.telemetry = SessionTelemetry(self._last_now, initial)
        self._changed = asyncio.Event()
        self._dispatch_task: asyncio.Task[None] | None = None
        self._timer: asyncio.TimerHandle | None = None
        self._closed = False
        self._receipts: dict[str, str] = {}
        self._intake_servers = {t.id: t.server_id for t in initial.tickets}
        self._last_reset: tuple[str, str, str] | None = None
        self.optimizer_report: OptimizerReport | None = None
        self.last_issued_report: OptimizerReport | None = None
        self.dispatch_counts: Counter[str] = Counter()
        self._planning_sequence = 0

    @property
    def snapshot(self) -> Snapshot:
        return self._snapshot

    def now(self) -> datetime:
        self._last_now = max(self._last_now, self._clock())
        return self._last_now

    async def after_revision(self, revision: int) -> Snapshot:
        while self.snapshot.revision <= revision:
            # Publication replaces the event and signals the old one in one loop turn.
            await self._changed.wait()
        return self.snapshot

    def _publish(self, *, session_id: str | None = None) -> None:
        previous = self.snapshot
        at, state = self.now(), self.controller.state
        if session_id is not None:
            self.telemetry = SessionTelemetry(at, state)
        else:
            self.telemetry.totals = self.telemetry.utilization(
                previous.state, (at - previous.published_at).total_seconds()
            )
            self.telemetry.record(at, state)
        self._snapshot = replace(
            previous,
            session_id=session_id or previous.session_id,
            revision=previous.revision + 1,
            published_at=at,
            state=state,
        )
        previous, self._changed = self._changed, asyncio.Event()
        previous.set()

    async def execute(
        self, session_id: str, key: str, fingerprint: str, change: Callable[[], object]
    ) -> Snapshot:
        """Commit and record the receipt before yielding to planning or another command."""
        # Session identity and idempotency keys guard duplicate and stale commands.
        if session_id != self.snapshot.session_id:
            if (session_id, key, fingerprint) == self._last_reset:
                return self.snapshot
            raise CommandError(409, "stale_session", "Refresh the operational session")
        previous = self._receipts.get(key)
        if previous is not None and previous != fingerprint:
            raise CommandError(409, "idempotency_conflict", "Key was used for a different command")
        if previous is None:
            before = self.controller.state
            try:
                change()
            except KeyError as error:
                raise CommandError(404, "not_found", str(error.args[0])) from error
            except ValueError as error:
                raise CommandError(409, "transition_conflict", str(error)) from error
            if self.snapshot.session_id != session_id:
                self._last_reset = (session_id, key, fingerprint)
            else:
                self._receipts[key] = fingerprint
                if before is not self.controller.state:
                    self._publish()
            self.kick()
        if self._dispatch_task is not None:
            await asyncio.shield(self._dispatch_task)
        return self.snapshot

    def admit(
        self,
        ticket_id: str,
        server_id: str | None,
        orders: tuple[tuple[str, tuple[str, ...]], ...],
        *,
        display_number: str | None = None,
        pos_reference: str | None = None,
    ) -> None:
        state = self.controller.state
        drinks = tuple(
            Drink(f"{ticket_id}:{n}", ticket_id, definition_id, modifiers)
            for n, (definition_id, modifiers) in enumerate(orders, 1)
        )
        existing = next((ticket for ticket in state.tickets if ticket.id == ticket_id), None)
        if existing is not None:
            if tuple((d.definition_id, d.modifiers) for d in existing.drinks) != orders:
                raise CommandError(409, "ticket_conflict", "Ticket ID already has different drinks")
            # Initial responsibility is part of the source order, even after a handoff.
            if self._intake_servers[ticket_id] != server_id:
                raise CommandError(
                    409, "ticket_conflict", "Ticket ID has a different source server"
                )
            if (existing.display_number, existing.pos_reference) != (display_number, pos_reference):
                raise CommandError(409, "ticket_conflict", "Ticket ID has different order metadata")
            return
        jobs = []
        assigned = Counter(job.equipment_id for job in state.equipment_jobs)
        try:
            check_ticket_capacity(ticket_id, len(drinks), state.zones)
            for drink in drinks:
                prep = self.catalog.resolve(drink).preparation
                if not prep.required_equipment_kinds:
                    continue
                equipment = min(
                    (e for e in state.equipment if e.kind in prep.required_equipment_kinds),
                    key=lambda e: (assigned[e.id] / e.capacity, e.id),
                    default=None,
                )
                if (
                    equipment is None
                    or prep.estimated_unattended_seconds is None
                    or not self.duration_config.retrieval_first_drink_seconds
                ):
                    raise ValueError(f"No configured processing and retrieval for {drink.id}")
                assigned[equipment.id] += 1
                jobs.append(
                    EquipmentJob(
                        f"job/{drink.id}",
                        equipment.id,
                        (drink.id,),
                        timedelta(seconds=prep.estimated_unattended_seconds),
                    )
                )
        except (KeyError, ValueError) as error:
            raise CommandError(422, "invalid_order", str(error.args[0])) from error
        self.controller.admit(
            Ticket(
                ticket_id,
                self.now(),
                drinks,
                server_id,
                display_number=display_number,
                pos_reference=pos_reference,
            ),
            equipment_jobs=tuple(jobs),
        )
        self._intake_servers[ticket_id] = server_id

    def acknowledge(self, bartender_id: str, instruction_id: str, *, done: bool) -> None:
        state = self.controller.state
        instruction = next((i for i in state.instructions if i.id == instruction_id), None)
        if instruction is None or instruction.bartender_id != bartender_id:
            raise CommandError(
                409, "stale_instruction", "Instruction does not match this bartender"
            )
        target = InstructionState.DONE if done else InstructionState.SKIPPED
        if instruction.state is target:
            return
        if instruction.state is not InstructionState.STARTED:
            raise CommandError(
                409, "stale_instruction", "Instruction was already resolved differently"
            )
        resolve = self.controller.complete if done else self.controller.skip
        resolve(instruction_id, at=self.now())

    def collect(self, ticket_id: str) -> None:
        if ticket_id not in self.controller.state.collected_ticket_ids:
            self.controller.collect(ticket_id, at=self.now())

    def reset(self) -> None:
        state = self.controller.state
        if not self.demo_reset:
            raise CommandError(403, "reset_disabled", "Demo reset is disabled")
        if (
            state.occupied_equipment_jobs
            or state.staging_destinations
            or any(b.active_instruction_id for b in state.bartenders)
        ):
            raise CommandError(
                409, "bar_in_use", "Resolve active work and clear physical reservations first"
            )
        self.controller = ExecutionController(self.initial, catalog=self.catalog)
        self._receipts.clear()
        self._intake_servers = {t.id: t.server_id for t in self.initial.tickets}
        self.dispatch_counts.clear()
        self.optimizer_report = None
        self.last_issued_report = None
        self._planning_sequence = 0
        self._publish(session_id=uuid4().hex)

    def kick(self) -> None:
        if not self._closed and (self._dispatch_task is None or self._dispatch_task.done()):
            self._dispatch_task = asyncio.create_task(self._dispatch())

    async def close(self) -> None:
        self._closed = True
        if self._timer is not None:
            self._timer.cancel()
        if self._dispatch_task is not None:
            await self._dispatch_task

    def _schedule_wakeup(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._closed:
            return
        now = self.now()
        finishes = [
            job.estimated_finish_at
            for job in self.controller.state.occupied_equipment_jobs
            if job.state is EquipmentJobState.STARTED
        ]
        if finishes:
            self._timer = asyncio.get_running_loop().call_later(
                max(0, (min(finishes) - now).total_seconds()), self.kick
            )

    def _advance_estimates(self) -> None:
        now = self.now()
        for job in self.controller.state.occupied_equipment_jobs:
            if job.state is EquipmentJobState.STARTED and job.estimated_finish_at <= now:
                self.controller.mark_job_estimated_done(job.id, at=now)
                self._publish()

    @staticmethod
    def _issue(
        controller: ExecutionController,
        proposal: Dispatch,
        context: SchedulingContext,
        at: datetime,
    ) -> None:
        planned_from = proposal.planned_from or context.state
        predecessors = (
            planned_from.instructions
            if proposal.expected_predecessors is None
            else proposal.expected_predecessors
        )
        controller.issue(
            proposal.instruction,
            proposal.bartender_id,
            at=at,
            batch=proposal.batch,
            staging_destinations=dict(proposal.destinations) or None,
            reserve_on_equipment_start=True,
            planned_from=planned_from,
            expected_predecessors={
                i.id: i
                for i in predecessors
                if i.id in proposal.instruction.predecessor_instruction_ids
            },
        )

    async def _dispatch(self) -> None:
        try:
            while not self._closed:
                self._advance_estimates()
                state = self.controller.state
                if not any(b.available for b in state.bartenders) or not any(
                    t.state is not TicketState.READY for t in state.active_tickets
                ):
                    return
                if not await self._dispatch_one(state):
                    return
        finally:
            self._schedule_wakeup()

    async def _dispatch_one(self, state: BarState) -> bool:
        base = self.snapshot
        self._planning_sequence += 1
        sequence = self._planning_sequence
        objective = self.policy.objective
        context = SchedulingContext(
            state,
            self.now(),
            self.catalog,
            self.duration_config,
            self.estimated_pickup_seconds,
            frozenset(),
        )
        started = perf_counter()
        error = None
        planning = milp = evaluation = baseline = None
        heuristic_improvements = 0
        fallback_used = False
        planning_failed = False
        planning_error = None
        immediate = ImmediateCheck()
        baseline_proposal = None
        previous_result = self.policy.last_result
        try:
            proposal = await asyncio.to_thread(self.policy.choose, context)
            planning = self.policy.last_diagnostics
            result = self.policy.last_result
            fallback_used = bool(planning and planning.fallback_used)
            immediate = self.policy.last_immediate
            baseline_proposal = self.policy.last_fifo
        except Exception as failure:
            logger.exception("Hybrid dispatch planning failed")
            error = f"{type(failure).__name__}: {failure}"
            planning_error = error
            proposal = None
            planning_failed = True
            result = self.policy.last_result
            if result is previous_result:
                result = None
            if result is not None:
                # HybridPolicy stores the current optimization result before checking
                # immediate eligibility. Keep that selection if the check fails.
                planning = result.diagnostics
                immediate = self.policy.last_immediate

        milp = result.milp.diagnostics if result and result.milp else None
        evaluation = result.incumbent.evaluation if result and result.incumbent else None
        baseline = result.initial.evaluation if result and result.initial else None
        heuristic_improvements = result.heuristic.improvements if result and result.heuristic else 0

        outcome: PlanningOutcome = "idle"
        selected_proposal = proposal if not fallback_used else None
        selected_commitment = None
        issued_action = None
        fallbacks: list[FifoFallback] = []
        if fallback_used:
            trigger: FallbackTrigger = (
                "selected_action_ineligible"
                if evaluation is not None
                else "no_feasible_continuation"
            )
            fallbacks.append(FifoFallback(trigger, proposed=_describe(proposal)))
        committed_source = None
        rejections = 0
        checked_revision = base.revision
        for attempt in range(2):
            self._advance_estimates()
            if self.snapshot.session_id != base.session_id or self._closed:
                return True
            checked_revision = self.snapshot.revision
            if checked_revision != base.revision:
                outcome = "superseded"
                break
            if proposal is not None:
                rejection = None
                try:
                    self._issue(self.controller, proposal, context, self.now())
                except (ValueError, KeyError, TypeError, OverflowError) as failure:
                    error = str(failure)
                    rejection = error
                    outcome = "rejected"
                    rejections += 1
                    self.dispatch_counts["commitment_rejections"] += 1
                else:
                    self._publish()
                    outcome = "issued"
                    committed_source = (
                        "live_fifo" if attempt else planning.dispatch_source if planning else None
                    )
                    current = self.controller.state
                    issued_action = DispatchAction.describe(
                        current.instructions[-1], proposal.bartender_id
                    )
                    if proposal.destinations:
                        reserved = current.staging_destinations
                        issued_action = replace(
                            issued_action,
                            staging_destinations=issued_action.staging_destinations
                            | {
                                did: reserved[did]
                                for did, _ in proposal.destinations
                                if did in reserved
                            },
                        )
                commitment = Commitment(checked_revision, rejection)
                if fallbacks:
                    fallbacks[-1] = replace(
                        fallbacks[-1], commitment=commitment, committed=issued_action
                    )
                else:
                    selected_commitment = commitment
                if outcome == "issued":
                    break
            elif error is None:
                break
            if attempt == 0:
                fallback_used = True
                trigger = "planning_exception" if planning_failed else "commitment_rejected"
                retry_error = None
                try:
                    proposal = await asyncio.to_thread(
                        LiveFifo().choose, replace(context, now=self.now())
                    )
                except Exception as failure:
                    logger.exception("FIFO fallback planning failed")
                    retry_error = f"{type(failure).__name__}: {failure}"
                    error = f"{error}; FIFO {retry_error}"
                    proposal = None
                fallbacks.append(
                    FifoFallback(
                        trigger,
                        proposed=_describe(proposal),
                        planning_error=retry_error,
                        equivalence=compare_dispatches(selected_proposal, proposal),
                    )
                )

        self.dispatch_counts[outcome] += 1
        if error is not None:
            self.dispatch_counts["passes_with_errors"] += 1
        scored = evaluation or baseline
        reason: DispatchReason
        if outcome == "superseded":
            reason = "superseded"
        elif fallbacks:
            reason = fallbacks[0].trigger
        elif outcome == "issued":
            reason = "selected_continuation_committed"
        else:
            reason = "no_work_available"
        selected_action = (
            _describe(selected_proposal)
            if selected_proposal
            else DispatchAction.describe(immediate.instruction, immediate.bartender_id)
            if immediate.instruction is not None and immediate.bartender_id is not None
            else None
        )
        if selected_action is not None and immediate.destinations is not None:
            selected_action = replace(
                selected_action, staging_destinations=dict(immediate.destinations)
            )
        self.optimizer_report = OptimizerReport(
            planning_pass_id=f"{base.session_id}:{sequence}",
            sequence=sequence,
            session_id=base.session_id,
            planned_from_revision=base.revision,
            planned_at=context.now,
            outcome=outcome,
            planning_failed=planning_failed,
            scored_ticket_count=len(scored.tickets) if scored else None,
            comparison=(
                PlanComparison.from_evaluations(baseline, evaluation)
                if outcome != "superseded" and not planning_failed
                else None
            ),
            objective_weights=ObjectiveWeights(objective.time_weight, objective.quality_weight),
            selected_source=planning.selected_source if evaluation and planning else None,
            committed_source=committed_source,
            heuristic_improvements=heuristic_improvements,
            milp_improved_incumbent=planning.selected_source == "milp" if planning else None,
            solver_termination=milp.termination if milp else None,
            elapsed_seconds=perf_counter() - started,
            fallback_used=fallback_used,
            commitment_rejections=rejections,
            error=error,
            planning=planning,
            milp=milp,
            predicted_score=_finite(evaluation.score) if evaluation else None,
            predicted_time_cost=_finite(evaluation.time_cost) if evaluation else None,
            predicted_quality_cost=_finite(evaluation.quality_cost) if evaluation else None,
            dispatch=DispatchDiagnostics(
                reason=reason,
                checked_revision=checked_revision,
                selected_objective=_finite(evaluation.score) if evaluation else None,
                fifo_objective=_finite(baseline.score) if baseline else None,
                selected_wait_cost=_finite(evaluation.time_cost) if evaluation else None,
                fifo_wait_cost=_finite(baseline.time_cost) if baseline else None,
                selected_action=selected_action,
                predicted_start_seconds=immediate.start_seconds,
                immediate_status=immediate.status,
                selected_commitment=selected_commitment,
                baseline_equivalence=compare_dispatches(selected_proposal, baseline_proposal),
                fifo_fallbacks=tuple(fallbacks),
                issued_action=issued_action,
                planning_error=planning_error,
            ),
        )
        self.telemetry.planning.record(self.optimizer_report)
        if outcome == "issued":
            self.last_issued_report = self.optimizer_report
        return outcome in ("issued", "superseded")
