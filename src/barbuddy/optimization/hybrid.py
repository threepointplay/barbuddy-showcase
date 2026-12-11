"""Original hybrid planning contracts, budget diagnostics and native adapter probe.

BarBuddy’s stage allocation, scope selection, and incumbent replacement are withheld.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from barbuddy.domain import BarState, DrinkState, TicketState

if TYPE_CHECKING:
    from .batching import BatchScheduleCandidate
    from .heuristic import SearchBudget, SearchResult
    from .milp import MilpCandidateConfig, MilpResult
    from .milp_solver import MilpSolverConfig
    from .planning_budget import PlanningBudget, PlanningRun


@dataclass(frozen=True, slots=True)
class HybridConfig:
    """Limits for selectable stages, ticket decisions and candidate generation."""

    budget: PlanningBudget
    heuristic: SearchBudget
    candidates: MilpCandidateConfig
    solver: MilpSolverConfig
    max_tickets: int
    max_operations: int

    def __post_init__(self) -> None:
        if any(type(n) is not int or n < 1 for n in (self.max_tickets, self.max_operations)):
            raise ValueError("Hybrid scope limits must be positive integers")


@dataclass(slots=True)
class HybridDiagnostics:
    outstanding_tickets: int = 0
    outstanding_drinks: int = 0
    outstanding_operations: int | None = None
    scope_ticket_ids: tuple[str, ...] = ()
    scope_operations: int = 0
    restricted_scope: bool = False
    initial_objective: float | None = None
    initial_error: str | None = None
    heuristic_objective: float | None = None
    milp_independent_objective: float | None = None
    selected_source: str = "none"
    milp_skip_reason: str | None = None
    milp_rejection_reason: str | None = None
    budget_operations: int = 0
    budget_exhaustion: str | None = None
    deadline_overrun_seconds: float = 0.0
    stage_seconds: dict[str, float] = field(default_factory=dict)
    total_seconds: float = 0.0
    dispatch_source: str | None = None
    fallback_used: bool = False
    stale_plan_rejections: int = 0
    commitment_rejections: int = 0

    @classmethod
    def from_state(cls, state: BarState) -> HybridDiagnostics:
        outstanding = tuple(t for t in state.active_tickets if t.state is not TicketState.READY)
        return cls(
            outstanding_tickets=len(outstanding),
            outstanding_drinks=sum(
                d.state is not DrinkState.READY for t in outstanding for d in t.drinks
            ),
        )

    def finish(self, run: PlanningRun) -> None:
        self.total_seconds = run.elapsed
        limit = run.budget.max_seconds
        self.deadline_overrun_seconds = 0.0 if limit is None else max(0, self.total_seconds - limit)
        self.budget_operations = run.operations
        self.budget_exhaustion = "elapsed" if self.deadline_overrun_seconds else run.exhaustion
        self.stage_seconds = dict(run.stage_seconds)


@dataclass(frozen=True, slots=True)
class HybridResult:
    incumbent: BatchScheduleCandidate | None
    heuristic: SearchResult | None
    milp: MilpResult | None
    diagnostics: HybridDiagnostics
    initial: BatchScheduleCandidate | None = None


def solver_unavailable_reason() -> str | None:
    """Check the optional native adapter before latency-sensitive dispatch."""
    try:
        from pulp import HiGHS

        if not HiGHS(msg=False).available():
            return "PuLP's native HiGHS adapter is unavailable"
    except (ImportError, OSError, RuntimeError) as error:
        return f"Install barbuddy[milp] to enable HiGHS ({error})"
    return None
