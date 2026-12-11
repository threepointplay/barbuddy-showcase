"""Run the validation-only Phase 3A study or forecast from a saved checkpoint."""

import json
from argparse import ArgumentParser
from dataclasses import asdict, replace
from datetime import timedelta
from pathlib import Path

import torch

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import DrinkFamilies
from barbuddy.forecasting.factorial_data import FactorialConfig, factorial_blocks
from barbuddy.forecasting.neural import NeuralDemandProvider
from barbuddy.forecasting.phase3a import (
    SMOKE_BUDGET,
    StudyBudget,
    run_phase3a,
    write_phase3a_summary,
)
from barbuddy.forecasting.sequential import sequence_frame


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--predict", type=Path, metavar="CHECKPOINT")
    action.add_argument("--summarize-only", action="store_true")
    parser.add_argument("--partition", choices=("familiar", "unseen"), default="unseen")
    parser.add_argument("--seed-block", type=int, choices=(0, 1), default=0)
    parser.add_argument("--shift", type=int, default=0, help="Zero-based development shift index")
    parser.add_argument(
        "--minute", type=int, default=90, help="Minutes since development shift opening"
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--coarse-only", action="store_true", help="Skip dense development scoring")
    parser.add_argument("--epochs", type=int, help="Override the preset epoch limit")
    parser.add_argument("--threads", type=int, default=2, help="CPU threads used by PyTorch")
    args = parser.parse_args()
    if args.threads < 1 or (args.epochs is not None and args.epochs < 1):
        parser.error("--threads and --epochs must be positive")
    torch.set_num_threads(args.threads)

    if args.predict:
        provider = NeuralDemandProvider.load(args.predict)
        block = factorial_blocks(FactorialConfig())[args.seed_block]
        assignments = block.validation[args.partition]
        if not 0 <= args.shift < len(assignments):
            parser.error("--shift must index the selected development partition")
        catalog = sample_catalog()
        shift = assignments[args.shift].generate(catalog)
        window = shift.observations.window
        cutoff = window.opens_at + timedelta(minutes=args.minute)
        if not window.opens_at <= cutoff < window.closes_at:
            parser.error("--minute must fall within the service window")
        frame = sequence_frame(
            shift.observations.snapshot_at(cutoff),
            DrinkFamilies(catalog),
            lookback_minutes=provider.config.lookback_minutes,
        )
        forecast = provider.predict(frame, generated_at=cutoff)
        print(json.dumps(asdict(forecast), default=str, indent=2, allow_nan=False))
        return

    output = args.output or Path("artifacts/forecasting/phase3a" + ("-smoke" if args.smoke else ""))
    if args.summarize_only:
        study = json.loads((output / "study.json").read_text(encoding="utf-8"))
        write_phase3a_summary(study, output)
    else:
        budget = SMOKE_BUDGET if args.smoke else StudyBudget()
        if args.epochs:
            budget = replace(budget, max_epochs=args.epochs)
        run_phase3a(
            output,
            smoke=args.smoke,
            dense=not args.coarse_only,
            budget=budget,
            progress=lambda message: print(message, flush=True),
        )
    print(output / "study.json")
    print(output / "summary.json")
    print(output / "learning-curves.csv")


if __name__ == "__main__":
    main()
