"""An individually ordered drink, independent of its reusable definition."""

from dataclasses import dataclass, replace

from .enums import DrinkState


@dataclass(frozen=True, slots=True)
class Drink:
    id: str
    ticket_id: str
    definition_id: str
    modifiers: tuple[str, ...] = ()
    state: DrinkState = DrinkState.NOT_STARTED

    def __post_init__(self) -> None:
        if not all((self.id, self.ticket_id, self.definition_id)):
            raise ValueError("Drink ID, ticket ID, and definition ID must be nonempty")
        if not isinstance(self.modifiers, tuple):
            raise TypeError("modifiers must be a tuple")
        if any(not isinstance(item, str) or not item for item in self.modifiers):
            raise ValueError("modifiers must contain nonempty strings")
        if not isinstance(self.state, DrinkState):
            raise TypeError("state must be a DrinkState")

    def start(self) -> "Drink":
        """Record that the first related instruction was displayed."""
        if self.state is not DrinkState.NOT_STARTED:
            raise ValueError(f"Cannot start drink from {self.state}")
        return replace(self, state=DrinkState.STARTED)

    def mark_ready(self) -> "Drink":
        """Called after the final preparation/staging instruction is DONE."""
        if self.state is not DrinkState.STARTED:
            raise ValueError(f"Cannot mark drink ready from {self.state}")
        return replace(self, state=DrinkState.READY)
