"""Plot the selected LSTM's generated Phase 3A learning curves with Matplotlib."""

import csv
import json
from argparse import ArgumentParser
from pathlib import Path


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "study", type=Path, help="Directory containing study.json and learning-curves.csv"
    )
    parser.add_argument("figure", type=Path, help="Output path such as learning-curves.png")
    args = parser.parse_args()

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    study = json.loads((args.study / "study.json").read_text(encoding="utf-8"))
    selected = study["selected_lstm"]
    seeds = [str(block["generation_seed"]) for block in study["blocks"]]
    with (args.study / "learning-curves.csv").open(encoding="utf-8") as file:
        runs = {seed: [] for seed in seeds}
        for row in csv.DictReader(file):
            if row["group"] == "coarse" and row["variant"] == selected:
                runs[row["generation_seed"]].append(row)
    figure, axes = plt.subplots(
        1,
        len(runs),
        squeeze=False,
        sharey=True,
        figsize=(4.6 * len(runs), 3.7),
        layout="constrained",
    )
    for axis, (seed, rows) in zip(axes[0], runs.items(), strict=True):
        epochs = [int(row["epoch"]) for row in rows]
        axis.plot(
            epochs,
            [float(row["training_probe_deviance"]) for row in rows],
            color="#19776d",
            label="Training probe",
        )
        axis.plot(
            epochs,
            [float(row["validation_deviance"]) for row in rows],
            color="#a64a20",
            label="Stopping partition",
        )
        best = next(row for row in rows if row["selected"] == "True")
        axis.scatter(
            int(best["epoch"]),
            float(best["validation_deviance"]),
            color="#a64a20",
            zorder=4,
            label="Retained checkpoint",
        )
        axis.set(title=f"Generation {seed} · model seed {best['model_seed']}", xlabel="Epoch")
        axis.grid(axis="y", alpha=0.24)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0, 0].set_ylabel("Mean Poisson deviance per target cell")
    axes[0, -1].legend(frameon=False, loc="best")
    figure.suptitle(f"Phase 3A learning curves · {selected}")
    figure.savefig(args.figure, dpi=160, bbox_inches="tight")
    plt.close(figure)


if __name__ == "__main__":
    main()
