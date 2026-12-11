"""Proposed or committed groupings of ordered drinks.

Compatibility and simultaneous-batch reservations belong to the catalog and
execution controller, respectively. A batch carries IDs, not duplicated drinks.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Batch:
    id: str
    drink_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Batch ID must be nonempty")
        if not isinstance(self.drink_ids, tuple) or not self.drink_ids:
            raise ValueError("A batch requires at least one drink ID")
        if any(
            not isinstance(drink_id, str) or not drink_id.strip() for drink_id in self.drink_ids
        ):
            raise ValueError("Batch drink IDs must be nonempty strings")
        if len(set(self.drink_ids)) != len(self.drink_ids):
            raise ValueError("Duplicate drink IDs in a batch")
