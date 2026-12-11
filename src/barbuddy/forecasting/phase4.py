"""Bounded, resumable Phase 4 forecasting study on development shifts."""

import csv
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import timedelta
from functools import cache
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import torch

from barbuddy.catalog import sample_catalog
from barbuddy.simulation.demand import SyntheticShift

from .classical import ClassicalProvider
from .contract import HORIZON, DrinkFamilies
from .dataset import ShiftDataset, build_shift_dataset
from .diagnostic_baselines import (
    ContextualMeanProvider,
    contextual_mean_candidate,
    historical_mean_candidate,
    zero_candidate,
)
from .evaluation import evaluate_forecasts
from .experiment import rolling_average_candidate
from .factorial_data import FactorialBlock, FactorialConfig, ShiftAssignment, factorial_blocks
from .neural import NeuralConfig, NeuralDemandProvider
from .observations import ReservationStatus
from .phase3a import _file_hash, _key, _neural_candidate, _read_json, _write_json
from .phase4_report import blend_deviance, evaluate_blend, measure, summarize
from .phase25_report import paired_contrast
from .sarimax import ORDERS, SarimaxDemandProvider, SarimaxShift
from .sequential import build_sequence_shift
from .statistical import TSBDemandProvider, build_statistical_shift, history_counts, shift_history

STUDY_VERSION = "phase4-v1"
STATISTICAL_LOADERS = {
    "tsb": TSBDemandProvider,
    "sarimax": SarimaxDemandProvider,
    "contextual-mean": ContextualMeanProvider,
}


class DevelopmentData:
    def __init__(self, smoke: bool) -> None:
        self.catalog = sample_catalog()
        self.families = DrinkFamilies(self.catalog)
        blocks = factorial_blocks(FactorialConfig())
        self.reserved = frozenset(a for block in blocks for a in block.final_holdout)
        self.blocks = blocks[:1] if smoke else blocks
        self.smoke = smoke
        self.raw = cache(self._raw)
        self.sequence = cache(self._sequence)
        self.statistical = cache(self._statistical)

    def _raw(self, assignment: ShiftAssignment) -> SyntheticShift:
        if assignment in self.reserved:
            raise ValueError("Phase 4 data cannot materialize a final holdout assignment")
        return assignment.generate(self.catalog)

    def _sequence(self, assignment: ShiftAssignment, seconds: int) -> ShiftDataset:
        raw = self.raw(assignment)
        return build_sequence_shift(
            raw.shift_id,
            raw.observations,
            self.families,
            regime=raw.regime,
            origin_step=timedelta(seconds=seconds),
        )

    def _statistical(self, assignment: ShiftAssignment) -> SarimaxShift:
        raw = self.raw(assignment)
        rows = shift_history(raw.observations.snapshot_at(raw.window.closes_at), self.families)
        return SarimaxShift(raw.window, rows, raw.observations.seatings is not None)

    def evaluation(
        self, assignments: tuple[ShiftAssignment, ...], seconds: int
    ) -> tuple[ShiftDataset, ...]:
        return tuple(
            build_statistical_shift(
                raw.shift_id,
                raw.observations,
                self.families,
                regime=raw.regime,
                origin_step=timedelta(seconds=seconds),
                neural_steps=60,
            )
            for raw in map(self.raw, assignments)
        )

    def surge_detector(self, assignments: tuple[ShiftAssignment, ...]):
        intervals = {raw.shift_id: raw.surge_intervals for raw in map(self.raw, assignments)}

        def overlaps(shift_id, origin):
            return any(
                item.starts_at < origin + HORIZON and origin < item.ends_at
                for item in intervals[shift_id]
            )

        return overlaps

    def reservation_detector(self, assignments: tuple[ShiftAssignment, ...]):
        # Private attribution is used for scoring only. Require that the booking existed as of origin.
        linked_orders = {}
        for raw in map(self.raw, assignments):
            known = {}
            for update in raw.observations.reservation_updates:
                if update.status is ReservationStatus.BOOKED:
                    known.setdefault(update.reservation_id, update.observed_at)
            linked_orders[raw.shift_id] = tuple(
                (known[party.reservation_id], order)
                for party in raw.party_activity
                if party.reservation_id in known
                for order in party.order_times
            )

        def linked(shift_id, origin):
            return (
                sum(
                    known_at <= origin < order <= origin + HORIZON
                    for known_at, order in linked_orders[shift_id]
                )
                >= 3
            )

        return linked


def _cached_fit(directory: Path, identity: dict, train: Callable, *, suffix: str) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    key = _key(identity)
    manifest = directory / f"{key}.json"
    artifact = directory / f"{key}{suffix}"
    prior = _read_json(manifest)
    if (
        prior
        and _key(prior.get("identity")) == key
        and artifact.is_file()
        and prior.get("sha256") == _file_hash(artifact)
    ):
        return prior
    started = perf_counter()
    provider, metadata = train()
    seconds = perf_counter() - started
    with TemporaryDirectory(dir=directory) as temp:
        path = Path(temp) / f"model{suffix}"
        provider.save(path)
        path.replace(artifact)
    record = {
        "identity": identity,
        "artifact": artifact.name,
        "sha256": _file_hash(artifact),
        "artifact_bytes": artifact.stat().st_size,
        "training_seconds": seconds,
        "training": metadata,
    }
    _write_json(manifest, record)
    return record


def _tft_fit(
    directory: Path, data: DevelopmentData, block: FactorialBlock, config: NeuralConfig
) -> dict:
    training = block.training["D"][:14] if data.smoke else block.training["D"]
    stopping = block.stopping[:2] if data.smoke else block.stopping
    origins, stopping_origins = (32, 12) if data.smoke else (800, 252)
    grid = 1800 if data.smoke else 600
    candidate = _neural_candidate(config, origins, stopping_origins)

    def train():
        train_shifts = tuple(data.sequence(a, grid) for a in training)
        stopping_shifts = tuple(data.sequence(a, grid) for a in stopping)
        fitted = candidate.train(train_shifts, stopping_shifts)
        return fitted.provider, fitted.metadata

    return _cached_fit(
        directory,
        {
            "study": STUDY_VERSION,
            "config": candidate.configuration,
            "grid": grid,
            "threads": torch.get_num_threads(),
            "versions": {name: version(name) for name in ("torch", "pytorch-forecasting", "numpy")},
            "training": [asdict(a) for a in training],
            "stopping": [asdict(a) for a in stopping],
        },
        train,
        suffix=".pt",
    )


def fit_tft_grid(output: Path, data: DevelopmentData, progress: Callable[[str], None]) -> dict:
    records = {}
    for block in data.blocks:
        config = NeuralConfig(
            architecture="tft",
            hidden_size=32,
            dropout=0.1,
            batch_size=64,
            max_epochs=1 if data.smoke else 5,
            patience=3,
            seed=block.training_seed,
        )
        grid = {"base": config}
        if not data.smoke:
            grid.update(
                {
                    "hidden-16": replace(config, hidden_size=16),
                    "dropout-0.2": replace(config, dropout=0.2),
                    "lr-0.002": replace(config, learning_rate=0.002),
                }
            )
        runs = {}
        for label, settings in grid.items():
            progress(f"TFT seed {block.training_seed} {label}")
            runs[label] = _tft_fit(output / "fits", data, block, settings)
        records[str(block.training_seed)] = runs
        data.sequence.cache_clear()
        data.raw.cache_clear()
    scores = {
        label: sum(
            min(epoch["validation_deviance"] for epoch in runs[label]["training"]["epochs"])
            for runs in records.values()
        )
        / len(records)
        for label in grid
    }
    results = {
        "selected": min(scores, key=scores.get),
        "stopping_deviance": scores,
        "fits": records,
    }
    _write_json(output / "tft.json", results)
    with TemporaryDirectory(dir=output) as temp:
        path = Path(temp) / "tft-learning-curves.csv"
        with path.open("w", newline="", encoding="utf-8") as file:
            rows = (
                {"training_seed": seed, "variant": label, **epoch}
                for seed, variants in records.items()
                for label, run in variants.items()
                for epoch in run["training"]["epochs"]
            )
            first = next(rows)
            writer = csv.DictWriter(file, first.keys())
            writer.writeheader()
            writer.writerow(first)
            writer.writerows(rows)
        path.replace(output / path.name)
    return results


def _statistical_fits(output: Path, data: DevelopmentData, progress: Callable[[str], None]) -> dict:
    grid_tsb = ((0.05, 0.1), (0.1, 0.1), (0.2, 0.1), (0.1, 0.2))
    fits = {}
    scores = {}
    categories = data.families.categories
    options = {
        "tsb": grid_tsb[:1] if data.smoke else grid_tsb,
        "sarimax": ORDERS[:1] if data.smoke else ORDERS,
        "contextual-mean": ((50,),),
    }
    directory = output / "fits"
    for block in data.blocks:
        block_fits = fits[str(block.training_seed)] = {}
        assignments = block.training["D"][:14] if data.smoke else block.training["D"]
        stopping_assignments = block.stopping[:2] if data.smoke else block.stopping
        stopping = data.evaluation(stopping_assignments, 1800 if data.smoke else 600)
        for name, parameters in options.items():
            model_fits = block_fits[name] = {}
            training = (
                assignments[: (6 if data.smoke else 24)] if name == "sarimax" else assignments
            )
            for settings in parameters:
                label = "/".join(map(str, settings))
                identity = {
                    "study": STUDY_VERSION,
                    "name": name,
                    "parameters": settings,
                    "training": [asdict(a) for a in training],
                    "max_iterations": 60,
                    "versions": {lib: version(lib) for lib in ("numpy", "scipy", "statsmodels")},
                }
                if name == "sarimax":
                    identity["fit_method"] = "profiled-gaussian"

                def train(name=name, training=training, settings=settings):
                    if name == "contextual-mean":
                        shifts = tuple(
                            build_shift_dataset(
                                raw.shift_id,
                                raw.observations,
                                data.families,
                                regime=raw.regime,
                                origin_step=timedelta(seconds=1800 if data.smoke else 600),
                            )
                            for raw in map(data.raw, training)
                        )
                        fitted = contextual_mean_candidate().train(shifts, ())
                        return fitted.provider, {**fitted.metadata, "shifts": len(shifts)}
                    shifts = tuple(map(data.statistical, training))
                    metadata = {
                        "shifts": len(shifts),
                        "training_rows": sum(len(s.rows) for s in shifts),
                        "training_origins": None,
                    }
                    if name == "tsb":
                        initial = tuple(
                            history_counts(shift.rows, len(categories) + 1) for shift in shifts
                        )
                        model = TSBDemandProvider.fit(
                            initial,
                            categories,
                            occurrence_alpha=settings[0],
                            size_alpha=settings[1],
                        )
                        return model, {**metadata, "parameter_count": 2 * len(model.initial_size)}
                    model = SarimaxDemandProvider.fit(shifts, categories, order=settings)
                    return model, {
                        **metadata,
                        "parameter_count": sum(len(c.parameters) for c in model.channels),
                        "channels": [
                            {"order": c.order, "converged": c.converged, "status": c.status}
                            for c in model.channels
                        ],
                    }

                progress(f"{name} seed {block.training_seed} {label}")
                record = _cached_fit(directory, identity, train, suffix=".joblib")
                score_identity = {
                    "fit": record["sha256"],
                    "stopping": [asdict(a) for a in stopping_assignments],
                    "grid": 1800 if data.smoke else 600,
                    "study": STUDY_VERSION,
                }
                score_path = directory / f"stopping-{_key(score_identity)}.json"
                score_record = _read_json(score_path)
                if score_record is None or _key(score_record.get("identity")) != _key(
                    score_identity
                ):
                    model = STATISTICAL_LOADERS[name].load(directory / record["artifact"])
                    score = evaluate_forecasts(model, stopping)["overall"]["bucket"]["all_cells"][
                        "mean_poisson_deviance"
                    ]
                    score_record = {"identity": score_identity, "deviance": score}
                    _write_json(score_path, score_record)
                model_fits[label] = record
                scores.setdefault(name, {}).setdefault(label, []).append(score_record["deviance"])
        data.statistical.cache_clear()
        data.raw.cache_clear()
    averages = {
        name: {label: float(np.mean(values)) for label, values in runs.items()}
        for name, runs in scores.items()
    }
    results = {
        "selected": {name: min(runs, key=runs.get) for name, runs in averages.items()},
        "stopping_deviance": averages,
        "fits": fits,
    }
    _write_json(output / "statistical.json", results)
    return results


def _prior_fits(phase3a: Path, phase25: Path, block: FactorialBlock) -> dict:
    def selected_block(directory: Path) -> tuple[dict, dict]:
        study = _read_json(directory / "study.json")
        if not study:
            raise ValueError(f"Reproduce the prior study checkpoints in {directory} first")
        return study, next(
            b
            for b in study["blocks"]
            if (b["generation_seed"], b["training_seed"])
            == (block.generation_seed, block.training_seed)
        )

    neural_study, neural = selected_block(phase3a)
    _, classical = selected_block(phase25)
    names = {
        "lstm": neural_study["selected_lstm"],
        "tabular-mlp": "tabular-mlp",
        "history-mlp": "history-mlp",
        "xgboost": "xgboost",
        "random-forest": "random-forest",
    }
    result = {}
    for name, label in names.items():
        directory = phase3a / "runs"
        report = _read_json(directory / f"{neural['coarse'][label]}.json")
        fit = report["fit"]
        path = directory / fit["artifact"]
        if _file_hash(path) != fit["artifact_sha256"]:
            raise ValueError(f"Prior checkpoint digest differs for {name}: {path}")
        result[name] = (path, {**fit, "sha256": fit["artifact_sha256"]}, report["evaluation"])
    directory = phase25 / "runs"
    key = classical["matrix"]["D"]["practical"]["svr"]
    report = _read_json(directory / f"{key}.json")
    path = directory / f"{key}.joblib"
    if path.stat().st_size != report["artifact_bytes"]:
        raise ValueError("Prior SVR artifact size differs from its manifest")
    result["svr"] = (path, {**report, "sha256": _file_hash(path)}, report["evaluation"])
    return result


def phase3a_controls(phase3a: Path, blocks: tuple[FactorialBlock, ...]) -> dict:
    """Extract the original, training-budget-matched neural comparison without refitting."""
    manifest = _read_json(phase3a / "study.json")
    by_seed = {block["training_seed"]: block["coarse"] for block in manifest["blocks"]}
    names = ("lstm-D", "history-mlp", "tabular-mlp", "xgboost", "random-forest")
    runs = [
        {
            name: _read_json(phase3a / "runs" / f"{by_seed[block.training_seed][name]}.json")
            for name in names
        }
        for block in blocks
    ]
    results = {}
    for partition in ("familiar", "unseen"):
        reports = [{name: run[name]["evaluation"][partition] for name in names} for run in runs]
        metrics = {}
        for name in names:
            records = [run[name]["fit"] for run in runs]
            scores = [report[name] for report in reports]
            metrics[name] = {
                "deviance": float(
                    np.mean(
                        [
                            r["overall"]["bucket"]["all_cells"]["mean_poisson_deviance"]
                            for r in scores
                        ]
                    )
                ),
                "ticket_5m_mae": float(
                    np.mean([r["overall"]["five_minute"]["tickets"]["mae"] for r in scores])
                ),
                "family_5m_mae": float(
                    np.mean([r["overall"]["five_minute"]["drink_families"]["mae"] for r in scores])
                ),
                "p50_ms": float(np.mean([r["inference_ms"]["p50"] for r in scores])),
                "p95_ms": float(np.mean([r["inference_ms"]["p95"] for r in scores])),
                "parameters": records[0]["training"].get("parameter_count"),
                "training_origins": [fit["training"]["training_origins"] for fit in records],
            }
        contrasts = (
            ("lstm-D", "history-mlp"),
            ("lstm-D", "tabular-mlp"),
            ("history-mlp", "tabular-mlp"),
            ("tabular-mlp", "xgboost"),
            ("tabular-mlp", "random-forest"),
        )
        results[partition] = {
            "models": metrics,
            "paired": {
                f"{name} minus {baseline}": {
                    metric: paired_contrast(reports, {name: 1.0, baseline: -1.0}, metric)
                    for metric in ("deviance", "ticket_5m_mae", "family_5m_mae")
                }
                for name, baseline in contrasts
            },
        }
    return results


def run_phase4(
    output: Path,
    *,
    phase3a: Path,
    phase25: Path,
    smoke: bool = False,
    dense: bool = True,
    progress: Callable[[str], None] = print,
) -> dict:
    """Fit the new providers, then score cached models and a stopping-selected blend."""
    from .phase4_calendar import calendar_study

    data = DevelopmentData(smoke)
    tft = fit_tft_grid(output, data, progress)
    stats = _statistical_fits(output, data, progress)
    calendar = calendar_study(output, data.families, smoke=smoke)
    cases = []
    blend_grid = []
    category_names = data.families.categories
    for block in data.blocks:
        prior = _prior_fits(phase3a, phase25, block)
        seed = str(block.training_seed)
        directory = output / "fits"
        models = {}
        for name, (path, fit, _) in prior.items():
            loader = NeuralDemandProvider if path.suffix == ".pt" else ClassicalProvider
            models[name] = (loader.load(path), fit)
        record = tft["fits"][seed][tft["selected"]]
        models["tft"] = (NeuralDemandProvider.load(directory / record["artifact"]), record)
        for name, loader in STATISTICAL_LOADERS.items():
            record = stats["fits"][seed][name][stats["selected"][name]]
            models[name] = (loader.load(directory / record["artifact"]), record)
        training_assignments = block.training["D"][:14] if smoke else block.training["D"]
        time_mean_identity = {
            "name": "historical-mean",
            "training": [asdict(a) for a in training_assignments],
            "grid": 1800 if smoke else 600,
        }
        historical_training = tuple(
            data.sequence(a, time_mean_identity["grid"]) for a in training_assignments
        )
        started = perf_counter()
        historical = historical_mean_candidate().train(historical_training, ())
        models["historical-mean"] = (
            historical.provider,
            {
                "sha256": _key(time_mean_identity),
                "training_seconds": perf_counter() - started,
                "training": historical.metadata,
            },
        )
        data.sequence.cache_clear()
        del historical_training
        for candidate in (rolling_average_candidate(), zero_candidate()):
            fitted = candidate.train((), ())
            models[candidate.name] = (
                fitted.provider,
                {
                    "sha256": _key(candidate.configuration | {"name": candidate.name}),
                    "training_seconds": 0.0,
                    "training": fitted.metadata,
                },
            )
        cases.append((block, models, prior))
        stopping = block.stopping[:2] if smoke else block.stopping
        shifts = data.evaluation(stopping, 1800 if smoke else 600)
        tags = {
            "surge": data.surge_detector(stopping),
            "booking": data.reservation_detector(stopping),
        }
        captures = [
            measure(
                output / "predictions",
                {
                    "study": STUDY_VERSION,
                    "name": name,
                    "fit": models[name][1]["sha256"],
                    "role": "blend-selection",
                },
                models[name][0],
                shifts,
                **tags,
            )
            for name in ("xgboost", "lstm")
        ]
        blend_grid.append(blend_deviance(*captures))
        data.raw.cache_clear()

    blend_scores = {w: float(np.mean([grid[w] for grid in blend_grid])) for w in blend_grid[0]}
    weight = min(blend_scores, key=blend_scores.get)
    summary = {
        "study_version": STUDY_VERSION,
        "final_holdout_reserved": len(data.reserved),
        "categories": category_names,
        "blend_selection": {
            "lstm_weight": weight,
            "stopping_deviance": blend_scores,
            "by_seed": blend_grid,
        },
        "tft_selection": tft["stopping_deviance"],
        "statistical_selection": stats["stopping_deviance"],
        "calendar": calendar,
        "phase3a_controls": phase3a_controls(phase3a, data.blocks),
    }
    cost_keys = ("training_seconds", "artifact_bytes")
    costs = []
    for _, models, _ in cases:
        records = {
            name: {**{key: record.get(key) for key in cost_keys}, "training": record["training"]}
            for name, (_, record) in models.items()
        }
        records["svr"]["training"] = models["svr"][1]["training"]
        records["xgboost-lstm"] = {
            key: sum(
                (records[name][key] or 0)
                for name in ("xgboost", "lstm")
                if 0 < weight < 1 or (name == "lstm") == (weight == 1)
            )
            for key in cost_keys
        }
        costs.append(records)
    summary["costs_by_seed"] = costs
    dense_models = {
        "tft",
        "lstm",
        "xgboost",
        "historical-mean",
        "contextual-mean",
        "rolling-average",
        "tsb",
        "sarimax",
    }
    for grid, seconds in (("coarse", 1800 if smoke else 600), ("dense", 300 if smoke else 30)):
        if grid == "dense" and not dense:
            continue
        blocks = []
        for block, models, prior in cases:
            partitions = {}
            for partition, assignments in block.validation.items():
                if smoke:
                    assignments = assignments[:2]
                shifts = data.evaluation(assignments, seconds)
                tags = {
                    "surge": data.surge_detector(assignments),
                    "booking": data.reservation_detector(assignments),
                }
                reports = {}
                for name, (model, fit) in models.items():
                    if grid == "dense" and name not in dense_models:
                        continue
                    progress(f"{grid} {partition} seed {block.training_seed} {name}")
                    run = measure(
                        output / "predictions",
                        {"study": STUDY_VERSION, "name": name, "fit": fit["sha256"]},
                        model,
                        shifts,
                        batch=grid == "dense" and isinstance(model, NeuralDemandProvider),
                        **tags,
                    )
                    if (
                        not smoke
                        and grid == "coarse"
                        and name in prior
                        and run.scores["origin_sha256"]
                        != prior[name][2][partition]["origin_sha256"]
                    ):
                        raise ValueError(f"Prior {name} study used different development origins")
                    reports[name] = run
                component_fits = [models[name][1]["sha256"] for name in ("xgboost", "lstm")]
                blended = evaluate_blend(
                    output / "predictions",
                    {"study": STUDY_VERSION, "name": "xgboost-lstm", "fits": component_fits},
                    shifts,
                    reports["xgboost"],
                    reports["lstm"],
                    weight,
                    **tags,
                )
                partitions[partition] = {
                    name: report.scores for name, report in reports.items()
                } | {"xgboost-lstm": blended}
                if grid == "coarse" and partition == "familiar":
                    frame = shifts[0].examples[len(shifts[0].examples) // 2].features
                    partitions["tft_example_diagnostics"] = models["tft"][0].tft_diagnostics(frame)
            blocks.append(partitions)
            data.raw.cache_clear()
        summary[grid] = summarize(blocks, dense=grid == "dense")
        _write_json(output / f"{grid}-diagnostics.json", blocks)
        _write_json(output / "summary.json", summary)
    return summary
