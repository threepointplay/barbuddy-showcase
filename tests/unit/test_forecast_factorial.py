from dataclasses import replace
from datetime import timedelta

import pytest

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import DrinkFamilies
from barbuddy.forecasting.dataset import build_shift_dataset
from barbuddy.forecasting.factorial_data import FactorialConfig, ShiftAssignment, factorial_blocks
from barbuddy.forecasting.features import extract_features


def test_factorial_is_nested_and_evaluation_assignments_ignore_training_pool_size():
    settings = FactorialConfig()
    blocks = factorial_blocks(settings)
    assert blocks == factorial_blocks(settings)
    assert len(blocks) == 2
    dates = set()
    for block, resized in zip(
        blocks, factorial_blocks(replace(settings, large_shifts=200)), strict=True
    ):
        a, b, c, d = (block.training[label] for label in "ABCD")
        assert a == c[:100] and b == d[:100]
        assert len(c) == len(d) == 400
        assert sum(x == y for x, y in zip(c, d, strict=True)) == 200
        assert len({s.regime for s in a}) == 7
        assert len({s.regime for s in b}) == 12
        assert block.validation == resized.validation
        assert block.final_holdout == resized.final_holdout
        assert {s.regime for s in block.validation["familiar"]} == {s.regime for s in a}
        assert not {s.regime for s in block.validation["unseen"]} & {s.regime for s in d}
        groups = (c, block.stopping, *block.validation.values(), block.final_holdout)
        for group in groups:
            current = {s.service_date for s in group}
            assert current.isdisjoint(dates)
            dates.update(current)
        assert block.stopping[-1].service_date < block.validation["familiar"][0].service_date


def test_future_outcomes_and_surge_events_do_not_enter_features():
    catalog = sample_catalog()
    families = DrinkFamilies(catalog)
    block = factorial_blocks(FactorialConfig())[0]
    assignment = next(s for s in block.validation["unseen"] if s.regime == "late-walk-in-wave")
    shift = assignment.generate(catalog)
    assert shift == assignment.generate(catalog)
    assert shift.generator_version == "2"
    assert shift.surge_intervals
    cutoff = shift.window.opens_at + timedelta(hours=1)
    snapshot = shift.observations.snapshot_at(cutoff)
    truncated = replace(
        shift.observations,
        orders=snapshot.orders,
        reservation_updates=snapshot.reservation_updates,
        seatings=snapshot.seatings,
    )
    full = build_shift_dataset(
        shift.shift_id, shift.observations, families, origin_step=timedelta(hours=1)
    )
    features = full.examples[1].features
    assert features == extract_features(truncated.snapshot_at(cutoff), families)
    assert not any(
        "surge" in name or "regime" in name or "party_id" in name for name in features.tabular()
    )


def test_phase25_runner_never_generates_final_holdout(monkeypatch, tmp_path):
    for dependency in ("numpy", "joblib", "sklearn", "xgboost"):
        pytest.importorskip(dependency)
    from barbuddy.forecasting import phase25

    config = FactorialConfig(
        small_shifts=14,
        large_shifts=15,
        origin_step_seconds=3600,
        familiar_repeats=1,
        unseen_repeats=1,
        seed_pairs=((91, 92),),
    )
    block = factorial_blocks(config)[0]
    generated = []
    generate = ShiftAssignment.generate

    def generate_recorded(self, catalog):
        generated.append(self)
        return generate(self, catalog)

    def measure(candidate, training, stopping, validation, surge_at, **kwargs):
        assert {name: len(shifts) for name, shifts in validation.items()} == {
            "familiar": 7,
            "unseen": 3,
        }
        assert len(stopping) == 7
        assert all(s.window.closes_at < stopping[0].window.opens_at for s in training)
        return candidate.name

    monkeypatch.setattr(ShiftAssignment, "generate", generate_recorded)
    monkeypatch.setattr(phase25, "_measure", measure)
    study = phase25.run_phase25(config, tmp_path, progress=lambda _: None)
    assert len(study["blocks"][0]["assignments"]["final_holdout"]) == 32
    assert not set(block.final_holdout) & set(generated)
    assert set(generated) == {
        *block.training["C"],
        *block.training["D"],
        *block.stopping,
        *block.validation["familiar"],
        *block.validation["unseen"],
    }


def test_paired_bootstrap_uses_complete_shifts_and_rejects_mismatched_origins():
    pytest.importorskip("numpy")
    from barbuddy.forecasting.phase25_report import paired_contrast

    def evaluation(values, digest="same"):
        return {
            "origin_sha256": digest,
            "by_shift": {
                str(i): {"bucket": {"all_cells": {"mean_poisson_deviance": value}}}
                for i, value in enumerate(values)
            },
        }

    control = evaluation(range(12))
    candidate = evaluation(range(2, 14))
    contrast = paired_contrast(
        [{"candidate": candidate, "control": control}], {"candidate": 1, "control": -1}, "deviance"
    )
    assert contrast["shifts"] == 12
    assert contrast["mean"] == 2
    assert contrast["confidence_95"] == [2, 2]
    assert len(contrast["by_shift"]) == 12
    with pytest.raises(ValueError, match="matching shifts and origins"):
        paired_contrast(
            [{"candidate": candidate, "control": evaluation(range(12), "different")}],
            {"candidate": 1, "control": -1},
            "deviance",
        )


def test_completed_candidate_run_is_resumed_without_fitting_again(tmp_path):
    for dependency in ("numpy", "joblib", "sklearn", "xgboost"):
        pytest.importorskip(dependency)
    from barbuddy.forecasting.experiment import Candidate, FittedCandidate
    from barbuddy.forecasting.phase25 import _measure

    catalog = sample_catalog()
    validation = factorial_blocks(FactorialConfig())[0].validation["familiar"][0].generate(catalog)
    shifts = (
        build_shift_dataset(
            validation.shift_id,
            validation.observations,
            DrinkFamilies(catalog),
            origin_step=timedelta(hours=2),
        ),
    )
    from barbuddy.forecasting.baseline import RollingAverageProvider

    calls = []

    def fit(training, stopping):
        calls.append((training, stopping))
        return FittedCandidate(
            RollingAverageProvider(),
            {"training_origins": 0, "training_rows": 0},
            lambda path: path.write_bytes(b"model"),
        )

    candidate = Candidate("example", {}, fit)

    def run(signature):
        return _measure(
            candidate,
            (),
            (),
            {"familiar": shifts},
            lambda *_: False,
            cache=tmp_path,
            signature=signature,
        )

    key = run({"setting": 1})
    assert run({"setting": 1}) == key
    assert len(calls) == 1
    (tmp_path / f"{key}.joblib").write_bytes(b"")
    assert run({"setting": 1}) == key
    assert len(calls) == 2
    assert run({"setting": 2}) != key
    assert len(calls) == 3
