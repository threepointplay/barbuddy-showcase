"""Synthetic fixtures are representative but not calibrated recipe data."""

import pytest

from barbuddy.catalog import check_batch, sample_catalog
from barbuddy.domain import Batch, Drink


def test_six_sample_definitions_resolve() -> None:
    catalog = sample_catalog()
    assert {d.id for d in catalog.definitions} == {
        "rum-coke",
        "margarita",
        "old-fashioned",
        "draft-beer",
        "pina-colada",
        "bottled-beer",
    }
    assert catalog.get("pina-colada").preparation.estimated_unattended_seconds == 40
    assert catalog.get("draft-beer").quality.holding_sensitivity > 0
    assert catalog.get("bottled-beer").quality.holding_sensitivity == 0


def test_sample_margaritas_batch_across_tickets() -> None:
    catalog = sample_catalog()
    drinks = (
        Drink("d1", "t1", "margarita"),
        Drink("d2", "t2", "margarita"),
    )
    batch = Batch("b1", ("d1", "d2"))
    assert check_batch(batch, drinks, catalog).compatible


def test_incompatible_types_rejected() -> None:
    catalog = sample_catalog()
    drinks = (Drink("d1", "t1", "margarita"), Drink("d2", "t2", "rum-coke"))
    assert not check_batch(Batch("b1", ("d1", "d2")), drinks, catalog).compatible


def test_missing_definition_rejected() -> None:
    with pytest.raises(KeyError):
        sample_catalog().get("unknown-drink")
