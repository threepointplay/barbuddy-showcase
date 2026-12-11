from dataclasses import replace
from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.contract import DemandCounts, DrinkFamilies
from barbuddy.forecasting.dataset import DatasetSplit, build_shift_dataset
from barbuddy.forecasting.observations import ObservationHistory, PosOrder, ServiceWindow


@pytest.fixture(scope="module")
def classical():
    for library in ("numpy", "joblib", "sklearn", "xgboost"):
        pytest.importorskip(library)
    return import_module("barbuddy.forecasting.classical")


@pytest.fixture(scope="module")
def small_partitions():
    families = DrinkFamilies(sample_catalog())
    shifts = []
    for day in range(3):
        start = datetime(2026, 11, 2 + day, 17, tzinfo=UTC)
        window = ServiceWindow("venue", start, start + timedelta(minutes=16), UTC)
        orders = []
        for i, second in enumerate(range(24, 925, 39 + day * 4)):
            instant = start + timedelta(seconds=second)
            drinks = ("draft-beer",) if i % 2 else ("draft-beer", "pina-colada")
            orders.append(PosOrder(instant, instant, drinks))
        shifts.append(
            build_shift_dataset(
                f"shift-{day}",
                ObservationHistory(window, tuple(orders)),
                families,
                regime="held-out" if day == 2 else "mixed",
                origin_step=timedelta(seconds=90),
            )
        )
    return DatasetSplit((shifts[0],), (shifts[1],), (shifts[2],))


def small_config(classical, model):
    return {
        "forest": classical.RandomForestConfig(
            n_estimators=5, max_depth=3, min_samples_leaf=1, n_jobs=1
        ),
        "svr": classical.SVRConfig(origin_limit=20),
        "xgb": classical.XGBoostConfig(
            n_estimators=8, max_depth=2, early_stopping_rounds=2, n_jobs=1
        ),
    }[model]


@pytest.mark.parametrize("kind", ["forest", "svr", "xgb"])
def test_training_prediction_and_artifact_round_trip(classical, small_partitions, tmp_path, kind):
    train = small_partitions.train[0].examples
    validation = small_partitions.validation[0].examples if kind == "xgb" else ()
    holdout = small_partitions.test[0].examples[0]
    config = small_config(classical, kind)
    provider = classical.ClassicalProvider(config).fit(train, validation=validation)
    raw = provider.predict_detailed(holdout.features, generated_at=holdout.origin)
    forecast = raw.forecast
    assert forecast.model_id == config.model_id
    assert forecast.categories == holdout.features.categories
    assert tuple(row.ends_at for row in forecast.buckets) == tuple(
        row.ends_at for row in holdout.targets
    )
    assert len(forecast.buckets) == 10
    inactive = forecast.categories.index("shaken-cocktail")
    assert all(row.counts.drinks[inactive] == 0 for row in forecast.buckets)
    assert any(row.counts.tickets > 0 for row in forecast.buckets)
    assert provider.metadata.training_rows == len(train) * (1 if kind == "forest" else 70)
    assert provider.metadata.validation_rows == len(validation) * 70
    assert (provider.feature_importance() is None) == (kind == "svr")
    assert (provider.metadata.best_boosting_round is not None) == (kind == "xgb")

    artifact = tmp_path / "model.joblib"
    provider.save(artifact)
    loaded = classical.ClassicalProvider.load(artifact)
    assert loaded.metadata == provider.metadata
    assert loaded.predict_detailed(holdout.features, generated_at=holdout.origin) == raw
    repeat = classical.ClassicalProvider(config).fit(train, validation=validation)
    assert repeat.predict(holdout.features, generated_at=holdout.origin) == forecast


@pytest.mark.parametrize("kind", ["forest", "svr", "xgb"])
def test_all_zero_targets_produce_a_constant_forecast(classical, small_partitions, kind):
    original = small_partitions.train[0].examples[0]
    zero_example = replace(
        original,
        targets=tuple(replace(b, counts=DemandCounts(0, (0,) * 6)) for b in original.targets),
    )
    model = classical.ClassicalProvider(small_config(classical, kind)).fit((zero_example,))
    forecast = model.predict(original.features, generated_at=original.origin)
    assert model.metadata.active_outputs == model.metadata.training_rows == 0
    assert all(bucket.counts == DemandCounts(0, (0,) * 6) for bucket in forecast.buckets)


def test_trained_forecast_closes_zero_exposure_buckets(classical, small_partitions):
    train = small_partitions.train[0].examples
    model = classical.ClassicalProvider(small_config(classical, "forest")).fit(train)
    example = train[0]
    features = replace(
        example.features,
        upcoming=tuple(replace(bucket, open_seconds=0) for bucket in example.features.upcoming),
    )
    forecast = model.predict(features, generated_at=example.origin)
    assert all(bucket.counts == DemandCounts(0, (0,) * 6) for bucket in forecast.buckets)


def test_poisson_forest_with_sparse_and_single_active_output(classical, small_partitions):
    train = small_partitions.train[0].examples
    settings = replace(small_config(classical, "forest"), criterion="poisson")
    provider = classical.ClassicalProvider(settings).fit(train)
    assert provider.metadata.active_outputs > 1
    provider.predict(train[0].features, generated_at=train[0].origin)
    first = train[0]
    targets = tuple(
        replace(b, counts=DemandCounts(int(i == 0), (0,) * 6)) for i, b in enumerate(first.targets)
    )
    provider.fit((replace(first, targets=targets),))
    forecast = provider.predict(first.features, generated_at=first.origin)
    assert provider.metadata.active_outputs == 1
    assert forecast.buckets[0].counts.tickets == 1
    assert sum(b.counts.tickets for b in forecast.buckets[1:]) == 0


def test_svr_scaler_and_model_budgets_cannot_use_evaluation_rows(classical, small_partitions):
    np = pytest.importorskip("numpy")
    train = small_partitions.train[0].examples
    validation = small_partitions.validation[0].examples
    svr = classical.ClassicalProvider(small_config(classical, "svr")).fit(train)
    state = svr._state()
    x, _ = state.schema.native(train)
    expected_scaler = state.schema.pooled_features(x).mean(axis=0, dtype=float)
    assert np.allclose(state.estimator.named_steps["standardscaler"].mean_, expected_scaler)
    with pytest.raises(ValueError, match="only used for XGBoost"):
        svr.fit(train, validation=validation)
    with pytest.raises(ValueError, match="configured budget"):
        classical.ClassicalProvider(replace(svr.config, origin_limit=1)).fit(train)
    with pytest.raises(ValueError, match="follow the training"):
        classical.ClassicalProvider(small_config(classical, "xgb")).fit(train, validation=train)
    with pytest.raises(ValueError, match="exceed the XGBoost budget"):
        config = replace(small_config(classical, "xgb"), validation_origin_limit=1)
        classical.ClassicalProvider(config).fit(train, validation=validation)


def test_prediction_policy_clips_negatives_and_rejects_invalid_shapes(classical, small_partitions):
    np = pytest.importorskip("numpy")
    train = small_partitions.train[0].examples
    provider = classical.ClassicalProvider(small_config(classical, "svr")).fit(train)
    original = provider._state()

    class Estimator:
        def __init__(self, response):
            self.response = response

        def predict(self, features):
            return self.response

    def estimate(values):
        provider._fitted = replace(original, estimator=Estimator(values))
        return provider.predict_detailed(train[0].features, generated_at=train[0].origin)

    result = estimate(np.full(70, -0.1))
    assert result.negative_values_clipped == 70
    assert len(result.raw_counts) == 10
    assert result.raw_counts[0] == pytest.approx((-0.1,) * 7)
    assert all(bucket.counts == DemandCounts(0, (0,) * 6) for bucket in result.forecast.buckets)
    from barbuddy.forecasting.evaluation import evaluate_forecasts

    scored = evaluate_forecasts(provider, (small_partitions.train[0],), surge_at=lambda _, __: True)
    raw = scored["prediction_distribution"]["raw"]["tickets"]["bucket"]
    served = scored["prediction_distribution"]["served"]["tickets"]["bucket"]
    assert raw["fraction_negative"] == 1
    assert raw["mean_negative_magnitude"] == pytest.approx(0.1)
    assert served["fraction_zero"] == 1
    assert raw["by_target"]["nonzero"]["bias"] < served["by_target"]["nonzero"]["bias"]
    assert scored["overall"]["bucket"]["tickets"]["fraction_floored"] == 1
    assert scored["by_demand_intensity"]["arrival_surge"]["origins"] == scored["origins"]
    for invalid in (np.full(70, np.nan), np.zeros((10, 7))):
        with pytest.raises(ValueError, match="invalid shape or nonfinite"):
            estimate(invalid)


def test_comparison_covers_identical_origins_and_writes_model_artifacts(
    classical, small_partitions, tmp_path
):
    from barbuddy.forecasting.experiment import (
        classical_candidates,
        comparison_markdown,
        rolling_average_candidate,
        run_comparison,
    )

    overrides = {
        "random-forest": {"n_estimators": 5, "n_jobs": 1},
        "xgboost": {"n_estimators": 8, "n_jobs": 1},
    }
    candidates = (
        rolling_average_candidate(),
        *classical_candidates(preset="smoke", seed=31, overrides=overrides),
    )
    report = run_comparison(small_partitions, candidates, partition="test", artifacts=tmp_path)
    models = report["models"]
    assert len({m["evaluation"]["origin_sha256"] for m in models.values()}) == 1
    assert all(set(m["evaluation"]["by_profile"]) == {"held-out"} for m in models.values())
    assert all(
        m["training"].get("training_origins_by_profile", {}).get("held-out") is None
        for m in models.values()
    )
    assert sorted(file.stem for file in tmp_path.glob("*.joblib")) == [
        "random-forest",
        "svr",
        "xgboost",
    ]
    assert "Ticket MAE" in comparison_markdown(report)
    with pytest.raises(ValueError, match="disjoint chronological"):
        run_comparison(
            replace(small_partitions, test=small_partitions.validation),
            candidates,
            partition="test",
        )
