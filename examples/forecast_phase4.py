"""Run the BarBuddy Phase 4 development forecasting study."""

from argparse import ArgumentParser
from pathlib import Path

import torch

from barbuddy.forecasting.phase4 import run_phase4


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--phase3a", type=Path, default=Path("artifacts/forecasting/phase3a"))
    parser.add_argument("--phase25", type=Path, default=Path("artifacts/forecasting/phase25"))
    parser.add_argument("--coarse-only", action="store_true")
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    output = args.output or Path("artifacts/forecasting/phase4" + ("-smoke" if args.smoke else ""))
    if args.audit_only:
        from barbuddy.forecasting.phase3a import _write_json
        from barbuddy.forecasting.phase4_audit import dataset_audit

        output.mkdir(parents=True, exist_ok=True)
        _write_json(
            output / "dataset-audit.json", dataset_audit(include_dense=not args.coarse_only)
        )
        return
    run_phase4(
        output,
        phase3a=args.phase3a,
        phase25=args.phase25,
        smoke=args.smoke,
        dense=not args.coarse_only,
        progress=lambda line: print(line, flush=True),
    )


if __name__ == "__main__":
    main()
