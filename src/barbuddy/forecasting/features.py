"""One temporal representation for both tabular and sequential predictors."""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import cos, sin, tau

from .contract import BUCKET_DURATION, DemandCounts, DrinkFamilies, bucket_ends
from .observations import ObservationSnapshot, ServiceWindow


@dataclass(frozen=True, slots=True)
class FeatureConfig:
    history_bucket_seconds: int = 30
    lookback_seconds: tuple[int, ...] = (60, 120, 300)

    def __post_init__(self) -> None:
        step = self.history_bucket_seconds
        if (
            type(step) is not int
            or step < 1
            or not isinstance(self.lookback_seconds, tuple)
            or not self.lookback_seconds
            or any(type(w) is not int or w < 1 or w % step for w in self.lookback_seconds)
            or self.lookback_seconds != tuple(sorted(set(self.lookback_seconds)))
        ):
            raise ValueError("Lookbacks must be unique increasing multiples of the history bucket")


DEFAULT_FEATURE_CONFIG = FeatureConfig()


@dataclass(frozen=True, slots=True)
class RecentBucket:
    ends_at: datetime
    observed_seconds: float
    counts: DemandCounts
    seated_covers: int
    pos_observed: bool = True
    reserved_covers_at_start: int = 0


@dataclass(frozen=True, slots=True)
class RecentDemand:
    lookback_seconds: int
    observed_seconds: float
    counts: DemandCounts
    seated_covers: int

    @property
    def mean_ticket_size(self) -> float:
        return sum(self.counts.drinks) / self.counts.tickets if self.counts.tickets else 0.0


@dataclass(frozen=True, slots=True)
class UpcomingBucket:
    ends_at: datetime
    open_seconds: float
    reservations: int
    reserved_covers: int
    time_sin: float = 0.0
    time_cos: float = 0.0


@dataclass(frozen=True, slots=True)
class FeatureFrame:
    cutoff: datetime
    categories: tuple[str, ...]
    time_sin: float
    time_cos: float
    weekday: int
    seating_observed: bool
    history: tuple[RecentBucket, ...]
    recent: tuple[RecentDemand, ...]
    ticket_rate_change_per_minute: float
    upcoming: tuple[UpcomingBucket, ...]
    observed_history: tuple[RecentBucket, ...] = ()
    service_window: ServiceWindow | None = None
    statistical_history: tuple[RecentBucket, ...] = ()

    def tabular(self) -> dict[str, float]:
        """Return a deterministic numeric row without timestamps or shift identifiers."""
        row = {"time_sin": self.time_sin, "time_cos": self.time_cos}
        row.update({f"weekday_{day}": float(day == self.weekday) for day in range(7)})
        row["seating_observed"] = float(self.seating_observed)
        row["ticket_rate_change_per_minute"] = self.ticket_rate_change_per_minute
        for window in self.recent:
            seconds = window.lookback_seconds
            row[f"observed_seconds_{seconds}"] = window.observed_seconds
            row[f"tickets_{seconds}"] = window.counts.tickets
            row[f"drinks_{seconds}"] = sum(window.counts.drinks)
            row[f"mean_ticket_size_{seconds}"] = window.mean_ticket_size
            row[f"seated_covers_{seconds}"] = float(window.seated_covers)
            for category, count in zip(self.categories, window.counts.drinks, strict=True):
                row[f"drinks_{seconds}/{category}"] = count
        for index, bucket in enumerate(self.upcoming, start=1):
            row[f"open_seconds_{index}"] = bucket.open_seconds
            row[f"reservations_{index}"] = float(bucket.reservations)
            row[f"reserved_covers_{index}"] = float(bucket.reserved_covers)
        return row


def _open_seconds(window: ServiceWindow, start: datetime, end: datetime) -> float:
    return max(0.0, (min(window.closes_at, end) - max(window.opens_at, start)).total_seconds())


def _clock_cycle(local: datetime) -> tuple[float, float]:
    clock_seconds = local.hour * 3600 + local.minute * 60 + local.second + local.microsecond / 1e6
    angle = tau * clock_seconds / 86400
    return sin(angle), cos(angle)


def _recent(history: tuple[RecentBucket, ...], seconds: int, category_count: int) -> RecentDemand:
    observed = tuple(bucket for bucket in history if bucket.pos_observed)
    return RecentDemand(
        seconds,
        sum(b.observed_seconds for b in observed),
        DemandCounts(
            sum(b.counts.tickets for b in observed),
            tuple(sum(b.counts.drinks[i] for b in observed) for i in range(category_count)),
        ),
        sum(b.seated_covers for b in history),
    )


def _past_buckets(
    snapshot: ObservationSnapshot,
    families: DrinkFamilies,
    step: timedelta,
    count: int,
    *,
    by_report_time: bool = False,
) -> tuple[RecentBucket, ...]:
    start = snapshot.cutoff - count * step
    ends = tuple(start + i * step for i in range(1, count + 1))
    tickets = [0] * count
    drinks = [[0] * len(families.categories) for _ in ends]
    covers = [0] * count
    earliest = max(start, snapshot.window.opens_at) if by_report_time else start
    for order in snapshot.orders:
        at = order.observed_at if by_report_time else order.arrived_at
        if at > earliest:
            index = bisect_left(ends, at)
            tickets[index] += 1
            for definition_id in order.definition_ids:
                drinks[index][families.index(definition_id)] += 1
    for seating in snapshot.seatings or ():
        if seating.observed_at > earliest:
            covers[bisect_left(ends, seating.observed_at)] += seating.party_size
    return tuple(
        RecentBucket(
            end,
            _open_seconds(snapshot.window, end - step, end),
            DemandCounts(ticket, tuple(mix)),
            size,
            not any(gap.overlaps(end - step, end) for gap in snapshot.pos_gaps),
        )
        for end, ticket, mix, size in zip(ends, tickets, drinks, covers, strict=True)
    )


def reported_history(
    snapshot: ObservationSnapshot, families: DrinkFamilies, steps: int
) -> tuple[RecentBucket, ...]:
    """Bin reports by when the feed exposed them. Pre-open rows are empty padding."""
    if type(steps) is not int or steps < 1:
        raise ValueError("History needs a positive number of 30-second steps")
    return _past_buckets(snapshot, families, BUCKET_DURATION, steps, by_report_time=True)


def _upcoming(snapshot: ObservationSnapshot) -> tuple[UpcomingBucket, ...]:
    ends = bucket_ends(snapshot.cutoff)
    counts = [0] * len(ends)
    covers = [0] * len(ends)
    for booking in snapshot.pending_reservations:
        if snapshot.cutoff < booking.scheduled_at <= ends[-1]:
            index = bisect_left(ends, booking.scheduled_at)
            counts[index] += 1
            covers[index] += booking.party_size
    return tuple(
        UpcomingBucket(
            end,
            _open_seconds(snapshot.window, end - BUCKET_DURATION, end),
            count,
            size,
            *_clock_cycle(end.astimezone(snapshot.window.timezone)),
        )
        for end, count, size in zip(ends, counts, covers, strict=True)
    )


def extract_features(
    snapshot: ObservationSnapshot,
    families: DrinkFamilies,
    config: FeatureConfig = DEFAULT_FEATURE_CONFIG,
) -> FeatureFrame:
    """Use only records visible at cutoff, with bins open on the left and closed on the right."""
    local = snapshot.cutoff.astimezone(snapshot.window.timezone)
    time_sin, time_cos = _clock_cycle(local)
    step = config.history_bucket_seconds
    shortest, longest = config.lookback_seconds[0], config.lookback_seconds[-1]
    short_bins = shortest // step
    history = _past_buckets(
        snapshot, families, timedelta(seconds=step), max(2 * shortest, longest) // step
    )
    recent = tuple(
        _recent(history[-(seconds // step) :], seconds, len(families.categories))
        for seconds in config.lookback_seconds
    )
    latest = recent[0]
    previous = _recent(history[-2 * short_bins : -short_bins], shortest, len(families.categories))
    rate_change = 0.0
    if latest.observed_seconds and previous.observed_seconds:
        rate_change = 60 * (
            latest.counts.tickets / latest.observed_seconds
            - previous.counts.tickets / previous.observed_seconds
        )
    return FeatureFrame(
        snapshot.cutoff,
        families.categories,
        time_sin,
        time_cos,
        local.weekday(),
        snapshot.seatings is not None,
        history,
        recent,
        rate_change,
        _upcoming(snapshot),
        service_window=snapshot.window,
    )
