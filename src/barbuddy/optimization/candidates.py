"""Immutable speculative work for later use by a schedule search algorithm.

A CandidatePlan is NOT a BarState and does not claim bartender time, equipment,
or any drink completion. Competing plans can contain mutually exclusive actions.
Only the selected instruction is issued atomically via ExecutionController.issue().
"""

from dataclasses import dataclass

from barbuddy.domain import Batch, Instruction, InstructionState


@dataclass(frozen=True, slots=True)
class CandidatePlan:
    """Alternative instructions, not execution records. No optimizer yet."""

    instructions: tuple[Instruction, ...]
    batches: tuple[Batch, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.instructions, tuple) or not all(
            isinstance(item, Instruction) for item in self.instructions
        ):
            raise TypeError("instructions must be a tuple of Instruction")
        if not isinstance(self.batches, tuple) or not all(
            isinstance(item, Batch) for item in self.batches
        ):
            raise TypeError("batches must be a tuple of Batch")
        if any(
            item.state is not InstructionState.NOT_STARTED or item.bartender_id is not None
            for item in self.instructions
        ):
            raise ValueError("Candidate instructions cannot be displayed or assigned")
        ids = [item.id for item in self.instructions]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate candidate instruction ID")
        batch_ids = [item.id for item in self.batches]
        if len(batch_ids) != len(set(batch_ids)):
            raise ValueError("Duplicate candidate batch ID")
        for instruction in self.instructions:
            if instruction.batch_id is not None:
                matching = next(
                    (batch for batch in self.batches if batch.id == instruction.batch_id), None
                )
                if matching is None or not set(instruction.drink_ids).issubset(matching.drink_ids):
                    raise ValueError("Candidate instruction has missing or invalid batch")
