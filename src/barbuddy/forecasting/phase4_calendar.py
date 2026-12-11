"""Dedicated chronological fixture for additive Holt–Winters verification."""

from datetime import date, time, timedelta
from pathlib import Path
from time import perf_counter

import numpy as np

from barbuddy.simulation.demand import VenueConfig

from .contract import DrinkFamilies
from .diagnostic_baselines import historical_mean_candidate
from .evaluation import evaluate_forecasts
from .holt_winters import HoltWintersDemandProvider, ServiceDay
from .observations import ObservationHistory, PosOrder
from .phase3a import _file_hash, _read_json, _write_json
from .statistical import build_statistical_shift

FIXTURE_VERSION = 2


def chronological_fixture(*, weeks: int = 10, seed: int = 404) -> tuple[ServiceDay, ...]:
    rng = np.random.default_rng(seed)
    venue = VenueConfig(venue_id="weekly-fixture", opening=time(17), closing=time(19))
    result = []
    for i in range(7 * weeks):
        day = date(2026, 1, 5) + timedelta(days=i)
        weekday = day.weekday()
        if weekday == 0:
            result.append(ServiceDay(venue.venue_id, day, "closed"))
            continue
        window = venue.service_window(day)
        weekend = weekday in (4, 5)
        orders = []
        for bucket in range(240):
            intensity = (0.21 if bucket < 120 else 0.38) * (2.4 if weekend else 1)
            for _ in range(rng.poisson(intensity)):
                at = window.opens_at + timedelta(seconds=30 * bucket + int(rng.integers(1, 30)))
                choices = (
                    "rum-coke",
                    "pina-colada",
                    "margarita",
                    "old-fashioned",
                    "draft-beer",
                    "bottled-beer",
                )
                mix = (
                    (0.14, 0.28, 0.20, 0.18, 0.13, 0.07)
                    if weekend
                    else (0.27, 0.06, 0.10, 0.12, 0.30, 0.15)
                )
                drinks = tuple(rng.choice(choices, size=int(rng.integers(1, 4)), p=mix).tolist())
                orders.append(PosOrder(at, at, drinks))
        result.append(
            ServiceDay(venue.venue_id, day, "observed", ObservationHistory(window, tuple(orders)))
        )
    return tuple(result)


def calendar_study(output: Path, families: DrinkFamilies, *, smoke: bool = False) -> dict:
    path = output / "calendar.json"
    checkpoint = output / "holt-winters.joblib"
    saved = _read_json(path)
    if (
        saved
        and saved.get("fixture_version") == FIXTURE_VERSION
        and saved.get("smoke") == smoke
        and checkpoint.is_file()
        and saved.get("artifact_sha256") == _file_hash(checkpoint)
    ):
        return saved
    days = chronological_fixture(weeks=5 if smoke else 10)
    training, development = days[:-14], days[-14:]

    def shifts(items):
        return tuple(
            build_statistical_shift(
                str(day.day), day.history, families, origin_step=timedelta(minutes=5)
            )
            for day in items
            if day.history is not None
        )

    train_shifts, eval_shifts = shifts(training), shifts(development)
    started = perf_counter()
    provider = HoltWintersDemandProvider.fit(training, families)
    fit_seconds = perf_counter() - started
    provider.save(checkpoint)
    historical = historical_mean_candidate().train(train_shifts, ()).provider
    results = {
        "fixture_version": FIXTURE_VERSION,
        "smoke": smoke,
        "seed": 404,
        "training_calendar_days": len(training),
        "development_calendar_days": len(development),
        "fitted_open_shifts": len(train_shifts),
        "evaluated_open_shifts": len(eval_shifts),
        "training_seconds": fit_seconds,
        "artifact_sha256": _file_hash(checkpoint),
        "artifact_bytes": checkpoint.stat().st_size,
        "parameter_count": sum(
            sum(bool(value) for value in model.params_formatted["optimized"])
            for model in provider.models
            if model is not None
        ),
        "scores": {
            name: evaluate_forecasts(model, eval_shifts)
            for name, model in (("holt-winters", provider), ("historical-mean", historical))
        },
    }
    _write_json(path, results)
    return results
