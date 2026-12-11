"""Immutable bartender work instructions and their legal state transitions."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from .enums import InstructionState


class InstructionType(StrEnum):
    PREPARE_AND_STAGE = "PREPARE_AND_STAGE"
    GROUPED_PREPARATION = "GROUPED_PREPARATION"
    START_EQUIPMENT = "START_EQUIPMENT"
    RETRIEVE_AND_STAGE = "RETRIEVE_AND_STAGE"


@dataclass(frozen=True, slots=True)
class Instruction:
    id: str
    kind: InstructionType
    drink_ids: tuple[str, ...]
    description: str
    batch_id: str | None = None
    final_drink_ids: tuple[str, ...] = ()
    predecessor_instruction_ids: tuple[str, ...] = ()
    equipment_job_id: str | None = None
    bartender_id: str | None = None
    state: InstructionState = InstructionState.NOT_STARTED
    displayed_at: datetime | None = None
    resolved_at: datetime | None = None
    staging_destinations: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Instruction ID must be nonempty")
        if not isinstance(self.kind, InstructionType):
            raise TypeError("kind must be an InstructionType")
        if not isinstance(self.drink_ids, tuple) or not self.drink_ids:
            raise ValueError("An instruction requires at least one drink ID")
        if any(not isinstance(value, str) or not value.strip() for value in self.drink_ids):
            raise ValueError("Instruction drink IDs must be nonempty strings")
        if len(set(self.drink_ids)) != len(self.drink_ids):
            raise ValueError("Duplicate drink IDs in an instruction")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("Instruction description must be nonempty")
        if self.batch_id is not None and (
            not isinstance(self.batch_id, str) or not self.batch_id.strip()
        ):
            raise ValueError("batch_id must be a nonempty string or None")
        if not isinstance(self.final_drink_ids, tuple):
            raise TypeError("final_drink_ids must be a tuple")
        if len(set(self.final_drink_ids)) != len(self.final_drink_ids) or not set(
            self.final_drink_ids
        ).issubset(self.drink_ids):
            raise ValueError("final_drink_ids must be unique and included in drink_ids")
        if self.kind is InstructionType.START_EQUIPMENT and self.final_drink_ids:
            raise ValueError("Equipment start cannot finalize a drink")
        if not isinstance(self.staging_destinations, tuple) or any(
            not isinstance(pair, tuple)
            or len(pair) != 2
            or any(not isinstance(value, str) or not value.strip() for value in pair)
            for pair in self.staging_destinations
        ):
            raise ValueError("Staging destinations must be immutable drink and zone ID pairs")
        destinations = dict(self.staging_destinations)
        if len(destinations) != len(self.staging_destinations) or not destinations.keys() <= set(
            self.final_drink_ids
        ):
            raise ValueError("Staging destinations must uniquely identify final drinks")
        if not isinstance(self.predecessor_instruction_ids, tuple):
            raise TypeError("predecessor_instruction_ids must be a tuple")
        if any(
            not isinstance(value, str) or not value.strip()
            for value in self.predecessor_instruction_ids
        ):
            raise ValueError("Predecessor IDs must be nonempty strings")
        if len(set(self.predecessor_instruction_ids)) != len(self.predecessor_instruction_ids):
            raise ValueError("Duplicate predecessor instruction ID")
        if self.id in self.predecessor_instruction_ids:
            raise ValueError("Instruction cannot depend on itself")
        if self.equipment_job_id is not None and (
            not isinstance(self.equipment_job_id, str) or not self.equipment_job_id.strip()
        ):
            raise ValueError("equipment_job_id must be a nonempty string or None")
        if self.bartender_id is not None and (
            not isinstance(self.bartender_id, str) or not self.bartender_id.strip()
        ):
            raise ValueError("bartender_id must be a nonempty string or None")
        if not isinstance(self.state, InstructionState):
            raise TypeError("state must be an InstructionState")
        if self.displayed_at is not None and not isinstance(self.displayed_at, datetime):
            raise TypeError("displayed_at must be a datetime or None")
        if self.resolved_at is not None and not isinstance(self.resolved_at, datetime):
            raise TypeError("resolved_at must be a datetime or None")
        if self.state is InstructionState.NOT_STARTED:
            if self.displayed_at is not None or self.resolved_at is not None:
                raise ValueError("NOT STARTED instruction cannot have lifecycle timestamps")
        elif self.state is InstructionState.STARTED:
            if (
                self.bartender_id is None
                or self.displayed_at is None
                or self.resolved_at is not None
            ):
                raise ValueError("STARTED instruction needs bartender and display time")
        else:
            if self.bartender_id is None or self.displayed_at is None or self.resolved_at is None:
                raise ValueError("Terminal instruction needs bartender and both timestamps")
        if (
            self.resolved_at is not None
            and self.displayed_at is not None
            and self.resolved_at < self.displayed_at
        ):
            raise ValueError("Cannot resolve instruction before it was displayed")

    def display_to(self, bartender_id: str, *, at: datetime) -> "Instruction":
        """Commit immutable instruction content to one bartender."""
        if self.state is not InstructionState.NOT_STARTED:
            raise ValueError("Only NOT STARTED instructions can be displayed")
        if self.bartender_id is not None and self.bartender_id != bartender_id:
            raise ValueError("Instruction already reserved for another bartender")
        return replace(
            self,
            state=InstructionState.STARTED,
            bartender_id=bartender_id,
            displayed_at=at,
        )

    def complete(self, *, at: datetime) -> "Instruction":
        return self._resolve(InstructionState.DONE, at=at)

    def skip(self, *, at: datetime) -> "Instruction":
        return self._resolve(InstructionState.SKIPPED, at=at)

    def _resolve(self, target: InstructionState, *, at: datetime) -> "Instruction":
        if self.state is not InstructionState.STARTED:
            raise ValueError("Only STARTED instructions can be resolved")
        return replace(self, state=target, resolved_at=at)
