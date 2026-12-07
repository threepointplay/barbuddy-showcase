# BarBuddy proprietary source excerpt with omissions. For evaluation only. See NOTICE.md.
# Immutable expected counts and the provider interface. The private UTC, count and bucket
# helpers, forecast quantile type, and remaining contract checks are omitted.
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

BUCKET_DURATION = timedelta(seconds=30)
BUCKET_COUNT = 10
HORIZON = BUCKET_DURATION * BUCKET_COUNT


def bucket_ends(origin: datetime) -> tuple[datetime, ...]:
    return tuple(origin + BUCKET_DURATION * index for index in range(1, BUCKET_COUNT + 1))


@dataclass(frozen=True, slots=True)
class DemandCounts:
    tickets: float
    drinks: tuple[float, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.drinks, tuple) or not all(
            _valid_count(value) for value in (self.tickets, *self.drinks)
        ):
            raise ValueError("Demand counts must be finite nonnegative numbers in immutable rows")


@dataclass(frozen=True, slots=True)
class DemandBucket:
    ends_at: datetime
    counts: DemandCounts

    def __post_init__(self) -> None:
        object.__setattr__(self, "ends_at", utc(self.ends_at))
        if not isinstance(self.counts, DemandCounts):
            raise TypeError("A bucket requires demand counts")


@dataclass(frozen=True, slots=True)
class DemandForecast:
    """Expected counts for (cutoff, cutoff + horizon], valid through the final bucket."""

    generated_at: datetime
    observation_cutoff: datetime
    model_id: str
    model_version: str
    categories: tuple[str, ...]
    buckets: tuple[DemandBucket, ...]
    bucket_duration: timedelta = BUCKET_DURATION
    horizon: timedelta = HORIZON
    quantiles: tuple[ForecastQuantile, ...] = ()

    @property
    def valid_until(self) -> datetime:
        return self.observation_cutoff + self.horizon

    def __post_init__(self) -> None:
        object.__setattr__(self, "generated_at", utc(self.generated_at))
        object.__setattr__(self, "observation_cutoff", utc(self.observation_cutoff))
        if self.bucket_duration != BUCKET_DURATION or self.horizon != HORIZON:
            raise ValueError("Demand forecasts require ten consecutive 30-second buckets")
        if not self.observation_cutoff <= self.generated_at < self.valid_until:
            raise ValueError("Generation time must be within the forecast validity window")
        if any(
            not isinstance(v, str) or not v.strip() for v in (self.model_id, self.model_version)
        ):
            raise ValueError("Model ID and version are required")
        if (
            not isinstance(self.categories, tuple)
            or not self.categories
            or any(not isinstance(name, str) or not name.strip() for name in self.categories)
            or self.categories != tuple(sorted(set(self.categories)))
        ):
            raise ValueError("Demand categories must be nonempty, unique and sorted")
        self._validate_grid(self.buckets)
        # Editorial omission: quantile validation.

    def _validate_grid(self, buckets: tuple[DemandBucket, ...]) -> None:
        if (
            not isinstance(buckets, tuple)
            or any(not isinstance(bucket, DemandBucket) for bucket in buckets)
            or tuple(bucket.ends_at for bucket in buckets) != bucket_ends(self.observation_cutoff)
            or any(len(bucket.counts.drinks) != len(self.categories) for bucket in buckets)
        ):
            raise ValueError("Demand buckets must match the ordered forecast grid and categories")


class ForecastProvider(Protocol):
    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        """Generate expectations from already observable inputs."""
        ...
