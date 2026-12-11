"""In-memory planning decisions and session aggregates."""

from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime
from math import isclose, isfinite
from typing import Literal

from barbuddy.domain import Batch, Instruction, InstructionType
from barbuddy.evaluation import ScheduleEvaluation
from barbuddy.simulation.policies import Dispatch, ImmediateStatus

PlanningOutcome = Literal["issued", "idle", "rejected", "superseded"]
FallbackTrigger = Literal[
    "selected_action_ineligible",
    "no_feasible_continuation",
    "planning_exception",
    "commitment_rejected",
]
Equivalence = Literal["equivalent", "different", "unknown"]
DispatchReason = (
    FallbackTrigger | Literal["selected_continuation_committed", "superseded", "no_work_available"]
)
OPTIMIZED_SOURCES = ("heuristic", "milp")


@dataclass(frozen=True, slots=True)
class DispatchAction:
    instruction_id: str
    kind: InstructionType
    bartender_id: str
    drink_ids: tuple[str, ...]
    final_drink_ids: tuple[str, ...]
    predecessor_ids: tuple[str, ...]
    equipment_job_id: str | None
    batch_id: str | None
    staging_destinations: dict[str, str]

    @classmethod
    def describe(
        cls, instruction: Instruction, bartender_id: str, proposal: Dispatch | None = None
    ) -> "DispatchAction":
        return cls(
            instruction.id,
            instruction.kind,
            bartender_id,
            instruction.drink_ids,
            instruction.final_drink_ids,
            instruction.predecessor_instruction_ids,
            instruction.equipment_job_id,
            instruction.batch_id,
            dict(proposal.destinations if proposal else instruction.staging_destinations),
        )


def compare_dispatches(selected: Dispatch | None, fifo: Dispatch | None) -> Equivalence:
    """Compare commitments against the same snapshot, ignoring generated labels and IDs."""
    if selected is None or fifo is None:
        return "unknown"
    left, right = selected.instruction, fifo.instruction
    if not isinstance(left, Instruction) or not isinstance(right, Instruction):
        return "unknown"
    if (
        selected.bartender_id != fifo.bartender_id
        or left.kind != right.kind
        or left.drink_ids != right.drink_ids
        or frozenset(left.final_drink_ids) != frozenset(right.final_drink_ids)
        or frozenset(left.predecessor_instruction_ids)
        != frozenset(right.predecessor_instruction_ids)
        or left.equipment_job_id != right.equipment_job_id
        or (left.batch_id is None) != (right.batch_id is None)
        or dict(selected.destinations) != dict(fifo.destinations)
    ):
        return "different"
    # The controller fills final destinations from the reservations. An embedded
    # destination is an assertion about the reservation, not another placement.
    for instruction, proposal in ((left, selected), (right, fifo)):
        if (
            not dict(instruction.staging_destinations).items()
            <= dict(proposal.destinations).items()
        ):
            return "unknown"
    if (
        set(left.drink_ids) != set(left.final_drink_ids)
        and left.kind
        in (
            InstructionType.PREPARE_AND_STAGE,
            InstructionType.GROUPED_PREPARATION,
        )
        and left.description != right.description
    ):
        return "different"
    if left.batch_id is not None:
        if not isinstance(selected.batch, Batch) or not isinstance(fifo.batch, Batch):
            return "unknown"
        if selected.batch.drink_ids != fifo.batch.drink_ids:
            return "different"
    return "equivalent"


@dataclass(frozen=True, slots=True)
class Commitment:
    revision: int
    rejection_reason: str | None


@dataclass(frozen=True, slots=True)
class FifoFallback:
    trigger: FallbackTrigger
    proposed: DispatchAction | None = None
    commitment: Commitment | None = None
    committed: DispatchAction | None = None
    planning_error: str | None = None
    equivalence: Equivalence = "unknown"


@dataclass(frozen=True, slots=True)
class DispatchDiagnostics:
    reason: DispatchReason
    checked_revision: int
    selected_objective: float | None
    fifo_objective: float | None
    selected_wait_cost: float | None
    fifo_wait_cost: float | None
    selected_action: DispatchAction | None
    predicted_start_seconds: float | None
    immediate_status: ImmediateStatus | None
    selected_commitment: Commitment | None
    baseline_equivalence: Equivalence
    fifo_fallbacks: tuple[FifoFallback, ...]
    issued_action: DispatchAction | None
    planning_error: str | None


@dataclass(frozen=True, slots=True)
class DispatchSummary:
    optimized_selections: dict[str, int]
    optimized_commitment_attempts: int
    optimized_commitments: int
    committed_instructions: dict[str, int]
    optimized_passes_with_fallback: int
    optimized_fallback_percent: float | None
    fallback_invocations_after_optimized_selection: int
    successful_fallbacks: int
    unsuccessful_fallbacks: int
    superseded_fallbacks: int
    fallback_triggers: dict[str, int]
    controller_rejections: dict[str, int]
    fifo_equivalence: dict[str, int]
    optimized_selections_without_immediate_work: int
    superseded_passes: int


@dataclass(frozen=True, slots=True)
class PlanComparison:
    ticket_count: int
    fifo_wait_cost: float
    selected_wait_cost: float
    fifo_prep_seconds: float | None
    selected_prep_seconds: float | None
    wait_cost_difference: float
    wait_cost_improvement_percent: float | None

    @classmethod
    def from_evaluations(
        cls, fifo: ScheduleEvaluation | None, selected: ScheduleEvaluation | None
    ) -> "PlanComparison | None":
        """Compare the paired full continuations evaluated by a single policy call."""
        if (
            fifo is None
            or selected is None
            or not fifo.tickets
            or {t.ticket_id for t in fifo.tickets} != {t.ticket_id for t in selected.tickets}
            or not all(isfinite(v) and v >= 0 for v in (fifo.time_cost, selected.time_cost))
        ):
            return None
        difference = fifo.time_cost - selected.time_cost
        percent = (difference / fifo.time_cost) * 100 if fifo.time_cost > 0 else None
        fifo_prep, selected_prep = (
            sum(i.human_seconds for i in plan.instructions) for plan in (fifo, selected)
        )
        return cls(
            len(fifo.tickets),
            fifo.time_cost,
            selected.time_cost,
            fifo_prep if isfinite(fifo_prep) and fifo_prep >= 0 else None,
            selected_prep if isfinite(selected_prep) and selected_prep >= 0 else None,
            difference,
            percent if percent is not None and isfinite(percent) else None,
        )


@dataclass(frozen=True, slots=True)
class ObjectiveWeights:
    time_weight: float
    quality_weight: float


@dataclass(frozen=True, slots=True)
class PlanningDecision:
    planning_pass_id: str
    sequence: int
    session_id: str
    planned_from_revision: int
    planned_at: datetime
    outcome: PlanningOutcome
    planning_failed: bool
    scored_ticket_count: int | None
    comparison: PlanComparison | None
    objective_weights: ObjectiveWeights
    selected_source: str | None
    committed_source: str | None
    heuristic_improvements: int
    milp_improved_incumbent: bool | None
    solver_termination: str | None
    elapsed_seconds: float
    fallback_used: bool
    commitment_rejections: int
    error: str | None
    dispatch: DispatchDiagnostics | None = field(default=None, kw_only=True)


@dataclass(frozen=True, slots=True)
class PlanningLatency:
    count: int
    min_seconds: float
    mean_seconds: float
    max_seconds: float


@dataclass(frozen=True, slots=True)
class PlanningSummary:
    completed_passes: int
    comparable_passes: int
    improved_passes: int
    improved_pass_percent: float | None
    percentage_passes: int
    peak_improvement_percent: float | None
    mean_improvement_percent: float | None
    selected_continuations: dict[str, int]
    committed_instructions: dict[str, int]
    latency: PlanningLatency | None
    heuristic_improvements: int
    milp_improvements: int
    fallback_passes: int
    commitment_rejections: int
    rejected_passes: int
    failed_planning_passes: int
    dispatch: DispatchSummary


class PlanningTelemetry:
    """Keep recent decisions and count whole-session activity independently."""

    def __init__(self, history_limit: int = 512) -> None:
        self.history: deque[PlanningDecision] = deque(maxlen=history_limit)
        self._last_sequence = 0
        self._completed = self._comparable = self._improved = self._percentages = 0
        self._mean_percent: float | None = None
        self._peak_percent: float | None = None
        self._selected: Counter[str] = Counter(dict.fromkeys(("fifo", "heuristic", "milp"), 0))
        self._committed = self._selected.copy()
        self._latency_total = self._latency_max = 0.0
        self._latency_min = float("inf")
        self._heuristic = self._milp = self._fallback = self._rejections = 0
        self._rejected = self._failed = 0
        self._optimized: Counter[str] = Counter(dict.fromkeys(OPTIMIZED_SOURCES, 0))
        self._dispatch_committed: Counter[str] = Counter()
        self._dispatch_rejections: Counter[str] = Counter()
        self._fallback_triggers: Counter[str] = Counter()
        self._equivalence: Counter[str] = Counter()
        self._attempts = self._optimized_commits = self._no_immediate = 0
        self._optimized_fallback_passes = self._optimized_fallbacks = 0
        self._fallback_successes = self._fallback_failures = self._fallback_superseded = 0
        self._superseded = 0

    def record(self, decision: PlanningDecision) -> None:
        """Consume each decision once, in service order, after its commit attempt."""
        if decision.sequence <= self._last_sequence:
            return
        self._last_sequence = decision.sequence
        self.history.append(decision)
        self._record_dispatch(decision)
        if decision.outcome == "superseded":
            return
        self._fallback += decision.fallback_used
        self._rejections += decision.commitment_rejections
        self._rejected += decision.outcome == "rejected"
        self._failed += decision.planning_failed
        if decision.outcome == "issued":
            source = decision.committed_source
            if source in ("initial", "live_fifo"):
                source = "fifo"
            self._committed[
                source if source is not None and source in self._committed else "unknown"
            ] += 1

        if decision.planning_failed or decision.outcome == "rejected":
            return
        self._completed += 1
        seconds = decision.elapsed_seconds
        self._latency_total += seconds
        self._latency_min = min(self._latency_min, seconds)
        self._latency_max = max(self._latency_max, seconds)
        source = "fifo" if decision.selected_source == "initial" else decision.selected_source
        if source is not None and source in self._selected:
            self._selected[source] += 1
        self._heuristic += decision.heuristic_improvements
        self._milp += decision.milp_improved_incumbent is True

        comparison = decision.comparison
        if comparison is None:
            return
        self._comparable += 1
        self._improved += comparison.wait_cost_difference > 0 and not isclose(
            comparison.fifo_wait_cost, comparison.selected_wait_cost, rel_tol=1e-12, abs_tol=1e-9
        )
        percent = comparison.wait_cost_improvement_percent
        if percent is not None:
            self._percentages += 1
            if self._mean_percent is None or self._peak_percent is None:
                self._mean_percent = self._peak_percent = percent
            else:
                n = self._percentages
                self._mean_percent = self._mean_percent * ((n - 1) / n) + percent / n
                self._peak_percent = max(self._peak_percent, percent)

    def _record_dispatch(self, decision: PlanningDecision) -> None:
        dispatch = decision.dispatch
        source = decision.selected_source
        self._superseded += decision.outcome == "superseded"
        if decision.outcome == "issued":
            self._dispatch_committed[decision.committed_source or "unknown"] += 1
        if dispatch is None:
            return
        attempt = dispatch.selected_commitment
        if source in OPTIMIZED_SOURCES:
            self._optimized[source] += 1
            self._attempts += attempt is not None
            self._optimized_commits += attempt is not None and attempt.rejection_reason is None
            self._no_immediate += any(
                fallback.trigger == "selected_action_ineligible"
                for fallback in dispatch.fifo_fallbacks
            )
            self._optimized_fallback_passes += bool(dispatch.fifo_fallbacks)
            self._optimized_fallbacks += len(dispatch.fifo_fallbacks)
        if attempt is not None and attempt.rejection_reason is not None:
            self._dispatch_rejections[attempt.rejection_reason] += 1
        for fallback in dispatch.fifo_fallbacks:
            self._fallback_triggers[fallback.trigger] += 1
            if fallback.committed is not None:
                self._fallback_successes += 1
                if source in OPTIMIZED_SOURCES:
                    self._equivalence[fallback.equivalence] += 1
            elif decision.outcome == "superseded" and fallback.commitment is None:
                self._fallback_superseded += 1
            else:
                self._fallback_failures += 1
            if fallback.commitment is not None and fallback.commitment.rejection_reason is not None:
                self._dispatch_rejections[fallback.commitment.rejection_reason] += 1

    def _dispatch_summary(self) -> DispatchSummary:
        selections = self._optimized.total()
        return DispatchSummary(
            optimized_selections=dict(self._optimized),
            optimized_commitment_attempts=self._attempts,
            optimized_commitments=self._optimized_commits,
            committed_instructions=dict(self._dispatch_committed),
            optimized_passes_with_fallback=self._optimized_fallback_passes,
            optimized_fallback_percent=(
                100 * self._optimized_fallback_passes / selections if selections else None
            ),
            fallback_invocations_after_optimized_selection=self._optimized_fallbacks,
            successful_fallbacks=self._fallback_successes,
            unsuccessful_fallbacks=self._fallback_failures,
            superseded_fallbacks=self._fallback_superseded,
            fallback_triggers=dict(self._fallback_triggers),
            controller_rejections=dict(self._dispatch_rejections),
            fifo_equivalence=dict(self._equivalence),
            optimized_selections_without_immediate_work=self._no_immediate,
            superseded_passes=self._superseded,
        )

    def summary(self) -> PlanningSummary:
        latency = (
            PlanningLatency(
                self._completed,
                self._latency_min,
                self._latency_total / self._completed,
                self._latency_max,
            )
            if self._completed
            else None
        )
        return PlanningSummary(
            completed_passes=self._completed,
            comparable_passes=self._comparable,
            improved_passes=self._improved,
            improved_pass_percent=(
                100 * self._improved / self._comparable if self._comparable else None
            ),
            percentage_passes=self._percentages,
            peak_improvement_percent=self._peak_percent,
            mean_improvement_percent=self._mean_percent,
            selected_continuations=dict(self._selected),
            committed_instructions=dict(self._committed),
            latency=latency,
            heuristic_improvements=self._heuristic,
            milp_improvements=self._milp,
            fallback_passes=self._fallback,
            commitment_rejections=self._rejections,
            rejected_passes=self._rejected,
            failed_planning_passes=self._failed,
            dispatch=self._dispatch_summary(),
        )
