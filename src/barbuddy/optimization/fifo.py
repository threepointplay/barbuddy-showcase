"""Original immutable FIFO input and result contracts.

The baseline's instruction generation, worker assignment and staging projection are withheld.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from barbuddy.evaluation.models import ProposedSchedule, ScheduleEvaluation

from .candidates import CandidatePlan


@dataclass(frozen=True, slots=True)
class FifoScheduleResult:
    """A reproducible proposed plan plus the evaluator's score and details."""

    plan: CandidatePlan
    proposed: ProposedSchedule
    evaluation: ScheduleEvaluation


@dataclass(frozen=True, slots=True)
class FifoInputs:
    """Known historical facts and forecasts that the bar snapshot does not store.

    READY timestamps are fallback offsets in seconds relative to `now` for
    legacy snapshots lacking a recorded final acknowledgment.
    """

    existing_drink_ready_seconds: Mapping[str, float] = field(default_factory=dict)
    existing_processing_milestones: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    initial_equipment_available_seconds: Mapping[str, float] = field(default_factory=dict)
    active_remaining_seconds: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in (
            "existing_drink_ready_seconds",
            "existing_processing_milestones",
            "initial_equipment_available_seconds",
            "active_remaining_seconds",
        ):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
