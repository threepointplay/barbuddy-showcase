"""Run the reproducible Phase 2.5 study and save its validation results."""

import json
from argparse import ArgumentParser
from pathlib import Path

from barbuddy.forecasting.factorial_data import FactorialConfig
from barbuddy.forecasting.phase25 import run_phase25
from barbuddy.forecasting.phase25_report import summarize_phase25


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--summarize-only", action="store_true", help="Read completed runs without fitting"
    )
    parser.add_argument(
        "--smoke", action="store_true", help="Exercise the workflow with smaller pools"
    )
    args = parser.parse_args()
    settings = (
        FactorialConfig(
            small_shifts=14,
            large_shifts=28,
            seed_pairs=((25017, 171),),
            familiar_repeats=1,
            unseen_repeats=1,
            origin_step_seconds=1800,
        )
        if args.smoke
        else FactorialConfig()
    )
    output = args.output or Path("artifacts/forecasting/phase25" + ("-smoke" if args.smoke else ""))
    if args.summarize_only:
        study = json.loads((output / "study.json").read_text(encoding="utf-8"))
    else:
        study = run_phase25(settings, output, progress=lambda message: print(message, flush=True))
    summary = summarize_phase25(study, output)
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(output / "study.json")
    print(output / "summary.json")


if __name__ == "__main__":
    main()
