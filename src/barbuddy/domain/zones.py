"""Ticket-level physical staging zones with explicit pickup release."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace

from .enums import ZoneState


@dataclass(frozen=True, slots=True)
class Zone:
    id: str
    capacity: int = 1
    state: ZoneState = ZoneState.AVAILABLE
    ticket_id: str | None = None
    drink_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Zone ID must be nonempty")
        if isinstance(self.capacity, bool) or not isinstance(self.capacity, int):
            raise TypeError("Zone capacity must be an integer")
        if self.capacity < 1:
            raise ValueError("Zone capacity must be positive")
        if not isinstance(self.state, ZoneState):
            raise TypeError("state must be a ZoneState")
        if (
            not isinstance(self.drink_ids, tuple)
            or any(not isinstance(did, str) or not did.strip() for did in self.drink_ids)
            or len(set(self.drink_ids)) != len(self.drink_ids)
        ):
            raise ValueError("Reserved drink IDs must be a unique tuple of nonempty strings")
        if len(self.drink_ids) > self.capacity:
            raise ValueError(f"Reserved positions exceed capacity of zone {self.id}")
        if self.state is ZoneState.AVAILABLE:
            if self.ticket_id is not None or self.drink_ids:
                raise ValueError("AVAILABLE zone cannot have a ticket or reserved drinks")
        elif not isinstance(self.ticket_id, str) or not self.ticket_id.strip():
            raise ValueError("ASSIGNED or READY zone requires a ticket ID")

    @classmethod
    def configure(
        cls, total_capacity: int, zone_count: int, *, capacities: tuple[int, ...] | None = None
    ) -> tuple["Zone", ...]:
        """Build numbered zones with capacities in standard drink positions."""
        if any(type(value) is not int for value in (total_capacity, zone_count)):
            raise TypeError("Counter capacity and zone count must be integers")
        if not 1 <= zone_count <= total_capacity:
            raise ValueError("Zone count must be between one and total counter capacity")
        if capacities is None:
            capacities = (total_capacity // zone_count,) * zone_count
        if len(capacities) != zone_count:
            raise ValueError("Supply exactly one capacity per zone")
        zones = tuple(cls(f"Z{index}", capacity) for index, capacity in enumerate(capacities, 1))
        if sum(zone.capacity for zone in zones) > total_capacity:
            raise ValueError("Configured zones exceed total counter capacity")
        return zones

    def assign(self, ticket_id: str, drink_ids: tuple[str, ...] = ()) -> "Zone":
        if self.state is not ZoneState.AVAILABLE:
            raise ValueError("Only AVAILABLE zones can be assigned")
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise ValueError("Ticket ID must be nonempty")
        return replace(self, state=ZoneState.ASSIGNED, ticket_id=ticket_id, drink_ids=drink_ids)

    def mark_ready(self) -> "Zone":
        """Caller verifies the associated ticket is READY before this transition."""
        if self.state is not ZoneState.ASSIGNED:
            raise ValueError("Only ASSIGNED zones can become READY")
        return replace(self, state=ZoneState.READY)

    def collect(self) -> "Zone":
        """Server pickup acknowledgement releases a READY zone."""
        if self.state is not ZoneState.READY:
            raise ValueError("Only READY zones can be collected")
        return replace(self, state=ZoneState.AVAILABLE, ticket_id=None, drink_ids=())

    def cancel_assignment(self) -> "Zone":
        """Explicit manual release before readiness, subject to physical clearance."""
        if self.state is not ZoneState.ASSIGNED:
            raise ValueError("Only ASSIGNED zones can cancel an assignment")
        return replace(self, state=ZoneState.AVAILABLE, ticket_id=None, drink_ids=())


class OversizedTicketError(ValueError):
    """A ticket can never fit in the configured staging zones."""


class InsufficientStagingCapacityError(ValueError):
    """A ticket can fit in the bar, but currently eligible zones are too small."""


def check_ticket_capacity(ticket_id: str, drink_count: int, zones: tuple[Zone, ...]) -> None:
    total = sum(zone.capacity for zone in zones)
    if drink_count > total:
        raise OversizedTicketError(
            f"Ticket {ticket_id} requires {drink_count} positions; "
            f"total configured staging capacity is {total}"
        )


def validate_positions(destinations: Mapping[str, str], zones: Mapping[str, Zone]) -> None:
    """Check the reserved positions of one ticket, in standard drink units."""
    for zid, count in Counter(destinations.values()).items():
        if zid not in zones:
            raise ValueError(f"Unknown staging zone {zid}")
        if count > zones[zid].capacity:
            raise ValueError(f"Reserved positions exceed capacity of zone {zid}")


# Candidate destination selection is withheld. Reservations below apply supplied destinations.


def reserve_positions(
    zones: tuple[Zone, ...], ticket_id: str, destinations: Mapping[str, str]
) -> tuple[Zone, ...]:
    """Apply one ticket's destinations on a snapshot without changing existing positions."""
    validate_positions(destinations, {zone.id: zone for zone in zones})
    updated = []
    for zone in zones:
        if zone.ticket_id == ticket_id and any(
            destinations.get(did) != zone.id for did in zone.drink_ids
        ):
            raise ValueError("Existing staging reservations must be honored")
        assigned = tuple(did for did, zid in destinations.items() if zid == zone.id)
        if assigned:
            if zone.ticket_id is None:
                zone = zone.assign(ticket_id, assigned)
            elif zone.ticket_id != ticket_id:
                raise ValueError(f"Staging zone {zone.id} is owned by another ticket")
            elif set(assigned) != set(zone.drink_ids):
                zone = replace(zone, drink_ids=assigned)
        updated.append(zone)
    return tuple(updated)
