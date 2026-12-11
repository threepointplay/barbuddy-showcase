"""Train, persist and compare candidates on one common evaluation partition."""

from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from time import perf_counter
from typing import Literal

from .baseline import RollingAverageProvider
from .contract import ForecastProvider
from .dataset import DatasetSplit, ShiftDataset
from .evaluation import POISSON_MEAN_FLOOR, evaluate_forecasts, paired_shift_errors
from .experiment_data import sample_origins
from .tabular import FEATURE_GROUPS

type Shifts = tuple[ShiftDataset, ...]


@dataclass(frozen=True, slots=True)
class FittedCandidate:
    provider: ForecastProvider
    metadata: dict
    save: Callable[[Path], None] | None = None
    feature_importance: dict[str, float] | None = None


@dataclass(frozen=True, slots=True)
class Candidate:
    name: str
    configuration: dict
    train: Callable[[Shifts, Shifts], FittedCandidate]


def rolling_average_candidate() -> Candidate:
    provider = RollingAverageProvider()

    def trained(training: Shifts, validation: Shifts) -> FittedCandidate:
        return FittedCandidate(provider, {"training_origins": 0, "training_rows": 0})

    return Candidate("rolling-average", asdict(provider), trained)


def classical_candidates(
    *,
    preset: Literal["smoke", "research"],
    seed: int,
    feature_groups: tuple[str, ...] = FEATURE_GROUPS,
    overrides: dict | None = None,
) -> tuple[Candidate, ...]:
    """Configure the built-in learners. Other providers can supply a Candidate directly."""
    from .classical import (
        ClassicalConfig,
        ClassicalProvider,
        RandomForestConfig,
        SVRConfig,
        XGBoostConfig,
    )

    def candidate(config: ClassicalConfig) -> Candidate:
        def train(training: Shifts, validation: Shifts) -> FittedCandidate:
            provider = ClassicalProvider(config, feature_groups=feature_groups)
            selected = sample_origins(training, limit=config.origin_limit, seed=config.seed)
            stopping = ()
            if isinstance(config, XGBoostConfig) and config.early_stopping_rounds is not None:
                stopping = sample_origins(
                    validation, limit=config.validation_origin_limit, seed=config.seed
                )
            provider.fit(selected, validation=stopping)
            selected_examples = {id(example) for example in selected}
            by_regime = Counter()
            by_shift = Counter()
            digest = sha256()
            for shift in training:
                for example in shift.examples:
                    if id(example) in selected_examples:
                        by_regime[shift.regime or "unspecified"] += 1
                        by_shift[shift.shift_id] += 1
                        digest.update(f"{shift.shift_id}\t{example.origin.isoformat()}\n".encode())
            available = sum(len(shift.examples) for shift in training)
            selection = (
                "all"
                if available == len(selected)
                else (
                    "shift-stratified plus uniform fill"
                    if config.origin_limit >= sum(bool(s.examples) for s in training)
                    else "regime-stratified plus uniform fill"
                )
            )
            metadata = {
                **asdict(provider.metadata),
                "available_origins": available,
                "available_stopping_origins": sum(len(s.examples) for s in validation)
                if stopping
                else 0,
                "training_origins_by_profile": dict(by_regime),
                "training_shifts_represented": len(by_shift),
                "training_origin_sha256": digest.hexdigest(),
                "origin_selection": selection,
                "support_vectors": provider.support_vector_count(),
            }
            metadata["versions"] = dict(metadata["versions"])
            if isinstance(config, XGBoostConfig):
                importance = "normalized_mean_gain"
            elif isinstance(config, RandomForestConfig):
                importance = "mean_decrease_in_impurity"
            else:
                importance = None
            metadata["feature_importance_kind"] = importance
            return FittedCandidate(provider, metadata, provider.save, provider.feature_importance())

        return Candidate(
            config.model_id, {**asdict(config), "feature_groups": feature_groups}, train
        )

    defaults = (RandomForestConfig(seed=seed), SVRConfig(seed=seed), XGBoostConfig(seed=seed))
    if preset == "smoke":
        forest, svr, boosted = defaults
        defaults = (
            replace(forest, n_estimators=30, max_depth=6, origin_limit=500),
            replace(svr, origin_limit=64),
            replace(
                boosted, n_estimators=45, max_depth=4, origin_limit=200, validation_origin_limit=80
            ),
        )
    overrides = overrides or {}
    if set(overrides) - {config.model_id for config in defaults}:
        raise ValueError("Overrides must name a supported classical model")
    return tuple(
        candidate(replace(config, **overrides.get(config.model_id, {}))) for config in defaults
    )


def _partition_inventory(shifts: Shifts) -> list[dict]:
    return [
        {
            "shift_id": shift.shift_id,
            "profile": shift.regime,
            "origins": len(shift.examples),
            "opening_utc": shift.window.opens_at.isoformat(),
            "closing_utc": shift.window.closes_at.isoformat(),
        }
        for shift in shifts
    ]


def run_comparison(
    data: DatasetSplit[ShiftDataset],
    candidates: tuple[Candidate, ...],
    *,
    partition: Literal["validation", "test"],
    baseline: str = "rolling-average",
    artifacts: Path | None = None,
) -> dict:
    """Fit on train, pass validation for selection, and score a single requested partition."""
    if partition not in ("validation", "test"):
        raise ValueError("Choose validation or test evaluation")
    names = tuple(candidate.name for candidate in candidates)
    if (
        len(names) != len(set(names))
        or baseline not in names
        or any(not name.replace("-", "").isalnum() for name in names)
    ):
        raise ValueError("Candidates must have unique artifact-safe names and include the baseline")
    partitions = (
        (data.train, data.validation, data.test)
        if partition == "test"
        else (data.train, data.validation)
    )
    if any(not any(shift.examples for shift in shifts) for shifts in partitions):
        raise ValueError("Each used partition requires forecast origins")
    ids = [shift.shift_id for shifts in partitions for shift in shifts]
    if len(ids) != len(set(ids)) or any(
        max(s.window.closes_at for s in older) > min(s.window.opens_at for s in newer)
        for older, newer in pairwise(partitions)
    ):
        raise ValueError("Comparison requires disjoint chronological shift partitions")
    evaluation = partitions[-1]
    fitted_models = []
    if artifacts is not None:
        artifacts.mkdir(parents=True, exist_ok=True)
    for candidate in candidates:
        started = perf_counter()
        fitted = candidate.train(data.train, data.validation)
        training_seconds = perf_counter() - started
        artifact_bytes = None
        if artifacts is not None and fitted.save is not None:
            path = artifacts / f"{candidate.name}.joblib"
            fitted.save(path)
            artifact_bytes = path.stat().st_size
        fitted_models.append((candidate, fitted, training_seconds, artifact_bytes))

    models = {}
    for candidate, fitted, training_seconds, artifact_bytes in fitted_models:
        models[candidate.name] = {
            "configuration": candidate.configuration,
            "training": fitted.metadata,
            "training_seconds": training_seconds,
            "artifact_bytes": artifact_bytes,
            "feature_importance": fitted.feature_importance,
            "evaluation": evaluate_forecasts(fitted.provider, evaluation),
        }
    control = models[baseline]["evaluation"]
    for name, model in models.items():
        if name != baseline:
            model["paired_shift_mae_vs_baseline"] = paired_shift_errors(
                model["evaluation"], control
            )
    return {
        "synthetic": True,
        "evaluated_partition": partition,
        "poisson_mean_floor": POISSON_MEAN_FLOOR,
        "baseline": baseline,
        "partitions": {
            "train": _partition_inventory(data.train),
            "validation": _partition_inventory(data.validation),
            "test": _partition_inventory(data.test) if partition == "test" else None,
        },
        "models": models,
    }


def comparison_markdown(report: dict) -> str:
    models = report["models"]
    control = models[report["baseline"]]["evaluation"]
    lines = [
        "# Synthetic forecasting comparison",
        "",
        f"The {report['evaluated_partition']} partition supplied {control['origins']} identical forecast origins.",
        "",
        "| Model | Ticket MAE / 30 s | Ticket RMSE | Ticket Poisson deviance | Ticket bias | Family MAE / 30 s | Tickets MAE / 5 min | Total drinks MAE / 5 min |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, model in models.items():
        scores = model["evaluation"]["overall"]
        ticket = scores["bucket"]["tickets"]
        values = [ticket[key] for key in ("mae", "rmse", "mean_poisson_deviance", "bias")]
        values.extend(
            (
                scores["bucket"]["drink_families"]["mae"],
                scores["five_minute"]["tickets"]["mae"],
                scores["five_minute"]["total_drinks"]["mae"],
            )
        )
        lines.append(f"| {name} | " + " | ".join(f"{value:.4f}" for value in values) + " |")
    lines.extend(
        (
            "",
            "| Model | Train origins | Train rows | Fit seconds | Inference p50 ms | Inference p95 ms | Clipped cells | Artifact KiB |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        )
    )
    for name, model in models.items():
        data, metrics = model["training"], model["evaluation"]
        artifact = (
            "n/a" if model["artifact_bytes"] is None else f"{model['artifact_bytes'] / 1024:.1f}"
        )
        lines.append(
            f"| {name} | {data['training_origins']} | {data['training_rows']} | {model['training_seconds']:.3f} | "
            f"{metrics['inference_ms']['p50']:.3f} | {metrics['inference_ms']['p95']:.3f} | "
            f"{metrics['fraction_of_forecast_cells_clipped']:.1%} | {artifact} |"
        )
    lines.extend(
        (
            "",
            "## Ticket MAE per 30-second bucket by profile",
            "",
            "| Profile | " + " | ".join(models) + " |",
            "| --- |" + " ---: |" * len(models),
        )
    )
    for name in sorted(control["by_profile"]):
        values = [
            m["evaluation"]["by_profile"][name]["bucket"]["tickets"]["mae"] for m in models.values()
        ]
        lines.append(f"| {name} | " + " | ".join(f"{value:.4f}" for value in values) + " |")
    lines.append(
        "\nThe JSON report includes per-horizon, drink-family, profile, and shift metrics, as well as paired shift differences against the rolling average.\n"
    )
    return "\n".join(lines)
