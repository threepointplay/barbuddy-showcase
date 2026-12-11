"""Conservative, explicit eligibility for grouping ordered drinks."""

from dataclasses import dataclass

from barbuddy.domain.batches import Batch
from barbuddy.domain.drinks import Drink

from .catalog import DrinkCatalog
from .models import DrinkDefinition


@dataclass(frozen=True, slots=True)
class BatchCompatibility:
    compatible: bool
    reason: str


def check_batch(
    batch: Batch,
    drinks: tuple[Drink, ...],
    catalog: DrinkCatalog,
) -> BatchCompatibility:
    """Check known batch constraints without claiming physical recipe verification.

    The provided drinks must match the batch exactly. Cross-ticket membership is
    permitted; ticket ID does not influence batching feasibility.
    """
    if len({drink.id for drink in drinks}) != len(drinks):
        return BatchCompatibility(False, "Duplicate ordered drink ID")
    if set(batch.drink_ids) != {drink.id for drink in drinks}:
        return BatchCompatibility(False, "Batch IDs do not match provided drinks")

    return check_recipe_batch(
        tuple(catalog.resolve(drink) for drink in drinks),
        mixed_modifiers=len({drink.modifiers for drink in drinks}) > 1,
    )


def check_recipe_batch(
    definitions: tuple[DrinkDefinition, ...], *, mixed_modifiers: bool = False
) -> BatchCompatibility:
    """Check catalog batch permissions without constructing ordered drinks."""
    groups = {definition.batching.group for definition in definitions}
    if len(groups) != 1:
        return BatchCompatibility(False, "Different batch groups")
    if len(definitions) > min(definition.batching.max_size for definition in definitions):
        return BatchCompatibility(False, "Batch size exceeds a definition limit")
    if len({definition.id for definition in definitions}) > 1 and not all(
        definition.batching.allow_cross_definition for definition in definitions
    ):
        return BatchCompatibility(False, "Cross-definition batching not allowed")
    if mixed_modifiers and not all(
        definition.batching.allow_mixed_modifiers for definition in definitions
    ):
        return BatchCompatibility(False, "Mixed modifiers not allowed")
    return BatchCompatibility(True, "Permitted by catalog policy")


def recipes_share_setup(
    definitions: tuple[DrinkDefinition, ...], *, excluded_families: tuple[str, ...]
) -> bool:
    """Check the catalog portion of mixed-recipe shared preparation eligibility."""
    profiles = tuple(d.preparation for d in definitions)
    return (
        len({d.id for d in definitions}) >= 2
        and all(
            not p.required_equipment_kinds and p.family not in excluded_families for p in profiles
        )
        and (
            all(p.glassware_kind for p in profiles)
            or bool(set.intersection(*(set(p.ingredient_setup_groups) for p in profiles)))
            or bool(set.intersection(*(set(p.tool_setup_groups) for p in profiles)))
        )
    )
