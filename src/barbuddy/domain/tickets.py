"""Tickets aggregate drinks and derive their preparation state."""

from dataclasses import dataclass, replace
from datetime import datetime

from .drinks import Drink
from .enums import DrinkState, TicketState


@dataclass(frozen=True, slots=True)
class ServerTransfer:
    id: str
    receiving_server_id: str

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, str) or not value.strip()
            for value in (self.id, self.receiving_server_id)
        ):
            raise ValueError("Server transfer requires a transfer ID and receiving server")


@dataclass(frozen=True, slots=True)
class Ticket:
    id: str
    arrived_at: datetime
    drinks: tuple[Drink, ...]
    server_id: str | None = None
    pending_server_transfer: ServerTransfer | None = None
    display_number: str | None = None
    pos_reference: str | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("Ticket ID must be nonempty")
        if self.server_id is not None and (
            not isinstance(self.server_id, str) or not self.server_id.strip()
        ):
            raise ValueError("Server ID must be nonempty")
        if self.pending_server_transfer is not None and (
            not isinstance(self.pending_server_transfer, ServerTransfer)
            or self.server_id is None
            or self.pending_server_transfer.receiving_server_id == self.server_id
        ):
            raise ValueError("Pending transfers require distinct responsible and receiving servers")
        if not isinstance(self.arrived_at, datetime):
            raise TypeError("arrived_at must be a datetime")
        if not isinstance(self.drinks, tuple) or not self.drinks:
            raise ValueError("A ticket must contain at least one drink in this initial model")
        if any(not isinstance(drink, Drink) for drink in self.drinks):
            raise TypeError("All ticket contents must be Drink objects")
        if any(drink.ticket_id != self.id for drink in self.drinks):
            raise ValueError("Every drink must belong to its containing ticket")
        ids = [drink.id for drink in self.drinks]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate drink IDs within a ticket")

    @property
    def state(self) -> TicketState:
        """Derived status; never stored separately from drink states."""
        if all(drink.state is DrinkState.READY for drink in self.drinks):
            return TicketState.READY
        if all(drink.state is DrinkState.NOT_STARTED for drink in self.drinks):
            return TicketState.NOT_STARTED
        return TicketState.STARTED

    def with_drink(self, updated: Drink) -> "Ticket":
        """Replace one drink with its next valid version, preserving identity."""
        originals = {drink.id: drink for drink in self.drinks}
        original = originals.get(updated.id)
        if original is None:
            raise ValueError(f"Drink {updated.id!r} does not belong to ticket {self.id!r}")
        if (
            original.ticket_id != updated.ticket_id
            or original.definition_id != updated.definition_id
            or original.modifiers != updated.modifiers
        ):
            raise ValueError("A preparation-state update cannot change drink identity or modifiers")
        valid = {
            DrinkState.NOT_STARTED: {DrinkState.NOT_STARTED, DrinkState.STARTED},
            DrinkState.STARTED: {DrinkState.STARTED, DrinkState.READY},
            DrinkState.READY: {DrinkState.READY},
        }
        if updated.state not in valid[original.state]:
            raise ValueError("Drink state may not move backwards or skip STARTED")
        return replace(
            self,
            drinks=tuple(updated if drink.id == updated.id else drink for drink in self.drinks),
        )
