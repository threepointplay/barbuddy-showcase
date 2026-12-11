"""Session telemetry integrated between authoritative publications."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime

from barbuddy.domain import BarState, DrinkState, TicketState, ZoneState

from .planning_telemetry import PlanningTelemetry


@dataclass(frozen=True, slots=True)
class BacklogPoint:
    at: datetime
    tickets: int
    drinks: int


@dataclass(frozen=True, slots=True)
class Utilization:
    occupied_seconds: float
    capacity_seconds: float

    def __add__(self, other: "Utilization") -> "Utilization":
        return Utilization(
            self.occupied_seconds + other.occupied_seconds,
            self.capacity_seconds + other.capacity_seconds,
        )


def exposure(state: BarState, seconds: float) -> tuple[Utilization, ...]:
    """Use clocked-in bartender, configured equipment-slot and physical zone time."""
    return (
        Utilization(
            seconds * sum(b.active_instruction_id is not None for b in state.bartenders),
            seconds * sum(b.clocked_in for b in state.bartenders),
        ),
        Utilization(
            seconds * len(state.occupied_equipment_jobs),
            seconds * sum(unit.capacity for unit in state.equipment),
        ),
        Utilization(
            seconds * sum(z.state is not ZoneState.AVAILABLE for z in state.zones),
            seconds * len(state.zones),
        ),
    )


class SessionTelemetry:
    """Integrals cover the whole session. The chart retains 512 backlog changes."""

    def __init__(self, at: datetime, state: BarState) -> None:
        self.started_at = at
        self.totals = exposure(state, 0)
        self.backlog: deque[BacklogPoint] = deque(maxlen=512)
        self.planning = PlanningTelemetry()
        self.record(at, state)

    def record(self, at: datetime, state: BarState) -> None:
        tickets = tuple(t for t in state.active_tickets if t.state is not TicketState.READY)
        point = BacklogPoint(
            at,
            len(tickets),
            sum(d.state is not DrinkState.READY for t in tickets for d in t.drinks),
        )
        last = self.backlog[-1] if self.backlog else None
        if last is None or (last.tickets, last.drinks) != (point.tickets, point.drinks):
            self.backlog.append(point)

    def utilization(self, state: BarState, seconds: float) -> tuple[Utilization, ...]:
        return tuple(
            total + interim
            for total, interim in zip(self.totals, exposure(state, seconds), strict=True)
        )
