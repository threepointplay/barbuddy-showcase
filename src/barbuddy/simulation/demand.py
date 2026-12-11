"""Seeded synthetic restaurant demand and its point-in-time observations."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from math import isfinite
from random import Random

from barbuddy.catalog import DrinkCatalog
from barbuddy.domain import Ticket
from barbuddy.forecasting.observations import (
    ObservationHistory,
    PosOrder,
    ReservationStatus,
    ReservationUpdate,
    Seating,
    ServiceWindow,
)

from .workload import MenuChoice, _make_ticket, _weight_check


@dataclass(frozen=True, slots=True)
class VenueConfig:
    venue_id: str = "sample-restaurant"
    timezone: tzinfo = UTC
    opening: time = time(17)
    closing: time = time(23)
    observe_seating: bool = True

    def __post_init__(self) -> None:
        if self.opening.tzinfo or self.closing.tzinfo or self.opening == self.closing:
            raise ValueError("Opening and closing must be distinct local clock times")

    def service_window(self, service_date: date) -> ServiceWindow:
        closing_date = service_date + timedelta(days=self.closing < self.opening)
        return ServiceWindow(
            self.venue_id,
            datetime.combine(service_date, self.opening, self.timezone),
            datetime.combine(closing_date, self.closing, self.timezone),
            self.timezone,
        )


@dataclass(frozen=True, slots=True)
class Surge:
    """Extra party intensities per hour, with a start fraction and jitter in minutes."""

    start_fraction: float
    duration_minutes: float
    walkins_per_hour: float = 0
    reservations_per_hour: float = 0
    jitter_minutes: float = 0
    gradual: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.start_fraction < 1 or not 0 < self.duration_minutes < float("inf"):
            raise ValueError("A surge requires a start inside service and positive duration")
        values = (self.walkins_per_hour, self.reservations_per_hour, self.jitter_minutes)
        if any(not isfinite(value) or value < 0 for value in values):
            raise ValueError("Surge rates and jitter must be finite and nonnegative")


def _validate_range(bounds: tuple[float, float]) -> None:
    low, high = bounds
    if not 0 <= low <= high or not isfinite(high):
        raise ValueError("Ranges must be finite, ordered and nonnegative")


@dataclass(frozen=True, slots=True)
class PartyBehavior:
    """Delay ranges in stated units and optional shared round participation."""

    sizes: tuple[tuple[int, float], ...] = ((1, 1), (2, 6), (3, 2), (4, 4), (6, 2), (8, 1))
    booking_lead_hours: tuple[float, float] = (1, 72)
    cancellation_notice_minutes: tuple[float, float] = (3, 75)
    lateness_minutes: tuple[float, float] = (2, 18)
    no_show_grace_minutes: float = 20
    cancellation_probability: float = 0.06
    no_show_probability: float = 0.05
    late_probability: float = 0.15
    initial_order_minutes: tuple[float, float] = (0.5, 4.0)
    repeat_order_minutes: tuple[float, float] = (14, 42)
    initial_drink_probability: float = 0.87
    repeat_drink_probability: float = 0.66
    repeat_round_probability: float = 0.55
    max_repeat_rounds: int = 2
    party_preference_probability: float = 0.50
    reserved_initial_order_minutes: tuple[float, float] | None = None
    front_loaded_initial_delay: bool = False
    shared_participation: float = 0.0
    repeat_taper_minutes: float = 0.0
    repeat_requires_order: bool = False

    def __post_init__(self) -> None:
        _weight_check(tuple(weight for _, weight in self.sizes))
        if any(type(size) is not int or size < 1 for size, _ in self.sizes):
            raise ValueError("Party sizes must be positive integers")
        for bounds in (
            self.booking_lead_hours,
            self.cancellation_notice_minutes,
            self.lateness_minutes,
            self.initial_order_minutes,
            self.repeat_order_minutes,
        ):
            _validate_range(bounds)
        if self.reserved_initial_order_minutes is not None:
            _validate_range(self.reserved_initial_order_minutes)
        if not 0 <= self.repeat_taper_minutes < float("inf"):
            raise ValueError("The closing taper must be finite and nonnegative")
        if not 0 <= self.no_show_grace_minutes < float("inf"):
            raise ValueError("No-show grace must be finite and nonnegative")
        if type(self.max_repeat_rounds) is not int or self.max_repeat_rounds < 0:
            raise ValueError("Maximum repeat rounds must be a nonnegative integer")
        statuses = (self.cancellation_probability, self.no_show_probability, self.late_probability)
        other = (
            self.initial_drink_probability,
            self.repeat_drink_probability,
            self.repeat_round_probability,
            self.party_preference_probability,
            self.shared_participation,
        )
        if any(not 0 <= p <= 1 for p in (*statuses, *other)) or sum(statuses) > 1:
            raise ValueError("Probabilities must be in [0, 1] with disjoint reservation outcomes")


@dataclass(frozen=True, slots=True)
class DemandProfile:
    """Piecewise-constant party rates and configurable service and preference variation."""

    name: str = "typical-dinner"
    walkins_per_hour: float = 12
    reservations_per_hour: float = 10
    bands: tuple[tuple[float, float], ...] = ((0, 0.55), (0.23, 1.55), (0.57, 1.10), (0.84, 0.53))
    weekday_multipliers: tuple[float, ...] = (0.72, 0.8, 0.88, 1, 1.12, 1.24, 0.88)
    shift_activity_range: tuple[float, float] = (0.8, 1.2)
    shift_preference_range: tuple[float, float] = (0.65, 1.35)
    surges: tuple[Surge, ...] = ()
    menu: tuple[MenuChoice, ...] = ()
    behavior: PartyBehavior = PartyBehavior()

    def __post_init__(self) -> None:
        starts = tuple(start for start, _ in self.bands)
        if (
            not starts
            or starts[0] != 0
            or not all(0 <= start < 1 for start in starts)
            or starts != tuple(sorted(set(starts)))
        ):
            raise ValueError("Demand bands must have increasing start fractions beginning at zero")
        if not self.name.strip() or len(self.weekday_multipliers) != 7:
            raise ValueError("A profile requires a name and seven weekday multipliers")
        rates = (self.walkins_per_hour, self.reservations_per_hour)
        values = (*rates, *self.weekday_multipliers, *(rate for _, rate in self.bands))
        if any(not isfinite(value) or value < 0 for value in values):
            raise ValueError("Rates and multipliers must be finite and nonnegative")
        _validate_range(self.shift_activity_range)
        _validate_range(self.shift_preference_range)
        if not self.shift_preference_range[0]:
            raise ValueError("Shift preference multipliers must be positive")


@dataclass(frozen=True, slots=True)
class ReservationOutcome:
    """Private simulation truth. Predictors only receive timestamped updates."""

    reservation_id: str
    status: ReservationStatus
    seated_at: datetime | None


@dataclass(frozen=True, slots=True)
class PartyActivity:
    """Private seating-to-order linkage for offline analysis."""

    seated_at: datetime
    order_times: tuple[datetime, ...]
    reservation_id: str | None


@dataclass(frozen=True, slots=True)
class SurgeInterval:
    """Private simulation truth after arrival-surge jitter and service clipping."""

    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class SyntheticShift:
    shift_id: str
    service_date: date
    seed: int
    venue: VenueConfig
    profile: DemandProfile
    trace: tuple[Ticket, ...]
    observations: ObservationHistory
    reservation_outcomes: tuple[ReservationOutcome, ...]
    generator_version: str = "1"
    party_activity: tuple[PartyActivity, ...] = ()
    surge_intervals: tuple[SurgeInterval, ...] = ()

    @property
    def window(self) -> ServiceWindow:
        return self.observations.window

    @property
    def regime(self) -> str:
        return self.profile.name


def _poisson_times(
    rng: Random, start: datetime, end: datetime, parties_per_hour: float
) -> Iterator[datetime]:
    """Draw exponential gaps in seconds within a half-open segment."""
    rate = parties_per_hour / 3600
    if not isfinite(rate):
        raise ValueError("Combined demand rates must be finite")
    if rate <= 0 or start >= end:
        return
    duration = (end - start).total_seconds()
    offset = rng.expovariate(rate)
    while offset < duration:
        instant = start + timedelta(seconds=offset)
        if instant < end:
            yield instant
        offset += rng.expovariate(rate)


def _party_times(
    rng: Random,
    window: ServiceWindow,
    profile: DemandProfile,
    weekday: int,
    *,
    random_bookings: bool,
    surge_intervals: list[SurgeInterval],
) -> Iterator[tuple[datetime, bool, None]]:
    duration = window.closes_at - window.opens_at
    activity = rng.uniform(*profile.shift_activity_range) * profile.weekday_multipliers[weekday]
    band_ends = (*(start for start, _ in profile.bands[1:]), 1.0)
    for (start, multiplier), end in zip(profile.bands, band_ends, strict=True):
        opens = window.opens_at + duration * start
        closes = window.opens_at + duration * end
        for reserved, rate in (
            (False, profile.walkins_per_hour),
            (True, profile.reservations_per_hour),
        ):
            if not reserved or random_bookings:
                for at in _poisson_times(rng, opens, closes, rate * multiplier * activity):
                    yield at, reserved, None
    for surge in profile.surges:
        jitter = timedelta(minutes=rng.uniform(-surge.jitter_minutes, surge.jitter_minutes))
        start = max(window.opens_at, window.opens_at + duration * surge.start_fraction + jitter)
        end = min(window.closes_at, start + timedelta(minutes=surge.duration_minutes))
        if (
            start < end
            and activity
            and (surge.walkins_per_hour or (random_bookings and surge.reservations_per_hour))
        ):
            surge_intervals.append(SurgeInterval(start, end))
        for reserved, rate in (
            (False, surge.walkins_per_hour),
            (True, surge.reservations_per_hour),
        ):
            if not reserved or random_bookings:
                for at in _poisson_times(rng, start, end, rate * activity):
                    if not surge.gradual or rng.random() < 1 - abs(
                        2 * (at - start) / (end - start) - 1
                    ):
                        yield at, reserved, None


def _reservation(
    rng: Random, booking: ReservationUpdate, closes: datetime, behavior: PartyBehavior
) -> tuple[ReservationUpdate, ReservationOutcome]:
    scheduled = booking.scheduled_at
    roll = rng.random()
    cancel, miss, late = (
        behavior.cancellation_probability,
        behavior.no_show_probability,
        behavior.late_probability,
    )
    if roll < cancel:
        notice = scheduled - timedelta(minutes=rng.uniform(*behavior.cancellation_notice_minutes))
        update = replace(
            booking,
            observed_at=max(booking.observed_at, notice),
            status=ReservationStatus.CANCELLED,
        )
        return update, ReservationOutcome(booking.reservation_id, update.status, None)
    seated = scheduled
    if cancel + miss <= roll < cancel + miss + late:
        seated += timedelta(minutes=rng.uniform(*behavior.lateness_minutes))
    if roll < cancel + miss or seated >= closes:
        confirmed = min(closes, scheduled + timedelta(minutes=behavior.no_show_grace_minutes))
        if seated >= closes:
            confirmed = closes
        update = replace(booking, observed_at=confirmed, status=ReservationStatus.NO_SHOW)
        return update, ReservationOutcome(booking.reservation_id, update.status, None)
    update = replace(booking, observed_at=seated, status=ReservationStatus.SEATED)
    return update, ReservationOutcome(booking.reservation_id, update.status, seated)


def _rounds(
    rng: Random,
    seated: datetime,
    closes: datetime,
    size: int,
    menu: tuple[MenuChoice, ...],
    weights: tuple[float, ...],
    behavior: PartyBehavior,
    *,
    reserved: bool,
) -> Iterator[tuple[datetime, tuple[MenuChoice, ...]]]:
    favorite = rng.choices(menu, weights)[0]
    low, high = (
        behavior.reserved_initial_order_minutes
        if reserved and behavior.reserved_initial_order_minutes is not None
        else behavior.initial_order_minutes
    )
    delay = (
        rng.triangular(low, high, low)
        if behavior.front_loaded_initial_delay
        else rng.uniform(low, high)
    )
    at = seated + timedelta(minutes=delay)
    for index in range(1 + behavior.max_repeat_rounds):
        if at >= closes:
            break
        probability = behavior.initial_drink_probability
        if index:
            probability = behavior.repeat_drink_probability
            if behavior.repeat_taper_minutes:
                probability *= min(
                    1.0, (closes - at).total_seconds() / (60 * behavior.repeat_taper_minutes)
                )
        if behavior.shared_participation:
            shared = rng.random()
            count = sum(
                (shared if rng.random() < behavior.shared_participation else rng.random())
                < probability
                for _ in range(size)
            )
        else:
            count = sum(rng.random() < probability for _ in range(size))
        if count:
            items = tuple(
                favorite
                if rng.random() < behavior.party_preference_probability
                else rng.choices(menu, weights)[0]
                for _ in range(count)
            )
            yield at, items
        if (
            index == behavior.max_repeat_rounds
            or (behavior.repeat_requires_order and not count)
            or rng.random() >= behavior.repeat_round_probability
        ):
            break
        at += timedelta(minutes=rng.uniform(*behavior.repeat_order_minutes))


def generate_shift(
    catalog: DrinkCatalog,
    service_date: date,
    *,
    seed: int,
    venue: VenueConfig = VenueConfig(),
    profile: DemandProfile = DemandProfile(),
    bookings: tuple[ReservationUpdate, ...] | None = None,
) -> SyntheticShift:
    """Create a simulator-ready shift. Explicit bookings replace generated reservation arrivals."""
    window = venue.service_window(service_date)
    provided = bookings or ()
    if any(
        b.status is not ReservationStatus.BOOKED
        or b.observed_at > b.scheduled_at
        or not window.opens_at <= b.scheduled_at < window.closes_at
        for b in provided
    ) or len({b.reservation_id for b in provided}) != len(provided):
        raise ValueError(
            "Explicit bookings must be unique, announced on time and scheduled within service"
        )
    menu = profile.menu or tuple(MenuChoice(item.id) for item in catalog.definitions)
    for choice in menu:
        catalog.get(choice.definition_id)
    _weight_check(tuple(choice.weight for choice in menu))
    rng = Random(seed)
    weights = tuple(choice.weight * rng.uniform(*profile.shift_preference_range) for choice in menu)
    _weight_check(weights)
    sizes, size_weights = zip(*profile.behavior.sizes, strict=True)
    surge_intervals: list[SurgeInterval] = []
    party_times: list[tuple[datetime, bool, ReservationUpdate | None]] = list(
        _party_times(
            rng,
            window,
            profile,
            service_date.weekday(),
            random_bookings=bookings is None,
            surge_intervals=surge_intervals,
        )
    )
    party_times.extend(
        (b.scheduled_at, True, b) for b in sorted(provided, key=lambda b: b.reservation_id)
    )
    party_times.sort(key=lambda party: (party[0], party[1]))
    behavior = profile.behavior
    updates, outcomes, seatings, orders = [], [], [], []
    party_activity = []
    for at, reserved, booking in party_times:
        size = booking.party_size if booking is not None else rng.choices(sizes, size_weights)[0]
        reservation_id = None
        seated = at
        if reserved:
            if booking is None:
                reservation_id = f"reservation-{rng.getrandbits(128):032x}"
                booked_at = at - timedelta(hours=rng.uniform(*behavior.booking_lead_hours))
                booking = ReservationUpdate(reservation_id, booked_at, at, size)
            update, outcome = _reservation(rng, booking, window.closes_at, behavior)
            updates.extend((booking, update))
            outcomes.append(outcome)
            reservation_id, seated = outcome.reservation_id, outcome.seated_at
        if seated is not None:
            seatings.append(Seating(seated, size, reservation_id))
            rounds = tuple(
                _rounds(
                    rng, seated, window.closes_at, size, menu, weights, behavior, reserved=reserved
                )
            )
            orders.extend(rounds)
            party_activity.append(
                PartyActivity(seated, tuple(at for at, _ in rounds), reservation_id)
            )

    shift_id = f"{venue.venue_id}/{service_date.isoformat()}/{profile.name}/{seed}"
    orders.sort(key=lambda order: order[0])
    trace = tuple(
        _make_ticket(f"{shift_id}/ticket-{i:06}", at, items)
        for i, (at, items) in enumerate(orders, start=1)
    )
    observations = ObservationHistory(
        window,
        tuple(
            PosOrder(at, at, tuple(item.definition_id for item in items)) for at, items in orders
        ),
        tuple(updates),
        tuple(seatings) if venue.observe_seating else None,
    )
    uses_new_mechanisms = (
        behavior.reserved_initial_order_minutes is not None
        or behavior.front_loaded_initial_delay
        or behavior.shared_participation
        or behavior.repeat_taper_minutes
        or behavior.repeat_requires_order
        or any(surge.gradual for surge in profile.surges)
    )
    return SyntheticShift(
        shift_id,
        service_date,
        seed,
        venue,
        profile,
        trace,
        observations,
        tuple(outcomes),
        generator_version="2" if uses_new_mechanisms else "1",
        party_activity=tuple(party_activity),
        surge_intervals=tuple(surge_intervals),
    )
