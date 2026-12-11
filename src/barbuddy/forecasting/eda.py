"""Training-only diagnostics for synthetic POS, reservations, and target layouts."""

from collections import Counter, defaultdict
from datetime import datetime

import numpy as np
from numpy.typing import ArrayLike

from barbuddy.simulation.demand import SyntheticShift

from .contract import BUCKET_DURATION, DrinkFamilies
from .dataset import ShiftDataset
from .observations import ReservationStatus
from .tabular import TabularSchema, bucket_values

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _summary(values: ArrayLike, *, histogram: bool = False) -> dict:
    values = np.asarray(values, dtype=float)
    if not values.size:
        return {"n": 0, "mean": None, "variance": None, "zero_fraction": None, "dispersion": None}
    mean, variance = float(values.mean()), float(values.var())
    result = {
        "n": int(values.size),
        "mean": mean,
        "variance": variance,
        "zero_fraction": float(np.mean(values == 0)),
        "dispersion": variance / mean if mean > 0 else None,
        "p05": float(np.percentile(values, 5)),
        "p50": float(np.percentile(values, 50)),
        "p95": float(np.percentile(values, 95)),
    }
    if histogram:
        unique, counts = np.unique(values, return_counts=True)
        result["histogram"] = {str(int(k)): int(v) for k, v in zip(unique, counts, strict=True)}
    return result


def _correlation(x: ArrayLike, y: ArrayLike) -> float | None:
    if np.size(x) < 2 or not np.std(x) or not np.std(y):
        return None
    return float(np.corrcoef(x, y)[0, 1])


type CountSeries = tuple[np.ndarray, np.ndarray, tuple[datetime, ...]]


def _service_counts(shift: SyntheticShift) -> CountSeries:
    window = shift.window
    n = (window.closes_at - window.opens_at) // BUCKET_DURATION
    tickets, drinks = np.zeros((2, n), dtype=int)
    for order in shift.observations.orders:
        index = (order.arrived_at - window.opens_at) // BUCKET_DURATION
        if index < n:
            tickets[index] += 1
            drinks[index] += len(order.definition_ids)
    times = tuple(
        (window.opens_at + i * BUCKET_DURATION).astimezone(window.timezone) for i in range(n)
    )
    return tickets, drinks, times


def _seasonal_and_lags(series: list[CountSeries]) -> dict:
    clock, weekday = defaultdict(list), defaultdict(list)
    for tickets, drinks, times in series:
        for t, a, b in zip(times, tickets, drinks, strict=True):
            clock[(t.hour, t.minute // 30)].append((a, b))
            weekday[t.weekday()].append((a, b))
    clock_means = {key: np.asarray(values).mean(axis=0) for key, values in clock.items()}
    raw = [np.column_stack((tickets, drinks)) for tickets, drinks, _ in series]
    residuals = [
        counts - np.asarray([clock_means[(t.hour, t.minute // 30)] for t in times])
        for counts, (_, _, times) in zip(raw, series, strict=True)
    ]
    lags = {}
    for lag in (1, 2, 4, 10):
        stats = {}
        for kind, values in (("raw", raw), ("detrended", residuals)):
            left = np.concatenate([row[:-lag] for row in values])
            right = np.concatenate([row[lag:] for row in values])
            stats[kind] = {
                name: _correlation(left[:, col], right[:, col])
                for col, name in enumerate(("tickets", "drinks"))
            }
        lags[str(lag * 30)] = stats

    def rates(pairs: list[tuple[int, int]]) -> dict:
        array = np.asarray(pairs)
        return {
            "buckets": len(pairs),
            "tickets": float(array[:, 0].mean()),
            "drinks": float(array[:, 1].mean()),
        }

    return {
        "clock_half_hours": {f"{h:02}:{m * 30:02}": rates(clock[h, m]) for h, m in sorted(clock)},
        "weekdays": {_DAYS[day]: rates(weekday[day]) for day in sorted(weekday)},
        "lag_seconds": lags,
    }


def _seating_relationships(shifts: tuple[SyntheticShift, ...]) -> dict:
    outcomes = Counter()
    delays = []
    first_orders: dict[str, list[float]] = defaultdict(list)
    seats = Counter()
    for shift in shifts:
        scheduled = {
            update.reservation_id: update.scheduled_at
            for update in shift.observations.reservation_updates
            if update.status is ReservationStatus.BOOKED
        }
        for outcome in shift.reservation_outcomes:
            outcomes[outcome.status.value] += 1
            if outcome.seated_at is not None:
                delays.append(
                    (outcome.seated_at - scheduled[outcome.reservation_id]).total_seconds()
                )
        for party in shift.party_activity:
            group = "reserved" if party.reservation_id is not None else "walk_in"
            seats[group] += 1
            if party.order_times:
                first_orders[group].append((party.order_times[0] - party.seated_at).total_seconds())
    return {
        "reservation_outcomes": dict(outcomes),
        "scheduled_to_seated_seconds": _summary(delays),
        "seated_to_first_order_seconds": {
            group: {
                "seated": seats[group],
                "ordered_fraction": len(values) / seats[group],
                **_summary(values),
            }
            for group in sorted(seats)
            for values in (first_orders[group],)
        },
    }


def analyze_training(
    shifts: tuple[SyntheticShift, ...], datasets: tuple[ShiftDataset, ...], families: DrinkFamilies
) -> dict:
    """Inspect only explicitly supplied training shifts and their matching windows."""
    if not shifts or tuple(s.shift_id for s in shifts) != tuple(s.shift_id for s in datasets):
        raise ValueError("EDA requires matching raw and windowed training shifts")
    examples = tuple(example for shift in datasets for example in shift.examples)
    if not examples:
        raise ValueError("EDA requires training origins")
    schema = TabularSchema.from_frame(examples[0].features)
    frames = tuple(example.features for example in examples)
    features = schema.features(frames, require_finite=False)
    targets = np.asarray([bucket_values(example.targets) for example in examples])
    tickets, drinks = targets[:, :, 0], targets[:, :, 1:].sum(axis=-1)
    series = [_service_counts(shift) for shift in shifts]
    profiles = defaultdict(list)
    by_shift = {}
    frequencies = Counter()
    for shift in shifts:
        totals = (len(shift.trace), sum(len(ticket.drinks) for ticket in shift.trace))
        profiles[shift.regime].append(totals)
        by_shift[shift.shift_id] = {
            "profile": shift.regime,
            "tickets": totals[0],
            "drinks": totals[1],
        }
        frequencies.update(
            families.by_definition[key]
            for order in shift.observations.orders
            for key in order.definition_ids
        )

    next_tickets = tickets.sum(axis=1)
    pos = [frame.recent[-1].counts.tickets for frame in frames]
    seats = [frame.recent[-1].seated_covers for frame in frames]
    covers = [sum(row.reserved_covers for row in frame.upcoming) for frame in frames]
    n = len(examples)
    return {
        "dimensions": {
            "shifts": len(shifts),
            "origins": n,
            "features": features.shape[1],
            "pooled_features": len(schema.pooled_names),
            "outputs_per_origin": schema.output_size,
            "target_values": n * schema.output_size,
        },
        "pos_ticket_buckets": _summary(np.concatenate([s[0] for s in series]), histogram=True),
        "pos_drink_buckets": _summary(np.concatenate([s[1] for s in series]), histogram=True),
        "ticket_targets": _summary(tickets, histogram=True),
        "drink_targets": _summary(drinks, histogram=True),
        "target_families": {
            name: _summary(targets[:, :, i]) for i, name in enumerate(schema.categories, 1)
        },
        "actual_family_frequencies": {family: frequencies[family] for family in schema.categories},
        "calendar": _seasonal_and_lags(series),
        "seating": _seating_relationships(shifts),
        "between_shifts": {
            "tickets": _summary([v["tickets"] for v in by_shift.values()]),
            "drinks": _summary([v["drinks"] for v in by_shift.values()]),
        },
        "profiles": {
            name: {
                "tickets_per_shift": _summary(np.asarray(values)[:, 0]),
                "drinks_per_shift": _summary(np.asarray(values)[:, 1]),
            }
            for name, values in sorted(profiles.items())
        },
        "shifts": by_shift,
        "signal_pearson_to_next_five_minute_tickets": {
            "recent_pos_tickets": _correlation(pos, next_tickets),
            "recent_seated_covers": _correlation(seats, next_tickets),
            "upcoming_reserved_covers": _correlation(covers, next_tickets),
        },
        "feature_integrity": {
            "nan_cells": int(np.isnan(features).sum()),
            "infinite_cells": int(np.isinf(features).sum()),
            "origins_without_seating_feed": sum(not frame.seating_observed for frame in frames),
            "origins_with_partial_pos_history": sum(
                frame.recent[-1].observed_seconds < frame.recent[-1].lookback_seconds
                for frame in frames
            ),
        },
        "dense_float32_bytes": {
            "native_x_and_y": n * (features.shape[1] + schema.output_size) * 4,
            "pooled_x_and_y": n * schema.output_size * (len(schema.pooled_names) + 1) * 4,
        },
    }


def eda_markdown(report: dict) -> str:
    def fmt(value: float | None, digits: int = 3) -> str:
        return "n/a" if value is None else f"{value:.{digits}f}"

    dimensions = report["dimensions"]
    lines = [
        "# Synthetic training data analysis",
        "",
        (
            f"{dimensions['shifts']} training shifts, {dimensions['origins']} origins, "
            f"{dimensions['features']} native features and {dimensions['outputs_per_origin']} outputs per origin. "
            f"The pooled representation has {dimensions['pooled_features']} features per scalar target."
        ),
        "",
        "| Count (per 30 seconds) | Mean | Variance | Variance / mean | Zero fraction |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name in ("pos_ticket_buckets", "pos_drink_buckets", "ticket_targets", "drink_targets"):
        summary = report[name]
        lines.append(
            f"| {name.replace('_', ' ')} | "
            + " | ".join(
                fmt(summary[key]) for key in ("mean", "variance", "dispersion", "zero_fraction")
            )
            + " |"
        )
    lines.extend(
        (
            "",
            "| Drink family | POS drinks | Mean targets | Zero fraction |",
            "| --- | ---: | ---: | ---: |",
        )
    )
    for name, stats in report["target_families"].items():
        lines.append(
            f"| {name} | {report['actual_family_frequencies'][name]} | {fmt(stats['mean'])} | {fmt(stats['zero_fraction'])} |"
        )
    for group, title in (("clock_half_hours", "Local time"), ("weekdays", "Weekday")):
        lines.extend(("", f"| {title} | Tickets / 30 s | Drinks / 30 s |", "| --- | ---: | ---: |"))
        for name, stats in report["calendar"][group].items():
            lines.append(f"| {name} | {fmt(stats['tickets'])} | {fmt(stats['drinks'])} |")
    lines.extend(
        (
            "",
            "| Lag seconds | Tickets raw | Tickets detrended | Drinks raw | Drinks detrended |",
            "| ---: | ---: | ---: | ---: | ---: |",
        )
    )
    for lag, stats in report["calendar"]["lag_seconds"].items():
        lines.append(
            f"| {lag} | "
            + " | ".join(
                fmt(stats[kind][channel])
                for channel in ("tickets", "drinks")
                for kind in ("raw", "detrended")
            )
            + " |"
        )
    lines.extend(
        (
            "",
            "| Profile | Shifts | Mean tickets per shift | Mean drinks per shift |",
            "| --- | ---: | ---: | ---: |",
        )
    )
    for name, stats in report["profiles"].items():
        lines.append(
            f"| {name} | {stats['tickets_per_shift']['n']} | {fmt(stats['tickets_per_shift']['mean'], 1)} | {fmt(stats['drinks_per_shift']['mean'], 1)} |"
        )
    lines.extend(("", "## Signals and data quality", ""))
    for name, value in report["signal_pearson_to_next_five_minute_tickets"].items():
        lines.append(
            f"- {name.replace('_', ' ')} correlation with next five-minute ticket totals is {fmt(value)}."
        )
    outcomes = report["seating"]["reservation_outcomes"]
    delay = report["seating"]["scheduled_to_seated_seconds"]
    lines.append(
        f"- Reservation outcomes {outcomes}. Median scheduled-to-seated offset is {fmt(delay.get('p50'), 1)} s and p95 is {fmt(delay.get('p95'), 1)} s."
    )
    for group, stats in report["seating"]["seated_to_first_order_seconds"].items():
        lines.append(
            f"- {group.replace('_', ' ')} first orders have median seating delay {fmt(stats.get('p50'), 1)} s. The ordered fraction is {fmt(stats['ordered_fraction'])}."
        )
    for name, count in report["feature_integrity"].items():
        lines.append(f"- {name.replace('_', ' ').capitalize()} totals {count}.")
    for layout, size in report["dense_float32_bytes"].items():
        lines.append(
            f"- {layout.replace('_', ' ')} requires {size / 2**20:.2f} MiB in dense float32."
        )
    lines.append(
        "\nThe JSON report includes full count histograms and shift-level totals. Memory estimates cover input arrays and labels only.\n"
    )
    return "\n".join(lines)
