"""Provider-independent scoring for aligned ticket and drink-count forecasts."""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from time import perf_counter
from typing import Protocol, runtime_checkable

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .contract import BUCKET_DURATION, DemandForecast, ForecastComputation, ForecastProvider
from .dataset import ShiftDataset
from .features import FeatureFrame
from .tabular import bucket_values

POISSON_MEAN_FLOOR = 1e-9
NEAR_ZERO_COUNT = 0.01


@runtime_checkable
class _ReportsCorrections(Protocol):
    def predict_detailed(
        self, features: FeatureFrame, *, generated_at: datetime
    ) -> ForecastComputation: ...


def count_metrics(actual: ArrayLike, predicted: ArrayLike) -> dict[str, int | float]:
    """Score every nonnegative count pair. Bias is forecast minus realized."""
    y = np.asarray(actual, dtype=np.float64)
    forecast = np.asarray(predicted, dtype=np.float64)
    if (
        y.shape != forecast.shape
        or not y.size
        or not np.isfinite(y).all()
        or not np.isfinite(forecast).all()
        or (y < 0).any()
        or (forecast < 0).any()
    ):
        raise ValueError("Scoring requires matching nonempty arrays of finite nonnegative counts")
    y, forecast = y.reshape(-1), forecast.reshape(-1)
    error = forecast - y
    mu = np.maximum(forecast, POISSON_MEAN_FLOOR)
    deviance = mu - y
    positive = y > 0
    deviance[positive] += y[positive] * (np.log(y[positive]) - np.log(mu[positive]))
    return {
        "count": y.size,
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.sqrt(np.square(error).mean())),
        "mean_poisson_deviance": float(2 * np.maximum(deviance, 0).mean()),
        "bias": float(error.mean()),
        "fraction_floored": float(np.mean(forecast < POISSON_MEAN_FLOOR)),
    }


def _count_groups(actual: NDArray, predicted: NDArray) -> dict:
    return {
        "all_cells": count_metrics(actual, predicted),
        "tickets": count_metrics(actual[..., 0], predicted[..., 0]),
        "drink_families": count_metrics(actual[..., 1:], predicted[..., 1:]),
    }


def _scored_windows(actual: NDArray, predicted: NDArray) -> dict:
    y_total = actual.sum(axis=1)
    mu_total = predicted.sum(axis=1)
    return {
        "bucket": _count_groups(actual, predicted),
        "five_minute": {
            "tickets": count_metrics(y_total[:, 0], mu_total[:, 0]),
            "drink_families": count_metrics(y_total[:, 1:], mu_total[:, 1:]),
            "total_drinks": count_metrics(
                actual[:, :, 1:].sum(axis=(1, 2)), predicted[:, :, 1:].sum(axis=(1, 2))
            ),
        },
    }


def _distribution(actual: NDArray, prediction: NDArray) -> dict:
    negative = prediction[prediction < 0]
    error = prediction - actual
    zero = actual == 0
    return {
        "cells": prediction.size,
        "fraction_zero": float(np.mean(prediction == 0)),
        "fraction_near_zero": float(np.mean(np.abs(prediction) <= NEAR_ZERO_COUNT)),
        "fraction_negative": float(negative.size / prediction.size),
        "mean_negative_magnitude": float(-negative.mean()) if negative.size else None,
        "max_negative_magnitude": float(-negative.min()) if negative.size else None,
        "mean": float(prediction.mean()),
        "bias": float(error.mean()),
        "mae": float(np.abs(error).mean()),
        "quantiles": dict(
            zip(
                ("p01", "p10", "p50", "p90", "p95", "p99"),
                np.percentile(prediction, (1, 10, 50, 90, 95, 99)).tolist(),
                strict=True,
            )
        ),
        "by_target": {
            name: {
                "count": int(mask.sum()),
                "mae": float(np.abs(error[mask]).mean()),
                "bias": float(error[mask].mean()),
                "mean_observed": float(actual[mask].mean()),
                "mean_predicted": float(prediction[mask].mean()),
            }
            if mask.any()
            else None
            for name, mask in (("zero", zero), ("nonzero", ~zero))
        },
    }


def _diagnostic_channels(actual: NDArray, predictions: dict[str, NDArray]) -> dict:
    def channels(values: NDArray) -> dict[str, NDArray]:
        return {
            "all_cells": values,
            "tickets": values[:, :, 0],
            "drink_families": values[:, :, 1:],
            "total_drinks": values[:, :, 1:].sum(axis=2),
        }

    targets = channels(actual)
    return {
        name: {
            channel: {
                "bucket": _distribution(targets[channel], values),
                "five_minute": _distribution(targets[channel].sum(axis=1), values.sum(axis=1)),
            }
            for channel, values in channels(prediction).items()
        }
        for name, prediction in predictions.items()
    }


def evaluate_forecasts(
    provider: ForecastProvider,
    shifts: tuple[ShiftDataset, ...],
    *,
    surge_at: Callable[[str, datetime], bool] | None = None,
    capture: Callable[[DemandForecast, float], None] | None = None,
) -> dict:
    """Use a common ordered set of origins without exposing tags or targets to providers."""
    actual = []
    predicted = []
    raw = []
    surge = []
    latency_ms = []
    origin_digest = sha256()
    by_shift = defaultdict(list)
    by_profile = defaultdict(list)
    categories = None
    model = None
    corrections = 0
    reports_corrections = isinstance(provider, _ReportsCorrections)
    for shift in shifts:
        for example in shift.examples:
            frame = example.features
            started = perf_counter()
            if reports_corrections:
                computation = provider.predict_detailed(frame, generated_at=example.origin)
                forecast = computation.forecast
                corrections += computation.negative_values_clipped
                if computation.raw_counts is not None:
                    raw.append(computation.raw_counts)
            else:
                forecast = provider.predict(frame, generated_at=example.origin)
            latency_ms.append((perf_counter() - started) * 1_000)
            if categories is None:
                categories = frame.categories
                model = (forecast.model_id, forecast.model_version)
            if (
                frame.categories != categories
                or forecast.categories != categories
                or forecast.observation_cutoff != example.origin
                or tuple(b.ends_at for b in forecast.buckets)
                != tuple(b.ends_at for b in example.targets)
            ):
                raise ValueError(
                    "Forecasts and targets must share origin, bucket grid, and family order"
                )
            if model != (forecast.model_id, forecast.model_version):
                raise ValueError("Evaluation requires a single forecast model and version")
            if capture is not None:
                capture(forecast, latency_ms[-1])
            origin_digest.update(f"{shift.shift_id}\t{example.origin.isoformat()}\n".encode())
            by_shift[shift.shift_id].append(len(actual))
            by_profile[shift.regime or "unspecified"].append(len(actual))
            actual.append(bucket_values(example.targets))
            predicted.append(bucket_values(forecast.buckets))
            if surge_at is not None:
                surge.append(surge_at(shift.shift_id, example.origin))
    if categories is None or model is None:
        raise ValueError("Evaluation requires origins")
    y = np.asarray(actual)
    mu = np.asarray(predicted)
    estimates = {"observed": y, "served": mu}
    if raw:
        raw_array = np.asarray(raw)
        if raw_array.shape != y.shape or not np.isfinite(raw_array).all():
            raise ValueError("Raw diagnostics require an aligned, finite estimate for every cell")
        estimates.update(raw=raw_array, clipped_only=np.maximum(raw_array, 0))
    demand = y[:, :, 0].sum(axis=1)
    slices = {
        "zero_tickets": demand == 0,
        "one_to_four_tickets": (0 < demand) & (demand < 5),
        "five_or_more_tickets": demand >= 5,
    }
    if surge_at is not None:
        slices["arrival_surge"] = np.asarray(surge, dtype=bool)
        slices["outside_arrival_surge"] = ~slices["arrival_surge"]
    return {
        "model_id": model[0],
        "model_version": model[1],
        "origins": len(actual),
        "origin_sha256": origin_digest.hexdigest(),
        "negative_values_clipped": corrections,
        "fraction_of_forecast_cells_clipped": corrections / mu.size,
        "inference_ms": {
            "mean": float(np.mean(latency_ms)),
            "p50": float(np.percentile(latency_ms, 50)),
            "p95": float(np.percentile(latency_ms, 95)),
        },
        "overall": _scored_windows(y, mu),
        "prediction_distribution": _diagnostic_channels(y, estimates),
        "by_demand_intensity": {
            name: {"origins": int(mask.sum()), "scores": _scored_windows(y[mask], mu[mask])}
            if mask.any()
            else None
            for name, mask in slices.items()
        },
        "by_horizon_seconds": {
            str(int(BUCKET_DURATION.total_seconds() * (i + 1))): {
                **_count_groups(y[:, i], mu[:, i]),
                "by_family": {
                    family: count_metrics(y[:, i, j], mu[:, i, j])
                    for j, family in enumerate(categories, 1)
                },
            }
            for i in range(y.shape[1])
        },
        "by_family": {
            family: {
                "bucket": count_metrics(y[:, :, i], mu[:, :, i]),
                "five_minute": count_metrics(y[:, :, i].sum(axis=1), mu[:, :, i].sum(axis=1)),
            }
            for i, family in enumerate(categories, 1)
        },
        "by_profile": {
            name: _scored_windows(y[indices], mu[indices]) for name, indices in by_profile.items()
        },
        "by_shift": {
            name: _scored_windows(y[indices], mu[indices]) for name, indices in by_shift.items()
        },
    }


def paired_shift_errors(candidate: dict, baseline: dict) -> dict:
    """Compare MAEs within shifts, giving each shift equal weight in the mean difference."""
    if candidate["origin_sha256"] != baseline["origin_sha256"]:
        raise ValueError("Paired forecast metrics require exactly matching origins")
    differences = {}
    for shift, scores in candidate["by_shift"].items():
        control = baseline["by_shift"][shift]
        differences[shift] = {
            "all_cell_poisson_deviance": scores["bucket"]["all_cells"]["mean_poisson_deviance"]
            - control["bucket"]["all_cells"]["mean_poisson_deviance"],
            "ticket_poisson_deviance": scores["bucket"]["tickets"]["mean_poisson_deviance"]
            - control["bucket"]["tickets"]["mean_poisson_deviance"],
            "ticket_bucket_mae": scores["bucket"]["tickets"]["mae"]
            - control["bucket"]["tickets"]["mae"],
            "drink_family_bucket_mae": scores["bucket"]["drink_families"]["mae"]
            - control["bucket"]["drink_families"]["mae"],
            "five_minute_ticket_mae": scores["five_minute"]["tickets"]["mae"]
            - control["five_minute"]["tickets"]["mae"],
            "five_minute_total_drink_mae": scores["five_minute"]["total_drinks"]["mae"]
            - control["five_minute"]["total_drinks"]["mae"],
        }
    return {
        "by_shift": differences,
        "mean": {
            name: float(np.mean([scores[name] for scores in differences.values()]))
            for name in next(iter(differences.values()))
        },
    }
