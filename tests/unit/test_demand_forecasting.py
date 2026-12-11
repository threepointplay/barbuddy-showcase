from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from barbuddy.catalog import DrinkCatalog, sample_catalog
from barbuddy.forecasting.baseline import RollingAverageProvider
from barbuddy.forecasting.contract import (
    BUCKET_COUNT,
    BUCKET_DURATION,
    HORIZON,
    DemandCounts,
    DrinkFamilies,
    ForecastQuantile,
)
from barbuddy.forecasting.dataset import (
    ShiftDataset,
    build_shift_dataset,
    realized_demand,
    split_shifts,
)
from barbuddy.forecasting.features import FeatureConfig, extract_features
from barbuddy.forecasting.observations import (
    ObservationHistory,
    PosOrder,
    ReservationStatus,
    ReservationUpdate,
    Seating,
    ServiceWindow,
)

OPEN = datetime(2026, 11, 27, 22, tzinfo=UTC)
FAMILIES = DrinkFamilies(sample_catalog())


def at(seconds: float) -> datetime:
    return OPEN + timedelta(seconds=seconds)


def order(seconds, *drinks, received=None):
    return PosOrder(at(seconds), at(seconds if received is None else received), drinks)


def window(duration=1200):
    return ServiceWindow("venue", OPEN, at(duration), timezone(timedelta(hours=-5)))


def test_future_mutations_do_not_change_snapshots_or_features():
    known = ReservationUpdate("known", at(-3600), at(330), 6)
    later = ReservationUpdate("future-booking", at(325), at(350), 10)
    received_seating = Seating(at(300), 4)
    visible_order = order(300, "draft-beer", "draft-beer")
    past_arrival_received_later = order(298, "margarita", received=305)
    history = ObservationHistory(
        window(),
        (visible_order, past_arrival_received_later, order(340, "margarita")),
        (known, later, replace(known, observed_at=at(310), status=ReservationStatus.CANCELLED)),
        (Seating(at(340), 8), received_seating),
    )
    modified = ObservationHistory(
        history.window,
        (visible_order, order(298, "old-fashioned", received=305), order(380, "pina-colada")),
        (known, replace(known, observed_at=at(310), scheduled_at=at(350), party_size=2)),
        (received_seating,),
    )
    cutoff = at(300)
    snapshot = history.snapshot_at(cutoff)
    assert snapshot == modified.snapshot_at(cutoff)
    assert snapshot.orders == (visible_order,)
    assert snapshot.reservation_updates == snapshot.pending_reservations == (known,)
    assert snapshot.seatings == (received_seating,)
    assert history.snapshot_at(at(305)).orders == (visible_order, past_arrival_received_later)
    assert history.snapshot_at(at(310)).pending_reservations == ()
    assert modified.snapshot_at(at(310)).pending_reservations[0].party_size == 2
    assert later in history.snapshot_at(at(325)).pending_reservations
    with pytest.raises(ValueError, match="available at cutoff"):
        replace(snapshot, reservation_updates=(later,))
    first = extract_features(snapshot, FAMILIES)
    second = extract_features(modified.snapshot_at(cutoff), FAMILIES)
    assert first == second
    assert first.tabular() == second.tabular()
    assert "regime" not in first.tabular()
    assert first.upcoming[0].reservations == 1
    assert first.upcoming[0].reserved_covers == 6
    assert first.recent[0].seated_covers == 4
    assert first.recent[0].mean_ticket_size == 2
    assert realized_demand(history, FAMILIES, cutoff) != realized_demand(modified, FAMILIES, cutoff)


def test_feature_windows_rates_and_missing_seating():
    history = ObservationHistory(
        window(), (order(0, "draft-beer"), order(45, "draft-beer"), order(60, "margarita"))
    )
    config = FeatureConfig(history_bucket_seconds=15, lookback_seconds=(30, 90))
    features = extract_features(history.snapshot_at(at(60)), FAMILIES, config)
    assert tuple(b.observed_seconds for b in features.history) == (0, 0, 15, 15, 15, 15)
    assert len(features.history) == 6
    assert features.weekday == 4
    assert features.time_sin == pytest.approx(-0.967046, abs=1e-6)
    assert features.recent[-1].observed_seconds == 60
    assert features.recent[-1].counts.tickets == 3
    assert features.ticket_rate_change_per_minute == 4
    row = features.tabular()
    assert row["tickets_30"] == row["drinks_30"] == 2
    assert row["drinks_30/shaken-cocktail"] == 1
    assert row["weekday_4"] == 1
    assert row["seating_observed"] == row["seated_covers_30"] == 0
    with pytest.raises(ValueError, match="multiples"):
        FeatureConfig(history_bucket_seconds=12, lookback_seconds=(30,))


def test_dataset_target_alignment_and_shift_boundaries():
    history = ObservationHistory(
        window(365),
        (
            order(0, "draft-beer"),
            order(0.000001, "draft-beer", "margarita"),
            order(30, "draft-beer", received=305),
            order(30.000001, "pina-colada"),
            order(300, "rum-coke"),
            order(300.000001, "draft-beer"),
            order(364.999999, "margarita"),
        ),
    )
    dataset = build_shift_dataset("shift", history, FAMILIES)
    assert [example.origin for example in dataset.examples] == [at(0), at(30), at(60)]
    first = dataset.examples[0]
    assert first.features.recent[0].counts.tickets == 1
    assert first.features.recent[0].observed_seconds == 0
    assert len(first.targets) == BUCKET_COUNT == 10
    assert tuple(b.ends_at for b in first.targets) == tuple(at(s) for s in range(30, 301, 30))
    assert tuple(b.counts.tickets for b in first.targets) == (2, 1, 0, 0, 0, 0, 0, 0, 0, 1)
    assert first.targets[0].counts.drinks[FAMILIES.index("draft-beer")] == 2
    assert first.targets[0].counts.drinks[FAMILIES.index("margarita")] == 1
    assert first.targets[1].counts.drinks[FAMILIES.index("pina-colada")] == 1
    assert dataset.examples[-1].targets[-1].ends_at == at(360)
    assert sum(b.counts.tickets for b in realized_demand(history, FAMILIES, at(65))) == 3
    with pytest.raises(ValueError, match="complete horizon"):
        realized_demand(history, FAMILIES, at(65.000001))
    with pytest.raises(ValueError, match="complete horizon"):
        realized_demand(history, FAMILIES, at(-1))
    with pytest.raises(ValueError, match="within the service window"):
        replace(history, orders=(*history.orders, order(365, "margarita")))
    assert not build_shift_dataset("short", ObservationHistory(window(299)), FAMILIES).examples


def test_chronological_split_keeps_overlapping_windows_and_excludes_held_out_regimes():
    shifts = []
    for day in range(8):
        opens = OPEN + timedelta(days=day)
        service = ServiceWindow("venue", opens, opens + timedelta(hours=6), UTC)
        shifts.append(ShiftDataset(str(day), service, "surge" if day == 5 else "normal", ()))
    alternate = replace(shifts[4], shift_id="alternate")
    shifts.append(alternate)
    options = {"held_out_regimes": frozenset({"surge"})}
    splits = split_shifts(reversed(shifts), **options)
    assert splits == split_shifts(shifts, **options)
    assert tuple(s.shift_id for s in splits.train) == ("0", "1", "2", "3")
    assert tuple(s.shift_id for s in splits.validation) == ("4", "alternate")
    assert tuple(s.shift_id for s in splits.test) == ("5", "6", "7")
    assert len({s.shift_id for s in (*splits.train, *splits.validation, *splits.test)}) == len(
        shifts
    )
    assert max(s.window.closes_at for s in splits.validation) <= splits.test[0].window.opens_at
    with pytest.raises(ValueError, match="unique"):
        split_shifts((*shifts, shifts[0]))
    with pytest.raises(ValueError, match="earlier shift groups"):
        split_shifts(shifts, held_out_regimes=frozenset({"normal"}))


def test_families_reuse_preparation_and_distinguish_equipment():
    catalog = sample_catalog()
    margarita = catalog.get("margarita")
    second = replace(margarita, id="second-shaken")
    powered = replace(
        margarita,
        id="powered-shaken",
        preparation=replace(margarita.preparation, required_equipment_kinds=("mixer",)),
    )
    families = DrinkFamilies(DrinkCatalog((*catalog.definitions, second, powered)))
    assert families.by_definition["second-shaken"] == "shaken-cocktail"
    assert families.by_definition["powered-shaken"] == "shaken-cocktail[manual:mixer]"
    assert families.by_definition["pina-colada"] == "blended-cocktail[unattended:blender]"


def test_rolling_forecast_pro_rates_open_time_and_warmup():
    history = ObservationHistory(
        window(620), (order(400, "pina-colada"), order(600, "margarita", "margarita"))
    )
    provider = RollingAverageProvider()
    features = extract_features(history.snapshot_at(at(600)), FAMILIES)
    forecast = provider.predict(features, generated_at=at(601))
    assert forecast.observation_cutoff == at(600)
    assert forecast.generated_at == at(601)
    assert forecast.valid_until == at(900)
    assert forecast.horizon == HORIZON and forecast.bucket_duration == BUCKET_DURATION
    assert forecast.buckets[0].counts.tickets == pytest.approx(2 * 20 / 300)
    assert forecast.buckets[0].counts.drinks[FAMILIES.index("margarita")] == pytest.approx(
        2 * 20 / 300
    )
    assert all(
        bucket.counts.tickets == sum(bucket.counts.drinks) == 0 for bucket in forecast.buckets[1:]
    )
    initial = provider.predict(
        extract_features(history.snapshot_at(OPEN), FAMILIES), generated_at=OPEN
    )
    assert all(bucket.counts.tickets == 0 for bucket in initial.buckets)
    with pytest.raises(FrozenInstanceError):
        forecast.model_id = "other"


@pytest.mark.parametrize("count", [-1, float("inf"), -float("inf"), float("nan"), True])
def test_invalid_expected_counts_are_rejected(count):
    with pytest.raises(ValueError, match="finite nonnegative"):
        DemandCounts(count, (1,))
    with pytest.raises(ValueError, match="finite nonnegative"):
        DemandCounts(1, (count,))


def test_forecast_validates_shape_grid_timestamps_categories_and_uncertainty():
    features = extract_features(ObservationHistory(window()).snapshot_at(at(600)), FAMILIES)
    forecast = RollingAverageProvider().predict(features, generated_at=at(600))
    for invalid in (
        {"buckets": forecast.buckets[:-1]},
        {"buckets": tuple(reversed(forecast.buckets))},
        {
            "buckets": (
                replace(forecast.buckets[0], counts=DemandCounts(1, (1,))),
                *forecast.buckets[1:],
            )
        },
        {"categories": (*forecast.categories, forecast.categories[0])},
        {"categories": tuple(reversed(forecast.categories))},
        {"model_id": ""},
        {"bucket_duration": timedelta(seconds=60)},
        {"horizon": timedelta(minutes=3)},
        {"generated_at": at(599)},
        {"generated_at": at(900)},
        {"observation_cutoff": at(600).replace(tzinfo=None)},
    ):
        with pytest.raises(ValueError):
            replace(forecast, **invalid)
    lower = ForecastQuantile(0.1, forecast.buckets)
    upper = ForecastQuantile(0.9, forecast.buckets)
    assert replace(forecast, quantiles=(lower, upper)).quantiles == (lower, upper)
    with pytest.raises(ValueError, match="probabilities"):
        replace(forecast, quantiles=(upper, lower))
    with pytest.raises(ValueError, match="ordered forecast grid"):
        replace(forecast, quantiles=(replace(lower, buckets=()),))
    with pytest.raises(ValueError, match="nondecreasing"):
        higher_counts = replace(
            forecast.buckets[0], counts=DemandCounts(1, (0,) * len(forecast.categories))
        )
        replace(
            forecast,
            quantiles=(replace(lower, buckets=(higher_counts, *forecast.buckets[1:])), upper),
        )
