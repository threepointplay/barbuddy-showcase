import json
from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import DrinkFamilies
from barbuddy.forecasting.dataset import build_shift_dataset
from barbuddy.forecasting.observations import ObservationHistory, ServiceWindow


def test_phase3a_resumes_scoring_checks_artifact_hash_and_keeps_grid_identity(
    tmp_path, monkeypatch
):
    for library in ("numpy", "torch", "joblib", "sklearn", "xgboost"):
        pytest.importorskip(library)
    phase = import_module("barbuddy.forecasting.phase3a")
    from barbuddy.forecasting.baseline import RollingAverageProvider
    from barbuddy.forecasting.experiment import Candidate, FittedCandidate

    start = datetime(2027, 1, 1, tzinfo=UTC)
    window = ServiceWindow("venue", start, start + timedelta(minutes=6), UTC)
    history = ObservationHistory(window)
    families = DrinkFamilies(sample_catalog())
    provider = RollingAverageProvider()
    trains = []
    loads = []

    def train(training, stopping):
        trains.append(1)
        return FittedCandidate(provider, {}, lambda path: path.write_bytes(b"test checkpoint"))

    def load(path):
        loads.append(path)
        assert path.read_bytes() == b"test checkpoint"
        return provider

    monkeypatch.setattr(phase.NeuralDemandProvider, "load", load)
    runs = phase._Runs(tmp_path, lambda _: None)
    candidate = Candidate("test-lstm", {}, train)

    def measure(grid):
        return runs.measure(
            "test-lstm",
            candidate,
            lambda: ((), ()),
            lambda: (
                {
                    "familiar": (
                        build_shift_dataset(
                            "dev", history, families, origin_step=timedelta(seconds=grid)
                        ),
                    )
                },
                lambda *_: False,
            ),
            fit_identity={"training": "fixed"},
            evaluation_identity={"seconds": grid},
            neural=True,
        )

    coarse = measure(60)
    assert measure(60) == coarse and len(trains) == 1 and not loads
    dense = measure(30)
    assert dense != coarse and len(trains) == len(loads) == 1
    coarse_report, dense_report = (runs.report(key) for key in (coarse, dense))
    assert coarse_report["fit"] == dense_report["fit"]
    assert (
        coarse_report["evaluation"]["familiar"]["origin_sha256"]
        != dense_report["evaluation"]["familiar"]["origin_sha256"]
    )

    report_path = tmp_path / f"{coarse}.json"
    report_path.write_text("{interrupted", encoding="utf-8")
    assert measure(60) == coarse and len(trains) == 1 and len(loads) == 2
    assert (
        json.loads(report_path.read_text(encoding="utf-8"))["evaluation"]["familiar"]["origins"]
        == 2
    )
    artifact = tmp_path / coarse_report["fit"]["artifact"]
    artifact.write_bytes(b"Test checkpoint")  # Same length so size alone cannot catch corruption.
    assert measure(60) == coarse and len(trains) == 2 and len(loads) == 2
    assert artifact.read_bytes() == b"test checkpoint"
