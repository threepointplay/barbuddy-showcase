"""Bartender participation in an active BARBUDDY work session."""

from dataclasses import dataclass, replace

from .enums import InstructionState
from .instructions import Instruction


@dataclass(frozen=True, slots=True)
class Bartender:
    id: str
    clocked_in: bool = False
    active_instruction_id: str | None = None
    display_name: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Bartender ID must be nonempty")
        if not isinstance(self.clocked_in, bool):
            raise TypeError("clocked_in must be a bool")
        if self.active_instruction_id is not None and (
            not isinstance(self.active_instruction_id, str)
            or not self.active_instruction_id.strip()
        ):
            raise ValueError("active_instruction_id must be a nonempty string or None")
        if self.active_instruction_id is not None and not self.clocked_in:
            raise ValueError("A clocked-out bartender cannot have an active instruction")

    @property
    def available(self) -> bool:
        return self.clocked_in and self.active_instruction_id is None

    def clock_in(self) -> "Bartender":
        if self.clocked_in:
            raise ValueError("Bartender is already clocked in")
        return replace(self, clocked_in=True)

    def clock_out(self) -> "Bartender":
        if not self.clocked_in:
            raise ValueError("Bartender is already clocked out")
        if self.active_instruction_id is not None:
            raise ValueError("Resolve active instruction before clocking out")
        return replace(self, clocked_in=False)

    def begin(self, instruction: Instruction) -> "Bartender":
        """Link a committed (STARTED) instruction to this bartender."""
        if not self.available:
            raise ValueError("Bartender is not available for an instruction")
        if instruction.state is not InstructionState.STARTED or instruction.bartender_id != self.id:
            raise ValueError("Instruction must be STARTED and assigned to this bartender")
        return replace(self, active_instruction_id=instruction.id)

    def release(self, instruction: Instruction) -> "Bartender":
        """Release only the matching terminal instruction."""
        if self.active_instruction_id != instruction.id:
            raise ValueError("Instruction does not match bartender's active instruction")
        if instruction.bartender_id != self.id or instruction.state not in (
            InstructionState.DONE,
            InstructionState.SKIPPED,
        ):
            raise ValueError("Instruction must be terminal and assigned to this bartender")
        return replace(self, active_instruction_id=None)
