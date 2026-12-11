"""Original BarBuddy simulation contracts. Dispatch implementations are withheld."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from barbuddy.catalog import DrinkCatalog
from barbuddy.domain import BarState, Batch, Instruction
from barbuddy.estimation import DurationConfig, QualityConfig


@dataclass(frozen=True, slots=True)
class Dispatch:
    """One proposed immediate commitment and whole-ticket destinations."""

    instruction: Instruction
    bartender_id: str
    destinations: tuple[tuple[str, str], ...] = ()
    batch: Batch | None = None
    planned_from: BarState | None = None
    expected_predecessors: tuple[Instruction, ...] | None = None


ImmediateStatus = Literal[
    "eligible",
    "future_start",
    "bartender_unavailable",
    "predecessor_incomplete",
    "equipment_capacity",
    "equipment_finish_pending",
    "staging_reservation_rejected",
]


@dataclass(slots=True)
class ImmediateCheck:
    """Observe the action offered, or the first evaluated action skipped."""

    instruction: Instruction | None = None
    bartender_id: str | None = None
    start_seconds: float | None = None
    status: ImmediateStatus | None = None
    destinations: tuple[tuple[str, str], ...] | None = None


@dataclass(frozen=True, slots=True)
class SchedulingContext:
    state: BarState
    now: datetime
    catalog: DrinkCatalog
    duration_config: DurationConfig
    estimated_pickup_seconds: float
    infeasible_ticket_ids: frozenset[str]
    quality_config: QualityConfig


class SchedulingPolicy(Protocol):
    def choose(self, context: SchedulingContext) -> Dispatch | None:
        """Offer one immediate action or defer until the next observable change."""
