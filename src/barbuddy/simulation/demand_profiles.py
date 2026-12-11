"""Illustrative profile presets for repeatable forecasting experiments."""

from dataclasses import replace

from barbuddy.catalog import DrinkCatalog

from .demand import DemandProfile, PartyBehavior, Surge
from .workload import MenuChoice

_DEFAULT_BEHAVIOR = PartyBehavior()
_PROFILES = {
    profile.name: profile
    for profile in (
        DemandProfile("quiet-weekday", walkins_per_hour=4, reservations_per_hour=2),
        DemandProfile(),
        DemandProfile(
            "reservation-heavy-friday",
            walkins_per_hour=5,
            reservations_per_hour=25,
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                cancellation_probability=0.02,
                no_show_probability=0.01,
                late_probability=0.06,
                initial_order_minutes=(0.25, 2),
            ),
        ),
        DemandProfile("busy-saturday", walkins_per_hour=24, reservations_per_hour=17),
        DemandProfile("cocktail-heavy"),
        DemandProfile(
            "bursty-event",
            walkins_per_hour=8,
            reservations_per_hour=6,
            surges=(
                Surge(0.34, 22, walkins_per_hour=20, reservations_per_hour=55, jitter_minutes=12),
                Surge(0.66, 15, walkins_per_hour=46, jitter_minutes=16),
            ),
        ),
        DemandProfile(
            "unexpected-walk-in-surge",
            walkins_per_hour=8,
            reservations_per_hour=5,
            surges=(Surge(0.51, 18, walkins_per_hour=105, jitter_minutes=24),),
        ),
        DemandProfile(
            "reservation-disruptions",
            walkins_per_hour=8,
            reservations_per_hour=23,
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                cancellation_probability=0.23,
                no_show_probability=0.25,
                late_probability=0.36,
                lateness_minutes=(5, 30),
            ),
        ),
    )
}

PROFILE_NAMES = tuple(_PROFILES)

_RESEARCH_PROFILES = {
    profile.name: profile
    for profile in (
        DemandProfile(
            "booked-early-dinner",
            walkins_per_hour=5,
            reservations_per_hour=25,
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                cancellation_probability=0.04,
                no_show_probability=0.025,
                late_probability=0.20,
                lateness_minutes=(1, 12),
                reserved_initial_order_minutes=(0.3, 2.0),
                initial_order_minutes=(1, 6),
                front_loaded_initial_delay=True,
            ),
        ),
        DemandProfile(
            "walk-in-table-service",
            walkins_per_hour=22,
            reservations_per_hour=4,
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                initial_order_minutes=(1, 7),
                sizes=((1, 4), (2, 8), (3, 2), (4, 2), (6, 1)),
                shared_participation=0.45,
                repeat_round_probability=0.36,
            ),
        ),
        DemandProfile(
            "group-celebrations",
            walkins_per_hour=8,
            reservations_per_hour=13,
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                sizes=((2, 3), (4, 5), (6, 5), (8, 2)),
                shared_participation=0.65,
                party_preference_probability=0.72,
                repeat_order_minutes=(12, 29),
                repeat_round_probability=0.67,
                repeat_requires_order=True,
            ),
        ),
        DemandProfile(
            "gradual-early-rush",
            walkins_per_hour=12,
            reservations_per_hour=12,
            surges=(Surge(0.16, 78, 24, 28, 6, gradual=True),),
            behavior=replace(_DEFAULT_BEHAVIOR, front_loaded_initial_delay=True),
        ),
        DemandProfile(
            "early-last-round",
            walkins_per_hour=14,
            reservations_per_hour=13,
            bands=((0, 0.60), (0.24, 1.60), (0.64, 1.0), (0.82, 0.40), (0.92, 0.18)),
            behavior=replace(
                _DEFAULT_BEHAVIOR, repeat_taper_minutes=45, repeat_requires_order=True
            ),
        ),
        DemandProfile(
            "late-walk-in-wave",
            walkins_per_hour=14,
            reservations_per_hour=3,
            surges=(Surge(0.73, 32, 65, jitter_minutes=29),),
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                front_loaded_initial_delay=True,
                shared_participation=0.35,
                repeat_taper_minutes=25,
            ),
        ),
        DemandProfile(
            "delayed-booked-service",
            walkins_per_hour=6,
            reservations_per_hour=25,
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                cancellation_probability=0.14,
                no_show_probability=0.15,
                late_probability=0.34,
                lateness_minutes=(4, 24),
                reserved_initial_order_minutes=(2, 10),
                initial_order_minutes=(0.5, 4),
                front_loaded_initial_delay=True,
                shared_participation=0.45,
            ),
        ),
        DemandProfile(
            "long-dinner-rounds",
            walkins_per_hour=13,
            reservations_per_hour=10,
            surges=(Surge(0.43, 96, 21, 7, 18, gradual=True),),
            behavior=replace(
                _DEFAULT_BEHAVIOR,
                repeat_order_minutes=(25, 55),
                repeat_round_probability=0.72,
                shared_participation=0.55,
                max_repeat_rounds=3,
                repeat_requires_order=True,
                repeat_taper_minutes=35,
            ),
        ),
    )
}

EXPANDED_TRAIN_PROFILES = tuple(_RESEARCH_PROFILES)[:5]
UNSEEN_VALIDATION_PROFILES = tuple(_RESEARCH_PROFILES)[5:]
_FAMILY_WEIGHTS = {
    "cocktail-heavy": {"shaken-cocktail": 6, "stirred-cocktail": 6, "blended-cocktail": 6},
    "group-celebrations": {"shaken-cocktail": 2.2, "blended-cocktail": 2.0},
    "late-walk-in-wave": {"shaken-cocktail": 1.5},
    "long-dinner-rounds": {"stirred-cocktail": 1.8},
}


def demand_profile(name: str, catalog: DrinkCatalog) -> DemandProfile:
    """Return a preset which callers can customize with dataclasses.replace."""
    profile = _PROFILES[name] if name in _PROFILES else _RESEARCH_PROFILES[name]
    if name in _FAMILY_WEIGHTS:
        weights = _FAMILY_WEIGHTS[name]
        menu = tuple(
            MenuChoice(item.id, weights.get(item.preparation.family, 1))
            for item in catalog.definitions
        )
        return replace(profile, menu=menu)
    return profile
