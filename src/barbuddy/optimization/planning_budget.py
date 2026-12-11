"""Cooperative wall-clock and deterministic work limits for one planning call."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from math import isfinite
from time import perf_counter


@dataclass(frozen=True, slots=True)
class PlanningBudget:
    """Work units count stage admissions, search attempts, evaluations and MIP nodes."""

    max_operations: int = 180
    max_seconds: float | None = 0.075
    validation_reserve_seconds: float = 0.008
    minimum_solver_seconds: float = 0.005

    def __post_init__(self) -> None:
        if type(self.max_operations) is not int or self.max_operations < 0:
            raise ValueError("max_operations must be a nonnegative integer")
        limits = (self.validation_reserve_seconds, self.minimum_solver_seconds)
        if self.max_seconds is not None:
            limits += (self.max_seconds,)
        for value in limits:
            if not isfinite(value) or value < 0:
                raise ValueError("Planning time limits must be finite and nonnegative")


class PlanningLimit(TimeoutError):
    """An optional stage could not continue within the shared budget."""


@dataclass(slots=True)
class PlanningRun:
    budget: PlanningBudget
    started: float = field(default_factory=lambda: perf_counter())
    operations: int = 0
    exhaustion: str | None = None
    stage_seconds: dict[str, float] = field(default_factory=dict)

    @property
    def remaining_operations(self) -> int:
        return self.budget.max_operations - self.operations

    @property
    def elapsed(self) -> float:
        return perf_counter() - self.started

    @property
    def remaining_seconds(self) -> float | None:
        if self.budget.max_seconds is None:
            return None
        return self.budget.max_seconds - self.elapsed

    def require(self, operations: int = 0, *, reserve_seconds: float = 0.0) -> None:
        remaining = self.remaining_seconds
        if remaining is not None and remaining <= reserve_seconds:
            self.exhaustion = "elapsed"
        elif self.remaining_operations < operations:
            self.exhaustion = "operations"
        else:
            return
        raise PlanningLimit(self.exhaustion)

    def consume(self, operations: int = 1) -> None:
        self.require(operations)
        self.operations += operations

    @contextmanager
    def phase(self, name: str) -> Iterator[None]:
        started = perf_counter()
        try:
            yield
        finally:
            self.stage_seconds[name] = self.stage_seconds.get(name, 0.0) + perf_counter() - started
