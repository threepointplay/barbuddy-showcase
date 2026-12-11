from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import BUCKET_COUNT, DrinkFamilies, bucket_ends
from barbuddy.forecasting.observations import (
    ObservationHistory,
    PosCoverageGap,
    PosOrder,
    ReservationStatus,
    ReservationUpdate,
    Seating,
    ServiceWindow,
)


@pytest.fixture
def service():
    opened = datetime(2027, 1, 4, 17, tzinfo=UTC)

    def at(seconds):
        return opened + timedelta(seconds=seconds)

    return ObservationHistory(
        ServiceWindow("venue", opened, at(900), UTC),
        (
            PosOrder(at(15), at(45), ("draft-beer",)),
            PosOrder(at(66), at(66), ("pina-colada",)),
            PosOrder(at(73), at(73), ("pina-colada", "draft-beer")),
            PosOrder(at(310), at(310), ("margarita",)),
        ),
        (
            ReservationUpdate("r", at(-15), at(150), 6),
            ReservationUpdate("r", at(95), at(150), 6, ReservationStatus.CANCELLED),
        ),
        (Seating(at(35), 4), Seating(at(100), 3)),
    )


def test_statistical_replay_masks_gaps_and_future_updates(service):
    pytest.importorskip("numpy")
    from barbuddy.forecasting.dataset import build_shift_dataset, realized_demand
    from barbuddy.forecasting.statistical import (
        build_statistical_shift,
        history_counts,
        statistical_frame,
    )

    families = DrinkFamilies(sample_catalog())
    start = service.window.opens_at
    gap = PosCoverageGap(start, start + timedelta(seconds=30), start + timedelta(seconds=80))
    incomplete = replace(service, pos_gaps=(gap,))
    earlier = start + timedelta(seconds=60)
    later = start + timedelta(seconds=90)
    earlier_frame = statistical_frame(incomplete.snapshot_at(earlier), families)
    assert earlier_frame == statistical_frame(service.snapshot_at(earlier), families)
    assert sum(b.reserved_covers for b in earlier_frame.upcoming) == 6
    later_frame = statistical_frame(incomplete.snapshot_at(later), families)
    assert later_frame.statistical_history[0].pos_observed is False
    import numpy as np

    assert np.isnan(history_counts(later_frame.statistical_history, 7)[0]).all()
    assert history_counts(later_frame.statistical_history, 7)[1, 0] == 1
    with pytest.raises(ValueError, match="coverage"):
        realized_demand(incomplete, families, start)
    assert build_shift_dataset("gap", incomplete, families).examples[0].origin > start
    for example in build_statistical_shift("shift", service, families).examples:
        assert example.features == statistical_frame(service.snapshot_at(example.origin), families)


def test_tsb_updates_occurrence_every_observation_and_size_on_hits(service, tmp_path):
    np = pytest.importorskip("numpy")
    from barbuddy.forecasting.statistical import TSBDemandProvider, statistical_frame

    model = TSBDemandProvider.fit(
        (np.array([[0.0, 0.0], [2.0, 0.0]]),), ("family",), occurrence_alpha=0.5, size_alpha=0.5
    )
    # p=.5 → .25 → .625, size=2 → 2 → 3. Missing rows cause neither update.
    assert model._rate(np.array([[0.0, 0.0], [np.nan, np.nan], [4.0, 0.0]])) == pytest.approx(
        [1.875, 0]
    )
    families = DrinkFamilies(sample_catalog())
    model = TSBDemandProvider.fit((np.ones((2, 7)),), families.categories)
    cutoff = service.window.opens_at
    frame = statistical_frame(service.snapshot_at(cutoff), families)
    forecast = model.predict(frame, generated_at=cutoff)
    assert all(b.counts.tickets == 1 for b in forecast.buckets)
    assert forecast.categories == families.categories
    assert tuple(b.ends_at for b in forecast.buckets) == bucket_ends(cutoff)
    path = tmp_path / "tsb.joblib"
    model.save(path)
    assert TSBDemandProvider.load(path).predict(frame, generated_at=cutoff) == forecast
    close = service.window.closes_at
    closed = statistical_frame(service.snapshot_at(close), families)
    assert all(b.counts.tickets == 0 for b in model.predict(closed, generated_at=close).buckets)


def test_sarimax_filter_matches_statsmodels_and_resets_across_shifts(service, tmp_path):
    np = pytest.importorskip("numpy")
    pytest.importorskip("statsmodels")
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    from barbuddy.forecasting.sarimax import (
        SarimaxDemandProvider,
        SarimaxShift,
        _arma_residuals,
        _profile,
    )
    from barbuddy.forecasting.statistical import shift_history, statistical_frame

    observations = np.array([0.0, 1.0, 2.0, np.nan, 0.0, 1.0, np.nan])
    phi, theta = 0.63, -0.24
    expected = (
        SARIMAX(observations, order=(1, 0, 1)).filter([phi, theta, 1.6]).forecast(BUCKET_COUNT)
    )
    result = _arma_residuals(observations[:, None], np.array([phi]), np.array([theta]))
    assert result[:, 0] == pytest.approx(expected)
    filled = np.nan_to_num(observations) + 1
    x = np.column_stack((np.ones(len(filled)), np.arange(len(filled))))
    blocks = (np.stack((np.column_stack((filled, x)), np.column_stack((observations, x))), axis=1),)
    for block in (blocks, (blocks[0][:, :1],)):
        loss, beta, variance = _profile(block, phi, theta)
        valid = np.isfinite(block[0][..., 0]).sum()
        reference = sum(
            SARIMAX(series[:, 0], exog=series[:, 1:], order=(1, 0, 1)).loglike(
                np.r_[beta, phi, theta, variance]
            )
            for series in block[0].transpose(1, 0, 2)
        )
        assert loss == pytest.approx(-2 * reference / valid)
    families = DrinkFamilies(sample_catalog())
    rows = shift_history(service.snapshot_at(service.window.closes_at), families)
    model = SarimaxDemandProvider.fit(
        (SarimaxShift(service.window, rows, True),), families.categories
    )
    thirty = service.window.opens_at + timedelta(seconds=30)
    frame = statistical_frame(service.snapshot_at(thirty), families)
    expected = model.predict(frame, generated_at=thirty)
    late = service.window.closes_at
    model.predict(statistical_frame(service.snapshot_at(late), families), generated_at=late)
    assert model.predict(frame, generated_at=thirty) == expected
    path = tmp_path / "sarimax.joblib"
    model.save(path)
    assert SarimaxDemandProvider.load(path).predict(frame, generated_at=thirty) == expected


def test_holt_winters_weekly_calendar_and_venue_isolation(tmp_path):
    pytest.importorskip("statsmodels")
    pytest.importorskip("torch")
    from barbuddy.forecasting.holt_winters import HoltWintersDemandProvider, ServiceDay
    from barbuddy.forecasting.phase4_calendar import chronological_fixture
    from barbuddy.forecasting.statistical import statistical_frame

    families = DrinkFamilies(sample_catalog())
    days = chronological_fixture(weeks=5)
    model = HoltWintersDemandProvider.fit(days[:28], families)
    assert model.fitted_days == 28
    assert days[0].status == "closed"
    with pytest.raises(ValueError, match="contiguous"):
        HoltWintersDemandProvider.fit(
            (*days[:10], ServiceDay(days[10].venue_id, days[10].day, "missing"), *days[11:28]),
            families,
        )
    with pytest.raises(ValueError, match="consecutive"):
        HoltWintersDemandProvider.fit((*days[:10], *days[11:28]), families)
    frames = [
        statistical_frame(day.history.snapshot_at(day.history.window.opens_at), families)
        for day in (days[29], days[32])
    ]
    weekday, friday = [model.predict(frame, generated_at=frame.cutoff) for frame in frames]
    assert sum(b.counts.tickets for b in friday.buckets) > sum(
        b.counts.tickets for b in weekday.buckets
    )
    path = tmp_path / "holt-winters.joblib"
    model.save(path)
    loaded = HoltWintersDemandProvider.load(path)
    frame = frames[-1]
    assert loaded.predict(frame, generated_at=frame.cutoff) == friday
    other = replace(frame, service_window=replace(frame.service_window, venue_id="other"))
    with pytest.raises(ValueError, match="venue"):
        loaded.predict(other, generated_at=frame.cutoff)


def test_tft_poisson_outputs_and_checkpoint(service, tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("pytorch_forecasting")
    from barbuddy.forecasting.neural import NeuralConfig, NeuralDemandProvider
    from barbuddy.forecasting.sequential import build_sequence_shift, sequence_frame

    families = DrinkFamilies(sample_catalog())
    training = build_sequence_shift("train", service, families, lookback_minutes=1)

    def later(at):
        return at + timedelta(days=1)

    validation_history = ObservationHistory(
        replace(
            service.window,
            opens_at=later(service.window.opens_at),
            closes_at=later(service.window.closes_at),
        ),
        tuple(
            replace(o, arrived_at=later(o.arrived_at), observed_at=later(o.observed_at))
            for o in service.orders
        ),
    )
    validation = build_sequence_shift(
        "validation", validation_history, families, lookback_minutes=1
    )
    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        model = NeuralDemandProvider(
            NeuralConfig(
                architecture="tft", lookback_minutes=1, hidden_size=8, max_epochs=1, patience=1
            )
        )
        model.fit(training.examples[:4], validation=validation.examples[:4])
        path = tmp_path / "tft.pt"
        model.save(path)
        loaded = NeuralDemandProvider.load(path)
        for example in (validation.examples[0], validation.examples[3]):
            frame = sequence_frame(
                validation_history.snapshot_at(example.origin), families, lookback_minutes=1
            )
            forecast = loaded.predict(frame, generated_at=example.origin)
            assert forecast == model.predict(frame, generated_at=example.origin)
            assert forecast.categories == families.categories
            assert tuple(b.ends_at for b in forecast.buckets) == bucket_ends(example.origin)
            assert all(
                b.counts.tickets > 0 and all(value > 0 for value in b.counts.drinks)
                for b in forecast.buckets
            )
            diagnostics = loaded.tft_diagnostics(frame)
            assert sum(diagnostics["encoder_variable_weights"].values()) == pytest.approx(1)
            assert len(diagnostics["encoder_attention_by_horizon"]) == BUCKET_COUNT
        frames = tuple(
            example.features for example in (validation.examples[0], validation.examples[3])
        )
        pair = loaded.predict_many(frames, generated_at=tuple(frame.cutoff for frame in frames))
        for batched, frame in zip(pair, frames, strict=True):
            single = loaded.predict(frame, generated_at=frame.cutoff)
            assert tuple(b.counts.tickets for b in batched.buckets) == pytest.approx(
                tuple(b.counts.tickets for b in single.buckets)
            )
        closed = sequence_frame(
            validation_history.snapshot_at(validation.window.closes_at),
            families,
            lookback_minutes=1,
        )
        assert all(
            b.counts.tickets == 0
            for b in loaded.predict(closed, generated_at=closed.cutoff).buckets
        )
    finally:
        torch.set_num_threads(threads)


def test_prediction_cache_validates_fit_digest_grid_and_blend(service, tmp_path):
    np = pytest.importorskip("numpy")
    pytest.importorskip("torch")
    from barbuddy.forecasting.baseline import RollingAverageProvider
    from barbuddy.forecasting.dataset import build_shift_dataset
    from barbuddy.forecasting.evaluation import count_metrics
    from barbuddy.forecasting.phase4_report import blend_deviance, measure, reduction

    class CountingProvider:
        calls = 0

        def predict(self, features, *, generated_at):
            self.calls += 1
            return RollingAverageProvider().predict(features, generated_at=generated_at)

    def no_tag(*_):
        return False

    shifts = (build_shift_dataset("test", service, DrinkFamilies(sample_catalog())),)
    model = CountingProvider()
    first = measure(tmp_path, {"fit": "v1"}, model, shifts, surge=no_tag, booking=no_tag)
    cached = measure(tmp_path, {"fit": "v1"}, model, shifts, surge=no_tag, booking=no_tag)
    assert model.calls == len(shifts[0].examples)
    assert np.array_equal(first.expected, cached.expected)
    score = count_metrics(first.observed, first.expected)["mean_poisson_deviance"]
    assert all(value == pytest.approx(score) for value in blend_deviance(first, cached).values())
    assert reduction(0, 1) is None
    assert reduction(2, 3) == -50
    next(tmp_path.glob("*.npz")).write_bytes(b"invalid")
    measure(tmp_path, {"fit": "v1"}, model, shifts, surge=no_tag, booking=no_tag)
    assert model.calls == 2 * len(shifts[0].examples)
    moved = (replace(shifts[0], shift_id="different"),)
    mismatch = measure(tmp_path, {"fit": "v1"}, model, moved, surge=no_tag, booking=no_tag)
    with pytest.raises(ValueError, match="identical"):
        blend_deviance(first, mismatch)
