"""Phase 2.5 assignments for a nested whole-shift factorial experiment."""

from dataclasses import dataclass
from datetime import date, timedelta
from random import Random

from barbuddy.catalog import DrinkCatalog
from barbuddy.simulation.demand import SyntheticShift, generate_shift
from barbuddy.simulation.demand_profiles import (
    EXPANDED_TRAIN_PROFILES,
    PROFILE_NAMES,
    UNSEEN_VALIDATION_PROFILES,
    demand_profile,
)

LEGACY_TRAIN_PROFILES = tuple(name for name in PROFILE_NAMES if name != "unexpected-walk-in-surge")
CONDITIONS = ("A", "B", "C", "D")
VALIDATION_PARTITIONS = ("familiar", "unseen")


@dataclass(frozen=True, slots=True)
class FactorialConfig:
    small_shifts: int = 100
    large_shifts: int = 400
    origin_step_seconds: int = 600
    seed_pairs: tuple[tuple[int, int], ...] = ((25017, 171), (25031, 313))
    familiar_repeats: int = 2
    unseen_repeats: int = 3

    def __post_init__(self) -> None:
        if not 14 <= self.small_shifts < self.large_shifts <= 400:
            raise ValueError("Require 14–400 nested training shifts with both sizes represented")
        if min(self.origin_step_seconds, self.familiar_repeats, self.unseen_repeats) < 1:
            raise ValueError("Origin spacing and validation coverage must be positive")
        if (
            self.familiar_repeats * len(LEGACY_TRAIN_PROFILES) > 40
            or self.unseen_repeats * len(UNSEEN_VALIDATION_PROFILES) > 50
        ):
            raise ValueError("Validation assignments must fit between reserved partition dates")
        if not self.seed_pairs or any(
            len({pair[column] for pair in self.seed_pairs}) != len(self.seed_pairs)
            for column in (0, 1)
        ):
            raise ValueError("Replications need distinct generation and training seeds")


@dataclass(frozen=True, slots=True)
class ShiftAssignment:
    service_date: date
    regime: str
    seed: int

    def generate(self, catalog: DrinkCatalog) -> SyntheticShift:
        return generate_shift(
            catalog, self.service_date, seed=self.seed, profile=demand_profile(self.regime, catalog)
        )


@dataclass(frozen=True, slots=True)
class FactorialBlock:
    generation_seed: int
    training_seed: int
    training: dict[str, tuple[ShiftAssignment, ...]]
    stopping: tuple[ShiftAssignment, ...]
    validation: dict[str, tuple[ShiftAssignment, ...]]
    final_holdout: tuple[ShiftAssignment, ...]


def _profile_rotation(profiles: tuple[str, ...], count: int, rng: Random) -> list[str]:
    order: list[str] = []
    while len(order) < count:
        order.extend(rng.sample(profiles, len(profiles)))
    return order[:count]


def _assign(start: date, profiles: list[str], rng: Random) -> tuple[ShiftAssignment, ...]:
    return tuple(
        ShiftAssignment(start + timedelta(days=i), profile, rng.getrandbits(64))
        for i, profile in enumerate(profiles)
    )


def factorial_blocks(config: FactorialConfig) -> tuple[FactorialBlock, ...]:
    """Assign dates and seeds before generating observations or windows.

    Independent RNG streams make evaluation assignments invariant to training size. Half of the
    expanded positions reuse the corresponding legacy shift, while the rest rotate new profiles.
    """
    blocks = []
    for i, (generation, training) in enumerate(config.seed_pairs):
        start = date(2027, 1, 4) + timedelta(days=700 * i)
        legacy_rng, expanded_rng, stopping_rng, familiar_rng, unseen_rng, holdout_rng = (
            Random(f"barbuddy-phase25/{generation}/{name}")
            for name in ("legacy", "expanded", "stopping", "familiar", "unseen", "holdout")
        )
        retained = iter(
            _profile_rotation(LEGACY_TRAIN_PROFILES, (config.large_shifts + 1) // 2, legacy_rng)
        )
        replaced = iter(
            _profile_rotation(LEGACY_TRAIN_PROFILES, config.large_shifts // 2, legacy_rng)
        )
        novel = iter(
            _profile_rotation(EXPANDED_TRAIN_PROFILES, config.large_shifts // 2, expanded_rng)
        )
        legacy = _assign(
            start,
            [next(replaced if j % 2 else retained) for j in range(config.large_shifts)],
            legacy_rng,
        )
        expanded = tuple(
            ShiftAssignment(item.service_date, next(novel), item.seed) if j % 2 else item
            for j, item in enumerate(legacy)
        )
        stopping = _assign(
            start + timedelta(days=410),
            _profile_rotation(LEGACY_TRAIN_PROFILES, 7, stopping_rng),
            stopping_rng,
        )
        familiar_count = len(LEGACY_TRAIN_PROFILES) * config.familiar_repeats
        unseen_count = len(UNSEEN_VALIDATION_PROFILES) * config.unseen_repeats
        familiar = _assign(
            start + timedelta(days=430),
            _profile_rotation(LEGACY_TRAIN_PROFILES, familiar_count, familiar_rng),
            familiar_rng,
        )
        unseen = _assign(
            start + timedelta(days=470),
            _profile_rotation(UNSEEN_VALIDATION_PROFILES, unseen_count, unseen_rng),
            unseen_rng,
        )
        final_profiles = (
            *LEGACY_TRAIN_PROFILES,
            *EXPANDED_TRAIN_PROFILES,
            *UNSEEN_VALIDATION_PROFILES,
            "unexpected-walk-in-surge",
        )
        holdout = _assign(
            start + timedelta(days=520),
            _profile_rotation(final_profiles, len(final_profiles) * 2, holdout_rng),
            holdout_rng,
        )
        blocks.append(
            FactorialBlock(
                generation,
                training,
                {
                    "A": legacy[: config.small_shifts],
                    "B": expanded[: config.small_shifts],
                    "C": legacy,
                    "D": expanded,
                },
                stopping,
                {"familiar": familiar, "unseen": unseen},
                holdout,
            )
        )
    return tuple(blocks)
