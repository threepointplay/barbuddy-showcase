from collections import Counter
from dataclasses import asdict, replace
from datetime import date, time, timedelta, timezone
from hashlib import sha256
from json import dumps

import pytest

from barbuddy.catalog import sample_catalog
from barbuddy.forecasting.observations import ReservationStatus, ReservationUpdate
from barbuddy.simulation import MenuChoice
from barbuddy.simulation.demand import DemandProfile, PartyBehavior, VenueConfig, generate_shift
from barbuddy.simulation.demand_profiles import PROFILE_NAMES, demand_profile

FRIDAY = date(2026, 11, 27)


def test_original_profile_feeds_match_phase_two():
    catalog = sample_catalog()
    records = []
    for name in PROFILE_NAMES:
        shift = generate_shift(catalog, FRIDAY, seed=42, profile=demand_profile(name, catalog))
        assert shift.generator_version == "1"
        feeds = shift.observations
        records.append(
            [
                name,
                [asdict(order) for order in feeds.orders],
                [asdict(update) for update in feeds.reservation_updates],
                [asdict(seating) for seating in feeds.seatings],
            ]
        )
    assert sha256(dumps(records, default=str, sort_keys=True).encode()).hexdigest() == (
        "28b0b868e42e6de34206cc98beb0fffc7da212950ade18b2403f0f23a1bc0f55"
    )


def test_shared_participation_and_reservation_specific_delay():
    catalog = sample_catalog()
    opens = VenueConfig().service_window(FRIDAY).opens_at
    bookings = tuple(
        ReservationUpdate(str(i), opens - timedelta(days=1), opens + timedelta(minutes=i * 5), 8)
        for i in range(1, 20)
    )
    profile = DemandProfile(
        walkins_per_hour=0,
        behavior=PartyBehavior(
            cancellation_probability=0,
            no_show_probability=0,
            late_probability=0,
            initial_order_minutes=(1, 1),
            reserved_initial_order_minutes=(3, 3),
            initial_drink_probability=0.5,
            shared_participation=1,
            max_repeat_rounds=0,
        ),
    )
    shift = generate_shift(catalog, FRIDAY, seed=71, profile=profile, bookings=bookings)
    assert shift.generator_version == "2"
    assert 0 < len(shift.trace) < len(bookings)
    assert all(len(ticket.drinks) == 8 for ticket in shift.trace)
    assert all(
        not party.order_times or party.order_times == (party.seated_at + timedelta(minutes=3),)
        for party in shift.party_activity
    )


def test_seed_reproducibility_and_catalog_ticket_trace():
    catalog = sample_catalog()
    profile = demand_profile("reservation-heavy-friday", catalog)
    shift = generate_shift(catalog, FRIDAY, seed=42, profile=profile)
    assert shift == generate_shift(catalog, FRIDAY, seed=42, profile=profile)
    different = generate_shift(catalog, FRIDAY, seed=43, profile=profile)
    assert different.trace != shift.trace
    assert different.reservation_outcomes != shift.reservation_outcomes
    assert shift.trace and shift.reservation_outcomes
    assert shift.seed == 42
    arrivals = tuple(ticket.arrived_at for ticket in shift.trace)
    assert arrivals == tuple(sorted(arrivals))
    assert all(shift.window.opens_at <= at < shift.window.closes_at for at in arrivals)
    assert len({ticket.id for ticket in shift.trace}) == len(shift.trace)
    assert len({len(ticket.drinks) for ticket in shift.trace}) > 1
    for ticket, order in zip(shift.trace, shift.observations.orders, strict=True):
        catalog.validate_drinks(ticket.drinks)
        assert order.arrived_at == order.observed_at == ticket.arrived_at
        assert order.definition_ids == tuple(drink.definition_id for drink in ticket.drinks)


@pytest.mark.parametrize("name", PROFILE_NAMES)
def test_every_profile_generates_catalog_work(name):
    catalog = sample_catalog()
    shift = generate_shift(catalog, FRIDAY, seed=42, profile=demand_profile(name, catalog))
    assert shift.trace and shift.profile.name == name


def test_profile_presets_change_volume_reservations_and_drink_mix():
    catalog = sample_catalog()
    shifts = {
        name: generate_shift(catalog, FRIDAY, seed=27, profile=demand_profile(name, catalog))
        for name in PROFILE_NAMES
    }
    assert len(shifts["busy-saturday"].trace) > 2 * len(shifts["quiet-weekday"].trace)
    assert len(shifts["reservation-heavy-friday"].reservation_outcomes) > len(
        shifts["busy-saturday"].reservation_outcomes
    )
    disruptions = Counter(r.status for r in shifts["reservation-disruptions"].reservation_outcomes)
    assert disruptions[ReservationStatus.CANCELLED] > 0
    assert disruptions[ReservationStatus.NO_SHOW] > 0

    def cocktail_share(name):
        counts = Counter(d.definition_id for t in shifts[name].trace for d in t.drinks)
        return sum(counts[key] for key in ("margarita", "old-fashioned", "pina-colada")) / sum(
            counts.values()
        )

    assert cocktail_share("cocktail-heavy") > cocktail_share("typical-dinner") + 0.15
    surge = shifts["unexpected-walk-in-surge"].profile.surges[0]
    assert surge.walkins_per_hour > 0 and surge.reservations_per_hour == 0
    assert any(surge.reservations_per_hour > 0 for surge in shifts["bursty-event"].profile.surges)


@pytest.mark.parametrize(
    ("behavior", "status", "delay"),
    [
        (
            PartyBehavior(cancellation_probability=1, no_show_probability=0, late_probability=0),
            ReservationStatus.CANCELLED,
            timedelta(minutes=-3),
        ),
        (
            PartyBehavior(cancellation_probability=0, no_show_probability=1, late_probability=0),
            ReservationStatus.NO_SHOW,
            timedelta(minutes=5),
        ),
        (
            PartyBehavior(cancellation_probability=0, no_show_probability=0, late_probability=1),
            ReservationStatus.SEATED,
            timedelta(minutes=2),
        ),
    ],
)
def test_private_reservation_outcome_only_appears_at_update(behavior, status, delay):
    behavior = replace(
        behavior,
        booking_lead_hours=(2, 2),
        cancellation_notice_minutes=(3, 3),
        no_show_grace_minutes=5,
        lateness_minutes=(2, 2),
    )
    profile = DemandProfile(walkins_per_hour=0, reservations_per_hour=25, behavior=behavior)
    shift = generate_shift(sample_catalog(), FRIDAY, seed=44, profile=profile)
    outcome = shift.reservation_outcomes[0]
    booking, update = [
        r
        for r in shift.observations.reservation_updates
        if r.reservation_id == outcome.reservation_id
    ]
    assert booking.status is ReservationStatus.BOOKED
    assert booking.observed_at == booking.scheduled_at - timedelta(hours=2)
    assert update.status is outcome.status is status
    assert update.observed_at == booking.scheduled_at + delay
    assert outcome.seated_at == (update.observed_at if status is ReservationStatus.SEATED else None)
    before = shift.observations.snapshot_at(update.observed_at - timedelta(microseconds=1))
    assert booking in before.pending_reservations
    assert update not in before.reservation_updates
    after = shift.observations.snapshot_at(update.observed_at)
    assert booking not in after.pending_reservations
    assert update in after.reservation_updates
    assert any(s.reservation_id == booking.reservation_id for s in after.seatings) == (
        status is ReservationStatus.SEATED
    )


def test_overnight_venue_preference_and_weekday_controls():
    venue = VenueConfig(
        timezone=timezone(timedelta(hours=-5)),
        opening=time(22),
        closing=time(1),
        observe_seating=False,
    )
    profile = DemandProfile(
        weekday_multipliers=(0, 0, 0, 0, 1, 0, 0),
        menu=(MenuChoice("draft-beer", modifiers=("light-foam",)),),
    )
    catalog = sample_catalog()
    shift = generate_shift(catalog, FRIDAY, seed=19, venue=venue, profile=profile)
    assert shift.window.closes_at - shift.window.opens_at == timedelta(hours=3)
    assert shift.window.opens_at.hour == 3
    assert shift.window.opens_at.astimezone(venue.timezone).date() == FRIDAY
    assert shift.observations.seatings is None
    assert shift.trace
    assert {(d.definition_id, d.modifiers) for ticket in shift.trace for d in ticket.drinks} == {
        ("draft-beer", ("light-foam",))
    }
    assert not generate_shift(
        catalog, FRIDAY + timedelta(days=1), seed=19, venue=venue, profile=profile
    ).trace
    with pytest.raises(KeyError):
        generate_shift(
            catalog, FRIDAY, seed=19, profile=replace(profile, menu=(MenuChoice("unknown"),))
        )


def test_explicit_reservation_schedule_produces_correlated_rounds():
    venue = VenueConfig()
    opens = venue.service_window(FRIDAY).opens_at
    booking = ReservationUpdate(
        "table-one", opens - timedelta(days=1), opens + timedelta(hours=1), 4
    )
    profile = DemandProfile(
        walkins_per_hour=0,
        reservations_per_hour=99,
        behavior=PartyBehavior(
            cancellation_probability=0,
            no_show_probability=0,
            late_probability=0,
            initial_order_minutes=(1, 1),
            repeat_order_minutes=(10, 10),
            initial_drink_probability=1,
            repeat_drink_probability=1,
            repeat_round_probability=1,
            party_preference_probability=1,
        ),
    )
    catalog = sample_catalog()
    shift = generate_shift(catalog, FRIDAY, seed=1, profile=profile, bookings=(booking,))
    assert shift.observations.snapshot_at(opens).pending_reservations == (booking,)
    assert len(shift.reservation_outcomes) == 1
    assert [t.arrived_at for t in shift.trace] == [
        booking.scheduled_at + timedelta(minutes=minutes) for minutes in (1, 11, 21)
    ]
    assert all(len(t.drinks) == booking.party_size for t in shift.trace)
    assert len({d.definition_id for t in shift.trace for d in t.drinks}) == 1
    assert not generate_shift(catalog, FRIDAY, seed=1, profile=profile, bookings=()).trace
    with pytest.raises(ValueError, match="unique"):
        generate_shift(catalog, FRIDAY, seed=1, profile=profile, bookings=(booking, booking))
    with pytest.raises(ValueError, match="positive integer party size"):
        replace(booking, party_size=4.5)
