"""Fit and serve independent-shift count models through the common forecast contract."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Self

import joblib
import numpy as np
from numpy.typing import NDArray

from .contract import BUCKET_DURATION, DemandBucket, DemandCounts, DemandForecast, DrinkFamilies
from .dataset import ShiftDataset, build_shift_dataset
from .features import FeatureFrame, RecentBucket, extract_features, reported_history
from .observations import ObservationHistory, ObservationSnapshot, ReservationStatus

type Counts = NDArray[np.float64]
STEP_SECONDS = BUCKET_DURATION.total_seconds()


def shift_history(
    snapshot: ObservationSnapshot, families: DrinkFamilies
) -> tuple[RecentBucket, ...]:
    """Cover the current service only. Recover bookings as known at each bucket start."""
    elapsed = snapshot.cutoff - snapshot.window.opens_at
    steps, partial = divmod(max(elapsed, timedelta(0)), BUCKET_DURATION)
    if not (steps or partial):
        return ()
    rows = reported_history(snapshot, families, steps + bool(partial))
    updates = iter(sorted(snapshot.reservation_updates, key=lambda event: event.observed_at))
    update = next(updates, None)
    pending = {}
    result = []
    for row in rows:
        start = row.ends_at - BUCKET_DURATION
        while update is not None and update.observed_at <= start:
            if update.status is ReservationStatus.BOOKED:
                pending[update.reservation_id] = update
            else:
                pending.pop(update.reservation_id, None)
            update = next(updates, None)
        covers = sum(
            r.party_size for r in pending.values() if start < r.scheduled_at <= row.ends_at
        )
        result.append(replace(row, reserved_covers_at_start=covers) if covers else row)
    return tuple(result)


def statistical_frame(snapshot: ObservationSnapshot, families: DrinkFamilies) -> FeatureFrame:
    return replace(
        extract_features(snapshot, families), statistical_history=shift_history(snapshot, families)
    )


def build_statistical_shift(
    shift_id: str,
    history: ObservationHistory,
    families: DrinkFamilies,
    *,
    origin_step: timedelta = BUCKET_DURATION,
    regime: str | None = None,
    neural_steps: int = 0,
) -> ShiftDataset:
    """Share immutable as-of rows on aligned grids with continuous POS coverage."""
    shift = build_shift_dataset(shift_id, history, families, origin_step=origin_step, regime=regime)
    if not shift.examples:
        return shift
    shared = not history.pos_gaps and origin_step % BUCKET_DURATION == timedelta(0)
    if shared:
        last = history.snapshot_at(shift.examples[-1].origin)
        rows = shift_history(last, families)
        neural_rows = (
            reported_history(last, families, len(rows) + neural_steps) if neural_steps else ()
        )
    examples = []
    for example in shift.examples:
        steps = (example.origin - history.window.opens_at) // BUCKET_DURATION
        if shared:
            prefix = rows[:steps]
            neural = neural_rows[steps : steps + neural_steps]
        else:
            snapshot = history.snapshot_at(example.origin)
            prefix = shift_history(snapshot, families)
            neural = reported_history(snapshot, families, neural_steps) if neural_steps else ()
        examples.append(
            replace(
                example,
                features=replace(
                    example.features, statistical_history=prefix, observed_history=neural
                ),
            )
        )
    return replace(shift, examples=tuple(examples))


def history_counts(rows: tuple[RecentBucket, ...], channels: int) -> Counts:
    """Missing and partial bins are unknown full-bucket counts."""
    return np.asarray(
        [
            [row.counts.tickets, *row.counts.drinks]
            if row.pos_observed and row.observed_seconds == STEP_SECONDS
            else [np.nan] * channels
            for row in rows
        ],
        dtype=np.float64,
    ).reshape(-1, channels)


def expected_forecast(
    model: str, frame: FeatureFrame, at: datetime, rates: Counts
) -> DemandForecast:
    """Apply scheduled exposure to nonnegative full-bucket means."""
    return DemandForecast(
        at,
        frame.cutoff,
        model,
        "1",
        frame.categories,
        tuple(
            DemandBucket(bucket.ends_at, DemandCounts(float(row[0]), tuple(map(float, row[1:]))))
            for bucket, row in zip(
                frame.upcoming,
                np.maximum(rates, 0)
                * np.asarray([bucket.open_seconds for bucket in frame.upcoming])[:, None]
                / STEP_SECONDS,
                strict=True,
            )
        ),
    )


def require_history(frame: FeatureFrame, categories: tuple[str, ...]) -> None:
    if frame.categories != categories or frame.service_window is None:
        raise ValueError("Expected the fitted categories and a statistical service frame")
    elapsed = max(frame.cutoff - frame.service_window.opens_at, timedelta(0))
    if len(frame.statistical_history) != -(-elapsed // BUCKET_DURATION) or (
        frame.statistical_history and frame.statistical_history[-1].ends_at != frame.cutoff
    ):
        raise ValueError("Statistical inference needs cutoff-aligned history from shift opening")


class StatisticalArtifact:
    """Persist fitted statistical parameters. Load only trusted local artifacts."""

    def save(self, path: Path) -> None:
        joblib.dump((1, self), path, compress=3)

    @classmethod
    def load(cls, path: Path) -> Self:
        version, provider = joblib.load(path)
        if version != 1 or not isinstance(provider, cls):
            raise ValueError("Unsupported statistical forecasting artifact")
        return provider


@dataclass(frozen=True, slots=True)
class TSBDemandProvider(StatisticalArtifact):
    categories: tuple[str, ...]
    initial_probability: Counts
    initial_size: Counts
    occurrence_alpha: float
    size_alpha: float

    @classmethod
    def fit(
        cls,
        training: tuple[Counts, ...],
        categories: tuple[str, ...],
        *,
        occurrence_alpha: float = 0.1,
        size_alpha: float = 0.1,
    ) -> Self:
        if not (0 < occurrence_alpha <= 1 and 0 < size_alpha <= 1):
            raise ValueError("TSB smoothing coefficients must be in (0, 1]")
        values = np.concatenate(training)
        if (
            values.ndim != 2
            or values.shape[1] != len(categories) + 1
            or not len(values)
            or np.isinf(values).any()
            or (values < 0).any()
        ):
            raise ValueError("TSB needs nonnegative channel counts or NaN gaps")
        positive = (values > 0).sum(axis=0)
        observed = np.isfinite(values).sum(axis=0)
        probability = positive / np.maximum(observed, 1)
        size = np.nansum(values, axis=0) / np.maximum(positive, 1)
        return cls(categories, probability, size, occurrence_alpha, size_alpha)

    def _rate(self, values: Counts) -> Counts:
        # Closed gaps never enter the service grid. Missing observations leave both estimates alone.
        probability = self.initial_probability.copy()
        size = self.initial_size.copy()
        for i, series in enumerate(values.T):
            observed = series[np.isfinite(series)]
            positive = observed[observed > 0]
            for sample, state, alpha in (
                (observed > 0, probability, self.occurrence_alpha),
                (positive, size, self.size_alpha),
            ):
                decay = 1 - alpha
                weights = np.power(decay, np.arange(len(sample)))
                state[i] = decay ** len(sample) * state[i] + alpha * (weights @ sample[::-1])
        return probability * size

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        require_history(features, self.categories)
        rates = self._rate(history_counts(features.statistical_history, len(self.categories) + 1))
        return expected_forecast(
            "tsb",
            features,
            generated_at,
            np.broadcast_to(rates, (len(features.upcoming), len(rates))),
        )
