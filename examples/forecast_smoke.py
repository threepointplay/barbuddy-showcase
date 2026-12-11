"""Exercise synthetic observations, feature extraction and the baseline forecast."""

import json
from argparse import ArgumentParser
from datetime import date, timedelta

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.baseline import RollingAverageProvider
from barbuddy.forecasting.contract import HORIZON, DrinkFamilies
from barbuddy.forecasting.dataset import realized_demand
from barbuddy.forecasting.features import extract_features
from barbuddy.simulation.demand import generate_shift
from barbuddy.simulation.demand_profiles import PROFILE_NAMES, demand_profile


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILE_NAMES, default="reservation-heavy-friday")
    parser.add_argument("--date", type=date.fromisoformat, default=date(2026, 11, 27))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--origin-minutes", type=int, default=160, help="Minutes after opening")
    args = parser.parse_args()

    catalog = sample_catalog()
    families = DrinkFamilies(catalog)
    shift = generate_shift(
        catalog, args.date, seed=args.seed, profile=demand_profile(args.profile, catalog)
    )
    if (
        not 0
        <= args.origin_minutes
        <= (shift.window.closes_at - shift.window.opens_at - HORIZON).total_seconds() / 60
    ):
        parser.error("origin must leave a full five-minute horizon during service")
    origin = shift.window.opens_at + timedelta(minutes=args.origin_minutes)
    snapshot = shift.observations.snapshot_at(origin)
    features = extract_features(snapshot, families)
    forecast = RollingAverageProvider().predict(features, generated_at=origin)
    actual = realized_demand(shift.observations, families, origin)

    print(f"Shift {shift.shift_id} | {len(shift.trace)} POS tickets")
    if shift.trace:
        ticket = shift.trace[0]
        sample = {
            "arrived_at": ticket.arrived_at.isoformat(),
            "drinks": [d.definition_id for d in ticket.drinks],
        }
        print(f"Sample realized POS ticket {json.dumps(sample)}")
    print(f"Observation cutoff {origin.isoformat()} | {len(snapshot.orders)} visible POS tickets")
    print(
        f"Model {forecast.model_id} {forecast.model_version} | valid until {forecast.valid_until.isoformat()}"
    )
    print("Drink family order | " + ", ".join(forecast.categories))
    print(
        "Bucket end UTC | predicted tickets | realized tickets | predicted drinks | realized drinks"
    )
    for prediction, target in zip(forecast.buckets, actual, strict=True):
        expected_drinks = [round(count, 2) for count in prediction.counts.drinks]
        print(
            f"{prediction.ends_at:%H:%M:%S} | {prediction.counts.tickets:.2f} | "
            f"{target.counts.tickets} | {expected_drinks} | {list(target.counts.drinks)}"
        )


if __name__ == "__main__":
    main()
