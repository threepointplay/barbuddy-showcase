"""Original quality estimator contracts. Estimation algorithms and defaults are withheld."""

from dataclasses import dataclass
from math import isfinite


def _nonnegative(value: float, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < 0:
        raise ValueError(f"{name} must be nonnegative")


@dataclass(frozen=True, slots=True)
class QualityConfig:
    """Configuration fields for quality-cost estimates."""

    holding_exponent: float
    processing_exponent: float

    def __post_init__(self) -> None:
        for name in ("holding_exponent", "processing_exponent"):
            value = getattr(self, name)
            _nonnegative(value, name)
            if value < 1:
                raise ValueError(f"{name} must be >= 1")


@dataclass(frozen=True, slots=True)
class DrinkQualityTimeline:
    """Predicted milestone seconds relative to a shared schedule origin.

    All times must use the SAME origin (e.g. current planning timestamp).
    - drink_ready_at: last preparation/staging instruction predicted complete.
    - ticket_ready_at: last required drink on the ticket predicted READY.
    - processing_done_at: ESTIMATED unattended equipment processing end.
    - retrieved_at: predicted retrieval of the equipment contents.

    Supplying processing_done_at without retrieved_at (or vice versa) is an
    error: missing context is NOT silently converted to zero degradation.
    """

    drink_id: str
    drink_ready_at: float
    ticket_ready_at: float
    processing_done_at: float | None = None
    retrieved_at: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.drink_id, str) or not self.drink_id.strip():
            raise ValueError("drink_id must be a nonempty string")
        _nonnegative(self.drink_ready_at, "drink_ready_at")
        _nonnegative(self.ticket_ready_at, "ticket_ready_at")
        if self.ticket_ready_at < self.drink_ready_at:
            raise ValueError("ticket_ready_at cannot precede drink_ready_at")
        if (self.processing_done_at is None) != (self.retrieved_at is None):
            raise ValueError("processing_done_at and retrieved_at must be provided together")
        if self.processing_done_at is not None and self.retrieved_at is not None:
            _nonnegative(self.processing_done_at, "processing_done_at")
            _nonnegative(self.retrieved_at, "retrieved_at")
            if self.retrieved_at < self.processing_done_at:
                raise ValueError("retrieved_at cannot precede estimated processing completion")
            if self.retrieved_at > self.drink_ready_at:
                raise ValueError("retrieved_at cannot occur after drink READY")


@dataclass(frozen=True, slots=True)
class QualityEstimate:
    """Auditable synthetic cost for one ordered drink."""

    drink_id: str
    holding_seconds: float
    processing_wait_seconds: float
    holding_cost: float
    processing_cost: float
    total_cost: float
    assumptions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in (
            "holding_seconds",
            "processing_wait_seconds",
            "holding_cost",
            "processing_cost",
            "total_cost",
        ):
            _nonnegative(getattr(self, name), name)
        if not isfinite(self.holding_cost + self.processing_cost):
            raise ValueError("Nonfinite combined quality cost")
        if abs(self.total_cost - (self.holding_cost + self.processing_cost)) > 1e-7:
            raise ValueError("Total quality cost must equal its components")

    def breakdown(self) -> dict[str, float]:
        return {"holding": self.holding_cost, "processing_wait": self.processing_cost}


@dataclass(frozen=True, slots=True)
class QualityBatchEstimate:
    """Portfolio Q = sum of costs for distinct ordered drinks."""

    total_cost: float
    drinks: tuple[QualityEstimate, ...]

    def __post_init__(self) -> None:
        if len({drink.drink_id for drink in self.drinks}) != len(self.drinks):
            raise ValueError("Duplicate drink quality estimates")
        _nonnegative(self.total_cost, "total_cost")
        if not isfinite(sum(d.total_cost for d in self.drinks)):
            raise ValueError("Nonfinite aggregate quality cost")
        if abs(self.total_cost - sum(d.total_cost for d in self.drinks)) > 1e-7:
            raise ValueError("Aggregate cost must equal sum of drink costs")
