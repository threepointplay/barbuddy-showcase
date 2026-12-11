"""Original duration estimator contracts. Estimation algorithms and defaults are withheld."""

from dataclasses import dataclass
from math import isfinite

from barbuddy.catalog import DrinkCatalog
from barbuddy.domain import Drink


def _nonnegative(value: float, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    if value < 0:
        raise ValueError(f"{label} must be nonnegative")


@dataclass(frozen=True, slots=True)
class DurationConfig:
    """Configuration fields for estimated incremental preparation costs."""

    per_modified_drink_seconds: float
    per_extra_modifier_variant_seconds: float
    per_extra_glassware_kind_seconds: float
    per_extra_ingredient_group_seconds: float
    per_extra_staging_zone_seconds: float
    preparation_family_switch_seconds: float
    retrieval_first_drink_seconds: float
    retrieval_additional_drink_seconds: float
    per_extra_prelaid_glass_savings_seconds: float
    per_repeated_glass_kind_savings_seconds: float
    per_shared_ingredient_group_savings_seconds: float
    per_shared_tool_group_savings_seconds: float
    per_extra_grouped_drink_coordination_seconds: float
    per_extra_preparation_family_in_group_seconds: float
    max_grouped_setup_savings_fraction: float
    consecutive_same_glassware_seconds: float
    consecutive_shared_ingredient_seconds: float
    consecutive_shared_tool_seconds: float
    max_consecutive_savings_fraction: float
    human_seconds: float
    unattended_seconds: float

    def __post_init__(self) -> None:
        for name in self.__dataclass_fields__:
            _nonnegative(getattr(self, name), name)
        if self.max_grouped_setup_savings_fraction > 1:
            raise ValueError("max_grouped_setup_savings_fraction cannot exceed 1")
        if self.max_consecutive_savings_fraction > 1:
            raise ValueError("max_consecutive_savings_fraction cannot exceed 1")


@dataclass(frozen=True, slots=True)
class PreparationContext:
    """Reusable setup known from the preceding instruction of ONE bartender.

    A grouped instruction can contribute several glass types and setup groups.
    Context is NOT a claim that ingredients or equipment are physically present;
    it is only a predictive feature for the next consecutive instruction.
    """

    glassware_kinds: frozenset[str]
    ingredient_groups: frozenset[str]
    tool_groups: frozenset[str]

    @classmethod
    def from_drinks(cls, drinks: tuple[Drink, ...], catalog: DrinkCatalog) -> "PreparationContext":
        profiles = tuple(catalog.resolve(drink).preparation for drink in drinks)
        return cls(
            glassware_kinds=frozenset(p.glassware_kind for p in profiles if p.glassware_kind),
            ingredient_groups=frozenset(g for p in profiles for g in p.ingredient_setup_groups),
            tool_groups=frozenset(g for p in profiles for g in p.tool_setup_groups),
        )


@dataclass(frozen=True, slots=True)
class DurationEstimate:
    """Inspectable prediction, not a time or resource reservation.

    `human_seconds` is how long a bartender is predicted occupied by the
    instruction. `unattended_seconds` is an estimated subsequent equipment-job
    duration, and MUST NOT be added to bartender occupancy. A scheduler is
    responsible for modeling overlaps, start times, and resource availability.
    """

    human_seconds: float
    unattended_seconds: float
    components: tuple[tuple[str, float], ...]
    assumptions: tuple[str, ...] = ()
    # Separately reported reductions, never added again to human_seconds.
    savings_breakdown: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        _nonnegative(self.human_seconds, "human_seconds")
        _nonnegative(self.unattended_seconds, "unattended_seconds")
        if any(not isinstance(name, str) or not name for name, _ in self.components):
            raise ValueError("All component names must be nonempty strings")
        if any(not isfinite(value) or value < 0 for _, value in self.components):
            raise ValueError("All components must be finite nonnegative numbers")
        if not isfinite(sum(value for _, value in self.components)):
            raise ValueError("Component total must be finite")
        if abs(self.human_seconds - sum(value for _, value in self.components)) > 1e-7:
            raise ValueError("Human duration must equal sum of components")
        if any(
            not isinstance(label, str)
            or not label
            or not isinstance(value, (int, float))
            or not isfinite(value)
            or value < 0
            for label, value in self.savings_breakdown
        ):
            raise ValueError("Savings breakdown needs finite nonnegative entries")

    def breakdown(self) -> dict[str, float]:
        return dict(self.components)
