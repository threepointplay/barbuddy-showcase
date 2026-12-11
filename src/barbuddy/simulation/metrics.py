"""Outcomes on the simulated timeline and separately labeled model estimates."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from math import ceil, floor
from statistics import mean

from barbuddy.catalog import DrinkCatalog
from barbuddy.domain import BarState, InstructionState, Ticket
from barbuddy.estimation import DrinkQualityTimeline, QualityConfig, estimate_drink_quality


@dataclass(frozen=True, slots=True)
class WaitStatistics:
    mean: float
    median: float
    p90: float
    p95: float
    maximum: float

    @classmethod
    def from_seconds(cls, values: list[float]) -> "WaitStatistics | None":
        """Linearly interpolate quantiles at index (n - 1) * probability."""
        if not values:
            return None
        ordered = sorted(values)

        def quantile(p: float) -> float:
            index = (len(ordered) - 1) * p
            low, high = floor(index), ceil(index)
            return ordered[low] + (index - low) * (ordered[high] - ordered[low])

        return cls(mean(ordered), quantile(0.5), quantile(0.9), quantile(0.95), ordered[-1])


@dataclass(frozen=True, slots=True)
class TicketOutcome:
    ticket_id: str
    arrived_at: datetime
    ready_at: datetime | None
    picked_up_at: datetime | None
    observed_wait_seconds: float


@dataclass(frozen=True, slots=True)
class BenchmarkMetrics:
    elapsed_seconds: float
    completed_tickets: int
    unfinished_tickets: int
    collected_tickets: int
    ready_awaiting_pickup: int
    unarrived_tickets: int
    completed_drinks: int
    unfinished_drinks: int
    tickets_per_hour: float
    drinks_per_hour: float
    completed_wait_seconds: WaitStatistics | None
    all_arrived_wait_lower_bound_seconds: WaitStatistics | None
    tickets: tuple[TicketOutcome, ...]
    staged_holding_seconds: float
    pre_ticket_ready_holding_seconds: float
    estimated_quality_loss: float
    quality_evaluated_drinks: int
    bartender_preparation_seconds: float
    bartender_retrieval_wait_seconds: float
    equipment_post_processing_hold_drink_seconds: float
    bartender_utilization: tuple[tuple[str, float], ...]
    equipment_utilization: tuple[tuple[str, float], ...]
    staging_zone_utilization: tuple[tuple[str, float], ...]
    staging_reserved_position_utilization: float
    staging_physical_position_utilization: float
    peak_occupied_zones: int


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def collect_metrics(
    trace: tuple[Ticket, ...],
    state: BarState,
    catalog: DrinkCatalog,
    quality_config: QualityConfig,
    origin: datetime,
    stop: datetime,
    pickups: Mapping[str, datetime],
    processing: Mapping[str, tuple[datetime, datetime]],
    bartender_seconds: Mapping[str, float],
    bartender_retrieval_wait_seconds: float,
    equipment_seconds: Mapping[str, float],
    zone_seconds: Mapping[str, float],
    reserved_position_seconds: float,
    staged_position_seconds: float,
    peak_zones: int,
) -> BenchmarkMetrics:
    def offset(at: datetime) -> float:
        return (at - origin).total_seconds()

    finalized = {
        did: i.resolved_at
        for i in state.instructions
        if i.state is InstructionState.DONE
        for did in i.final_drink_ids
    }
    outcomes = []
    completed = []
    quality = []
    pre_ready_holding = 0.0
    elapsed = offset(stop)
    for ticket in state.tickets:
        ready_times = [finalized[d.id] for d in ticket.drinks if d.id in finalized]
        ready = max(ready_times) if len(ready_times) == len(ticket.drinks) else None
        wait = ((ready or stop) - ticket.arrived_at).total_seconds()
        outcomes.append(
            TicketOutcome(ticket.id, ticket.arrived_at, ready, pickups.get(ticket.id), wait)
        )
        if ready is not None:
            completed.append(wait)
        for drink in ticket.drinks:
            if drink.id not in finalized:
                continue
            drink_ready = finalized[drink.id]
            pre_ready_holding += ((ready or stop) - drink_ready).total_seconds()
            milestones = processing.get(drink.id)
            if milestones is None and catalog.resolve(drink).quality.processing_sensitivity > 0:
                continue
            processing_done, retrieved = map(offset, milestones) if milestones else (None, None)
            timeline = DrinkQualityTimeline(
                drink.id, offset(drink_ready), offset(ready or stop), processing_done, retrieved
            )
            quality.append(
                estimate_drink_quality(drink, timeline, catalog, config=quality_config).total_cost
            )

    capacity_seconds = elapsed * sum(z.capacity for z in state.zones)
    return BenchmarkMetrics(
        elapsed_seconds=elapsed,
        completed_tickets=len(completed),
        unfinished_tickets=len(trace) - len(completed),
        collected_tickets=len(pickups),
        ready_awaiting_pickup=len(completed) - len(pickups),
        unarrived_tickets=len(trace) - len(state.tickets),
        completed_drinks=len(finalized),
        unfinished_drinks=sum(len(t.drinks) for t in trace) - len(finalized),
        tickets_per_hour=_ratio(3600 * len(completed), elapsed),
        drinks_per_hour=_ratio(3600 * len(finalized), elapsed),
        completed_wait_seconds=WaitStatistics.from_seconds(completed),
        all_arrived_wait_lower_bound_seconds=WaitStatistics.from_seconds(
            [outcome.observed_wait_seconds for outcome in outcomes]
        ),
        tickets=tuple(outcomes),
        staged_holding_seconds=staged_position_seconds,
        pre_ticket_ready_holding_seconds=pre_ready_holding,
        estimated_quality_loss=sum(quality),
        quality_evaluated_drinks=len(quality),
        bartender_preparation_seconds=sum(bartender_seconds.values())
        - bartender_retrieval_wait_seconds,
        bartender_retrieval_wait_seconds=bartender_retrieval_wait_seconds,
        equipment_post_processing_hold_drink_seconds=sum(
            max(0.0, (retrieved - finished).total_seconds())
            for finished, retrieved in processing.values()
        ),
        bartender_utilization=tuple(
            (b.id, _ratio(bartender_seconds.get(b.id, 0), elapsed))
            for b in state.bartenders
            if b.clocked_in
        ),
        equipment_utilization=tuple(
            (e.id, _ratio(equipment_seconds.get(e.id, 0), elapsed * e.capacity))
            for e in state.equipment
        ),
        staging_zone_utilization=tuple(
            (z.id, _ratio(zone_seconds.get(z.id, 0), elapsed)) for z in state.zones
        ),
        staging_reserved_position_utilization=_ratio(reserved_position_seconds, capacity_seconds),
        staging_physical_position_utilization=_ratio(staged_position_seconds, capacity_seconds),
        peak_occupied_zones=peak_zones,
    )
