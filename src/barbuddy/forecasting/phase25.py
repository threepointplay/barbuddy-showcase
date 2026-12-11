"""Run and resume the validation-only Phase 2.5 factorial and diagnostic studies."""

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from platform import python_version
from time import perf_counter

import numpy as np

from barbuddy.catalog import sample_catalog

from .classical import SVRConfig
from .contract import HORIZON, DrinkFamilies
from .dataset import build_shift_dataset
from .diagnostic_baselines import historical_mean_candidate, zero_candidate
from .evaluation import NEAR_ZERO_COUNT, POISSON_MEAN_FLOOR, evaluate_forecasts
from .experiment import Candidate, Shifts, classical_candidates, rolling_average_candidate
from .factorial_data import (
    CONDITIONS,
    VALIDATION_PARTITIONS,
    FactorialBlock,
    FactorialConfig,
    factorial_blocks,
)
from .tabular import FEATURE_GROUPS, bucket_values

STUDY_VERSION = "phase25-v1"
ABLATIONS = {
    "without-bookings": ("calendar", "pos", "seating"),
    "without-seating": ("calendar", "pos", "bookings"),
    "without-both": ("calendar", "pos"),
}
DEFAULT_EPSILON = SVRConfig().epsilon
EPSILONS = tuple(sorted({0.00, 0.01, 0.05, 0.10, 0.25, 0.50, DEFAULT_EPSILON}))
JOINT_EPSILON = 0.25
JOINT_C = (0.5, 4.0)
JOINT_GAMMA = (0.004, 0.04)
BUDGETS = {
    "matched": {"random-forest": 56, "svr": 56, "xgboost": 56},
    "practical-small": {"random-forest": 500, "svr": 56, "xgboost": 400},
    "practical-large": {"random-forest": 2000, "svr": 84, "xgboost": 1600},
}


def _json(value: object) -> str:
    return json.dumps(value, allow_nan=False, sort_keys=True, default=str)


def _write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(_json(value) + "\n", encoding="utf-8")
    temporary.replace(path)


def _learners(
    seed: int,
    budget: str,
    groups: tuple[str, ...] = FEATURE_GROUPS,
    *,
    epsilon: float = DEFAULT_EPSILON,
    c: float = 2.0,
    gamma: float | str = "scale",
) -> tuple[Candidate, ...]:
    settings = {
        "random-forest": {"n_estimators": 48, "n_jobs": 1},
        "svr": {"epsilon": epsilon, "c": c, "gamma": gamma},
        "xgboost": {"n_estimators": 80, "n_jobs": 1, "validation_origin_limit": 128},
    }
    for model, limit in BUDGETS[budget].items():
        settings[model]["origin_limit"] = limit
    return classical_candidates(
        preset="research", seed=seed, feature_groups=groups, overrides=settings
    )


def _training_summary(shifts: Shifts) -> dict:
    y = np.asarray([bucket_values(e.targets) for shift in shifts for e in shift.examples])
    categories = shifts[0].examples[0].features.categories
    return {
        "shifts": len(shifts),
        "origins": len(y),
        "target_cells": y.size,
        "profiles": dict(Counter(shift.regime for shift in shifts)),
        "targets": {
            name: {
                "mean": float(values.mean()),
                "variance": float(values.var()),
                "fraction_zero": float(np.mean(values == 0)),
            }
            for name, values in zip(("tickets", *categories), np.moveaxis(y, 2, 0), strict=True)
        },
    }


def _measure(
    candidate: Candidate,
    training: Shifts,
    stopping: Shifts,
    validation: dict[str, Shifts],
    surge_at: Callable[[str, datetime], bool],
    *,
    cache: Path,
    signature: dict,
) -> str:
    independent = candidate.name in ("rolling-average", "always-zero")
    identity = {
        **signature,
        "name": candidate.name,
        "configuration": candidate.configuration,
        "training_shifts": [] if independent else [shift.shift_id for shift in training],
        "stopping_shifts": [shift.shift_id for shift in stopping]
        if candidate.name == "xgboost"
        else [],
    }
    key = sha256(_json(identity).encode()).hexdigest()
    report = cache / f"{key}.json"
    artifact = cache / f"{key}.joblib"
    if report.is_file():
        saved = json.loads(report.read_text(encoding="utf-8"))
        size = saved["artifact_bytes"]
        if saved["identity"] == json.loads(_json(identity)) and (
            size is None or (artifact.is_file() and artifact.stat().st_size == size)
        ):
            return key
    started = perf_counter()
    fitted = candidate.train(training, stopping)
    fit_seconds = perf_counter() - started
    size = None
    if fitted.save is not None:
        temporary = artifact.with_suffix(".pending")
        fitted.save(temporary)
        temporary.replace(artifact)
        size = artifact.stat().st_size
    metadata = {
        "available_origins": 0 if independent else sum(len(shift.examples) for shift in training),
        "validation_origins": 0,
        "validation_rows": 0,
        "origin_selection": "no fit",
        **fitted.metadata,
    }
    _write_json(
        report,
        {
            "identity": identity,
            "training": metadata,
            "training_seconds": fit_seconds,
            "artifact_bytes": size,
            "feature_importance": fitted.feature_importance,
            "evaluation": {
                name: evaluate_forecasts(fitted.provider, shifts, surge_at=surge_at)
                for name, shifts in validation.items()
            },
        },
    )
    return key


def _run_block(
    block: FactorialBlock,
    config: FactorialConfig,
    versions: dict[str, str],
    cache: Path,
    progress: Callable[[str], None],
) -> dict:
    catalog = sample_catalog()
    families = DrinkFamilies(catalog)
    step = timedelta(seconds=config.origin_step_seconds)
    datasets = {}
    intervals = {}
    for assignment in dict.fromkeys(
        (
            *block.training["C"],
            *block.training["D"],
            *block.stopping,
            *(assignment for group in block.validation.values() for assignment in group),
        )
    ):
        raw = assignment.generate(catalog)
        intervals[raw.shift_id] = raw.surge_intervals
        datasets[assignment] = build_shift_dataset(
            raw.shift_id, raw.observations, families, regime=raw.regime, origin_step=step
        )
    training = {name: tuple(datasets[a] for a in block.training[name]) for name in CONDITIONS}
    stopping = tuple(datasets[a] for a in block.stopping)
    validation = {
        name: tuple(datasets[a] for a in block.validation[name]) for name in VALIDATION_PARTITIONS
    }

    def surge_at(shift_id: str, origin: datetime) -> bool:
        return any(
            interval.starts_at < origin + HORIZON and origin < interval.ends_at
            for interval in intervals[shift_id]
        )

    signature = {
        "study_version": STUDY_VERSION,
        "versions": versions,
        "origin_step_seconds": config.origin_step_seconds,
        "validation_shifts": {
            name: [shift.shift_id for shift in shifts] for name, shifts in validation.items()
        },
    }

    def measure(candidate: Candidate, condition: str, label: str) -> str:
        progress(
            f"seed {block.generation_seed}/{block.training_seed} {condition} {label} {candidate.name}"
        )
        return _measure(
            candidate,
            training[condition],
            stopping,
            validation,
            surge_at,
            cache=cache,
            signature=signature,
        )

    matrix = {}
    for condition in CONDITIONS:
        practical = "practical-small" if condition in ("A", "B") else "practical-large"
        matrix[condition] = {
            budget: {
                model.name: measure(model, condition, budget)
                for model in (
                    rolling_average_candidate(),
                    *_learners(block.training_seed, actual_budget),
                )
            }
            for budget, actual_budget in (("matched", "matched"), ("practical", practical))
        }
    epsilon = {
        str(eps): measure(
            _learners(block.training_seed, "matched", epsilon=eps)[1], "D", f"epsilon={eps}"
        )
        for eps in EPSILONS
    }
    joint = {"default-c-gamma": epsilon[str(JOINT_EPSILON)]}
    for c in JOINT_C:
        for gamma in JOINT_GAMMA:
            label = f"c={c}, gamma={gamma}"
            learner = _learners(
                block.training_seed, "matched", epsilon=JOINT_EPSILON, c=c, gamma=gamma
            )[1]
            joint[label] = measure(learner, "D", label)
    baselines = {
        model.name: measure(model, "D", "diagnostic")
        for model in (zero_candidate(), historical_mean_candidate())
    }
    ablations = {"all": matrix["D"]["practical"]}
    for label, groups in ABLATIONS.items():
        ablations[label] = {
            model.name: measure(model, "D", label)
            for model in _learners(block.training_seed, "practical-large", groups)
        }
    return {
        "generation_seed": block.generation_seed,
        "training_seed": block.training_seed,
        "training": {key: _training_summary(shifts) for key, shifts in training.items()},
        "development": {
            key: _training_summary(shifts)
            for key, shifts in {"stopping": stopping, **validation}.items()
        },
        "assignments": asdict(block),
        "matrix": matrix,
        "epsilon": epsilon,
        "joint": joint,
        "ablation": ablations,
        "diagnostic_baselines": baselines,
    }


def run_phase25(
    config: FactorialConfig, output: Path, *, progress: Callable[[str], None] = print
) -> dict:
    """Materialize training and development assignments. Reserve final assignments without generating them."""
    cache = output / "runs"
    cache.mkdir(parents=True, exist_ok=True)
    versions = {
        "python": python_version(),
        **{lib: version(lib) for lib in ("numpy", "joblib", "scikit-learn", "xgboost")},
    }
    report = {
        "synthetic": True,
        "calibrated_to_restaurant_data": False,
        "study_version": STUDY_VERSION,
        "settings": asdict(config),
        "poisson_mean_floor": POISSON_MEAN_FLOOR,
        "near_zero_count": NEAR_ZERO_COUNT,
        "budgets": BUDGETS,
        "versions": versions,
        "blocks": [],
    }
    for block in factorial_blocks(config):
        report["blocks"].append(_run_block(block, config, versions, cache, progress))
        _write_json(output / "study.json", report)
    return report
