"""Small SARIMAX regressions with a common likelihood across independent shifts."""

from dataclasses import dataclass
from datetime import datetime, tzinfo
from itertools import groupby
from typing import Self

import numpy as np
from scipy.linalg import cholesky_banded, solve_banded
from scipy.optimize import minimize

from .contract import BUCKET_COUNT, DemandForecast
from .features import FeatureFrame, RecentBucket, _clock_cycle
from .observations import ServiceWindow
from .statistical import (
    Counts,
    StatisticalArtifact,
    expected_forecast,
    history_counts,
    require_history,
)

Order = tuple[int, int, int]
ORDERS: tuple[Order, ...] = ((1, 0, 0), (1, 0, 1))


def _calendar(end: datetime, zone: tzinfo) -> tuple[float, ...]:
    local = end.astimezone(zone)
    return (1.0, *_clock_cycle(local), *(float(local.weekday() == day) for day in range(6)))


def _past_exog(rows: tuple[RecentBucket, ...], zone: tzinfo, seating: bool) -> Counts:
    return np.asarray(
        [
            (
                *_calendar(row.ends_at, zone),
                float(seating),
                sum(r.seated_covers for r in rows[max(0, i - 2) : i]) / 10,
                row.reserved_covers_at_start / 10,
            )
            for i, row in enumerate(rows)
        ],
        dtype=np.float64,
    ).reshape(-1, 12)


def _future_exog(frame: FeatureFrame, zone: tzinfo) -> Counts:
    # Recent seating persists only while its observed bucket remains in the trailing minute.
    recent = [row.seated_covers for row in frame.statistical_history[-2:]]
    recent = [0] * (2 - len(recent)) + recent
    return np.asarray(
        [
            (
                *_calendar(bucket.ends_at, zone),
                float(frame.seating_observed),
                sum(recent[i:]) / 10,
                bucket.reserved_covers / 10,
            )
            for i, bucket in enumerate(frame.upcoming)
        ]
    )


@dataclass(frozen=True, slots=True)
class SarimaxShift:
    window: ServiceWindow
    rows: tuple[RecentBucket, ...]
    seating_observed: bool


@dataclass(frozen=True, slots=True)
class _Channel:
    order: Order
    parameters: Counts
    converged: bool
    status: str


def _arma_residuals(values: Counts, phi: Counts, theta: Counts) -> Counts:
    """Forecast stationary ARMA(1,1) errors with exact scalar Kalman updates.

    The state transition is [[phi, 1], [0, 0]], with innovation loading [1, theta].
    Variance is measured in innovation-variance units, which cancels in the gain.
    """
    variance = (1 + theta**2 + 2 * phi * theta) / (1 - phi**2)
    mean = np.zeros_like(phi)
    for residual in values:
        observed = np.isfinite(residual)
        fraction = theta / variance
        mean = np.where(observed, phi * residual + fraction * (residual - mean), phi * mean)
        variance = np.where(
            observed,
            1 + theta**2 - theta * fraction,
            phi**2 * variance + 2 * phi * theta + theta**2 + 1,
        )
    return phi ** np.arange(BUCKET_COUNT)[:, None] * mean


def _whiten(block: Counts, phi: float, theta: float) -> tuple[Counts, float]:
    """Whiten stacked [target, exog] columns in independent, equal-length shifts."""
    steps, shifts, width = block.shape
    initial = (1 + theta**2 + 2 * phi * theta) / (1 - phi**2)
    valid = np.isfinite(block[..., 0])
    if valid.all():
        # AR filtering gives the first innovation stationary variance and tridiagonal MA covariance.
        values = block.copy()
        values[1:] -= phi * block[:-1]
        covariance = np.full((2, steps), theta)
        covariance[0, :] = 1 + theta**2
        covariance[0, 0] = initial
        covariance[1, -1] = 0
        factor = cholesky_banded(covariance, lower=True, check_finite=False)
        whitened = solve_banded((1, 0), factor, values.reshape(steps, -1), check_finite=False)
        return whitened.reshape(-1, width), float(2 * shifts * np.log(factor[0]).sum())

    mean = np.zeros((shifts, width))
    variance = np.full(shifts, initial)
    innovations = []
    logdet = 0.0
    for row, observed in zip(block, valid, strict=True):
        residual = np.where(observed[:, None], row - mean, 0.0)
        innovations.append(residual[observed] / np.sqrt(variance[observed, None]))
        logdet += float(np.log(variance[observed]).sum())
        fraction = theta / variance
        mean = phi * mean + (phi + fraction[:, None]) * residual
        variance = np.where(
            observed,
            1 + theta**2 - theta * fraction,
            phi**2 * variance + 2 * phi * theta + theta**2 + 1,
        )
    return np.concatenate(innovations), logdet


def _profile(blocks: tuple[Counts, ...], phi: float, theta: float) -> tuple[float, Counts, float]:
    whitened, logdet = zip(*(_whiten(block, phi, theta) for block in blocks), strict=True)
    values = np.concatenate(whitened)
    y, x = values[:, 0], values[:, 1:]
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residuals = y - x @ beta
    variance = max(float((residuals @ residuals) / len(y)), 1e-6)
    negative_twice_loglike = (
        np.log(2 * np.pi * variance)
        + (residuals @ residuals) / (len(y) * variance)
        + sum(logdet) / len(y)
    )
    return float(negative_twice_loglike), beta, variance


def _fit_channel(
    series: tuple[tuple[Counts, Counts], ...], order: Order, max_iterations: int
) -> _Channel:
    y = np.concatenate([target for target, _ in series])
    x = np.concatenate([exog for _, exog in series])
    valid = np.isfinite(y)
    beta = np.linalg.lstsq(x[valid], y[valid], rcond=None)[0]
    variance = max(float(np.mean((y[valid] - x[valid] @ beta) ** 2)) if valid.any() else 0.0, 1e-6)
    if not np.any(y[valid] > 0):
        return _Channel((0, 0, 0), np.r_[beta, variance], True, "zero or unobserved channel")
    grouped = groupby(sorted(series, key=lambda pair: len(pair[0])), key=lambda pair: len(pair[0]))
    blocks = tuple(
        np.stack([np.column_stack((target, exog)) for target, exog in group], axis=1)
        for _, group in grouped
    )
    terms = order[0] + order[2]

    def objective(parameters: Counts) -> float:
        return _profile(blocks, float(parameters[0]), float(parameters[1]) if terms == 2 else 0.0)[
            0
        ]

    result = minimize(
        objective,
        np.zeros(terms),
        method="L-BFGS-B",
        bounds=[(-0.98, 0.98)] * terms,
        options={"maxiter": max_iterations, "ftol": 1e-10},
    )
    if result.success and np.isfinite(result.fun) and np.isfinite(result.x).all():
        _, beta, variance = _profile(
            blocks, float(result.x[0]), float(result.x[1]) if terms == 2 else 0.0
        )
        return _Channel(order, np.r_[beta, result.x, variance], True, str(result.message))
    return _Channel((0, 0, 0), np.r_[beta, variance], False, str(result.message))


@dataclass(frozen=True, slots=True)
class SarimaxDemandProvider(StatisticalArtifact):
    categories: tuple[str, ...]
    channels: tuple[_Channel, ...]
    lookback_steps: int

    @classmethod
    def fit(
        cls,
        training: tuple[SarimaxShift, ...],
        categories: tuple[str, ...],
        *,
        order: Order = (1, 0, 1),
        lookback_steps: int = 60,
        max_iterations: int = 60,
    ) -> Self:
        if order not in ORDERS or min(lookback_steps, max_iterations) < 1 or not training:
            raise ValueError("Expected independent shifts and a supported SARIMAX configuration")
        width = len(categories) + 1
        series = tuple(
            (
                history_counts(shift.rows, width),
                _past_exog(shift.rows, shift.window.timezone, shift.seating_observed),
            )
            for shift in training
            if shift.rows
        )
        if not series:
            raise ValueError("SARIMAX requires observed service intervals")
        return cls(
            categories,
            tuple(
                _fit_channel(tuple((y[:, i], x) for y, x in series), order, max_iterations)
                for i in range(width)
            ),
            lookback_steps,
        )

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        require_history(features, self.categories)
        zone = features.service_window.timezone
        rows = features.statistical_history[-self.lookback_steps - 2 :]
        past = _past_exog(rows, zone, features.seating_observed)[-self.lookback_steps :]
        future = _future_exog(features, zone)
        values = history_counts(rows[-self.lookback_steps :], len(self.channels))
        beta = np.stack(
            [channel.parameters[: future.shape[1]] for channel in self.channels], axis=1
        )
        phi = np.zeros(len(self.channels))
        theta = np.zeros(len(self.channels))
        for i, channel in enumerate(self.channels):
            p, _, q = channel.order
            if p:
                phi[i] = channel.parameters[future.shape[1]]
            if q:
                theta[i] = channel.parameters[future.shape[1] + p]
        rates = future @ beta + _arma_residuals(values - past @ beta, phi, theta)
        return expected_forecast("sarimax", features, generated_at, rates)
