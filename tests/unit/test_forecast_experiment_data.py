from dataclasses import replace

import pytest

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import DrinkFamilies
from barbuddy.forecasting.experiment_data import (
    SMOKE_DATA,
    generate_partitions,
    sample_origins,
    window_shifts,
)


def test_experiment_splits_raw_shifts_before_windowing_and_representative_sampling():
    catalog = sample_catalog()
    config = replace(SMOKE_DATA, shifts=21, origin_step_seconds=600)
    raw = generate_partitions(catalog, config)
    assert raw == generate_partitions(catalog, config)
    assert raw.train[-1].window.closes_at < raw.validation[0].window.opens_at
    assert raw.validation[-1].window.closes_at < raw.test[0].window.opens_at
    assert {s.regime for s in raw.test} & set(config.held_out_regimes)
    assert not ({s.regime for s in (*raw.train, *raw.validation)} & set(config.held_out_regimes))
    assert any(
        a.service_date.weekday() == b.service_date.weekday() and a.regime != b.regime
        for a in raw.train
        for b in raw.train
    )
    training = window_shifts(raw.train, DrinkFamilies(catalog), config)
    picked = sample_origins(training, limit=len(training), seed=4)
    assert picked == sample_origins(training, limit=len(training), seed=4)
    assert picked != sample_origins(training, limit=len(training), seed=5)
    assert len(picked) == len(training)
    assert all(any(example in shift.examples for example in picked) for shift in training)
    with pytest.raises(ValueError, match="every demand regime"):
        sample_origins(training, limit=1, seed=4)


def test_training_eda_and_tabular_layout_use_only_available_features():
    np = pytest.importorskip("numpy")
    from barbuddy.forecasting.eda import analyze_training, eda_markdown
    from barbuddy.forecasting.tabular import TabularSchema, bucket_values

    catalog = sample_catalog()
    families = DrinkFamilies(catalog)
    raw = generate_partitions(catalog, SMOKE_DATA)
    shifts = window_shifts(raw.train, families, SMOKE_DATA)
    report = analyze_training(raw.train, shifts, families)
    assert report["dimensions"] == {
        "shifts": 6,
        "origins": 432,
        "features": 94,
        "pooled_features": 107,
        "outputs_per_origin": 70,
        "target_values": 30_240,
    }
    assert report["feature_integrity"]["nan_cells"] == 0
    assert report["seating"]["seated_to_first_order_seconds"]["walk_in"]["p50"] > 0
    assert set(report["shifts"]) == {s.shift_id for s in raw.train}
    assert "Training" in eda_markdown(report).title()
    assert sum(len(party.order_times) for party in raw.train[0].party_activity) == len(
        raw.train[0].trace
    )

    examples = shifts[0].examples[1:3]
    schema = TabularSchema.from_frame(examples[0].features)
    x, y = schema.native(examples)
    pool = schema.pooled_features(x)
    assert pool.shape == (140, 107)
    for index, example in enumerate(examples):
        assert np.array_equal(y[index], np.asarray(bucket_values(example.targets)).reshape(-1))
    i = schema.pooled_names.index("forecast_horizon_fraction")
    assert pool[8, i] == pytest.approx(0.2)
    assert pool[8, schema.pooled_names.index(f"target/drinks/{families.categories[0]}")] == 1
    assert (
        pool[8, schema.pooled_names.index("at_horizon/reserved_covers")]
        == examples[0].features.upcoming[1].reserved_covers
    )
    without_reservations = TabularSchema.from_frame(examples[0].features, ("calendar", "pos"))
    assert not any("reserv" in name or "seat" in name for name in without_reservations.pooled_names)
    bookings_only = TabularSchema.from_frame(examples[0].features, ("calendar", "pos", "bookings"))
    seating_only = TabularSchema.from_frame(examples[0].features, ("calendar", "pos", "seating"))
    split_groups = TabularSchema.from_frame(
        examples[0].features, ("calendar", "pos", "bookings", "seating")
    )
    assert split_groups.pooled_names == schema.pooled_names
    assert "at_horizon/reserved_covers" in bookings_only.pooled_names
    assert not any("seat" in name for name in bookings_only.pooled_names)
    assert "seated_covers_60" in seating_only.pooled_names
    assert not any("reserv" in name for name in seating_only.pooled_names)
