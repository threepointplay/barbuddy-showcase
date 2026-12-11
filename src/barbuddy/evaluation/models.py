"""Inputs and inspectable outputs of BARBUDDY schedule evaluation.

All times are measured in seconds relative to one timezone-aware ``now``.
Configuration and example data are explicitly uncalibrated.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite
from types import MappingProxyType


def _seconds(value: float, label: str, *, allow_negative: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    if not allow_negative and value < 0:
        raise ValueError(f"{label} must be nonnegative")
    return float(value)


@dataclass(frozen=True, slots=True)
class PlannedAction:
    """One candidate instruction assigned to a bartender.

    The *order of actions in a ProposedSchedule* is topological dispatch order,
    not a global serialization: independent bartenders run concurrently.
    """

    instruction_id: str
    bartender_id: str

    def __post_init__(self) -> None:
        if not self.instruction_id.strip() or not self.bartender_id.strip():
            raise ValueError("Action IDs must be nonempty")


@dataclass(frozen=True, slots=True)
class ProposedSchedule:
    actions: tuple[PlannedAction, ...]
    # Single-zone shorthand retained for existing callers.
    zone_by_ticket: Mapping[str, str] = field(default_factory=dict)
    # Projected *remaining* occupied time of STARTED (immutable) instructions.
    active_remaining_seconds: Mapping[str, float] = field(default_factory=dict)
    # READY drinks existed before this planning point; supply historical READY
    # offsets (negative offsets are supported) relative to `now`.
    existing_drink_ready_seconds: Mapping[str, float] = field(default_factory=dict)
    # Optional forecast for initially unoccupied slots in seconds from `now`.
    # Committed jobs use their own forecast retrieval completion.
    initial_equipment_available_seconds: Mapping[str, float] = field(default_factory=dict)
    # Optional historical milestones for previously READY equipment-dependent
    # drinks. No unseen historical facts are fabricated.
    existing_processing_milestones: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    # One hypothetical destination per active drink, including future placements.
    zone_by_drink: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.actions, tuple) or not all(
            isinstance(action, PlannedAction) for action in self.actions
        ):
            raise TypeError("actions must be a tuple of PlannedAction")
        ids = [action.instruction_id for action in self.actions]
        if len(ids) != len(set(ids)):
            raise ValueError("A candidate instruction cannot appear twice")
        for label, mapping in (
            ("active_remaining_seconds", self.active_remaining_seconds),
            ("existing_drink_ready_seconds", self.existing_drink_ready_seconds),
            ("initial_equipment_available_seconds", self.initial_equipment_available_seconds),
        ):
            for key, value in mapping.items():
                if not isinstance(key, str) or not key.strip():
                    raise ValueError(f"{label} keys must be nonempty strings")
                _seconds(value, label, allow_negative=label == "existing_drink_ready_seconds")
        for pair in self.existing_processing_milestones.values():
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError("Historical processing milestones must be (done, retrieved)")
            done = _seconds(pair[0], "historical processing DONE", allow_negative=True)
            retrieved = _seconds(pair[1], "historical retrieval", allow_negative=True)
            if done > retrieved:
                raise ValueError("Historical retrieval cannot precede processing DONE")
        # Dataclass freezing alone does not freeze caller-owned dictionaries.
        for name in (
            "zone_by_ticket",
            "zone_by_drink",
            "active_remaining_seconds",
            "existing_drink_ready_seconds",
            "initial_equipment_available_seconds",
            "existing_processing_milestones",
        ):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))


@dataclass(frozen=True, slots=True)
class EvaluationConfig:
    """Transparent normalization and ticket-lateness scoring.

    Raw T is in ticket-seconds plus optional excess-wait penalty units;
    raw Q is synthetic, dimensionless. Scales convert both to comparable
    *configured* values. They are NOT empirically validated defaults.
    """

    # The proprietary configuration is supplied by the caller in this distribution.
    time_weight: float
    quality_weight: float
    time_scale: float
    quality_scale: float
    lateness_threshold_seconds: float | None
    lateness_penalty_per_second_squared: float
    estimated_equipment_clear_seconds: float
    estimated_pickup_delay_seconds: float | None
    reserve_on_equipment_start: bool

    def __post_init__(self) -> None:
        for label in (
            "time_weight",
            "quality_weight",
            "time_scale",
            "quality_scale",
            "lateness_penalty_per_second_squared",
            "estimated_equipment_clear_seconds",
        ):
            _seconds(getattr(self, label), label)
        if self.time_weight + self.quality_weight <= 0:
            raise ValueError("At least one objective weight must be positive")
        if self.time_scale <= 0 or self.quality_scale <= 0:
            raise ValueError("Normalization scales must be positive")
        if self.estimated_pickup_delay_seconds is not None:
            _seconds(self.estimated_pickup_delay_seconds, "estimated_pickup_delay_seconds")
        if self.lateness_threshold_seconds is not None:
            _seconds(self.lateness_threshold_seconds, "lateness_threshold_seconds")
        if self.lateness_penalty_per_second_squared and self.lateness_threshold_seconds is None:
            raise ValueError("Lateness coefficient requires lateness threshold")


@dataclass(frozen=True, slots=True)
class InstructionTiming:
    instruction_id: str
    bartender_id: str
    start_seconds: float
    finish_seconds: float
    human_seconds: float
    unattended_seconds: float
    duration_breakdown: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class TicketTiming:
    ticket_id: str
    ready_seconds: float
    waiting_seconds: float
    waiting_cost: float


@dataclass(frozen=True, slots=True)
class ProjectedZoneUse:
    """Speculative future interval, NEVER an instruction to release the physical zone.

    A predicted pickup is not a confirmed collection. `assigned_seconds` is
    conservative: the first relevant staging instruction's start is used.
    """

    zone_id: str
    ticket_id: str
    assigned_seconds: float
    ready_seconds: float
    predicted_pickup_seconds: float | None


@dataclass(frozen=True, slots=True)
class ProjectedEquipmentUse:
    """Forecast occupancy from the planning instant onward, in seconds."""

    job_id: str
    equipment_id: str
    occupied_from_seconds: float
    processing_end_seconds: float | None
    retrieval_finish_seconds: float | None
    available_seconds: float | None


@dataclass(frozen=True, slots=True)
class ScheduleEvaluation:
    score: float
    time_cost: float
    quality_cost: float
    normalized_time: float
    normalized_quality: float
    instructions: tuple[InstructionTiming, ...]
    tickets: tuple[TicketTiming, ...]
    drink_ready_seconds: tuple[tuple[str, float], ...]
    quality_breakdown: tuple[tuple[str, float, float], ...]
    assumptions: tuple[str, ...]
    projected_zone_uses: tuple[ProjectedZoneUse, ...] = ()
    # Forecast completion offsets for fixed active instructions.
    active_finish_seconds: tuple[tuple[str, float], ...] = ()
    # READY offsets backed by recorded DONE acknowledgments in BarState.
    recorded_drink_ready_seconds: tuple[tuple[str, float], ...] = ()
    projected_equipment_uses: tuple[ProjectedEquipmentUse, ...] = ()
    drink_processing_milestones: tuple[tuple[str, tuple[float, float]], ...] = ()
