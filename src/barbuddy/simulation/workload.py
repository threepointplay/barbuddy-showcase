"""Seeded workload construction and synthetic duration variation."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from math import isfinite
from random import Random

from barbuddy.domain import Drink, Ticket


def _weight_check(weights: tuple[float, ...]) -> None:
    if (
        any(not isfinite(w) or w < 0 for w in weights)
        or not isfinite(sum(weights))
        or sum(weights) <= 0
    ):
        raise ValueError("Weights must be finite, nonnegative and have positive total")


@dataclass(frozen=True, slots=True)
class MenuChoice:
    definition_id: str
    weight: float = 1
    modifiers: tuple[str, ...] = ()


def _make_ticket(tid: str, at: datetime, items: Iterable[MenuChoice]) -> Ticket:
    drinks = tuple(
        Drink(f"{tid}/{n}", tid, item.definition_id, modifiers=item.modifiers)
        for n, item in enumerate(items, start=1)
    )
    return Ticket(tid, at, drinks)


@dataclass(frozen=True, slots=True)
class Workload:
    """Exponential arrivals or a simultaneous burst (mean interval zero).

    Ticket sizes and joint drink/modifier variants are weighted draws.
    The first ticket arrives at the supplied origin.
    """

    ticket_count: int
    mean_interarrival_seconds: float
    ticket_sizes: tuple[tuple[int, float], ...]
    menu: tuple[MenuChoice, ...]

    def generate(self, *, origin: datetime, seed: int) -> tuple[Ticket, ...]:
        if self.ticket_count < 0 or not isfinite(self.mean_interarrival_seconds):
            raise ValueError("Invalid arrival configuration")
        if self.mean_interarrival_seconds < 0 or any(size < 1 for size, _ in self.ticket_sizes):
            raise ValueError("Arrival interval must be nonnegative and ticket sizes positive")
        sizes, weights = zip(*self.ticket_sizes, strict=True) if self.ticket_sizes else ((), ())
        menu_weights = tuple(item.weight for item in self.menu)
        _weight_check(weights)
        _weight_check(menu_weights)
        rng = Random(seed)
        at = origin
        tickets = []
        for i in range(self.ticket_count):
            if i and self.mean_interarrival_seconds:
                at += timedelta(seconds=rng.expovariate(1 / self.mean_interarrival_seconds))
            tid = f"ticket-{i + 1:06}"
            count = rng.choices(sizes, weights)[0]
            tickets.append(_make_ticket(tid, at, rng.choices(self.menu, menu_weights, k=count)))
        return tuple(tickets)


@dataclass(frozen=True, slots=True)
class DurationVariation:
    """Uniform multiplier bounds relative to the synthetic estimated duration."""

    low: float = 1
    high: float = 1

    def __post_init__(self) -> None:
        if not 0 < self.low <= self.high or not isfinite(self.high):
            raise ValueError("Duration multipliers must be finite, ordered and positive")

    def sample(self, seed: int, stage: str, identity: str) -> float:
        digest = sha256(repr((seed, stage, identity)).encode()).digest()
        return Random(int.from_bytes(digest, "big")).uniform(self.low, self.high)
