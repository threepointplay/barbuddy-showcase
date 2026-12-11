"""Additive weekly Holt–Winters with exposure-aware intraday allocation."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Literal, Self

import numpy as np
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from .contract import DemandForecast, DrinkFamilies
from .features import FeatureFrame
from .observations import ObservationHistory
from .statistical import (
    STEP_SECONDS,
    Counts,
    StatisticalArtifact,
    expected_forecast,
    history_counts,
    require_history,
)

DayStatus = Literal["observed", "closed", "missing"]
WEEK = 7
PROFILE_BINS = 24


@dataclass(frozen=True, slots=True)
class ServiceDay:
    venue_id: str
    day: date
    status: DayStatus
    history: ObservationHistory | None = None

    def __post_init__(self) -> None:
        if (
            not self.venue_id.strip()
            or self.status not in ("observed", "closed", "missing")
            or ((self.status == "observed") != (self.history is not None))
        ):
            raise ValueError("Only a fully observed day has service observations")
        if self.history is not None:
            window = self.history.window
            if (
                window.venue_id != self.venue_id
                or window.opens_at.astimezone(window.timezone).date() != self.day
            ):
                raise ValueError(
                    "Service day and observation window must identify the same venue and date"
                )
            if self.history.pos_gaps:
                raise ValueError("Incomplete POS coverage must be marked as a missing day")


@dataclass(frozen=True, slots=True)
class HoltWintersDemandProvider(StatisticalArtifact):
    venue_id: str
    categories: tuple[str, ...]
    last_training_day: date
    fitted_days: int
    models: tuple
    cumulative_profile: Counts
    prior_count: float

    @classmethod
    def fit(
        cls, days: tuple[ServiceDay, ...], families: DrinkFamilies, *, prior_count: float = 5.0
    ) -> Self:
        """Fit the latest contiguous complete segment, with a minimum of three weekly cycles."""
        if not days or not np.isfinite(prior_count) or prior_count <= 0:
            raise ValueError("Holt–Winters needs calendar data and positive adjustment shrinkage")
        if len({entry.venue_id for entry in days}) != 1 or any(
            b.day - a.day != timedelta(days=1) for a, b in pairwise(days)
        ):
            raise ValueError(
                "Provide one venue and consecutive calendar days, marking missing dates explicitly"
            )
        last = next((i for i in range(len(days) - 1, -1, -1) if days[i].status != "missing"), -1)
        previous_gap = max(
            (i for i, day in enumerate(days[:last]) if day.status == "missing"), default=-1
        )
        complete = days[previous_gap + 1 : last + 1]
        if len(complete) < 3 * WEEK or not any(day.status == "observed" for day in complete):
            raise ValueError("Holt–Winters needs at least three contiguous complete calendar weeks")
        channels = len(families.categories) + 1
        totals = np.zeros((len(complete), channels))
        profile = np.zeros((WEEK, PROFILE_BINS, channels))
        for i, day in enumerate(complete):
            if day.history is None:
                continue
            window = day.history.window
            duration = (window.closes_at - window.opens_at).total_seconds()
            for order in day.history.orders:
                index = min(
                    PROFILE_BINS - 1,
                    int(
                        PROFILE_BINS
                        * (order.arrived_at - window.opens_at).total_seconds()
                        / duration
                    ),
                )
                row = profile[day.day.weekday(), index]
                row[0] += 1
                totals[i, 0] += 1
                for definition in order.definition_ids:
                    channel = families.index(definition) + 1
                    row[channel] += 1
                    totals[i, channel] += 1
        pooled = profile.sum(axis=0) + 1 / PROFILE_BINS
        pooled /= pooled.sum(axis=0)
        profile += 10 * pooled
        profile /= profile.sum(axis=1, keepdims=True)
        cumulative = np.pad(np.cumsum(profile, axis=1), ((0, 0), (1, 0), (0, 0)))
        models = tuple(
            ExponentialSmoothing(
                y,
                trend="add",
                seasonal="add",
                seasonal_periods=WEEK,
                initialization_method="estimated",
            ).fit()
            if np.any(y)
            else None
            for y in totals.T
        )
        if any(model is not None and not model.mle_retvals.success for model in models):
            raise ValueError("Additive Holt–Winters did not converge for every nonzero channel")
        return cls(
            complete[0].venue_id,
            families.categories,
            complete[-1].day,
            len(complete),
            models,
            cumulative,
            prior_count,
        )

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        require_history(features, self.categories)
        window = features.service_window
        service_day = window.opens_at.astimezone(window.timezone).date()
        lead = (service_day - self.last_training_day).days
        if window.venue_id != self.venue_id or lead < 1:
            raise ValueError("Holt–Winters needs a later service day for the fitted venue")
        total = np.maximum(
            [model.forecast(lead)[-1] if model is not None else 0.0 for model in self.models], 0
        )
        profile = self.cumulative_profile[service_day.weekday()]
        duration = (window.closes_at - window.opens_at).total_seconds()

        def share(seconds: Counts) -> Counts:
            position = np.clip(seconds * PROFILE_BINS / duration, 0, PROFILE_BINS)
            lower = np.minimum(position.astype(int), PROFILE_BINS - 1)
            return profile[lower] + (position - lower)[:, None] * (
                profile[lower + 1] - profile[lower]
            )

        rows = features.statistical_history
        values = history_counts(rows, len(total))
        observed = np.isfinite(values).all(axis=1)
        elapsed = np.asarray(
            [
                (row.ends_at - window.opens_at).total_seconds()
                for row, usable in zip(rows, observed, strict=True)
                if usable
            ]
        )
        observed_share = (share(elapsed) - share(elapsed - STEP_SECONDS)).sum(axis=0)
        adjustment = (values[observed].sum(axis=0) + self.prior_count) / (
            total * observed_share + self.prior_count
        )
        ends = np.asarray(
            [(b.ends_at - window.opens_at).total_seconds() for b in features.upcoming]
        )
        exposure = np.asarray([b.open_seconds for b in features.upcoming])
        share_per_bucket = (share(ends) - share(ends - STEP_SECONDS)) * STEP_SECONDS
        full_bucket_means = (
            total
            * np.clip(adjustment, 0.25, 4.0)
            * share_per_bucket
            / np.where(exposure > 0, exposure, 1)[:, None]
        )
        return expected_forecast("holt-winters", features, generated_at, full_bucket_means)
