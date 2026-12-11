"""Convert public observations and shared labels into direct neural model inputs."""

from dataclasses import dataclass, replace
from datetime import timedelta

import numpy as np

from .contract import BUCKET_COUNT, BUCKET_DURATION, DrinkFamilies
from .dataset import ForecastExample, ShiftDataset, build_shift_dataset
from .features import FeatureFrame, extract_features, reported_history
from .observations import ObservationHistory, ObservationSnapshot
from .tabular import FEATURE_GROUPS, Float32Array, TabularSchema, bucket_values


def history_steps(lookback_minutes: int) -> int:
    if type(lookback_minutes) is not int or lookback_minutes < 1:
        raise ValueError("Lookback must be a positive whole number of minutes")
    return timedelta(minutes=lookback_minutes) // BUCKET_DURATION


def sequence_frame(
    snapshot: ObservationSnapshot, families: DrinkFamilies, *, lookback_minutes: int = 30
) -> FeatureFrame:
    """Extract inference features from a single as-of snapshot."""
    return replace(
        extract_features(snapshot, families),
        observed_history=reported_history(snapshot, families, history_steps(lookback_minutes)),
    )


def build_sequence_shift(
    shift_id: str,
    history: ObservationHistory,
    families: DrinkFamilies,
    *,
    lookback_minutes: int = 30,
    origin_step: timedelta = BUCKET_DURATION,
    regime: str | None = None,
) -> ShiftDataset:
    """Reuse the label grid and share immutable report-time buckets across aligned origins."""
    steps = history_steps(lookback_minutes)
    shift = build_shift_dataset(shift_id, history, families, origin_step=origin_step, regime=regime)
    if not shift.examples:
        return shift
    if not history.pos_gaps and origin_step % BUCKET_DURATION == timedelta(0):
        stride = origin_step // BUCKET_DURATION
        last = history.snapshot_at(shift.examples[-1].origin)
        buckets = reported_history(last, families, steps + (len(shift.examples) - 1) * stride)
        histories = (buckets[i * stride : i * stride + steps] for i in range(len(shift.examples)))
    else:
        histories = (
            reported_history(history.snapshot_at(e.origin), families, steps) for e in shift.examples
        )
    return replace(
        shift,
        examples=tuple(
            replace(e, features=replace(e.features, observed_history=buckets))
            for e, buckets in zip(shift.examples, histories, strict=True)
        ),
    )


@dataclass(frozen=True, slots=True)
class NeuralInputs:
    context: Float32Array
    future: Float32Array


@dataclass(frozen=True, slots=True)
class SequenceSchema:
    tabular: TabularSchema
    steps: int
    uses_history: bool

    @classmethod
    def from_frame(
        cls,
        frame: FeatureFrame,
        *,
        lookback_minutes: int,
        uses_history: bool,
        groups: tuple[str, ...] = FEATURE_GROUPS,
    ) -> "SequenceSchema":
        return cls(
            TabularSchema.from_frame(frame, groups), history_steps(lookback_minutes), uses_history
        )

    def inputs(self, frames: tuple[FeatureFrame, ...]) -> NeuralInputs:
        tabular = self.tabular
        columns = {name: index for index, name in enumerate(tabular.feature_names)}
        rows = tabular.features(frames)
        horizon_columns = [
            [columns[f"{name}_{i}"] for name in tabular.local_covariates]
            for i in range(1, BUCKET_COUNT + 1)
        ]
        future = rows[:, np.asarray(horizon_columns, dtype=np.intp)]
        weekdays = [columns[name] for name in columns if name.startswith("weekday_")]
        weekday = np.broadcast_to(rows[:, None, weekdays], (*future.shape[:2], len(weekdays)))
        future = np.concatenate((future, weekday), axis=2)
        if not self.uses_history:
            return NeuralInputs(rows, future)

        groups = tabular.groups
        pos = "pos" in groups
        seating = "seating" in groups or "reservations" in groups
        calendar = "calendar" in groups
        width = 1 + int(calendar) + (len(tabular.channels) if pos else 0) + 2 * int(seating)
        context = np.empty((len(frames), self.steps, width), dtype=np.float32)
        for i, frame in enumerate(frames):
            history = frame.observed_history[-self.steps :]
            if tuple(bucket.ends_at for bucket in history) != tuple(
                frame.cutoff - age * BUCKET_DURATION for age in range(self.steps - 1, -1, -1)
            ):
                raise ValueError(
                    "Frame needs consecutive 30-second reported history through cutoff"
                )
            for j, b in enumerate(history):
                counts = (
                    (b.counts.tickets, *b.counts.drinks)
                    if b.pos_observed
                    else (0.0,) * len(tabular.channels)
                )
                context[i, j] = (
                    float(b.observed_seconds > 0),
                    *((b.observed_seconds if b.pos_observed else 0.0,) if calendar else ()),
                    *(counts if pos else ()),
                    *((b.seated_covers, float(frame.seating_observed)) if seating else ()),
                )
        if not np.isfinite(context).all():
            raise ValueError("Reported history must be finite")
        return NeuralInputs(context, future)

    def labeled(self, examples: tuple[ForecastExample, ...]) -> tuple[NeuralInputs, Float32Array]:
        if not examples:
            raise ValueError("Expected at least one forecast example")
        inputs = self.inputs(tuple(e.features for e in examples))
        if any(
            tuple(b.ends_at for b in e.targets) != tuple(b.ends_at for b in e.features.upcoming)
            for e in examples
        ):
            raise ValueError("Training targets must use the forecast grid")
        targets = np.asarray([bucket_values(e.targets) for e in examples], dtype=np.float32)
        if targets.shape != (*inputs.future.shape[:2], len(self.tabular.channels)) or not (
            np.isfinite(targets).all() and (targets >= 0).all()
        ):
            raise ValueError("Expected finite nonnegative count targets in contract channel order")
        return inputs, targets


@dataclass(frozen=True, slots=True)
class Standardizer:
    mean: Float32Array
    scale: Float32Array

    @classmethod
    def fit(cls, values: Float32Array) -> "Standardizer":
        if not len(values):
            return cls(
                np.zeros(values.shape[-1], np.float32), np.ones(values.shape[-1], np.float32)
            )
        mean = values.mean(axis=0, dtype=np.float64).astype(np.float32)
        scale = values.std(axis=0, dtype=np.float64).astype(np.float32)
        return cls(mean, np.where(scale > 0, scale, 1.0))

    def transform(self, values: Float32Array) -> Float32Array:
        return (values - self.mean) / self.scale


@dataclass(frozen=True, slots=True)
class NeuralPreprocessing:
    context: Standardizer
    future: Standardizer

    @classmethod
    def fit(cls, inputs: NeuralInputs) -> "NeuralPreprocessing":
        context, future = inputs.context, inputs.future
        observed = context[context[..., 0] > 0, 1:] if context.ndim == 3 else context
        origins, horizons, width = future.shape
        return cls(
            Standardizer.fit(observed), Standardizer.fit(future.reshape(origins * horizons, width))
        )

    def transform(self, inputs: NeuralInputs) -> NeuralInputs:
        context = inputs.context
        if context.ndim == 3:
            mask = context[..., :1]
            values = np.where(mask > 0, self.context.transform(context[..., 1:]), 0)
            context = np.concatenate((mask, values), axis=-1)
        else:
            context = self.context.transform(context)
        return NeuralInputs(context, self.future.transform(inputs.future))
