"""Stateless recent-rate control for exercising the forecasting interface."""

from dataclasses import dataclass
from datetime import datetime

from .contract import DemandBucket, DemandCounts, DemandForecast
from .features import FeatureFrame


@dataclass(frozen=True, slots=True)
class RollingAverageProvider:
    lookback_seconds: int = 300

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        try:
            recent = next(w for w in features.recent if w.lookback_seconds == self.lookback_seconds)
        except StopIteration:
            raise ValueError("Requested rolling lookback is absent from features") from None
        buckets = []
        for bucket in features.upcoming:
            factor = bucket.open_seconds / recent.observed_seconds if recent.observed_seconds else 0
            buckets.append(
                DemandBucket(
                    bucket.ends_at,
                    DemandCounts(
                        recent.counts.tickets * factor,
                        tuple(count * factor for count in recent.counts.drinks),
                    ),
                )
            )
        return DemandForecast(
            generated_at,
            features.cutoff,
            "rolling-average",
            f"1/{self.lookback_seconds}s",
            features.categories,
            tuple(buckets),
        )
