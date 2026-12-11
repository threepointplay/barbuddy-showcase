"""Generic PuLP solution validation adapted from BarBuddy’s native solution decoder.

The operational mapping from columns to workers, resources and staged work is withheld.
"""

from __future__ import annotations

from collections.abc import Iterable
from math import isfinite
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pulp import LpProblem


def load_values(problem: LpProblem, values: Iterable[float], *, tolerance: float) -> None:
    """Load native column values in PuLP order and validate them against the model."""
    for v, value in zip(problem.variables(), values, strict=True):
        if not isfinite(value):
            raise ValueError("MILP column is nonfinite")
        v.varValue = value
    if not problem.valid(tolerance):
        raise ValueError("MILP column values violate model constraints or bounds")
