"""Verify the disclosed boundaries using a small, non-operational integer model."""

from datetime import UTC, datetime

import pytest

from barbuddy.domain import BarState
from barbuddy.evaluation import ProposedSchedule
from barbuddy.evaluation.evaluator import validate_schedule_inputs
from barbuddy.optimization import CandidatePlan, PlanningBudget
from barbuddy.optimization.fifo import FifoInputs
from barbuddy.optimization.hybrid import HybridDiagnostics
from barbuddy.optimization.milp_solution import load_values
from barbuddy.optimization.milp_solver import MilpSolverConfig, MilpStatus, solve_native
from barbuddy.optimization.planning_budget import PlanningRun


def test_fifo_inputs_and_diagnostic_snapshot_are_independent():
    offsets = {"drink": 1.0}
    inputs = FifoInputs(existing_drink_ready_seconds=offsets)
    offsets["drink"] = 2.0
    assert inputs.existing_drink_ready_seconds["drink"] == 1.0

    run = PlanningRun(PlanningBudget())
    run.consume()
    diagnostics = HybridDiagnostics.from_state(BarState())
    diagnostics.finish(run)
    assert diagnostics.budget_operations == 1
    assert diagnostics.outstanding_tickets == 0


def test_schedule_preflight_checks_timestamp_and_cancellation():
    state, candidate, proposed = BarState(), CandidatePlan(()), ProposedSchedule(())
    checkpoints = []
    validate_schedule_inputs(
        state,
        candidate,
        proposed,
        now=datetime(2026, 1, 1, tzinfo=UTC),
        checkpoint=lambda: checkpoints.append(True),
    )
    assert checkpoints == [True]
    with pytest.raises(ValueError, match="timezone-aware"):
        validate_schedule_inputs(state, candidate, proposed, now=datetime(2026, 1, 1))


def test_native_solver_warm_start_and_pulp_validation():
    pulp = pytest.importorskip("pulp")
    pytest.importorskip("highspy")
    problem = pulp.LpProblem()
    count = pulp.LpVariable("count", lowBound=0, cat=pulp.LpInteger)
    problem += count
    problem += count >= 2
    result = solve_native(problem, MilpSolverConfig(), warm_start={count: 3.0})
    assert result.status == MilpStatus.OPTIMAL
    assert result.warm_start_status == "native_set_solution_kOk"
    assert result.values == (2.0,)
    load_values(problem, result.values, tolerance=1e-8)
    with pytest.raises(ValueError, match="bounds|constraints"):
        load_values(problem, (1.0,), tolerance=1e-8)
    with pytest.raises(ValueError, match="nonfinite"):
        load_values(problem, (float("nan"),), tolerance=1e-8)


def test_native_solver_obeys_shared_work_budget_after_translation():
    pulp = pytest.importorskip("pulp")
    pytest.importorskip("highspy")
    problem = pulp.LpProblem()
    count = pulp.LpVariable("count", lowBound=1, cat=pulp.LpInteger)
    problem += count
    run = PlanningRun(PlanningBudget(max_operations=0))
    result = solve_native(problem, MilpSolverConfig(), planning=run)
    assert result.status == MilpStatus.NO_INCUMBENT
    assert result.termination == "planning_budget_after_translation"
    assert result.values is None
