"""Shared direct multi-horizon layout for the classical forecasting models."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from .contract import BUCKET_COUNT, DemandBucket, bucket_ends
from .dataset import ForecastExample
from .features import FeatureFrame

FEATURE_GROUPS = ("calendar", "pos", "reservations")
AVAILABLE_FEATURE_GROUPS = (*FEATURE_GROUPS, "bookings", "seating")
_COVARIATE_GROUPS = {
    "open_seconds": "calendar",
    "reservations": "bookings",
    "reserved_covers": "bookings",
    "future_time_sin": "calendar",
    "future_time_cos": "calendar",
}
Float32Array = NDArray[np.float32]


def bucket_values(buckets: tuple[DemandBucket, ...]) -> tuple[tuple[float, ...], ...]:
    """The first channel is tickets, followed by drinks in contract category order."""
    return tuple((bucket.counts.tickets, *bucket.counts.drinks) for bucket in buckets)


def _origin_features(frame: FeatureFrame) -> dict[str, float]:
    if tuple(bucket.ends_at for bucket in frame.upcoming) != bucket_ends(frame.cutoff):
        raise ValueError("Upcoming features must use the forecast grid")
    row = frame.tabular()
    for i, bucket in enumerate(frame.upcoming, 1):
        row[f"future_time_sin_{i}"] = bucket.time_sin
        row[f"future_time_cos_{i}"] = bucket.time_cos
    return row


def _feature_group(name: str) -> str:
    if name.startswith(("time_", "weekday_", "open_seconds_", "future_time_")):
        return "calendar"
    if name.startswith(("seating_", "seated_")):
        return "seating"
    if name.startswith(("reservations_", "reserved_covers_")):
        return "bookings"
    return "pos"


def _includes_group(groups: tuple[str, ...], group: str) -> bool:
    return group in groups or ("reservations" in groups and group in ("bookings", "seating"))


@dataclass(frozen=True, slots=True)
class TabularSchema:
    categories: tuple[str, ...]
    feature_names: tuple[str, ...]
    groups: tuple[str, ...]

    @classmethod
    def from_frame(
        cls, frame: FeatureFrame, groups: tuple[str, ...] = FEATURE_GROUPS
    ) -> "TabularSchema":
        if (
            not groups
            or len(set(groups)) != len(groups)
            or set(groups) - set(AVAILABLE_FEATURE_GROUPS)
        ):
            raise ValueError("Choose unique known feature groups")
        names = tuple(
            name
            for name in _origin_features(frame)
            if _includes_group(groups, _feature_group(name))
        )
        return cls(frame.categories, names, groups)

    @property
    def channels(self) -> tuple[str, ...]:
        return ("tickets", *(f"drinks/{name}" for name in self.categories))

    @property
    def output_size(self) -> int:
        return BUCKET_COUNT * len(self.channels)

    @property
    def local_covariates(self) -> tuple[str, ...]:
        return tuple(
            name for name, group in _COVARIATE_GROUPS.items() if _includes_group(self.groups, group)
        )

    @property
    def pooled_names(self) -> tuple[str, ...]:
        return (
            *self.feature_names,
            "forecast_horizon_fraction",
            *(f"target/{name}" for name in self.channels),
            *(f"at_horizon/{name}" for name in self.local_covariates),
        )

    def features(
        self, frames: tuple[FeatureFrame, ...], *, require_finite: bool = True
    ) -> Float32Array:
        rows = np.empty((len(frames), len(self.feature_names)), dtype=np.float32)
        for i, frame in enumerate(frames):
            row = _origin_features(frame)
            names = tuple(
                name for name in row if _includes_group(self.groups, _feature_group(name))
            )
            if frame.categories != self.categories or names != self.feature_names:
                raise ValueError(
                    "Feature or demand category ordering differs from the fitted schema"
                )
            rows[i] = [row[name] for name in names]
        if require_finite and not np.isfinite(rows).all():
            raise ValueError("Features must be finite")
        return rows

    def native(self, examples: tuple[ForecastExample, ...]) -> tuple[Float32Array, Float32Array]:
        features = self.features(tuple(example.features for example in examples))
        targets = np.empty((len(examples), self.output_size), dtype=np.float32)
        for i, example in enumerate(examples):
            if tuple(bucket.ends_at for bucket in example.targets) != bucket_ends(example.origin):
                raise ValueError("Training targets must use the forecast grid")
            values = bucket_values(example.targets)
            if any(len(row) != len(self.channels) for row in values):
                raise ValueError("Training target families must match the features")
            targets[i] = [value for row in values for value in row]
        if not np.isfinite(targets).all():
            raise ValueError("Targets must be finite")
        return features, targets

    def pooled_features(self, features: Float32Array) -> Float32Array:
        """Expand an origin once per horizon and channel, matching the native flatten order."""
        width = len(self.feature_names)
        channels = len(self.channels)
        covariates = self.local_covariates
        rows = np.empty((len(features), BUCKET_COUNT, channels, len(self.pooled_names)), np.float32)
        rows[..., :width] = features[:, None, None, :]
        rows[..., width] = np.arange(1, BUCKET_COUNT + 1)[None, :, None] / BUCKET_COUNT
        rows[..., width + 1 : width + 1 + channels] = np.eye(channels, dtype=np.float32)
        indices = {name: i for i, name in enumerate(self.feature_names)}
        for column, name in enumerate(covariates, width + 1 + channels):
            horizon_indices = [indices[f"{name}_{i}"] for i in range(1, BUCKET_COUNT + 1)]
            rows[..., column] = features[:, horizon_indices, None]
        return rows.reshape(len(features) * self.output_size, len(self.pooled_names))
