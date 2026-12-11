"""Run training-only exploration or compare forecasting providers on one partition."""

import json
from argparse import ArgumentParser
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import DrinkFamilies
from barbuddy.forecasting.dataset import DatasetSplit
from barbuddy.forecasting.eda import analyze_training, eda_markdown
from barbuddy.forecasting.experiment import (
    classical_candidates,
    comparison_markdown,
    rolling_average_candidate,
    run_comparison,
)
from barbuddy.forecasting.experiment_data import (
    RESEARCH_DATA,
    SMOKE_DATA,
    generate_partitions,
    window_shifts,
)
from barbuddy.forecasting.tabular import AVAILABLE_FEATURE_GROUPS, FEATURE_GROUPS
from barbuddy.simulation.demand_profiles import PROFILE_NAMES


def write_report(output: Path, report: dict, markdown: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    (output / "report.md").write_text(markdown, encoding="utf-8")
    print(output / "report.md")
    print(output / "report.json")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("eda", "validation", "test"))
    parser.add_argument("--preset", choices=("smoke", "research"), default="smoke")
    parser.add_argument("--shifts", type=int)
    parser.add_argument("--origin-step-seconds", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--start-date", type=date.fromisoformat)
    parser.add_argument("--validation-fraction", type=float)
    parser.add_argument("--test-fraction", type=float)
    regimes = parser.add_mutually_exclusive_group()
    regimes.add_argument("--hold-out", action="append", choices=PROFILE_NAMES)
    regimes.add_argument("--no-holdout", action="store_true")
    parser.add_argument("--feature-groups", nargs="+", choices=AVAILABLE_FEATURE_GROUPS)
    parser.add_argument(
        "--model-config", type=Path, help="JSON hyperparameter overrides by model ID"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    settings = SMOKE_DATA if args.preset == "smoke" else RESEARCH_DATA
    overrides = {
        key: getattr(args, key) for key in asdict(settings) if getattr(args, key, None) is not None
    }
    if args.hold_out is not None or args.no_holdout:
        overrides["held_out_regimes"] = tuple(args.hold_out or ())
    settings = replace(settings, **overrides)
    catalog = sample_catalog()
    families = DrinkFamilies(catalog)
    raw = generate_partitions(catalog, settings)
    train = window_shifts(raw.train, families, settings)
    output = args.output or Path("artifacts/forecasting") / args.preset / args.stage
    if args.stage == "eda":
        if args.model_config or args.feature_groups:
            parser.error("model and feature-group overrides apply to comparisons")
        report = analyze_training(raw.train, train, families)
        markdown = eda_markdown(report)
    else:
        validation = window_shifts(raw.validation, families, settings)
        test = window_shifts(raw.test, families, settings) if args.stage == "test" else ()
        overrides = (
            json.loads(args.model_config.read_text(encoding="utf-8")) if args.model_config else None
        )
        candidates = classical_candidates(
            preset=args.preset,
            seed=settings.seed,
            feature_groups=tuple(args.feature_groups or FEATURE_GROUPS),
            overrides=overrides,
        )
        report = run_comparison(
            DatasetSplit(train, validation, test),
            (rolling_average_candidate(), *candidates),
            partition=args.stage,
            artifacts=output / "models",
        )
        markdown = comparison_markdown(report)
    report["dataset_config"] = {**asdict(settings), "start_date": settings.start_date.isoformat()}
    report["generator_version"] = raw.train[0].generator_version
    write_report(output, report, markdown)


if __name__ == "__main__":
    main()
