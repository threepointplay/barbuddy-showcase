# Implementation guide

This distribution follows BarBuddy’s application tree. The React client, Python API and execution layers, forecasting research, and simulation code sit at their original paths. See the system diagram for the complete application’s data flow. [Architecture](architecture.md)

| Area | Start here | What to inspect |
| --- | --- | --- |
| Frontend engineering | [Operations provider](../frontend/src/operations/OperationsProvider.tsx), [store](../frontend/src/operations/store.ts), [UI primitives](../frontend/src/components/primitives.tsx) | Shared connection ownership, external-store subscriptions, command recovery and retry feedback, reusable controls |
| Backend and full stack | [FastAPI entry point](../src/barbuddy/api/main.py), [Pydantic contracts](../src/barbuddy/api/models.py), [API generator](../frontend/scripts/generate-api.mjs), [client](../frontend/src/api/client.ts) | Application lifespan, typed routes, structured errors, OpenAPI type generation and runtime response validation |
| Concurrency and consistency | [Command service](../src/barbuddy/execution/service.py), [atomic execution](../src/barbuddy/execution/controller.py), [WebSocket client](../frontend/src/api/socket.ts), [revision reducer](../frontend/src/operations/state.ts) | Session-scoped receipts, publish-before-await, stale-plan rejection, atomic change of immutable state and resynchronization |
| Dashboards and data visualization | [Service performance](../frontend/src/pages/PerformancePage.tsx), [chart and table components](../frontend/src/components/Analysis.tsx), [Optimization Lab](../frontend/src/pages/BenchmarksPage.tsx) | Revision-scoped report reads, accessible chart companions and interactive policy comparisons from archived runs |
| Data engineering | [Demand generator](../src/barbuddy/simulation/demand.py), [as-of observations](../src/barbuddy/forecasting/observations.py), [features](../src/barbuddy/forecasting/features.py), [dataset](../src/barbuddy/forecasting/dataset.py) | Seeded events, report-time visibility, chronological splitting and aligned multi-horizon labels |
| ML and deep learning | [Classical providers](../src/barbuddy/forecasting/classical.py), [PyTorch sequence models](../src/barbuddy/forecasting/neural.py), [TFT adapter](../src/barbuddy/forecasting/tft.py), [SARIMAX](../src/barbuddy/forecasting/sarimax.py) | Count forecasts, checkpointing, baselines and adapters, model-specific training and input layouts |
| Quantitative research | [Factorial design](../src/barbuddy/forecasting/factorial_data.py), [Phase 2.5 runner](../src/barbuddy/forecasting/phase25.py), [Phase 3A runner](../src/barbuddy/forecasting/phase3a.py), [Phase 4 runner](../src/barbuddy/forecasting/phase4.py), [paired evaluation](../src/barbuddy/forecasting/phase4_report.py) | Tuning, retrained ablations, quantity and diversity comparisons, familiar and unseen cohorts, ensemble selection, whole-shift bootstrap and resumable evaluation |
| Testing and reliability | [Atomic race tests](../tests/integration/test_atomic_commitment.py), [API integration suite](../tests/integration/test_api.py), [frontend store tests](../frontend/src/tests/store.test.ts), [Playwright workflow](../frontend/src/tests/browser/service.spec.ts) | Resource and command races, lifecycle behavior, revision and retry handling, and synchronized browser roles |
| Engineering tooling | [CI workflow](../.github/workflows/ci.yml), [Python extras and Ruff config](../pyproject.toml), [frontend scripts](../frontend/package.json), [npm lockfile](../frontend/package-lock.json) | Repeatable dependency resolution on the frontend, optional forecasting dependencies, lint, format, unit and browser verification |
| Mathematical optimization | [Native HiGHS adapter](../src/barbuddy/optimization/milp_solver.py), [column validation](../src/barbuddy/optimization/milp_solution.py), [planning budget](../src/barbuddy/optimization/planning_budget.py), [evaluator preflight](../src/barbuddy/evaluation/evaluator.py) | Warm starts, native termination reporting, cooperative budgets and validation against a supplied model. [Planning boundaries](../src/barbuddy/optimization/OMITTED.md) |

## Run the disclosed components

Use Python 3.12 from the repository root. The baseline, synthetic generator and domain model use the standard library. The optional extras enable scientific Python, PyTorch and PyTorch Forecasting for the full research pipeline.

```sh
python -m pip install -e .
python examples/forecast_smoke.py
python -m pip install -e ".[forecasting-phase4,milp,dev]"
ruff check .
ruff format --check .
python -m pytest
```

To train and evaluate on smaller synthetic partitions, run the three studies in order. They write checkpoints and reports to the ignored `artifacts/forecasting/` directory. Only load models you generated or obtained from a trusted source. The same entry points support the full study sizes and resumable evaluation. [Classical design](forecasting-phase25.md) · [Neural design](forecasting-phase3a.md) · [Architecture comparison and reproduction](forecasting-phase4.md)

```sh
python examples/forecast_phase25.py --smoke
python examples/forecast_phase3a.py --smoke
python examples/forecast_phase4.py --smoke --phase25 artifacts/forecasting/phase25-smoke --phase3a artifacts/forecasting/phase3a-smoke
```

To exercise the independent solver adapter against a small integer model, install `.[milp,dev]` and run `python -m pytest tests/unit/test_solver_disclosure.py`.

The frontend builds and its HTTP and WebSocket fixtures support component and store tests. The Optimization Lab reads its archived simulation results locally. Live ordering, work assignment, and the opt-in live tests require the complete FastAPI application. [Frontend commands](../frontend/README.md) · [Backend contracts](backend.md) · [Verification scope](testing.md)

## Source boundaries

- Complete original source includes the application routes, transport and command service, most domain and frontend modules, synthetic demand, forecasting and experimental runners through Phase 4, and the session instrumentation.
- Adapted source keeps the original package and file paths. It retains the estimator contracts, explicit zone commitment and reservation validation, policy and evaluator types, development test fixtures, and frontend wire and benchmark shapes without disclosing selected configuration, allocation, or native solver details.
- The private optimizer, remaining-work generation, shared setup and batching search, schedule scoring and resource formulations, estimator algorithms, automatic staging placement, and experiment code for forecast-conditioned planning are intentionally withheld. Forecast construction, model training and expected-count evaluation run independently. [Optimization boundary](../src/barbuddy/optimization/OMITTED.md) · [Evaluation boundary](../src/barbuddy/evaluation/OMITTED.md) · [Forecast-to-planner boundary](../src/barbuddy/forecasting/OMITTED.md)
- Product assets and aggregate benchmark records remain available. Aggregate results use simulated demand and workloads. Full application integration requires the withheld modules. [Proprietary notice](../NOTICE.md)
