"""Schedule evaluator contract and the original structural input checks.

Operational feasibility, timeline projection, and scoring are withheld.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from barbuddy.domain import BarState, DrinkState
from barbuddy.optimization import CandidatePlan

from .models import ProposedSchedule, ScheduleEvaluation


class ScheduleEvaluator(Protocol):
    """Read-only evaluator interface from the full application."""

    def evaluate(
        self,
        state: BarState,
        plan: CandidatePlan,
        proposed: ProposedSchedule,
        *,
        now: datetime,
        checkpoint: Callable[[], None] | None = None,
    ) -> ScheduleEvaluation:
        """Score the full continuation, optionally checking for cancellation between steps."""
        ...


def validate_schedule_inputs(
    state: BarState,
    plan: CandidatePlan,
    proposed: ProposedSchedule,
    *,
    now: datetime,
    checkpoint: Callable[[], None] | None = None,
) -> None:
    """Check types, timestamps, instruction identities and active snapshot references."""
    if checkpoint is not None:
        checkpoint()
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if not isinstance(state, BarState) or not isinstance(plan, CandidatePlan):
        raise TypeError("state and plan must be BarState and CandidatePlan")
    if not isinstance(proposed, ProposedSchedule):
        raise TypeError("proposed must be ProposedSchedule")
    tickets = {t.id: t for t in state.active_tickets}
    drinks = {d.id: d for t in tickets.values() for d in t.drinks}
    bartenders = {b.id: b for b in state.bartenders}
    instructions = {i.id: i for i in plan.instructions}
    committed = {i.id: i for i in state.instructions}

    if set(instructions).intersection(committed):
        raise ValueError("Candidate instructions must not reuse committed instruction IDs")
    if {a.instruction_id for a in proposed.actions} != set(instructions):
        raise ValueError("Every candidate instruction must be scheduled exactly once")
    if any(
        a.bartender_id not in bartenders or not bartenders[a.bartender_id].clocked_in
        for a in proposed.actions
    ):
        raise ValueError("All assigned bartenders must be clocked in")
    if any(d not in drinks for i in plan.instructions for d in i.drink_ids):
        raise ValueError("Candidate instruction references an unknown active drink")
    for i in plan.instructions:
        if any(drinks[d].state is DrinkState.READY for d in i.drink_ids):
            raise ValueError("Candidate instruction includes an already READY drink")
