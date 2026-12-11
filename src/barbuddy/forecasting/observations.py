"""Timestamped source observations and the immutable view available at a cutoff."""

from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from enum import StrEnum


def utc(at: datetime) -> datetime:
    """Require an unambiguous instant before doing elapsed-time arithmetic."""
    if not isinstance(at, datetime) or at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("Timestamps must be timezone-aware")
    return at.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class ServiceWindow:
    venue_id: str
    opens_at: datetime
    closes_at: datetime
    timezone: tzinfo

    def __post_init__(self) -> None:
        object.__setattr__(self, "opens_at", utc(self.opens_at))
        object.__setattr__(self, "closes_at", utc(self.closes_at))
        if not self.venue_id.strip() or self.opens_at >= self.closes_at:
            raise ValueError("A service window requires a venue and positive duration")
        if not isinstance(self.timezone, tzinfo):
            raise TypeError("Service time zone must be a tzinfo")


@dataclass(frozen=True, slots=True)
class PosOrder:
    arrived_at: datetime
    observed_at: datetime
    definition_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "arrived_at", utc(self.arrived_at))
        object.__setattr__(self, "observed_at", utc(self.observed_at))
        if self.observed_at < self.arrived_at:
            raise ValueError("POS reporting cannot precede arrival")
        if (
            not isinstance(self.definition_ids, tuple)
            or not self.definition_ids
            or any(not isinstance(key, str) or not key.strip() for key in self.definition_ids)
        ):
            raise ValueError("A POS order requires a tuple of drink definition IDs")


class ReservationStatus(StrEnum):
    BOOKED = "booked"
    CANCELLED = "cancelled"
    SEATED = "seated"
    NO_SHOW = "no-show"


@dataclass(frozen=True, slots=True)
class ReservationUpdate:
    reservation_id: str
    observed_at: datetime
    scheduled_at: datetime
    party_size: int
    status: ReservationStatus = ReservationStatus.BOOKED

    def __post_init__(self) -> None:
        object.__setattr__(self, "observed_at", utc(self.observed_at))
        object.__setattr__(self, "scheduled_at", utc(self.scheduled_at))
        if (
            not isinstance(self.reservation_id, str)
            or not self.reservation_id.strip()
            or type(self.party_size) is not int
            or self.party_size < 1
        ):
            raise ValueError("A reservation requires an ID and positive integer party size")
        if not isinstance(self.status, ReservationStatus):
            raise TypeError("Unknown reservation status")


@dataclass(frozen=True, slots=True)
class Seating:
    observed_at: datetime
    party_size: int
    reservation_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "observed_at", utc(self.observed_at))
        if type(self.party_size) is not int or self.party_size < 1:
            raise ValueError("Seating requires a positive integer party size")


@dataclass(frozen=True, slots=True)
class PosCoverageGap:
    """An interval of unreliable POS coverage and when that gap became known."""

    start: datetime
    end: datetime
    observed_at: datetime

    def __post_init__(self) -> None:
        for field in ("start", "end", "observed_at"):
            object.__setattr__(self, field, utc(getattr(self, field)))
        if not self.start < self.end <= self.observed_at:
            raise ValueError(
                "A POS coverage gap needs positive duration and a report after it ends"
            )

    def overlaps(self, start: datetime, end: datetime) -> bool:
        return self.start < end and start < self.end


@dataclass(frozen=True, slots=True)
class ObservationSnapshot:
    window: ServiceWindow
    cutoff: datetime
    orders: tuple[PosOrder, ...]
    reservation_updates: tuple[ReservationUpdate, ...]
    seatings: tuple[Seating, ...] | None
    pos_gaps: tuple[PosCoverageGap, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "cutoff", utc(self.cutoff))
        for events in (self.orders, self.reservation_updates, self.seatings, self.pos_gaps):
            if events is not None and (
                not isinstance(events, tuple) or any(e.observed_at > self.cutoff for e in events)
            ):
                raise ValueError("A snapshot requires immutable observations available at cutoff")

    @property
    def pending_reservations(self) -> tuple[ReservationUpdate, ...]:
        latest: dict[str, ReservationUpdate] = {}
        for update in sorted(self.reservation_updates, key=lambda event: event.observed_at):
            latest[update.reservation_id] = update
        return tuple(
            update for update in latest.values() if update.status is ReservationStatus.BOOKED
        )


@dataclass(frozen=True, slots=True)
class ObservationHistory:
    """Replay data for one service window. Give predictors only its snapshots or features."""

    window: ServiceWindow
    orders: tuple[PosOrder, ...] = ()
    reservation_updates: tuple[ReservationUpdate, ...] = ()
    seatings: tuple[Seating, ...] | None = None
    pos_gaps: tuple[PosCoverageGap, ...] = ()

    def __post_init__(self) -> None:
        if any(
            not self.window.opens_at <= o.arrived_at < self.window.closes_at for o in self.orders
        ):
            raise ValueError("POS arrivals must be within the service window")
        for name in ("orders", "reservation_updates", "seatings", "pos_gaps"):
            events = getattr(self, name)
            if events is not None:
                object.__setattr__(
                    self, name, tuple(sorted(events, key=lambda event: event.observed_at))
                )

    def snapshot_at(self, cutoff: datetime) -> ObservationSnapshot:
        cutoff = utc(cutoff)
        return ObservationSnapshot(
            self.window,
            cutoff,
            tuple(o for o in self.orders if o.observed_at <= cutoff),
            tuple(r for r in self.reservation_updates if r.observed_at <= cutoff),
            None
            if self.seatings is None
            else tuple(s for s in self.seatings if s.observed_at <= cutoff),
            tuple(gap for gap in self.pos_gaps if gap.observed_at <= cutoff),
        )
