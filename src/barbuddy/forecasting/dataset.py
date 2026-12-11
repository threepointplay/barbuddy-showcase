"""Offline labels and chronological, whole-shift experimental partitions."""

from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol, Self

from .contract import (
    HORIZON,
    DemandBucket,
    DemandCounts,
    DrinkFamilies,
    ForecastProvider,
    bucket_ends,
)
from .features import DEFAULT_FEATURE_CONFIG, FeatureConfig, FeatureFrame, extract_features
from .observations import ObservationHistory, ServiceWindow, utc


@dataclass(frozen=True, slots=True)
class ForecastExample:
    features: FeatureFrame
    targets: tuple[DemandBucket, ...]

    @property
    def origin(self) -> datetime:
        return self.features.cutoff


@dataclass(frozen=True, slots=True)
class ShiftDataset:
    shift_id: str
    window: ServiceWindow
    regime: str | None
    examples: tuple[ForecastExample, ...]


class _Shift(Protocol):
    @property
    def shift_id(self) -> str: ...

    @property
    def window(self) -> ServiceWindow: ...

    @property
    def regime(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class DatasetSplit[ShiftT: _Shift]:
    train: tuple[ShiftT, ...]
    validation: tuple[ShiftT, ...]
    test: tuple[ShiftT, ...]


class TrainableForecastProvider(ForecastProvider, Protocol):
    def fit(self, training: tuple[ForecastExample, ...]) -> Self:
        """Fit model and preprocessing using only the supplied training examples."""
        ...

    def save(self, path: Path) -> None: ...

    @classmethod
    def load(cls, path: Path) -> Self: ...


def realized_demand(
    history: ObservationHistory, families: DrinkFamilies, origin: datetime
) -> tuple[DemandBucket, ...]:
    """Count arrivals in (origin, origin + 5 min] for a complete in-service horizon."""
    origin = utc(origin)
    ends = bucket_ends(origin)
    if origin < history.window.opens_at or ends[-1] > history.window.closes_at:
        raise ValueError("Realized demand requires a complete horizon within service hours")
    if any(gap.overlaps(origin, ends[-1]) for gap in history.pos_gaps):
        raise ValueError("Realized demand requires complete POS coverage")
    tickets = [0] * len(ends)
    drinks = [[0] * len(families.categories) for _ in ends]
    for order in history.orders:
        if origin < order.arrived_at <= ends[-1]:
            index = bisect_left(ends, order.arrived_at)
            tickets[index] += 1
            for definition_id in order.definition_ids:
                drinks[index][families.index(definition_id)] += 1
    return tuple(
        DemandBucket(end, DemandCounts(count, tuple(mix)))
        for end, count, mix in zip(ends, tickets, drinks, strict=True)
    )


def build_shift_dataset(
    shift_id: str,
    history: ObservationHistory,
    families: DrinkFamilies,
    *,
    regime: str | None = None,
    origin_step: timedelta = timedelta(seconds=30),
    feature_config: FeatureConfig = DEFAULT_FEATURE_CONFIG,
) -> ShiftDataset:
    """Sample an opening-anchored grid and omit origins with censored targets."""
    if not shift_id or origin_step <= timedelta(0):
        raise ValueError("An identified shift and positive origin spacing are required")
    origin = history.window.opens_at
    last = history.window.closes_at - HORIZON
    examples = []
    while origin <= last:
        if not any(gap.overlaps(origin, origin + HORIZON) for gap in history.pos_gaps):
            features = extract_features(history.snapshot_at(origin), families, feature_config)
            examples.append(ForecastExample(features, realized_demand(history, families, origin)))
        if last - origin < origin_step:
            break
        origin += origin_step
    return ShiftDataset(shift_id, history.window, regime, tuple(examples))


def split_shifts[ShiftT: _Shift](
    shifts: Iterable[ShiftT],
    *,
    validation_fraction: float = 0.2,
    test_fraction: float = 0.2,
    held_out_regimes: frozenset[str] = frozenset(),
) -> DatasetSplit[ShiftT]:
    """Keep overlapping service windows together and hold out a chronological test suffix."""
    if not 0 < validation_fraction < 1 or not 0 < test_fraction < 1:
        raise ValueError("Validation and test fractions must lie between zero and one")
    if validation_fraction + test_fraction >= 1:
        raise ValueError("Validation and test fractions must leave room for training")
    ordered = sorted(shifts, key=lambda s: (s.window.opens_at, s.shift_id))
    if len({shift.shift_id for shift in ordered}) != len(ordered):
        raise ValueError("Shift identities must be unique")
    if held_out_regimes - {shift.regime for shift in ordered}:
        raise ValueError("Each held-out regime must be present")

    groups: list[list[ShiftT]] = []
    group_end = None
    for shift in ordered:
        if group_end is None or shift.window.opens_at >= group_end:
            groups.append([])
            group_end = shift.window.closes_at
        groups[-1].append(shift)
        group_end = max(group_end, shift.window.closes_at)

    test_from = len(groups) - max(1, int(len(groups) * test_fraction))
    for index, group in enumerate(groups):
        if any(shift.regime in held_out_regimes for shift in group):
            test_from = min(test_from, index)
            break
    validation_from = test_from - max(1, int(len(groups) * validation_fraction))
    if validation_from < 1:
        raise ValueError("Need enough earlier shift groups for both training and validation")
    return DatasetSplit(
        tuple(shift for group in groups[:validation_from] for shift in group),
        tuple(shift for group in groups[validation_from:test_from] for shift in group),
        tuple(shift for group in groups[test_from:] for shift in group),
    )
