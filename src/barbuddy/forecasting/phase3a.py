"""Resume a controlled Phase 3A study on Phase 2.5's development partitions."""

import csv
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from functools import cache
from hashlib import file_digest, sha256
from importlib.metadata import version
from pathlib import Path
from platform import python_version
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import torch

from barbuddy.catalog import sample_catalog
from barbuddy.simulation.demand import SyntheticShift

from .classical import ClassicalProvider
from .contract import HORIZON, DrinkFamilies
from .dataset import ForecastExample, ShiftDataset, build_shift_dataset
from .diagnostic_baselines import historical_mean_candidate
from .evaluation import evaluate_forecasts
from .experiment import Candidate, FittedCandidate, Shifts, rolling_average_candidate
from .experiment_data import sample_origins
from .factorial_data import CONDITIONS, FactorialConfig, ShiftAssignment, factorial_blocks
from .neural import NeuralConfig, NeuralDemandProvider
from .phase25 import ABLATIONS, _learners
from .phase25_report import FACTORIAL_CONTRASTS, METRICS, paired_contrast
from .sequential import build_sequence_shift
from .tabular import FEATURE_GROUPS

STUDY_VERSION = "phase3a-v1"


@dataclass(frozen=True, slots=True)
class StudyBudget:
    max_epochs: int = 25
    patience: int = 7
    small_origins: int = 1600
    large_origins: int = 3200
    higher_density_origins: int = 4800
    stopping_origins: int = 252
    coarse_seconds: int = 600
    dense_training_seconds: int = 300
    dense_validation_seconds: int = 30


SMOKE_BUDGET = StudyBudget(
    max_epochs=2,
    patience=2,
    small_origins=64,
    large_origins=96,
    higher_density_origins=128,
    stopping_origins=16,
    coarse_seconds=1800,
    dense_training_seconds=900,
    dense_validation_seconds=300,
)


def _json(value: object) -> str:
    return json.dumps(value, allow_nan=False, sort_keys=True, default=str)


def _write_json(path: Path, value: object) -> None:
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        temporary.write_text(_json(value) + "\n", encoding="utf-8")
        temporary.replace(path)


def _read_json(path: Path) -> dict | None:
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        return content if isinstance(content, dict) else None
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _key(value: object) -> str:
    return sha256(_json(value).encode()).hexdigest()


def _file_hash(path: Path) -> str:
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def _sample_digest(shifts: Shifts, selected: tuple[ForecastExample, ...]) -> str:
    selected_ids = {id(example) for example in selected}
    digest = sha256()
    for shift in shifts:
        for example in shift.examples:
            if id(example) in selected_ids:
                digest.update(f"{shift.shift_id}\t{example.origin.isoformat()}\n".encode())
    return digest.hexdigest()


def _neural_candidate(
    config: NeuralConfig, limit: int, stopping_limit: int, groups: tuple[str, ...] = FEATURE_GROUPS
) -> Candidate:
    def train(training: Shifts, stopping: Shifts) -> FittedCandidate:
        examples = sample_origins(training, limit=limit, seed=config.seed)
        validation = sample_origins(stopping, limit=stopping_limit, seed=config.seed)
        provider = NeuralDemandProvider(config, feature_groups=groups).fit(
            examples, validation=validation
        )
        metadata = asdict(provider.metadata)
        return FittedCandidate(
            provider,
            {
                **metadata,
                "available_origins": sum(len(s.examples) for s in training),
                "training_origin_sha256": _sample_digest(training, examples),
                "stopping_origin_sha256": _sample_digest(stopping, validation),
            },
            provider.save,
        )

    settings = asdict(config)
    if config.architecture != "tft":
        settings.pop("attention_heads")
    return Candidate(
        config.architecture,
        {
            **settings,
            "origin_limit": limit,
            "stopping_limit": stopping_limit,
            "groups": groups,
        },
        train,
    )


class _Runs:
    def __init__(self, path: Path, progress: Callable[[str], None]) -> None:
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self.progress = progress
        self.identity = {
            "study_version": STUDY_VERSION,
            "threads": torch.get_num_threads(),
            "versions": {
                "python": python_version(),
                **{
                    lib: version(lib)
                    for lib in ("torch", "numpy", "joblib", "scikit-learn", "xgboost")
                },
            },
        }

    def measure(
        self,
        label: str,
        candidate: Candidate,
        get_training: Callable[[], tuple[Shifts, Shifts]],
        get_evaluation: Callable[[], tuple[dict[str, Shifts], Callable[[str, datetime], bool]]],
        *,
        fit_identity: dict,
        evaluation_identity: dict,
        neural: bool,
    ) -> str:
        fit_identity = {
            **self.identity,
            **fit_identity,
            "candidate": candidate.name,
            "config": candidate.configuration,
        }
        fit_path = self.path / f"fit-{_key(fit_identity)}.json"
        prior = _read_json(fit_path)
        artifact = None
        if prior and _key(prior.get("identity")) == _key(fit_identity) and "artifact" in prior:
            if prior["artifact"] is not None:
                artifact = self.path / prior["artifact"]
                if not artifact.is_file() or _file_hash(artifact) != prior.get("artifact_sha256"):
                    artifact, prior = None, None
        else:
            prior = None
        identity = {"fit": _key(fit_identity), **evaluation_identity}
        key = _key(identity)
        report_path = self.path / f"{key}.json"
        saved = _read_json(report_path)
        if (
            saved
            and prior
            and _key(saved.get("identity")) == key
            and saved.get("fit") == prior
            and "evaluation" in saved
        ):
            self.progress(f"{label} cached")
            return key

        self.progress(label)
        if artifact is None:
            training, stopping = get_training()
            started = perf_counter()
            fitted = candidate.train(training, stopping)
            seconds = perf_counter() - started
            provider = fitted.provider
            fit_record = {
                "identity": fit_identity,
                "training_seconds": seconds,
                "training": fitted.metadata,
                "artifact": None,
                "artifact_bytes": None,
                "artifact_sha256": None,
            }
            if fitted.save is not None:
                suffix = ".pt" if neural else ".joblib"
                with TemporaryDirectory(dir=self.path) as directory:
                    temp = Path(directory) / f"model{suffix}"
                    fitted.save(temp)
                    digest = _file_hash(temp)
                    artifact = self.path / f"{digest}{suffix}"
                    temp.replace(artifact)
                fit_record.update(
                    artifact=artifact.name,
                    artifact_bytes=artifact.stat().st_size,
                    artifact_sha256=digest,
                )
            # Cheap baselines can be fitted again for a new grid while preserving their original fit time.
            prior = (prior or fit_record) if fitted.save is None else fit_record
            _write_json(fit_path, prior)
        else:
            loader = NeuralDemandProvider.load if neural else ClassicalProvider.load
            provider = loader(artifact)
        datasets, surge_at = get_evaluation()
        _write_json(
            report_path,
            {
                "identity": identity,
                "fit": prior,
                "evaluation": {
                    name: evaluate_forecasts(provider, shifts, surge_at=surge_at)
                    for name, shifts in datasets.items()
                },
            },
        )
        return key

    def report(self, key: str) -> dict:
        return json.loads((self.path / f"{key}.json").read_text(encoding="utf-8"))


def run_phase3a(
    output: Path,
    *,
    smoke: bool = False,
    dense: bool = True,
    budget: StudyBudget | None = None,
    progress: Callable[[str], None] = print,
) -> dict:
    """Build only assigned training, stopping, and development data. Keep fit and score caches."""
    budget = budget or (SMOKE_BUDGET if smoke else StudyBudget())
    runs = _Runs(output / "runs", progress)
    catalog = sample_catalog()
    families = DrinkFamilies(catalog)
    replications = factorial_blocks(FactorialConfig())
    reserved = frozenset(assignment for block in replications for assignment in block.final_holdout)
    if smoke:
        replications = replications[:1]

    @cache
    def raw(assignment: ShiftAssignment) -> SyntheticShift:
        if assignment in reserved:
            raise ValueError("Phase 3A cannot materialize final holdout assignments")
        return assignment.generate(catalog)

    @cache
    def dataset(assignment: ShiftAssignment, seconds: int, lookback: int) -> ShiftDataset:
        shift = raw(assignment)
        kwargs = {"origin_step": timedelta(seconds=seconds), "regime": shift.regime}
        if lookback:
            return build_sequence_shift(
                shift.shift_id, shift.observations, families, lookback_minutes=lookback, **kwargs
            )
        return build_shift_dataset(shift.shift_id, shift.observations, families, **kwargs)

    def evaluation(
        groups: dict[str, tuple[ShiftAssignment, ...]], seconds: int, lookback: int
    ) -> tuple[dict[str, Shifts], Callable[[str, datetime], bool]]:
        shifts = {
            name: tuple(dataset(a, seconds, lookback) for a in assignments)
            for name, assignments in groups.items()
        }
        intervals = {
            raw(a).shift_id: raw(a).surge_intervals for group in groups.values() for a in group
        }

        def surge_at(shift_id: str, origin: datetime) -> bool:
            return any(
                i.starts_at < origin + HORIZON and origin < i.ends_at for i in intervals[shift_id]
            )

        return shifts, surge_at

    study = {
        **runs.identity,
        "synthetic": True,
        "budget": asdict(budget),
        "final_shifts_reserved": len(reserved),
        "blocks": [],
    }
    procedures = []
    for block in replications:
        groups = {
            name: values[:2] if smoke else values for name, values in block.validation.items()
        }
        stopping = block.stopping[:2] if smoke else block.stopping
        default = NeuralConfig(
            max_epochs=budget.max_epochs, patience=budget.patience, seed=block.training_seed
        )
        variants = {
            "lookback-15": (replace(default, lookback_minutes=15), budget.coarse_seconds, None),
            "lookback-60": (replace(default, lookback_minutes=60), budget.coarse_seconds, None),
            "hidden-32": (replace(default, hidden_size=32), budget.coarse_seconds, None),
            "two-layers": (replace(default, layers=2), budget.coarse_seconds, None),
            "dense-training": (default, budget.dense_training_seconds, None),
            "dense-more-origins": (
                default,
                budget.dense_training_seconds,
                budget.higher_density_origins,
            ),
        }
        if smoke:
            variants = {
                name: variants[name]
                for name in ("lookback-15", "dense-training", "dense-more-origins")
            }
        runs_by_label = {}

        def measure(
            label: str,
            condition: str,
            candidate: Candidate,
            *,
            train_seconds: int = budget.coarse_seconds,
            eval_seconds: int = budget.coarse_seconds,
            neural: bool = False,
            block=block,
            groups=groups,
            stopping=stopping,
        ) -> str:
            train = block.training[condition]
            if smoke:
                train = train[: 14 if condition in ("A", "B") else 28]
            # A shared 60-minute representation supports every smaller model on each grid.
            lookback = 60 if neural else 0
            return runs.measure(
                f"seed {block.generation_seed}/{block.training_seed} {label} ({eval_seconds}s evaluation)",
                candidate,
                lambda: (
                    tuple(dataset(a, train_seconds, lookback) for a in train),
                    tuple(dataset(a, budget.coarse_seconds, lookback) for a in stopping),
                ),
                lambda: evaluation(groups, eval_seconds, lookback),
                fit_identity={
                    "train_grid": train_seconds,
                    "stopping_grid": budget.coarse_seconds,
                    "training": [asdict(a) for a in train],
                    "stopping": [asdict(a) for a in stopping],
                },
                evaluation_identity={
                    "grid": eval_seconds,
                    "groups": {
                        name: [asdict(a) for a in values] for name, values in groups.items()
                    },
                },
                neural=neural,
            )

        def neural_candidate(
            config: NeuralConfig, condition: str = "D", *, groups=FEATURE_GROUPS, limit=None
        ):
            if limit is None:
                limit = budget.small_origins if condition in ("A", "B") else budget.large_origins
            return _neural_candidate(config, limit, budget.stopping_origins, groups)

        for condition in CONDITIONS:
            label = f"lstm-{condition}"
            runs_by_label[label] = measure(
                label, condition, neural_candidate(default, condition), neural=True
            )
        trees = {
            model.name: model
            for model in _learners(block.training_seed, "matched" if smoke else "practical-large")
            if model.name != "svr"
        }
        development_models = {
            **trees,
            "historical-mean": historical_mean_candidate(),
            "rolling-average": rolling_average_candidate(),
            "tabular-mlp": neural_candidate(
                replace(default, architecture="tabular-mlp", hidden_size=112)
            ),
            "history-mlp": neural_candidate(
                replace(default, architecture="history-mlp", hidden_size=32)
            ),
        }
        for label, candidate in development_models.items():
            runs_by_label[label] = measure(label, "D", candidate, neural=label.endswith("-mlp"))
        for label, (config, seconds, limit) in variants.items():
            runs_by_label[label] = measure(
                label,
                "D",
                neural_candidate(config, limit=limit),
                train_seconds=seconds,
                neural=True,
            )
        study["blocks"].append(
            {
                "generation_seed": block.generation_seed,
                "training_seed": block.training_seed,
                "coarse": runs_by_label,
            }
        )
        procedures.append((measure, default, variants, development_models))
        dataset.cache_clear()
        raw.cache_clear()
        _write_json(output / "study.json", study)

    labels = ("lstm-D", *procedures[0][2])

    def mean_stopping_score(label: str) -> float:
        histories = [runs.report(b["coarse"][label])["fit"]["training"] for b in study["blocks"]]
        return float(
            np.mean([min(e["validation_deviance"] for e in h["epochs"]) for h in histories])
        )

    winner = min(labels, key=mean_stopping_score)
    study["selected_lstm"] = winner
    study["selection_stopping_deviance"] = {label: mean_stopping_score(label) for label in labels}
    for result, (measure, default, variants, models) in zip(
        study["blocks"], procedures, strict=True
    ):
        config, train_seconds, limit = variants.get(winner, (default, budget.coarse_seconds, None))
        winner_candidate = neural_candidate(config, limit=limit)
        result["ablation"] = {"full": result["coarse"][winner]}
        for label, groups in ABLATIONS.items():
            result["ablation"][label] = measure(
                label,
                "D",
                neural_candidate(config, groups=groups, limit=limit),
                train_seconds=train_seconds,
                neural=True,
            )
        if dense:
            result["dense"] = {
                winner: measure(
                    winner,
                    "D",
                    winner_candidate,
                    train_seconds=train_seconds,
                    eval_seconds=budget.dense_validation_seconds,
                    neural=True,
                ),
            }
            for label in ("xgboost", "historical-mean", "tabular-mlp", "history-mlp"):
                result["dense"][label] = measure(
                    label,
                    "D",
                    models[label],
                    eval_seconds=budget.dense_validation_seconds,
                    neural=label.endswith("-mlp"),
                )
        dataset.cache_clear()
        raw.cache_clear()
        _write_json(output / "study.json", study)
    write_phase3a_summary(study, output)
    return study


def write_phase3a_summary(study: dict, output: Path) -> None:
    @cache
    def load(key: str) -> dict:
        return json.loads((output / "runs" / f"{key}.json").read_text(encoding="utf-8"))

    def extract(report: dict, path: tuple[str, ...]) -> float:
        for name in path:
            report = report[name]
        return report

    blocks = study["blocks"]
    if not blocks or not all("ablation" in block for block in blocks):
        raise ValueError("Resume the study to finish the ablations before summarizing")
    winner = study["selected_lstm"]

    def assert_same_fit_origins(keys: list[str]) -> None:
        digests = {
            (metadata["training_origin_sha256"], metadata["stopping_origin_sha256"])
            for key in keys
            for metadata in (load(key)["fit"]["training"],)
        }
        if len(digests) != 1:
            raise ValueError(
                "Controlled neural fits must use the same training and stopping origins"
            )

    for block in blocks:
        coarse = block["coarse"]
        same_sample = (
            "lstm-D",
            "tabular-mlp",
            "history-mlp",
            "lookback-15",
            "lookback-60",
            "hidden-32",
            "two-layers",
        )
        assert_same_fit_origins([coarse[name] for name in same_sample if name in coarse])
        assert_same_fit_origins(list(block["ablation"].values()))

    summary = {}
    for grid in ("coarse", "ablation", "dense"):
        if grid not in blocks[0]:
            continue
        summary[grid] = {}
        for partition in ("familiar", "unseen"):
            evaluations = [
                {name: load(key)["evaluation"][partition] for name, key in block[grid].items()}
                for block in blocks
            ]
            control = "full" if grid == "ablation" else winner
            scores = {}
            for name in evaluations[0]:
                scores[name] = {
                    metric: float(
                        np.mean([extract(block[name]["overall"], path) for block in evaluations])
                    )
                    for metric, path in METRICS.items()
                }
                if name != control:
                    scores[name]["minus_selected_lstm"] = {
                        metric: paired_contrast(evaluations, {name: 1, control: -1}, metric)
                        for metric in ("deviance", "ticket_5m_mae")
                    }
            if grid == "coarse":
                scores["factorial"] = {
                    label: paired_contrast(
                        evaluations, {f"lstm-{k}": v for k, v in weights.items()}, "deviance"
                    )
                    for label, weights in FACTORIAL_CONTRASTS.items()
                }
            summary[grid][partition] = scores
    _write_json(output / "summary.json", summary)

    rows = []
    for block in blocks:
        for group in ("coarse", "ablation"):
            for label, key in block[group].items():
                metadata = load(key)["fit"]["training"]
                for epoch in metadata.get("epochs", ()):
                    rows.append(
                        {
                            "generation_seed": block["generation_seed"],
                            "model_seed": block["training_seed"],
                            "group": group,
                            "variant": label,
                            "selected": epoch["epoch"] == metadata["selected_epoch"],
                            **epoch,
                        }
                    )
    with TemporaryDirectory(dir=output) as directory:
        path = Path(directory) / "learning-curves.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        path.replace(output / path.name)
