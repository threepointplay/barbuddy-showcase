"""Demonstration only: values are illustrative, not measured BARBUDDY defaults."""

from barbuddy.catalog import (
    BatchPolicy,
    DrinkCatalog,
    DrinkDefinition,
    PreparationProfile,
    QualityDimension,
    QualityProfile,
    check_batch,
)
from barbuddy.domain import Batch, Drink

catalog = DrinkCatalog(
    definitions=(
        DrinkDefinition(
            id="margarita",
            name="Margarita",
            preparation=PreparationProfile(
                family="shaken-cocktail",
                estimated_single_seconds=45,
                estimated_additional_drink_seconds=20,
            ),
            quality=QualityProfile(
                dimensions=(QualityDimension.TEMPERATURE, QualityDimension.DILUTION),
                holding_grace_seconds=15,
                holding_sensitivity=0.01,
            ),
            batching=BatchPolicy(
                group="margarita",
                max_size=5,
                allow_mixed_modifiers=True,
            ),
        ),
        DrinkDefinition(
            id="pina-colada",
            name="Pina Colada",
            preparation=PreparationProfile(
                family="blended-cocktail",
                estimated_single_seconds=15,
                estimated_additional_drink_seconds=8,
                required_equipment_kinds=("blender",),
                estimated_unattended_seconds=40,
            ),
            quality=QualityProfile(
                dimensions=(QualityDimension.TEXTURE, QualityDimension.TEMPERATURE),
                holding_grace_seconds=10,
                holding_sensitivity=0.025,
                processing_grace_seconds=10,
                processing_sensitivity=0.02,
            ),
            batching=BatchPolicy(group="pina-colada", max_size=2),
        ),
    )
)

one = Drink(id="D1", ticket_id="T101", definition_id="margarita")
two = Drink(id="D2", ticket_id="T102", definition_id="margarita", modifiers=("salted-rim",))
result = check_batch(Batch(id="B1", drink_ids=(one.id, two.id)), (one, two), catalog)
print(f"Cross-ticket batch compatible: {result.compatible} ({result.reason})")
print(f"Margarita holding sensitivity: {catalog.resolve(one).quality.holding_sensitivity}")
