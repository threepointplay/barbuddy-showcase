"""Native HiGHS options, MIP starts and termination reporting for PuLP models."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isclose, isfinite
from time import perf_counter
from typing import TYPE_CHECKING

from .planning_budget import PlanningLimit

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pulp import LpProblem, LpVariable

    from .planning_budget import PlanningRun


class MilpStatus(StrEnum):
    OPTIMAL = "optimal_restricted_model"
    FEASIBLE = "feasible_unproven"
    INFEASIBLE = "model_infeasible"
    NO_INCUMBENT = "no_incumbent_within_budget"
    UNSUPPORTED = "unsupported_scenario"
    SOLVER_ERROR = "solver_error"
    INVALID_SOLUTION = "invalid_solution"


@dataclass(frozen=True, slots=True)
class MilpSolverConfig:
    """Native solve budget in seconds, relative gap fraction and absolute gap in objective units."""

    time_limit_seconds: float = 10.0
    relative_gap: float = 0.0
    absolute_gap: float = 0.0
    max_nodes: int | None = None

    def __post_init__(self) -> None:
        for name in ("time_limit_seconds", "relative_gap", "absolute_gap"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and nonnegative")
        if self.max_nodes is not None and (
            type(self.max_nodes) is not int or not 1 <= self.max_nodes <= 2_147_483_647
        ):
            raise ValueError("max_nodes must be a positive HiGHS integer")


@dataclass(slots=True)
class NativeResult:
    status: MilpStatus = MilpStatus.SOLVER_ERROR
    termination: str | None = None
    values: tuple[float, ...] | None = None
    objective: float | None = None
    bound: float | None = None
    gap: float | None = None
    translation_seconds: float = 0.0
    solver_seconds: float = 0.0
    warm_start_status: str | None = None
    message: str | None = None
    time_limit_seconds: float | None = None
    node_limit: int | None = None
    nodes: int | None = None


def _finite(value: float | None) -> float | None:
    return value if value is not None and isfinite(value) else None


def _classify(
    termination: str,
    *,
    feasible: bool,
    objective: float | None,
    bound: float | None,
    gap: float | None,
) -> MilpStatus:
    if termination == "kInfeasible":
        return MilpStatus.SOLVER_ERROR if feasible else MilpStatus.INFEASIBLE
    if termination == "kOptimal" and feasible:
        # HiGHS also uses kOptimal after satisfying a configured positive gap.
        if (
            gap == 0.0
            and objective is not None
            and bound is not None
            and isclose(objective, bound, rel_tol=0.0, abs_tol=1e-8)
        ):
            return MilpStatus.OPTIMAL
        return MilpStatus.FEASIBLE
    if termination in {
        "kTimeLimit",
        "kIterationLimit",
        "kSolutionLimit",
        "kObjectiveBound",
        "kObjectiveTarget",
        "kInterrupt",
        "kHighsInterrupt",
        "kMemoryLimit",
    }:
        return MilpStatus.FEASIBLE if feasible else MilpStatus.NO_INCUMBENT
    return MilpStatus.SOLVER_ERROR


def solve_native(
    problem: LpProblem,
    config: MilpSolverConfig,
    *,
    warm_start: Mapping[LpVariable, float] | None = None,
    planning: PlanningRun | None = None,
) -> NativeResult:
    """Translate in memory with PuLP and read status directly from highspy."""
    from highspy import HighsStatus, SolutionStatus
    from pulp import HiGHS

    result = NativeResult(time_limit_seconds=config.time_limit_seconds, node_limit=config.max_nodes)
    started = perf_counter()
    try:
        solver = HiGHS(
            msg=False,
            timeLimit=config.time_limit_seconds,
            gapRel=config.relative_gap,
            gapAbs=config.absolute_gap,
            random_seed=0,
            threads=1,
        )
        if not solver.available():
            raise RuntimeError("PuLP's native HiGHS adapter is unavailable")
        solver.createAndConfigureSolver(problem)
        solver.buildSolverModel(problem)
        native = problem.solverModel
        columns = problem.variables()
        if native.getNumCol() != len(columns) or native.getNumRow() != problem.numConstraints():
            raise RuntimeError("HiGHS did not load all PuLP rows and columns")
        if warm_start is not None:
            submitted = native.setSolution(
                len(columns), [v.index for v in columns], [warm_start[v] for v in columns]
            )
            result.warm_start_status = f"native_set_solution_{submitted.name}"
        result.translation_seconds = perf_counter() - started

        if planning is not None:
            reserve = planning.budget.validation_reserve_seconds
            minimum = planning.budget.minimum_solver_seconds
            try:
                planning.require(4, reserve_seconds=reserve + minimum)
            except PlanningLimit as error:
                result.status = MilpStatus.NO_INCUMBENT
                result.termination = "planning_budget_after_translation"
                result.message = str(error)
                return result
            remaining = planning.remaining_seconds
            result.time_limit_seconds = (
                None if remaining is None else min(config.time_limit_seconds, remaining - reserve)
            )
            if result.time_limit_seconds is not None and result.time_limit_seconds < minimum:
                result.status = MilpStatus.NO_INCUMBENT
                result.termination = "insufficient_solver_time"
                return result
            result.node_limit = min(
                config.max_nodes or 2_147_483_647, planning.remaining_operations - 3
            )
        if (
            native.setOptionValue(
                "time_limit",
                result.time_limit_seconds
                if result.time_limit_seconds is not None
                else float("inf"),
            )
            != HighsStatus.kOk
        ):
            raise RuntimeError("HiGHS rejected the solver time limit")
        if (
            result.node_limit is not None
            and native.setOptionValue("mip_max_nodes", result.node_limit) != HighsStatus.kOk
        ):
            raise RuntimeError("HiGHS rejected the MIP node limit")

        started = perf_counter()
        try:
            run_status = native.run()
        finally:
            result.solver_seconds = perf_counter() - started
            result.nodes = native.getInfo().mip_node_count
            if planning is not None:
                assert result.node_limit is not None
                used = result.node_limit if result.nodes < 0 else max(1, result.nodes)
                planning.operations += min(result.node_limit, used)
        result.termination = native.getModelStatus().name
        if run_status == HighsStatus.kError:
            raise RuntimeError(f"HiGHS run failed with {result.termination}")

        info = native.getInfo()
        solution = native.getSolution()
        feasible = (
            solution.value_valid
            and info.primal_solution_status == SolutionStatus.kSolutionStatusFeasible
            and len(solution.col_value) == len(columns)
        )
        if feasible:
            result.values = tuple(solution.col_value)
            result.objective = _finite(native.getObjectiveValue())
        if info.valid:
            result.bound = _finite(getattr(info, "mip_dual_bound", None))
            if feasible:
                result.gap = _finite(getattr(info, "mip_gap", None))
        result.status = _classify(
            result.termination,
            feasible=feasible,
            objective=result.objective,
            bound=result.bound,
            gap=result.gap,
        )
        if result.status is MilpStatus.SOLVER_ERROR:
            result.message = f"Unexpected HiGHS termination {result.termination}"
    except (RuntimeError, ValueError, TypeError, AttributeError) as error:
        if not result.translation_seconds:
            result.translation_seconds = perf_counter() - started
        result.message = str(error)
    return result


# BarBuddy's domain-specific secondary objective is withheld.
