"""Reusable drink metadata, independent of orders, scheduling and persistence.

Numeric parameters are configuration inputs, not empirically validated estimates.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite


def _positive_number(value: float, name: str, *, allow_zero: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < 0 or (not allow_zero and value == 0):
        raise ValueError(f"{name} must be {'nonnegative' if allow_zero else 'positive'}")


def _nonempty(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")


def _unique_names(values: tuple[str, ...], name: str) -> None:
    if not isinstance(values, tuple):
        raise TypeError(f"{name} must be a tuple")
    for value in values:
        _nonempty(value, name)
    if len(set(values)) != len(values):
        raise ValueError(f"{name} must contain unique values")


class QualityDimension(StrEnum):
    """Qualitative degradation categories; no physical model is implied."""

    TEMPERATURE = "TEMPERATURE"
    DILUTION = "DILUTION"
    TEXTURE = "TEXTURE"
    SEPARATION = "SEPARATION"
    CARBONATION = "CARBONATION"
    PRESENTATION = "PRESENTATION"


@dataclass(frozen=True, slots=True)
class PreparationProfile:
    """Candidate inputs to an eventual instruction-duration estimator.

    Time fields are *not* added or interpreted by the catalog. In particular,
    unattended processing time is distinct from bartender labor time.
    """

    family: str
    estimated_single_seconds: float
    estimated_additional_drink_seconds: float
    required_equipment_kinds: tuple[str, ...] = ()
    estimated_unattended_seconds: float | None = None
    glassware_kind: str | None = None
    ingredient_setup_groups: tuple[str, ...] = ()
    tool_setup_groups: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _nonempty(self.family, "preparation family")
        _positive_number(self.estimated_single_seconds, "estimated_single_seconds")
        _positive_number(
            self.estimated_additional_drink_seconds,
            "estimated_additional_drink_seconds",
            allow_zero=True,
        )
        _unique_names(self.required_equipment_kinds, "required_equipment_kinds")
        if self.glassware_kind is not None:
            _nonempty(self.glassware_kind, "glassware_kind")
        _unique_names(self.ingredient_setup_groups, "ingredient_setup_groups")
        _unique_names(self.tool_setup_groups, "tool_setup_groups")
        if self.estimated_unattended_seconds is not None:
            _positive_number(self.estimated_unattended_seconds, "estimated_unattended_seconds")
            if not self.required_equipment_kinds:
                raise ValueError("Unattended processing requires an equipment kind")


@dataclass(frozen=True, slots=True)
class QualityProfile:
    """Configurable, uncalibrated parameters for future quality-cost models."""

    dimensions: tuple[QualityDimension, ...] = ()
    holding_grace_seconds: float = 0.0
    holding_sensitivity: float = 0.0
    processing_grace_seconds: float = 0.0
    processing_sensitivity: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.dimensions, tuple):
            raise TypeError("dimensions must be a tuple")
        if any(not isinstance(item, QualityDimension) for item in self.dimensions):
            raise TypeError("dimensions must contain QualityDimension values")
        if len(set(self.dimensions)) != len(self.dimensions):
            raise ValueError("dimensions must be unique")
        for name in (
            "holding_grace_seconds",
            "holding_sensitivity",
            "processing_grace_seconds",
            "processing_sensitivity",
        ):
            _positive_number(getattr(self, name), name, allow_zero=True)
        if not self.dimensions and (self.holding_sensitivity or self.processing_sensitivity):
            raise ValueError("Nonzero sensitivity requires at least one quality dimension")


@dataclass(frozen=True, slots=True)
class BatchPolicy:
    """Conservative grouping permissions, not a physical recipe validation engine.

    Matching group is necessary, not sufficient: both definitions must explicitly
    opt into cross-definition batching and mixed-modifier preparation.
    """

    group: str
    max_size: int = 1
    allow_cross_definition: bool = False
    allow_mixed_modifiers: bool = False

    def __post_init__(self) -> None:
        _nonempty(self.group, "batch group")
        if isinstance(self.max_size, bool) or not isinstance(self.max_size, int):
            raise TypeError("max_size must be an integer")
        if self.max_size < 1:
            raise ValueError("max_size must be positive")
        if not isinstance(self.allow_cross_definition, bool):
            raise TypeError("allow_cross_definition must be a boolean")
        if not isinstance(self.allow_mixed_modifiers, bool):
            raise TypeError("allow_mixed_modifiers must be a boolean")


@dataclass(frozen=True, slots=True)
class DrinkDefinition:
    id: str
    name: str
    preparation: PreparationProfile
    quality: QualityProfile = field(default_factory=QualityProfile)
    batching: BatchPolicy = field(default_factory=lambda: BatchPolicy(group="unbatched"))

    def __post_init__(self) -> None:
        _nonempty(self.id, "definition ID")
        _nonempty(self.name, "drink name")
        if not isinstance(self.preparation, PreparationProfile):
            raise TypeError("preparation must be a PreparationProfile")
        if not isinstance(self.quality, QualityProfile):
            raise TypeError("quality must be a QualityProfile")
        if not isinstance(self.batching, BatchPolicy):
            raise TypeError("batching must be a BatchPolicy")
