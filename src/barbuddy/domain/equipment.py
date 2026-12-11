"""Physical equipment and predictions of unattended equipment processing.

DONE is an *estimated* processing completion, not proof that the equipment
has been physically cleared or made available for a subsequent job.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .enums import EquipmentJobState


@dataclass(frozen=True, slots=True)
class Equipment:
    id: str
    kind: str
    capacity: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Equipment ID must be nonempty")
        if not isinstance(self.kind, str) or not self.kind.strip():
            raise ValueError("Equipment kind must be nonempty")
        if isinstance(self.capacity, bool) or not isinstance(self.capacity, int):
            raise TypeError("Equipment capacity must be an integer")
        if self.capacity < 1:
            raise ValueError("Equipment capacity must be positive")


@dataclass(frozen=True, slots=True)
class EquipmentJob:
    id: str
    equipment_id: str
    drink_ids: tuple[str, ...]
    estimated_duration: timedelta
    state: EquipmentJobState = EquipmentJobState.NOT_STARTED
    started_at: datetime | None = None
    estimated_finish_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Equipment job ID must be nonempty")
        if not isinstance(self.equipment_id, str) or not self.equipment_id.strip():
            raise ValueError("Equipment ID must be nonempty")
        if not isinstance(self.drink_ids, tuple) or not self.drink_ids:
            raise ValueError("Equipment job requires at least one drink")
        if any(not isinstance(value, str) or not value.strip() for value in self.drink_ids):
            raise ValueError("Equipment job drink IDs must be nonempty strings")
        if len(set(self.drink_ids)) != len(self.drink_ids):
            raise ValueError("Duplicate drink IDs in equipment job")
        if not isinstance(self.estimated_duration, timedelta):
            raise TypeError("estimated_duration must be a timedelta")
        if self.estimated_duration <= timedelta(0):
            raise ValueError("Estimated processing duration must be positive")
        if not isinstance(self.state, EquipmentJobState):
            raise TypeError("state must be an EquipmentJobState")
        if self.state is EquipmentJobState.NOT_STARTED:
            if self.started_at is not None or self.estimated_finish_at is not None:
                raise ValueError("NOT STARTED job cannot have processing timestamps")
        else:
            if not isinstance(self.started_at, datetime) or not isinstance(
                self.estimated_finish_at, datetime
            ):
                raise ValueError("Started or done job needs start and estimated finish")
            if self.estimated_finish_at <= self.started_at:
                raise ValueError("Estimated finish must follow start")

    def start(self, *, at: datetime) -> "EquipmentJob":
        """Record acknowledged start of processing (not direct equipment telemetry)."""
        if self.state is not EquipmentJobState.NOT_STARTED:
            raise ValueError("Only NOT STARTED jobs can start")
        if not isinstance(at, datetime):
            raise TypeError("at must be a datetime")
        return replace(
            self,
            state=EquipmentJobState.STARTED,
            started_at=at,
            estimated_finish_at=at + self.estimated_duration,
        )

    def revise_estimate(self, *, estimated_finish_at: datetime) -> "EquipmentJob":
        """Update an uncertainty estimate without changing job state."""
        if self.state is not EquipmentJobState.STARTED:
            raise ValueError("Only STARTED jobs can revise their finish estimate")
        if not isinstance(estimated_finish_at, datetime):
            raise TypeError("estimated_finish_at must be a datetime")
        return replace(self, estimated_finish_at=estimated_finish_at)

    def mark_estimated_done(self) -> "EquipmentJob":
        """Mark *predicted* processing complete; this does not physically mean the equipment
        is actually done."""
        if self.state is not EquipmentJobState.STARTED:
            raise ValueError("Only STARTED equipment jobs can become DONE")
        return replace(self, state=EquipmentJobState.DONE)
