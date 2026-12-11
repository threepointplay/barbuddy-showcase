"""Shared demand schema and framework-independent runtime contract."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import isfinite
from types import MappingProxyType
from typing import TYPE_CHECKING, Protocol

from barbuddy.catalog import DrinkCatalog

from .observations import utc

if TYPE_CHECKING:
    from .features import FeatureFrame

BUCKET_DURATION = timedelta(seconds=30)
BUCKET_COUNT = 10
HORIZON = BUCKET_DURATION * BUCKET_COUNT


def bucket_ends(origin: datetime) -> tuple[datetime, ...]:
    return tuple(origin + BUCKET_DURATION * index for index in range(1, BUCKET_COUNT + 1))


@dataclass(frozen=True, slots=True)
class DrinkFamilies:
    """Derive categories from preparation family and equipment requirements."""

    catalog: DrinkCatalog = field(repr=False)
    categories: tuple[str, ...] = field(init=False)
    by_definition: Mapping[str, str] = field(init=False, repr=False, compare=False)
    _indices: Mapping[str, int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        labels = {}
        signatures = {}
        for definition in self.catalog.definitions:
            prep = definition.preparation
            equipment = tuple(sorted(prep.required_equipment_kinds))
            mode = "unattended" if prep.estimated_unattended_seconds is not None else "manual"
            label = prep.family
            if equipment:
                label = f"{label}[{mode}:{','.join(equipment)}]"
            signature = (prep.family, mode, equipment)
            if signatures.setdefault(label, signature) != signature:
                raise ValueError(f"Ambiguous demand category: {label}")
            labels[definition.id] = label
        categories = tuple(sorted(signatures))
        if not categories:
            raise ValueError("At least one catalog entry is required")
        indices = {name: index for index, name in enumerate(categories)}
        object.__setattr__(self, "categories", categories)
        object.__setattr__(self, "by_definition", MappingProxyType(labels))
        object.__setattr__(
            self,
            "_indices",
            MappingProxyType({key: indices[label] for key, label in labels.items()}),
        )

    def index(self, definition_id: str) -> int:
        return self._indices[definition_id]


def _valid_count(value: float) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 <= value
        and isfinite(value)
    )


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
class ForecastQuantile:
    probability: float
    buckets: tuple[DemandBucket, ...]

    def __post_init__(self) -> None:
        if not _valid_count(self.probability) or not 0 < self.probability < 1:
            raise ValueError("Quantile probabilities must be between zero and one")
        if not isinstance(self.buckets, tuple):
            raise TypeError("Quantile buckets must be a tuple")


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
        if not isinstance(self.quantiles, tuple) or any(
            not isinstance(q, ForecastQuantile) for q in self.quantiles
        ):
            raise TypeError("Forecast quantiles must be a tuple of ForecastQuantile values")
        probabilities = tuple(q.probability for q in self.quantiles)
        if probabilities != tuple(sorted(set(probabilities))):
            raise ValueError("Forecast quantiles must have unique increasing probabilities")
        for quantile in self.quantiles:
            self._validate_grid(quantile.buckets)
        for lower, upper in zip(self.quantiles, self.quantiles[1:]):
            for low, high in zip(lower.buckets, upper.buckets, strict=True):
                if low.counts.tickets > high.counts.tickets or any(
                    a > b for a, b in zip(low.counts.drinks, high.counts.drinks, strict=True)
                ):
                    raise ValueError("Forecast quantiles must be nondecreasing for each count")

    def _validate_grid(self, buckets: tuple[DemandBucket, ...]) -> None:
        if (
            not isinstance(buckets, tuple)
            or any(not isinstance(bucket, DemandBucket) for bucket in buckets)
            or tuple(bucket.ends_at for bucket in buckets) != bucket_ends(self.observation_cutoff)
            or any(len(bucket.counts.drinks) != len(self.categories) for bucket in buckets)
        ):
            raise ValueError("Demand buckets must match the ordered forecast grid and categories")


class ForecastProvider(Protocol):
    def predict(self, features: "FeatureFrame", *, generated_at: datetime) -> DemandForecast:
        """Generate expectations from already observable inputs."""
        ...


@dataclass(frozen=True, slots=True)
class ForecastComputation:
    """A contract forecast plus aggregate diagnostics about its raw estimates."""

    forecast: DemandForecast
    negative_values_clipped: int
    raw_counts: tuple[tuple[float, ...], ...] | None = field(
        default=None, compare=False, repr=False
    )
