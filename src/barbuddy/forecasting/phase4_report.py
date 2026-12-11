"""Common Phase 4 diagnostics, aligned prediction caching and paired comparisons."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from numpy.typing import NDArray

from .contract import DemandBucket, DemandCounts, DemandForecast, ForecastProvider, bucket_ends
from .evaluation import count_metrics, evaluate_forecasts
from .experiment import Shifts
from .features import FeatureFrame
from .phase3a import _file_hash, _key, _read_json, _write_json
from .phase25_report import paired_contrast
from .tabular import bucket_values

BLEND_WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0)
EQUIPMENT = ("blended-cocktail[unattended:blender]",)
PREPARATION = (*EQUIPMENT, "shaken-cocktail", "stirred-cocktail")
METRICS = ("deviance", "ticket_5m_mae", "family_5m_mae", "equipment_5m_mae")
type Tag = Callable[[str, datetime], bool]


def _origin_hash(shifts: Shifts) -> str:
    digest = sha256()
    for shift in shifts:
        for example in shift.examples:
            digest.update(f"{shift.shift_id}\t{example.origin.isoformat()}\n".encode())
    return digest.hexdigest()


def _extra_scores(shifts: Shifts, y: NDArray, mu: NDArray, booking: Tag, surge: Tag) -> dict:
    totals = y.sum(axis=1)
    predicted = mu.sum(axis=1)
    categories = shifts[0].examples[0].features.categories
    equipment = [categories.index(name) + 1 for name in EQUIPMENT]
    preparation = [categories.index(name) + 1 for name in PREPARATION]

    def score(mask: NDArray) -> dict | None:
        if not mask.any():
            return None
        return {
            "origins": int(mask.sum()),
            "observed_tickets": float(totals[mask, 0].mean()),
            "predicted_tickets": float(predicted[mask, 0].mean()),
            "tickets": count_metrics(totals[mask, 0], predicted[mask, 0]),
            "equipment": count_metrics(totals[mask][:, equipment], predicted[mask][:, equipment]),
            "preparation": count_metrics(
                totals[mask][:, preparation], predicted[mask][:, preparation]
            ),
        }

    pairs = [(s.shift_id, e.origin) for s in shifts for e in s.examples]
    reservation = np.asarray([booking(*pair) for pair in pairs])
    arrival_surge = np.asarray([surge(*pair) for pair in pairs])
    busy = totals[:, 0] >= 5
    return {
        "overall": score(np.ones(len(y), dtype=bool)),
        "predicted_ticket_calibration": {
            f"{lo:g}–{hi:g}": score((predicted[:, 0] >= lo) & (predicted[:, 0] < hi))
            for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 5), (5, np.inf))
        },
        "realized_slices": {
            "busy": score(busy),
            "busy_reservation_linked": score(busy & reservation),
            "busy_unexpected_surge_proxy": score(busy & arrival_surge & ~reservation),
            "surge_overlap": score(arrival_surge),
        },
    }


@dataclass(frozen=True, slots=True)
class PredictionRun:
    scores: dict
    expected: NDArray
    observed: NDArray
    latency_ms: NDArray


class _BatchReplay:
    def __init__(self, forecasts):
        self.forecasts = iter(forecasts)

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        return next(self.forecasts)


def _latency_summary(times: NDArray) -> dict:
    times = times[np.isfinite(times)]
    return {
        "mean": float(times.mean()),
        "p50": float(np.percentile(times, 50)),
        "p95": float(np.percentile(times, 95)),
        "measured_origins": len(times),
    }


def measure(
    directory: Path,
    identity: dict,
    model: ForecastProvider,
    shifts: Shifts,
    *,
    surge: Tag,
    booking: Tag,
    batch: bool = False,
) -> PredictionRun:
    """Cache predictions with the fit signature and exact ordered origin keys."""
    examples = tuple(e for shift in shifts for e in shift.examples)
    y = np.asarray([bucket_values(e.targets) for e in examples])
    identity = {
        **identity,
        "origins": _origin_hash(shifts),
        "labels": sha256(y.tobytes()).hexdigest(),
        "categories": examples[0].features.categories,
        "batch": batch,
    }
    key = _key(identity)
    directory.mkdir(parents=True, exist_ok=True)
    report = directory / f"{key}.json"
    raw = directory / f"{key}.npz"
    saved = _read_json(report)
    if (
        saved
        and _key(saved.get("identity")) == key
        and raw.is_file()
        and saved.get("sha256") == _file_hash(raw)
    ):
        with np.load(raw, allow_pickle=False) as arrays:
            return PredictionRun(
                saved["scores"], arrays["expected"], arrays["observed"], arrays["latency_ms"]
            )

    values = []
    latency = []

    def capture(forecast: DemandForecast, ms: float) -> None:
        values.append(bucket_values(forecast.buckets))
        latency.append(ms)

    scoring_provider = model
    if batch:
        forecasts = []
        for start in range(0, len(examples), 64):
            group = examples[start : start + 64]
            forecasts.extend(
                model.predict_many(
                    tuple(e.features for e in group), generated_at=tuple(e.origin for e in group)
                )
            )
        scoring_provider = _BatchReplay(forecasts)
    scores = evaluate_forecasts(scoring_provider, shifts, surge_at=surge, capture=capture)
    mu = np.asarray(values)
    times = np.asarray(latency)
    if batch:
        times.fill(np.nan)
        for i in np.linspace(0, len(examples) - 1, min(len(examples), 96), dtype=int):
            example = examples[i]
            started = perf_counter()
            model.predict(example.features, generated_at=example.origin)
            times[i] = (perf_counter() - started) * 1000
        scores["inference_ms"] = _latency_summary(times)
    scores["phase4"] = _extra_scores(shifts, y, mu, booking, surge)
    with TemporaryDirectory(dir=directory) as temp:
        path = Path(temp) / raw.name
        np.savez_compressed(path, expected=mu, observed=y, latency_ms=times)
        path.replace(raw)
    _write_json(report, {"identity": identity, "sha256": _file_hash(raw), "scores": scores})
    return PredictionRun(scores, mu, y, times)


def _require_alignment(left: PredictionRun, right: PredictionRun) -> None:
    if left.scores["origin_sha256"] != right.scores["origin_sha256"] or not np.array_equal(
        left.observed, right.observed
    ):
        raise ValueError("Blending requires identical evaluation origins and target arrays")


def blend_deviance(left: PredictionRun, right: PredictionRun) -> dict[float, float]:
    _require_alignment(left, right)
    return {
        w: count_metrics(left.observed, (1 - w) * left.expected + w * right.expected)[
            "mean_poisson_deviance"
        ]
        for w in BLEND_WEIGHTS
    }


@dataclass(frozen=True, slots=True)
class _BlendReplay:
    forecasts: dict[datetime, tuple[NDArray, NDArray]]
    weight: float

    def predict(self, features: FeatureFrame, *, generated_at: datetime) -> DemandForecast:
        left, right = self.forecasts[features.cutoff]
        rows = (1 - self.weight) * left + self.weight * right
        return DemandForecast(
            generated_at,
            features.cutoff,
            "xgboost-lstm",
            "1",
            features.categories,
            tuple(
                DemandBucket(end, DemandCounts(float(row[0]), tuple(map(float, row[1:]))))
                for end, row in zip(bucket_ends(features.cutoff), rows, strict=True)
            ),
        )


def evaluate_blend(
    directory: Path,
    identity: dict,
    shifts: Shifts,
    left: PredictionRun,
    right: PredictionRun,
    weight: float,
    *,
    surge: Tag,
    booking: Tag,
) -> dict:
    _require_alignment(left, right)
    origins = [e.origin for s in shifts for e in s.examples]
    if _origin_hash(shifts) != left.scores["origin_sha256"] or len(set(origins)) != len(origins):
        raise ValueError("A blend requires unique and ordered replay origins")
    if weight in (0, 1):
        source = left if weight == 0 else right
        return {**source.scores, "model_id": "xgboost-lstm"}
    replay = _BlendReplay(
        dict(zip(origins, zip(left.expected, right.expected, strict=True), strict=True)), weight
    )
    blended = measure(
        directory, {**identity, "weight": weight}, replay, shifts, surge=surge, booking=booking
    )
    latency = left.latency_ms + right.latency_ms + blended.latency_ms
    return {**blended.scores, "inference_ms": _latency_summary(latency)}


def _leaderboard_metrics(report: dict) -> dict:
    overall = report["overall"]
    return {
        "deviance": overall["bucket"]["all_cells"]["mean_poisson_deviance"],
        "ticket_5m_mae": overall["five_minute"]["tickets"]["mae"],
        "family_5m_mae": overall["five_minute"]["drink_families"]["mae"],
        "equipment_5m_mae": report["phase4"]["overall"]["equipment"]["mae"],
        "preparation_5m_mae": report["phase4"]["overall"]["preparation"]["mae"],
        "ticket_5m_bias": overall["five_minute"]["tickets"]["bias"],
        "drinks_5m_bias": overall["five_minute"]["total_drinks"]["bias"],
    }


def reduction(baseline: float, candidate: float) -> float | None:
    return 100 * (baseline - candidate) / baseline if baseline else None


def summarize(blocks: list[dict], *, dense: bool = False) -> dict:
    result = {}
    for partition in ("familiar", "unseen"):
        reports = [block[partition] for block in blocks]
        table = {}
        for name in reports[0]:
            individual = [r[name] for r in reports]
            if any(
                report["origin_sha256"] != block["rolling-average"]["origin_sha256"]
                for report, block in zip(individual, reports, strict=True)
            ):
                raise ValueError("Leaderboard models must use matched origins")
            models = [_leaderboard_metrics(r) for r in individual]
            table[name] = {key: float(np.mean([m[key] for m in models])) for key in models[0]} | {
                "p50_ms": float(np.mean([r["inference_ms"]["p50"] for r in individual])),
                "p95_ms": float(np.mean([r["inference_ms"]["p95"] for r in individual])),
                "origins": sum(r["origins"] for r in individual),
            }
        statistical = ("rolling-average", "historical-mean", "contextual-mean", "sarimax", "tsb")
        strongest = {key: min(statistical, key=lambda name: table[name][key]) for key in METRICS}
        ml = [name for name in table if name not in (*statistical, "always-zero")]
        improvements = {
            name: {
                key: {
                    baseline: reduction(table[other][key], table[name][key])
                    for baseline, other in (
                        ("rolling-average", "rolling-average"),
                        ("historical-mean", "historical-mean"),
                        ("strongest-statistical", strongest[key]),
                    )
                }
                for key in METRICS
            }
            for name in ml
        }
        contrasts = [
            ("lstm", "xgboost"),
            ("tft", "lstm"),
            ("xgboost-lstm", "lstm"),
            ("xgboost-lstm", "xgboost"),
        ]
        if not dense:
            contrasts += [
                ("lstm", "history-mlp"),
                ("lstm", "tabular-mlp"),
                ("history-mlp", "tabular-mlp"),
                ("tabular-mlp", "xgboost"),
                ("tabular-mlp", "random-forest"),
            ]
        paired = {
            f"{name} minus {baseline}": {
                key: paired_contrast(reports, {name: 1.0, baseline: -1.0}, key)
                for key in METRICS[:3]
            }
            for name, baseline in contrasts
            if name in table and baseline in table
        }
        result[partition] = {
            "leaderboard": table,
            "strongest_statistical": strongest,
            "relative_improvement_percent": improvements,
            "paired": paired,
        }
    return result
