"""Venue-scoped recipe composition from as-of training observations."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from json import dumps
from math import fsum, isfinite

from barbuddy.catalog import DrinkCatalog

from .contract import DrinkFamilies
from .observations import ObservationSnapshot, utc


def content_id(value: object) -> str:
    return sha256(dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def catalog_identity(catalog: DrinkCatalog) -> str:
    """Identify the current recipe definitions independently of catalog input order."""
    return content_id([asdict(d) for d in sorted(catalog.definitions, key=lambda d: d.id)])


class CompositionMethod(StrEnum):
    VENUE = "venue-provided"
    EMPIRICAL = "training-frequency"
    CATALOG = "uniform-catalog"


@dataclass(frozen=True, slots=True)
class RecipeWeight:
    definition_id: str
    fraction: float


@dataclass(frozen=True, slots=True)
class FamilyComposition:
    category: str
    method: CompositionMethod
    recipe_weights: tuple[RecipeWeight, ...]
    training_drinks: int

    def __post_init__(self) -> None:
        if not isinstance(self.recipe_weights, tuple) or not all(
            isinstance(weight, RecipeWeight) for weight in self.recipe_weights
        ):
            raise TypeError("Recipe weights must be an immutable tuple")


@dataclass(frozen=True, slots=True)
class RecipeComposition:
    catalog_id: str
    venue_id: str
    families: tuple[FamilyComposition, ...]
    training_cutoff: datetime | None
    unmapped_training_drinks: int

    def __post_init__(self) -> None:
        if not isinstance(self.families, tuple) or not all(
            isinstance(family, FamilyComposition) for family in self.families
        ):
            raise TypeError("Families must be an immutable tuple")
        if self.training_cutoff is not None:
            object.__setattr__(self, "training_cutoff", utc(self.training_cutoff))


def estimate_recipe_composition(
    families: DrinkFamilies,
    *,
    venue_id: str,
    training: tuple[ObservationSnapshot, ...] = (),
    venue_weights: Mapping[str, float] | None = None,
) -> RecipeComposition:
    """Fit one distribution per family from designated, previously observed training shifts.

    Supply one snapshot per service window. An explicit venue mix replaces the entire
    corresponding family; omitted recipes in that family receive zero weight.
    """
    if not venue_id.strip():
        raise ValueError("A venue ID is required")
    overrides = dict(venue_weights or {})
    for recipe, weight in overrides.items():
        if recipe not in families.by_definition:
            raise ValueError(f"Venue mix refers to unknown recipe: {recipe}")
        if (
            isinstance(weight, bool)
            or not isinstance(weight, (int, float))
            or not isfinite(weight)
            or weight < 0
        ):
            raise ValueError("Venue recipe weights must be finite and nonnegative")
    snapshots = tuple(s for s in training if s.window.venue_id == venue_id)
    if len({s.window.opens_at for s in snapshots}) != len(snapshots):
        raise ValueError("Use one training snapshot per venue service window")
    counts = Counter(
        recipe
        for snapshot in snapshots
        for order in snapshot.orders
        for recipe in order.definition_ids
    )
    by_family: dict[str, list[str]] = {category: [] for category in families.categories}
    for recipe, category in sorted(families.by_definition.items()):
        by_family[category].append(recipe)
    estimates = []
    for category, recipes in by_family.items():
        sample_size = sum(counts[r] for r in recipes)
        if any(r in overrides for r in recipes):
            method = CompositionMethod.VENUE
            masses = [overrides.get(r, 0.0) for r in recipes]
        elif sample_size:
            method = CompositionMethod.EMPIRICAL
            masses = [counts[r] for r in recipes]
        else:
            method = CompositionMethod.CATALOG
            masses = [1.0] * len(recipes)
        scale = max(masses)
        if scale == 0:
            raise ValueError(f"Venue mix for {category} requires positive total weight")
        scaled = [m / scale for m in masses]
        total = fsum(scaled)
        estimates.append(
            FamilyComposition(
                category,
                method,
                tuple(RecipeWeight(r, w / total) for r, w in zip(recipes, scaled, strict=True)),
                sample_size,
            )
        )
    return RecipeComposition(
        catalog_identity(families.catalog),
        venue_id,
        tuple(estimates),
        max((s.cutoff for s in snapshots), default=None),
        sum(count for recipe, count in counts.items() if recipe not in families.by_definition),
    )
