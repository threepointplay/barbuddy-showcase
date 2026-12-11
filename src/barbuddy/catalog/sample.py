"""Six representative synthetic Drink Definitions for examples and tests.

All times (seconds), batching limits, modifiers, and degradation coefficients
are ILLUSTRATIVE assumptions; they are not measured recipes, operator speed,
or scientifically calibrated quality functions. Not for live service use.
"""

from .catalog import DrinkCatalog
from .models import (
    BatchPolicy,
    DrinkDefinition,
    PreparationProfile,
    QualityDimension,
    QualityProfile,
)


def sample_catalog() -> DrinkCatalog:
    """Return a fresh immutable reference catalog for simulation development."""
    return DrinkCatalog(
        definitions=(
            DrinkDefinition(
                id="rum-coke",
                name="Rum & Coke",
                preparation=PreparationProfile(
                    family="built-highball",
                    estimated_single_seconds=25,
                    estimated_additional_drink_seconds=12,
                    glassware_kind="highball",
                    ingredient_setup_groups=("rum", "cola", "ice"),
                    tool_setup_groups=("jigger", "bar-spoon"),
                ),
                quality=QualityProfile(
                    dimensions=(QualityDimension.CARBONATION, QualityDimension.DILUTION),
                    holding_grace_seconds=12,
                    holding_sensitivity=0.006,
                ),
                batching=BatchPolicy(group="rum-coke", max_size=4, allow_mixed_modifiers=False),
            ),
            DrinkDefinition(
                id="margarita",
                name="Margarita",
                preparation=PreparationProfile(
                    family="shaken-cocktail",
                    estimated_single_seconds=45,
                    estimated_additional_drink_seconds=20,
                    glassware_kind="rocks",
                    ingredient_setup_groups=("tequila", "citrus", "triple-sec"),
                    tool_setup_groups=("jigger", "shaker"),
                ),
                quality=QualityProfile(
                    dimensions=(QualityDimension.TEMPERATURE, QualityDimension.DILUTION),
                    holding_grace_seconds=15,
                    holding_sensitivity=0.01,
                ),
                batching=BatchPolicy(group="margarita", max_size=5, allow_mixed_modifiers=True),
            ),
            DrinkDefinition(
                id="old-fashioned",
                name="Old Fashioned",
                preparation=PreparationProfile(
                    family="stirred-cocktail",
                    estimated_single_seconds=65,
                    estimated_additional_drink_seconds=32,
                    glassware_kind="rocks",
                    ingredient_setup_groups=("whiskey", "bitters", "sugar"),
                    tool_setup_groups=("jigger", "bar-spoon"),
                ),
                quality=QualityProfile(
                    dimensions=(QualityDimension.DILUTION, QualityDimension.TEMPERATURE),
                    holding_grace_seconds=40,
                    holding_sensitivity=0.003,
                ),
                batching=BatchPolicy(group="old-fashioned", max_size=3),
            ),
            DrinkDefinition(
                id="draft-beer",
                name="Draft Beer",
                preparation=PreparationProfile(
                    family="draft-pour",
                    estimated_single_seconds=22,
                    estimated_additional_drink_seconds=16,
                    glassware_kind="pint",
                    ingredient_setup_groups=("draft-tap",),
                ),
                quality=QualityProfile(
                    dimensions=(QualityDimension.CARBONATION, QualityDimension.PRESENTATION),
                    holding_grace_seconds=5,
                    holding_sensitivity=0.03,
                ),
                batching=BatchPolicy(group="draft-beer", max_size=3),
            ),
            DrinkDefinition(
                id="pina-colada",
                name="Piña Colada",
                preparation=PreparationProfile(
                    family="blended-cocktail",
                    estimated_single_seconds=17,
                    estimated_additional_drink_seconds=9,
                    required_equipment_kinds=("blender",),
                    estimated_unattended_seconds=40,
                    glassware_kind="hurricane",
                    ingredient_setup_groups=("rum", "pineapple", "coconut", "ice"),
                ),
                quality=QualityProfile(
                    dimensions=(QualityDimension.TEXTURE, QualityDimension.TEMPERATURE),
                    holding_grace_seconds=10,
                    holding_sensitivity=0.025,
                    processing_grace_seconds=5,
                    processing_sensitivity=0.02,
                ),
                batching=BatchPolicy(group="pina-colada", max_size=3),
            ),
            DrinkDefinition(
                id="bottled-beer",
                name="Bottled Beer",
                preparation=PreparationProfile(
                    family="bottle-service",
                    estimated_single_seconds=12,
                    estimated_additional_drink_seconds=8,
                    glassware_kind="bottle",
                    ingredient_setup_groups=("bottle-stock",),
                ),
                quality=QualityProfile(),
                batching=BatchPolicy(group="bottled-beer", max_size=4),
            ),
        )
    )
