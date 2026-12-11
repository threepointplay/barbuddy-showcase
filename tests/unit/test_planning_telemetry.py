from dataclasses import replace
from datetime import UTC, datetime

import pytest

from barbuddy.evaluation import ScheduleEvaluation, TicketTiming
from barbuddy.execution.planning_telemetry import (
    ObjectiveWeights,
    PlanComparison,
    PlanningDecision,
    PlanningTelemetry,
)


def evaluation(cost: float, *tickets: str) -> ScheduleEvaluation:
    return ScheduleEvaluation(
        score=0,
        time_cost=cost,
        quality_cost=0,
        normalized_time=0,
        normalized_quality=0,
        instructions=(),
        tickets=tuple(TicketTiming(ticket, 0, 0, 0) for ticket in tickets),
        drink_ready_seconds=(),
        quality_breakdown=(),
        assumptions=(),
    )


def decision(sequence: int, fifo: float, selected: float) -> PlanningDecision:
    return PlanningDecision(
        planning_pass_id=f"session:{sequence}",
        sequence=sequence,
        session_id="session",
        planned_from_revision=5,
        planned_at=datetime(2026, 1, 1, tzinfo=UTC),
        outcome="issued",
        planning_failed=False,
        scored_ticket_count=1,
        comparison=PlanComparison.from_evaluations(
            evaluation(fifo, "ticket"), evaluation(selected, "ticket")
        ),
        objective_weights=ObjectiveWeights(0.5, 0.5),
        selected_source="heuristic",
        committed_source="heuristic",
        heuristic_improvements=1,
        milp_improved_incumbent=False,
        solver_termination=None,
        elapsed_seconds=sequence * 0.01,
        fallback_used=False,
        commitment_rejections=0,
        error=None,
    )


def test_session_statistics_survive_history_eviction_and_use_distinct_denominators():
    telemetry = PlanningTelemetry(history_limit=2)
    assert telemetry.summary().mean_improvement_percent is None
    assert telemetry.summary().improved_pass_percent is None
    assert telemetry.summary().latency is None
    assert not telemetry.history

    one = decision(1, 100, 70)
    two = replace(decision(2, 100, 100), selected_source="initial", committed_source="initial")
    three = decision(3, 100, 120)
    zero_baseline = decision(4, 0, 5)
    missing = replace(decision(5, 100, 5), comparison=None)
    for item in (one, two, one, three, zero_baseline, missing, two):
        telemetry.record(item)

    assert list(telemetry.history) == [zero_baseline, missing]
    assert three.comparison.wait_cost_difference == -20
    assert three.comparison.wait_cost_improvement_percent == -20
    assert zero_baseline.comparison.wait_cost_difference == -5
    assert zero_baseline.comparison.wait_cost_improvement_percent is None
    summary = telemetry.summary()
    assert summary.completed_passes == 5
    assert summary.comparable_passes == 4
    assert summary.percentage_passes == 3
    assert summary.improved_passes == 1
    assert summary.improved_pass_percent == 25
    assert summary.peak_improvement_percent == 30
    assert summary.mean_improvement_percent == pytest.approx((30 - 20) / 3)
    assert summary.committed_instructions == {"fifo": 1, "heuristic": 4, "milp": 0}
    assert summary.latency.count == 5
    assert summary.latency.min_seconds == 0.01
    assert summary.latency.mean_seconds == pytest.approx(0.03)
    assert summary.latency.max_seconds == 0.05


def test_failed_and_rejected_plans_leave_committed_fallback_and_selection_separate():
    telemetry = PlanningTelemetry()
    telemetry.record(
        replace(
            decision(1, 100, 60),
            selected_source="milp",
            milp_improved_incumbent=True,
            committed_source="live_fifo",
            fallback_used=True,
            commitment_rejections=1,
        )
    )
    telemetry.record(
        replace(
            decision(2, 100, 50),
            outcome="rejected",
            committed_source=None,
            commitment_rejections=2,
        )
    )
    telemetry.record(replace(decision(3, 100, 10), outcome="superseded", committed_source=None))
    telemetry.record(
        replace(
            decision(4, 100, 10),
            planning_failed=True,
            committed_source="live_fifo",
            fallback_used=True,
        )
    )
    summary = telemetry.summary()
    assert [item.sequence for item in telemetry.history] == [1, 2, 3, 4]
    assert summary.dispatch.superseded_passes == 1
    assert summary.dispatch.committed_instructions == {"live_fifo": 2}
    assert summary.completed_passes == summary.comparable_passes == 1
    assert summary.improved_passes == 1
    assert summary.peak_improvement_percent == 40
    assert summary.selected_continuations == {"fifo": 0, "heuristic": 0, "milp": 1}
    assert summary.committed_instructions == {"fifo": 2, "heuristic": 0, "milp": 0}
    assert summary.milp_improvements == summary.heuristic_improvements == 1
    assert summary.fallback_passes == 2
    assert summary.commitment_rejections == 3
    assert summary.rejected_passes == summary.failed_planning_passes == 1


@pytest.mark.parametrize(
    ("fifo", "selected"),
    [
        (None, evaluation(0, "ticket")),
        (evaluation(0, "ticket"), None),
        (evaluation(0), evaluation(0)),
        (evaluation(10, "ticket"), evaluation(10, "different")),
        (evaluation(float("nan"), "ticket"), evaluation(10, "ticket")),
        (evaluation(10, "ticket"), evaluation(float("inf"), "ticket")),
        (evaluation(-1, "ticket"), evaluation(0, "ticket")),
    ],
)
def test_invalid_missing_or_empty_pairs_are_unavailable(fifo, selected):
    assert PlanComparison.from_evaluations(fifo, selected) is None


def test_signed_peak_when_all_percentages_are_negative_and_tolerance_for_ties():
    telemetry = PlanningTelemetry()
    telemetry.record(decision(1, 20, 22))
    telemetry.record(decision(2, 20, 26))
    assert telemetry.summary().peak_improvement_percent == -10
    assert telemetry.summary().mean_improvement_percent == -20
    telemetry.record(decision(3, 20, 20 - 1e-10))
    assert telemetry.summary().improved_passes == 0
