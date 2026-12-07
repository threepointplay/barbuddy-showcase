# BarBuddy proprietary source excerpts with omissions. For evaluation only. See NOTICE.md.
# Count metrics and paired-shift aggregation. Origin construction, report generation,
# resampling and the cached model comparison pipeline are omitted.
import numpy as np
from numpy.typing import ArrayLike

POISSON_MEAN_FLOOR = 1e-9


def count_metrics(actual: ArrayLike, predicted: ArrayLike) -> dict[str, int | float]:
    """Score every nonnegative count pair. Bias is forecast minus realized."""
    y = np.asarray(actual, dtype=np.float64)
    forecast = np.asarray(predicted, dtype=np.float64)
    if (
        y.shape != forecast.shape
        or not y.size
        or not np.isfinite(y).all()
        or not np.isfinite(forecast).all()
        or (y < 0).any()
        or (forecast < 0).any()
    ):
        raise ValueError("Scoring requires matching nonempty arrays of finite nonnegative counts")
    y, forecast = y.reshape(-1), forecast.reshape(-1)
    error = forecast - y
    mu = np.maximum(forecast, POISSON_MEAN_FLOOR)
    deviance = mu - y
    positive = y > 0
    deviance[positive] += y[positive] * (np.log(y[positive]) - np.log(mu[positive]))
    return {
        "count": y.size,
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.sqrt(np.square(error).mean())),
        "mean_poisson_deviance": float(2 * np.maximum(deviance, 0).mean()),
        "bias": float(error.mean()),
        "fraction_floored": float(np.mean(forecast < POISSON_MEAN_FLOOR)),
    }


def paired_shift_errors(candidate: dict, baseline: dict) -> dict:
    """Compare MAEs within shifts, giving each shift equal weight in the mean difference."""
    if candidate["origin_sha256"] != baseline["origin_sha256"]:
        raise ValueError("Paired forecast metrics require exactly matching origins")
    differences = {}
    for shift, scores in candidate["by_shift"].items():
        control = baseline["by_shift"][shift]
        differences[shift] = {
            "all_cell_poisson_deviance": scores["bucket"]["all_cells"]["mean_poisson_deviance"]
            - control["bucket"]["all_cells"]["mean_poisson_deviance"],
            # Editorial omission: additional bucket-level metrics.
            "five_minute_ticket_mae": scores["five_minute"]["tickets"]["mae"]
            - control["five_minute"]["tickets"]["mae"],
            "five_minute_total_drink_mae": scores["five_minute"]["total_drinks"]["mae"]
            - control["five_minute"]["total_drinks"]["mae"],
        }
    return {
        "by_shift": differences,
        "mean": {
            name: float(np.mean([scores[name] for scores in differences.values()]))
            for name in next(iter(differences.values()))
        },
    }
