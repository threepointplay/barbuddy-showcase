from dataclasses import replace
from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import BUCKET_COUNT, HORIZON, DrinkFamilies
from barbuddy.forecasting.observations import (
    ObservationHistory,
    PosOrder,
    ReservationStatus,
    ReservationUpdate,
    Seating,
    ServiceWindow,
)


@pytest.fixture(scope="module")
def modules():
    np = pytest.importorskip("numpy")
    torch = pytest.importorskip("torch")
    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    yield (
        np,
        import_module("barbuddy.forecasting.sequential"),
        import_module("barbuddy.forecasting.neural"),
    )
    torch.set_num_threads(threads)


def history(day=1, *, count=1):
    start = datetime(2027, 1, day, 17, tzinfo=UTC)

    def sec(value):
        return start + timedelta(seconds=value)

    return ObservationHistory(
        ServiceWindow("venue", start, sec(600), UTC),
        (
            PosOrder(sec(15), sec(45), ("draft-beer",) * count),
            PosOrder(sec(50), sec(75), ("pina-colada",) * count),
            PosOrder(sec(100), sec(100), ("draft-beer",) * count),
        ),
        (
            ReservationUpdate("r", sec(-10), sec(110), 6 * count),
            ReservationUpdate("r", sec(80), sec(110), 6 * count, ReservationStatus.CANCELLED),
        ),
        (Seating(sec(-10), 7), Seating(sec(20), count), Seating(sec(90), count)),
    )


def test_sequence_grid_and_cutoffs_match_online_replay(modules):
    np, sequence, _ = modules
    families = DrinkFamilies(sample_catalog())
    raw = history()
    built = sequence.build_sequence_shift("one", raw, families, lookback_minutes=2)
    frame = built.examples[2].features
    assert frame == sequence.sequence_frame(
        raw.snapshot_at(frame.cutoff), families, lookback_minutes=2
    )
    delayed_origin = built.examples[1].features
    assert delayed_origin.observed_history[-1].counts.tickets == 0
    assert delayed_origin.observed_history[-1].seated_covers == 1
    assert [b.counts.tickets for b in frame.observed_history] == [0, 0, 0, 1]
    assert [b.observed_seconds for b in frame.observed_history] == [0, 0, 30, 30]
    assert [b.counts.drinks[families.index("draft-beer")] for b in frame.observed_history] == [
        0,
        0,
        0,
        1,
    ]
    assert [b.reserved_covers for b in frame.upcoming][:2] == [0, 6]
    assert not any(b.reservations for b in built.examples[3].features.upcoming)
    assert not any(
        b.counts.tickets or b.seated_covers for b in built.examples[0].features.observed_history
    )
    schema = sequence.SequenceSchema.from_frame(frame, lookback_minutes=2, uses_history=True)
    x, y = schema.labeled(built.examples)
    assert x.context.shape == (len(built.examples), 4, 4 + len(schema.tabular.channels))
    assert y.shape == (len(built.examples), BUCKET_COUNT, 1 + len(families.categories))
    assert y.shape[1:] == (10, 7)
    assert np.array_equal(y[2, :2, 0], (0, 1))  # POS arrival, irrespective of reporting delay.
    assert x.future[2, 1, schema.tabular.local_covariates.index("reserved_covers")] == 6
    sparse = sequence.build_sequence_shift(
        "one", raw, families, origin_step=timedelta(seconds=90), lookback_minutes=2
    )
    assert sparse.examples == built.examples[::3]
    offset = sequence.build_sequence_shift(
        "one", raw, families, origin_step=timedelta(seconds=45), lookback_minutes=2
    )
    assert offset.examples[1].features == sequence.sequence_frame(
        raw.snapshot_at(offset.examples[1].origin), families, lookback_minutes=2
    )
    second = sequence.build_sequence_shift(
        "two", history(2, count=90), families, lookback_minutes=2
    )
    assert not any(b.counts.tickets for b in second.examples[0].features.observed_history)
    assert second.examples[0].features.observed_history[-1].ends_at == second.window.opens_at


def test_joint_ablation_removes_both_feeds_for_each_neural_context(modules):
    np, sequence, _ = modules
    families = DrinkFamilies(sample_catalog())
    raw = history()
    cutoff = raw.window.opens_at + timedelta(seconds=60)
    full = sequence.sequence_frame(raw.snapshot_at(cutoff), families, lookback_minutes=2)
    no_feeds = replace(raw, seatings=None, reservation_updates=())
    omitted = sequence.sequence_frame(no_feeds.snapshot_at(cutoff), families, lookback_minutes=2)
    for uses_history in (True, False):
        schema = sequence.SequenceSchema.from_frame(
            full, lookback_minutes=2, uses_history=uses_history, groups=("calendar", "pos")
        )
        a = schema.inputs((full,))
        b = schema.inputs((omitted,))
        assert np.array_equal(a.context, b.context)
        assert np.array_equal(a.future, b.future)


def test_pos_only_schema_supports_empty_horizon_covariates(modules):
    _, sequence, _ = modules
    raw = history()
    frame = sequence.sequence_frame(
        raw.snapshot_at(raw.window.opens_at), DrinkFamilies(sample_catalog())
    )
    schema = sequence.SequenceSchema.from_frame(
        frame, lookback_minutes=30, uses_history=True, groups=("pos",)
    )
    inputs = schema.inputs((frame,))
    standardized = sequence.NeuralPreprocessing.fit(inputs).transform(inputs)
    assert standardized.future.shape == (1, BUCKET_COUNT, 0)


@pytest.mark.parametrize("architecture", ("lstm", "tabular-mlp", "history-mlp"))
def test_provider_fit_scaling_evaluation_and_checkpoint(modules, tmp_path, architecture):
    np, sequence, neural = modules
    families = DrinkFamilies(sample_catalog())
    train = sequence.build_sequence_shift("one", history(), families, lookback_minutes=2)
    validation = sequence.build_sequence_shift(
        "two", history(2, count=10), families, lookback_minutes=2
    )
    config = neural.NeuralConfig(
        architecture=architecture,
        lookback_minutes=2,
        hidden_size=8,
        batch_size=8,
        max_epochs=3,
        patience=2,
    )
    provider = neural.NeuralDemandProvider(config).fit(
        train.examples, validation=validation.examples
    )
    state = provider._state()
    train_inputs = state.schema.inputs(tuple(e.features for e in train.examples))
    val_inputs = state.schema.inputs(tuple(e.features for e in validation.examples))
    valid_rows = train_inputs.context
    if architecture != "tabular-mlp":
        valid_rows = valid_rows[valid_rows[..., 0] > 0, 1:]
        assert np.count_nonzero(state.preprocessing.transform(train_inputs).context[0]) == 0
    assert np.allclose(state.preprocessing.context.mean, valid_rows.mean(axis=0))
    assert np.allclose(state.preprocessing.future.mean, train_inputs.future.mean(axis=(0, 1)))
    assert not np.array_equal(train_inputs.context, val_inputs.context)
    assert not np.array_equal(train_inputs.future, val_inputs.future)

    example = validation.examples[2]
    forecast = provider.predict(example.features, generated_at=example.origin)
    assert forecast.categories == families.categories
    assert forecast.model_id == architecture and forecast.model_version == neural.MODEL_VERSION
    assert forecast.observation_cutoff == example.origin
    assert forecast.horizon == HORIZON
    assert tuple(b.ends_at for b in forecast.buckets) == tuple(b.ends_at for b in example.targets)
    counts = np.array([(b.counts.tickets, *b.counts.drinks) for b in forecast.buckets])
    assert np.isfinite(counts).all() and (counts >= 0).all()
    assert provider.predict(example.features, generated_at=example.origin) == forecast
    closed = replace(
        example.features,
        upcoming=tuple(replace(b, open_seconds=0) for b in example.features.upcoming),
    )
    assert all(
        b.counts.tickets == 0 and not any(b.counts.drinks)
        for b in provider.predict(closed, generated_at=example.origin).buckets
    )

    artifact = tmp_path / "model.pt"
    provider.save(artifact)
    restored = neural.NeuralDemandProvider.load(artifact)
    assert restored.metadata == provider.metadata
    assert restored.predict(example.features, generated_at=example.origin) == forecast
    repeat = neural.NeuralDemandProvider(config).fit(train.examples, validation=validation.examples)
    assert repeat.predict(example.features, generated_at=example.origin) == forecast
    assert [replace(row, seconds=0) for row in provider.metadata.epochs] == [
        replace(row, seconds=0) for row in repeat.metadata.epochs
    ]

    metrics = import_module("barbuddy.forecasting.evaluation")
    scored = metrics.evaluate_forecasts(provider, (validation,))
    best = min(provider.metadata.epochs, key=lambda row: row.validation_deviance)
    assert best.epoch == provider.metadata.selected_epoch
    assert scored["overall"]["bucket"]["all_cells"]["mean_poisson_deviance"] == pytest.approx(
        best.validation_deviance, abs=1e-6
    )
    with pytest.raises(ValueError, match="follow the training"):
        provider.fit(train.examples, validation=train.examples)
