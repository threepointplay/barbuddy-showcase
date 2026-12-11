"""Summarize cached validation runs and bootstrap paired whole-shift contrasts."""

import json
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path

import numpy as np

from .factorial_data import CONDITIONS, VALIDATION_PARTITIONS

METRICS = {
    "deviance": ("bucket", "all_cells", "mean_poisson_deviance"),
    "ticket_deviance": ("bucket", "tickets", "mean_poisson_deviance"),
    "ticket_mae": ("bucket", "tickets", "mae"),
    "ticket_rmse": ("bucket", "tickets", "rmse"),
    "ticket_5m_mae": ("five_minute", "tickets", "mae"),
    "family_5m_mae": ("five_minute", "drink_families", "mae"),
    "ticket_5m_bias": ("five_minute", "tickets", "bias"),
    "drinks_5m_bias": ("five_minute", "total_drinks", "bias"),
}
FACTORIAL_CONTRASTS = {
    "quantity": {"A": -0.5, "B": -0.5, "C": 0.5, "D": 0.5},
    "diversity": {"A": -0.5, "B": 0.5, "C": -0.5, "D": 0.5},
    "interaction": {"A": 1, "B": -1, "C": -1, "D": 1},
}


def _score(scores: dict, metric: str) -> float:
    for component in METRICS[metric]:
        scores = scores[component]
    return scores


def paired_contrast(
    evaluations: Sequence[Mapping[str, dict]],
    weights: Mapping[str, float],
    metric: str,
    *,
    draws: int = 2000,
    seed: int = 2505,
) -> dict:
    """Resample whole shifts within generation blocks, keeping model and condition pairs intact."""
    if not evaluations or not weights or draws < 1:
        raise ValueError(
            "A contrast requires paired evaluation blocks, weights and bootstrap draws"
        )
    rng = np.random.default_rng(seed)
    block_draws = []
    block_means = []
    differences = {}
    for block in evaluations:
        reports = [block[name] for name in weights]
        shifts = reports[0]["by_shift"]
        if any(
            r["origin_sha256"] != reports[0]["origin_sha256"]
            or r["by_shift"].keys() != shifts.keys()
            for r in reports
        ):
            raise ValueError("Paired contrasts require matching shifts and origins")
        if differences.keys() & shifts.keys():
            raise ValueError("Generation blocks must have disjoint evaluation shifts")
        values = np.array(
            [
                sum(
                    weight * _score(block[name]["by_shift"][shift], metric)
                    for name, weight in weights.items()
                )
                for shift in shifts
            ]
        )
        differences.update(zip(shifts, values.tolist(), strict=True))
        block_means.append(float(values.mean()))
        block_draws.append(values[rng.integers(0, len(values), (draws, len(values)))].mean(axis=1))
    return {
        "mean": float(np.mean(block_means)),
        "shifts": len(differences),
        "by_shift": differences,
        "confidence_95": np.quantile(np.mean(block_draws, axis=0), [0.025, 0.975]).tolist()
        if len(differences) >= 12
        else None,
    }


def summarize_phase25(study: dict, output: Path) -> dict:
    @cache
    def load(key: str) -> dict:
        return json.loads((output / "runs" / f"{key}.json").read_text(encoding="utf-8"))

    blocks = study["blocks"]
    if len(blocks) != len(study["settings"]["seed_pairs"]):
        raise ValueError("Resume the study before summarizing an incomplete set of replications")
    result = {
        "matrix": {},
        "factorial": {},
        "epsilon": {},
        "joint": {},
        "ablation": {},
        "baselines": {},
        "rankings": {},
    }
    for validation in VALIDATION_PARTITIONS:

        def evaluation(key: str, partition: str = validation) -> dict:
            return load(key)["evaluation"][partition]

        def scores(keys: list[str]) -> dict:
            return {
                metric: float(np.mean([_score(evaluation(key)["overall"], metric) for key in keys]))
                for metric in METRICS
            }

        def plus_costs(keys: list[str]) -> dict:
            runs = [load(key) for key in keys]
            return {
                **scores(keys),
                "mean_fit_seconds": float(np.mean([r["training_seconds"] for r in runs])),
                "mean_inference_p50_ms": float(
                    np.mean([evaluation(key)["inference_ms"]["p50"] for key in keys])
                ),
                "mean_inference_p95_ms": float(
                    np.mean([evaluation(key)["inference_ms"]["p95"] for key in keys])
                ),
                "run_keys": keys,
            }

        matrix, factorial, rankings = {}, {}, {}
        for budget in ("matched", "practical"):
            matrix[budget], factorial[budget], rankings[budget] = {}, {}, {}
            for condition in CONDITIONS:
                group = [block["matrix"][condition][budget] for block in blocks]
                if budget == "matched" and any(
                    len(
                        {
                            load(key)["training"]["training_origin_sha256"]
                            for model, key in models.items()
                            if model != "rolling-average"
                        }
                    )
                    != 1
                    for models in group
                ):
                    raise ValueError("Matched learners must fit identical origins")
                matrix[budget][condition] = {}
                for model in group[0]:
                    keys = [models[model] for models in group]
                    paired = [
                        {
                            "model": evaluation(models[model]),
                            "rolling": evaluation(models["rolling-average"]),
                        }
                        for models in group
                    ]
                    summary = plus_costs(keys)
                    summary["paired_vs_rolling"] = {
                        metric: paired_contrast(paired, {"model": 1, "rolling": -1}, metric)
                        for metric in ("deviance", "ticket_5m_mae")
                    }
                    matrix[budget][condition][model] = summary
                rankings[budget][condition] = {
                    metric: sorted(
                        matrix[budget][condition],
                        key=lambda model: matrix[budget][condition][model][metric],
                    )
                    for metric in ("deviance", "ticket_mae", "ticket_5m_mae", "family_5m_mae")
                }
            for model in matrix[budget]["A"]:
                paired = [
                    {
                        condition: evaluation(block["matrix"][condition][budget][model])
                        for condition in CONDITIONS
                    }
                    for block in blocks
                ]
                factorial[budget][model] = {
                    label: {
                        metric: paired_contrast(paired, weights, metric)
                        for metric in ("deviance", "ticket_5m_mae")
                    }
                    for label, weights in FACTORIAL_CONTRASTS.items()
                }
        result["matrix"][validation] = matrix
        result["factorial"][validation] = factorial
        result["rankings"][validation] = rankings

        for sweep in ("epsilon", "joint"):
            settings = {}
            for setting in blocks[0].get(sweep, {}):
                keys = [block[sweep][setting] for block in blocks]
                selected = [load(key)["training"] for key in keys]
                for block, metadata in zip(blocks, selected, strict=True):
                    if (
                        metadata["training_origin_sha256"]
                        != load(block["matrix"]["D"]["matched"]["svr"])["training"][
                            "training_origin_sha256"
                        ]
                    ):
                        raise ValueError("SVR sweeps must keep identical fitted origins")
                settings[setting] = {
                    **plus_costs(keys),
                    "support_vectors": [row["support_vectors"] for row in selected],
                }
            result[sweep][validation] = settings
        result["baselines"][validation] = {
            model: plus_costs([block["diagnostic_baselines"][model] for block in blocks])
            for model in blocks[0]["diagnostic_baselines"]
        }

        ablation = {}
        for label, models in blocks[0]["ablation"].items():
            ablation[label] = {}
            for model in models.keys() - {"rolling-average"}:
                keys = [block["ablation"][label][model] for block in blocks]
                control = [block["ablation"]["all"][model] for block in blocks]
                if any(
                    load(key)["training"]["training_origin_sha256"]
                    != load(full)["training"]["training_origin_sha256"]
                    for key, full in zip(keys, control, strict=True)
                ):
                    raise ValueError("Ablations must retain identical fitted origins")
                paired = [
                    {"ablated": evaluation(key), "full": evaluation(full)}
                    for key, full in zip(keys, control, strict=True)
                ]
                profiles = paired[0]["full"]["by_profile"]
                ablation[label][model] = {
                    **scores(keys),
                    "paired_vs_all": paired_contrast(
                        paired, {"ablated": 1, "full": -1}, "deviance"
                    ),
                    "deviance_delta_by_profile": {
                        profile: float(
                            np.mean(
                                [
                                    _score(pair["ablated"]["by_profile"][profile], "deviance")
                                    - _score(pair["full"]["by_profile"][profile], "deviance")
                                    for pair in paired
                                ]
                            )
                        )
                        for profile in profiles
                    },
                }
        result["ablation"][validation] = ablation
    return result
