"""Validated immutable drink definition lookup."""

from dataclasses import dataclass

from barbuddy.domain.drinks import Drink

from .models import DrinkDefinition


@dataclass(frozen=True, slots=True)
class DrinkCatalog:
    definitions: tuple[DrinkDefinition, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.definitions, tuple):
            raise TypeError("definitions must be a tuple")
        if any(not isinstance(item, DrinkDefinition) for item in self.definitions):
            raise TypeError("definitions must contain DrinkDefinition values")
        identifiers = [item.id for item in self.definitions]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Duplicate Drink Definition ID")

    def get(self, definition_id: str) -> DrinkDefinition:
        for definition in self.definitions:
            if definition.id == definition_id:
                return definition
        raise KeyError(f"Unknown Drink Definition: {definition_id}")

    def resolve(self, drink: Drink) -> DrinkDefinition:
        """Look up reusable metadata without changing the ordered drink."""
        return self.get(drink.definition_id)

    def validate_drinks(self, drinks: tuple[Drink, ...]) -> None:
        """Reject ordered drinks whose definitions are absent from this catalog."""
        for drink in drinks:
            self.resolve(drink)
