"""Simple reference providers for the Phase 2.5 research comparisons."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from .contract import DemandBucket, DemandCounts, DemandForecast, bucket_ends
from .experiment import Candidate, FittedCandidate, Shifts
from .features import FeatureFrame
from .statistical import StatisticalArtifact
from .tabular import bucket_values


def _half_hour(instant: datetime) -> int:
    return instant.hour * 2 + instant.minute // 30


@dataclass(frozen=True, slots=True)
class _DiagnosticProvider:
    model_id: str
    means: dict[int, tuple[float, ...]]
    fallback: tuple[float, ...] = ()

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        zeros = (0.0,) * (len(features.categories) + 1)
        buckets = []
        for end, upcoming in zip(bucket_ends(features.cutoff), features.upcoming, strict=True):
            count = self.means.get(_half_hour(end), self.fallback or zeros)
            exposure = upcoming.open_seconds / 30
            buckets.append(
                DemandBucket(
                    end, DemandCounts(count[0] * exposure, tuple(x * exposure for x in count[1:]))
                )
            )
        return DemandForecast(
            generated_at, features.cutoff, self.model_id, "1", features.categories, tuple(buckets)
        )


def zero_candidate() -> Candidate:
    provider = _DiagnosticProvider("always-zero", {})

    def train(training: Shifts, validation: Shifts) -> FittedCandidate:
        return FittedCandidate(provider, {"training_origins": 0, "training_rows": 0})

    return Candidate(provider.model_id, {}, train)


def historical_mean_candidate() -> Candidate:
    """Estimate training-only UTC half-hour rates with 20 global-mean pseudo-buckets."""
    prior_buckets = 20

    def train(training: Shifts, validation: Shifts) -> FittedCandidate:
        cells = defaultdict(list)
        origins = 0
        for shift in training:
            seen = set()
            for example in shift.examples:
                origins += 1
                for bucket, values in zip(
                    example.targets, bucket_values(example.targets), strict=True
                ):
                    if bucket.ends_at not in seen:
                        cells[_half_hour(bucket.ends_at)].append(values)
                        seen.add(bucket.ends_at)
        mean = np.mean([values for group in cells.values() for values in group], axis=0)
        means = {
            group: tuple(
                (
                    (np.sum(values, axis=0) + prior_buckets * mean) / (len(values) + prior_buckets)
                ).tolist()
            )
            for group, values in cells.items()
        }
        return FittedCandidate(
            _DiagnosticProvider("historical-mean", means, tuple(mean.tolist())),
            {
                "training_origins": origins,
                "training_rows": sum(map(len, cells.values())),
                "origin_selection": "all; duplicate target buckets within a shift removed",
            },
        )

    return Candidate("historical-mean", {"prior_buckets": prior_buckets, "clock": "UTC"}, train)


def _context(features: FeatureFrame) -> tuple[bool, int]:
    return features.weekday in (4, 5), (
        int(any(recent.seated_covers for recent in features.recent))
        if features.seating_observed
        else -1
    )


@dataclass(frozen=True, slots=True)
class ContextualMeanProvider(StatisticalArtifact):
    categories: tuple[str, ...]
    rates: dict[tuple[int, bool, int], tuple[float, ...]]
    time_mean: _DiagnosticProvider

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        if features.categories != self.categories:
            raise ValueError("Contextual mean requires fitted category order")
        context = _context(features)
        buckets = []
        for bucket in features.upcoming:
            slot = _half_hour(bucket.ends_at)
            row = self.rates.get(
                (slot, *context), self.time_mean.means.get(slot, self.time_mean.fallback)
            )
            tickets, *drinks = (rate * bucket.open_seconds / 30 for rate in row)
            buckets.append(DemandBucket(bucket.ends_at, DemandCounts(tickets, tuple(drinks))))
        return DemandForecast(
            generated_at,
            features.cutoff,
            "contextual-mean",
            "1",
            features.categories,
            tuple(buckets),
        )


def contextual_mean_candidate() -> Candidate:
    """Stratify the time baseline by weekend-service flag and as-of seating activity."""
    prior = 50

    def train(training: Shifts, validation: Shifts) -> FittedCandidate:
        time_fit = historical_mean_candidate().train(training, validation)
        time_mean = time_fit.provider
        groups = defaultdict(list)
        for shift in training:
            seen = set()
            for example in shift.examples:
                context = _context(example.features)
                for bucket, values in zip(
                    example.targets, bucket_values(example.targets), strict=True
                ):
                    if bucket.ends_at not in seen:
                        groups[(_half_hour(bucket.ends_at), *context)].append(values)
                        seen.add(bucket.ends_at)
        rates = {
            key: tuple(
                (np.sum(values, axis=0) + prior * np.asarray(time_mean.means[key[0]]))
                / (len(values) + prior)
            )
            for key, values in groups.items()
        }
        categories = next(
            example.features.categories for shift in training for example in shift.examples
        )
        provider = ContextualMeanProvider(categories, rates, time_mean)
        return FittedCandidate(provider, time_fit.metadata, provider.save)

    return Candidate("contextual-mean", {"prior_buckets": prior}, train)
