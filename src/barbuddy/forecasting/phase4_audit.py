"""Count reproducible research workloads by shift identity and union of forecast grids."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import timedelta

from barbuddy.catalog import sample_catalog
from barbuddy.simulation.demand import VenueConfig
from barbuddy.simulation.demand_profiles import demand_profile

from .contract import HORIZON
from .experiment_data import RESEARCH_DATA, SMOKE_DATA, generate_partitions
from .factorial_data import FactorialConfig, factorial_blocks
from .observations import ObservationHistory
from .phase3a import _key
from .phase4_calendar import chronological_fixture


@dataclass(slots=True)
class _Workload:
    history: ObservationHistory
    regime: str
    roles: set[str] = field(default_factory=set)
    grids: set[int] = field(default_factory=set)

    @property
    def service_seconds(self) -> int:
        return (self.history.window.closes_at - self.history.window.opens_at) // timedelta(
            seconds=1
        )


def dataset_audit(*, include_dense: bool = True) -> dict:
    """Reconstruct documented main and smoke datasets. Reserved assignments supply metadata only."""
    catalog = sample_catalog()
    full = factorial_blocks(FactorialConfig())
    smoke = factorial_blocks(
        FactorialConfig(
            small_shifts=14,
            large_shifts=28,
            origin_step_seconds=1800,
            seed_pairs=((25017, 171),),
            familiar_repeats=1,
            unseen_repeats=1,
        )
    )
    holdout = {a for block in full for a in block.final_holdout}
    membership = defaultdict(lambda: (set(), set()))

    def assign(items, role, *grids):
        for a in items:
            if a in holdout:
                raise ValueError("The audit cannot generate a reserved assignment")
            member_roles, member_grids = membership[a]
            member_roles.add(role)
            member_grids.update(grids)

    for block in full:
        for name, assignments in block.training.items():
            assign(assignments, "training", 600, *((300,) if name == "D" else ()))
        assign(block.stopping, "early-stopping", 600)
        for name, assignments in block.validation.items():
            assign(assignments, name, 600, *((30,) if include_dense else ()))
    for block in smoke:
        for assignments in block.training.values():
            assign(assignments, "training", 1800)
        assign(block.stopping, "early-stopping", 1800)
        for name, assignments in block.validation.items():
            assign(assignments, name, 1800)
    # Phase 3A's smoke run subsamples the full factorial assignment rather than the small preset.
    first = full[0]
    for name, assignments in first.training.items():
        assign(
            assignments[: 14 if name in ("A", "B") else 28],
            "training",
            1800,
            *((900,) if name == "D" else ()),
        )
    assign(first.stopping[:2], "early-stopping", 1800)
    for name, assignments in first.validation.items():
        assign(assignments[:2], name, 300, 1800)

    observed = {}
    d_pool = {a for block in full for a in block.training["D"]}
    weekday_counts = defaultdict(Counter)
    for assignment, (roles, grids) in membership.items():
        shift = assignment.generate(catalog)
        observed[shift.shift_id] = _Workload(shift.observations, shift.regime, roles, grids)
        if assignment in d_pool:
            counts = weekday_counts[assignment.service_date.weekday()]
            counts["shifts"] += 1
            counts["tickets"] += len(shift.observations.orders)
            counts["blended_drinks"] += sum(
                o.definition_ids.count("pina-colada") for o in shift.observations.orders
            )
    for config in (SMOKE_DATA, RESEARCH_DATA):
        partitions = generate_partitions(catalog, config)
        for role, shifts in (
            ("training", partitions.train),
            ("legacy-validation", partitions.validation),
            ("legacy-test", partitions.test),
        ):
            for shift in shifts:
                workload = observed.setdefault(
                    shift.shift_id, _Workload(shift.observations, shift.regime)
                )
                workload.roles.add(role)
                # The legacy smoke test suffix is generated before splitting, with no saved score run.
                if role != "legacy-test" or config != SMOKE_DATA:
                    workload.grids.add(config.origin_step_seconds)

    fixture = chronological_fixture()
    fixture_shifts = {}
    for i, day in enumerate(fixture):
        if day.history is None:
            continue
        roles = {"training" if i < 56 else "calendar-development"}
        if 21 <= i < 35:
            roles.add("calendar-development")
        key = f"{day.venue_id}/{day.day}"
        regime = "fixture-weekend" if day.day.weekday() in (4, 5) else "fixture-standard"
        fixture_shifts[key] = _Workload(day.history, regime, roles, {300})

    def totals(rows):
        roles = Counter(role for row in rows.values() for role in row.roles)
        return {
            "shifts": len(rows),
            "shift_membership_by_partition": dict(roles),
            "shifts_in_multiple_roles": sum(len(row.roles) > 1 for row in rows.values()),
            "hours": sum(row.service_seconds for row in rows.values()) / 3600,
            "pos_tickets": sum(len(row.history.orders) for row in rows.values()),
            "drinks": sum(
                len(order.definition_ids) for row in rows.values() for order in row.history.orders
            ),
            "forecast_origins_materialized": sum(
                len(
                    set().union(
                        *(
                            range(0, row.service_seconds - int(HORIZON.total_seconds()) + 1, step)
                            for step in row.grids
                        )
                    )
                )
                for row in rows.values()
            ),
            "forecast_origins_eligible_at_30_seconds": sum(
                (row.service_seconds - int(HORIZON.total_seconds())) // 30 + 1
                for row in rows.values()
            ),
            "parameterized_regimes": sorted({row.regime for row in rows.values()}),
        }

    names = {row.regime for row in observed.values()}
    profiles = [asdict(demand_profile(name, catalog)) for name in names]
    venue = VenueConfig()
    return {
        "scope": "Documented forecasting study and smoke presets with the Phase 4 two-week calendar evaluation",
        "primary_and_legacy": totals(observed),
        "chronological_fixture": totals(fixture_shifts),
        "combined": totals(observed | fixture_shifts),
        "calendar_closed_days": sum(day.history is None for day in fixture),
        "condition_d_training_by_weekday_monday_zero": dict(weekday_counts),
        "behavior_parameter_sets": len({_key(profile["behavior"]) for profile in profiles}),
        "distinct_main_regime_parameter_sets": len(
            {
                _key({key: value for key, value in profile.items() if key != "name"})
                for profile in profiles
            }
        ),
        "reserved_metadata_only": {
            "shifts": len(holdout),
            "assigned_regimes": dict(Counter(a.regime for a in holdout)),
            "scheduled_operating_hours": sum(
                (w.closes_at - w.opens_at).total_seconds() / 3600
                for w in (venue.service_window(a.service_date) for a in holdout)
            ),
        },
    }
