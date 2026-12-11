"""Catalog contracts: metadata validation, lookup, and conservative batching."""

from dataclasses import FrozenInstanceError
from math import inf, nan

import pytest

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


def make_definition(
    id: str = "margarita",
    *,
    group: str = "shaken-margarita",
    max_size: int = 5,
    cross: bool = False,
    mixed: bool = False,
) -> DrinkDefinition:
    return DrinkDefinition(
        id=id,
        name=id.title(),
        preparation=PreparationProfile(
            family="shaken",
            estimated_single_seconds=45,
            estimated_additional_drink_seconds=20,
        ),
        quality=QualityProfile(
            dimensions=(QualityDimension.TEMPERATURE, QualityDimension.DILUTION),
            holding_grace_seconds=10,
            holding_sensitivity=0.01,
        ),
        batching=BatchPolicy(
            group=group,
            max_size=max_size,
            allow_cross_definition=cross,
            allow_mixed_modifiers=mixed,
        ),
    )


def make_drink(id: str, definition_id: str = "margarita", modifiers: tuple[str, ...] = ()) -> Drink:
    return Drink(id=id, ticket_id=f"ticket-{id}", definition_id=definition_id, modifiers=modifiers)


def test_catalog_resolves_ordered_drinks_without_mutation() -> None:
    definition = make_definition()
    catalog = DrinkCatalog((definition,))
    drink = make_drink("d1")
    assert catalog.get("margarita") is definition
    assert catalog.resolve(drink) is definition
    catalog.validate_drinks((drink,))
    assert drink.definition_id == "margarita"


def test_unknown_definition_raises() -> None:
    catalog = DrinkCatalog((make_definition(),))
    with pytest.raises(KeyError, match="Unknown"):
        catalog.resolve(make_drink("d1", "unknown"))


def test_reject_duplicate_definitions() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        DrinkCatalog((make_definition(), make_definition()))


def test_catalog_rejects_non_definitions() -> None:
    with pytest.raises(TypeError):
        DrinkCatalog(("margarita",))  # type: ignore[arg-type]


def test_quality_profile_rejects_negative_or_nonfinite_values() -> None:
    for value in (-1, nan, inf):
        with pytest.raises(ValueError):
            QualityProfile(holding_sensitivity=value)


def test_quality_profile_rejects_unclassified_degradation() -> None:
    with pytest.raises(ValueError, match="quality dimension"):
        QualityProfile(holding_sensitivity=0.4)


def test_preparation_profile_rejects_invalid_estimates() -> None:
    for value in (-1, 0, nan, inf):
        with pytest.raises(ValueError):
            PreparationProfile("shaken", value, 20)


def test_unattended_processing_requires_equipment() -> None:
    with pytest.raises(ValueError, match="equipment"):
        PreparationProfile("blended", 12, 5, estimated_unattended_seconds=40)
    profile = PreparationProfile("blended", 12, 5, ("blender",), estimated_unattended_seconds=40)
    assert profile.estimated_unattended_seconds == 40


def test_profiles_immutable() -> None:
    definition = make_definition()
    with pytest.raises(FrozenInstanceError):
        definition.name = "changed"  # type: ignore[misc]


def test_cross_ticket_batch_with_same_modifiers_is_permitted() -> None:
    d1, d2 = make_drink("d1"), make_drink("d2")
    assert d1.ticket_id != d2.ticket_id
    result = check_batch(Batch("b1", ("d1", "d2")), (d1, d2), DrinkCatalog((make_definition(),)))
    assert result.compatible


def test_mixed_modifiers_are_conservative_by_default() -> None:
    d1, d2 = make_drink("d1"), make_drink("d2", modifiers=("no-ice",))
    result = check_batch(Batch("b1", ("d1", "d2")), (d1, d2), DrinkCatalog((make_definition(),)))
    assert not result.compatible
    assert "modifiers" in result.reason


def test_mixed_modifiers_can_be_explicitly_enabled() -> None:
    d1, d2 = make_drink("d1"), make_drink("d2", modifiers=("salt-rim",))
    result = check_batch(
        Batch("b1", ("d1", "d2")),
        (d1, d2),
        DrinkCatalog((make_definition(mixed=True),)),
    )
    assert result.compatible


def test_batch_size_is_bounded() -> None:
    d1, d2 = make_drink("d1"), make_drink("d2")
    result = check_batch(
        Batch("b1", ("d1", "d2")),
        (d1, d2),
        DrinkCatalog((make_definition(max_size=1),)),
    )
    assert not result.compatible
    assert "size" in result.reason


def test_different_batch_groups_are_rejected() -> None:
    d1, d2 = make_drink("d1"), make_drink("d2", "beer")
    catalog = DrinkCatalog((make_definition(), make_definition("beer", group="draft-beer")))
    result = check_batch(Batch("b1", ("d1", "d2")), (d1, d2), catalog)
    assert not result.compatible


def test_cross_definition_requires_both_opt_in() -> None:
    d1, d2 = make_drink("d1"), make_drink("d2", "variant")
    batch = Batch("b1", ("d1", "d2"))
    catalog = DrinkCatalog((make_definition(), make_definition("variant")))
    assert not check_batch(batch, (d1, d2), catalog).compatible
    catalog = DrinkCatalog((make_definition(cross=True), make_definition("variant", cross=True)))
    assert check_batch(batch, (d1, d2), catalog).compatible


def test_batch_membership_must_match_exactly() -> None:
    d1, _d2 = make_drink("d1"), make_drink("d2")
    catalog = DrinkCatalog((make_definition(),))
    batch = Batch("b1", ("d1", "d2"))
    assert not check_batch(batch, (d1,), catalog).compatible
    assert not check_batch(batch, (d1, d1), catalog).compatible


def test_reject_bad_batch_policy() -> None:
    with pytest.raises(ValueError, match="positive"):
        BatchPolicy(group="shaken", max_size=0)
    with pytest.raises(TypeError, match="integer"):
        BatchPolicy(group="shaken", max_size=True)


def test_duplicate_equipment_kind_is_rejected() -> None:
    with pytest.raises(ValueError, match="unique"):
        PreparationProfile("blended", 12, 5, ("blender", "blender"))
