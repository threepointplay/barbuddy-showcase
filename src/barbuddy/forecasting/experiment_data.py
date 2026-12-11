"""Reproducible raw-shift partitions and bounded origin sampling."""

from dataclasses import dataclass
from datetime import date, timedelta
from random import Random

from barbuddy.catalog import DrinkCatalog
from barbuddy.simulation.demand import SyntheticShift, generate_shift
from barbuddy.simulation.demand_profiles import PROFILE_NAMES, demand_profile

from .contract import DrinkFamilies
from .dataset import DatasetSplit, ForecastExample, ShiftDataset, build_shift_dataset, split_shifts


@dataclass(frozen=True, slots=True)
class ExperimentConfig:
    shifts: int = 28
    origin_step_seconds: int = 120
    seed: int = 42
    start_date: date = date(2026, 11, 2)
    validation_fraction: float = 0.2
    test_fraction: float = 0.2
    held_out_regimes: tuple[str, ...] = ("unexpected-walk-in-surge",)

    def __post_init__(self) -> None:
        if self.shifts < 3 or self.origin_step_seconds < 1:
            raise ValueError("At least three shifts and positive origin spacing are required")
        if not 0 < self.test_fraction < 1 or not 0 < self.validation_fraction < 1:
            raise ValueError("Both evaluation fractions must be in (0, 1)")
        if self.test_fraction + self.validation_fraction >= 1:
            raise ValueError("Evaluation fractions must leave room for training")
        if len(set(self.held_out_regimes)) != len(self.held_out_regimes) or set(
            self.held_out_regimes
        ) - set(PROFILE_NAMES):
            raise ValueError("Held-out regimes must be unique known profile names")


SMOKE_DATA = ExperimentConfig(shifts=10, origin_step_seconds=300)
RESEARCH_DATA = ExperimentConfig()


def generate_partitions(
    catalog: DrinkCatalog, config: ExperimentConfig
) -> DatasetSplit[SyntheticShift]:
    """Assign held-out profiles to the test suffix, then split raw shifts."""
    known = tuple(name for name in PROFILE_NAMES if name not in config.held_out_regimes)
    test_count = max(1, int(config.shifts * config.test_fraction))
    if not known or len(config.held_out_regimes) > test_count:
        raise ValueError("Need a known profile and room in test for every held-out profile")
    test_start = config.shifts - test_count
    rng = Random(config.seed)
    shift_seeds = [rng.randrange(2**32) for _ in range(config.shifts)]
    profile_order = []
    while len(profile_order) < config.shifts:
        profile_order.extend(rng.sample(known, len(known)))
    shifts = []
    for index in range(config.shifts):
        test_index = index - test_start
        if 0 <= test_index < len(config.held_out_regimes):
            name = config.held_out_regimes[test_index]
        else:
            name = profile_order[index]
        shifts.append(
            generate_shift(
                catalog,
                config.start_date + timedelta(days=index),
                seed=shift_seeds[index],
                profile=demand_profile(name, catalog),
            )
        )
    return split_shifts(
        shifts,
        validation_fraction=config.validation_fraction,
        test_fraction=config.test_fraction,
        held_out_regimes=frozenset(config.held_out_regimes),
    )


def window_shifts(
    shifts: tuple[SyntheticShift, ...], families: DrinkFamilies, config: ExperimentConfig
) -> tuple[ShiftDataset, ...]:
    """Build examples for one already-assigned partition."""
    return tuple(
        build_shift_dataset(
            shift.shift_id,
            shift.observations,
            families,
            regime=shift.regime,
            origin_step=timedelta(seconds=config.origin_step_seconds),
        )
        for shift in shifts
    )


def sample_origins(
    shifts: tuple[ShiftDataset, ...], *, limit: int, seed: int
) -> tuple[ForecastExample, ...]:
    """Keep whole origin targets, representing every shift or at least every regime."""
    available = [shift for shift in shifts if shift.examples]
    examples = tuple(example for shift in available for example in shift.examples)
    if limit < 1 or not examples:
        raise ValueError("Training requires origins and a positive budget")
    if limit >= len(examples):
        return examples
    groups: dict[str | None, list[int]] = {}
    offset = 0
    for shift in available:
        group = shift.shift_id if limit >= len(available) else shift.regime
        groups.setdefault(group, []).extend(range(offset, offset + len(shift.examples)))
        offset += len(shift.examples)
    if limit < len(groups):
        raise ValueError("Origin budget is too small to represent every demand regime")
    rng = Random(seed)
    selected = {rng.choice(group) for group in groups.values()}
    selected.update(
        rng.sample([i for i in range(len(examples)) if i not in selected], limit - len(selected))
    )
    return tuple(examples[index] for index in sorted(selected))
