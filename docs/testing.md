# Software quality and testing

## Public verification

The public showcase passed **159 pytest cases**, **29 Vitest cases**, and **one standalone Playwright case**. The live-backend Vitest smoke case and the live multi-client Playwright case are opt-in checks that require the complete application.

| Check | Coverage | Requirement |
| --- | --- | --- |
| Python unit suite | Immutable domain models, catalog, telemetry, report-time cutoffs, leakage prevention, feature alignment, model checkpoint round trips and replay consistency | Install `.[forecasting-phase4,milp,dev]` to run the full public Python suite, including the standalone HiGHS tests |
| Python execution integration | Concurrent claims on the same bartender, drink, equipment and staging capacity, atomic rejection and pickup/reuse races | Runs with plain pytest after installing the project and test dependencies |
| API integration | REST and WebSocket contracts, concurrent commands, revision supersession, and recovery | Requires the full application and its planner. The source remains at `tests/integration/test_api.py` for inspection |
| Frontend unit and component tests | Request and socket transport, revision-aware state, view behavior, and archived benchmark navigation | Run `npm test` from `frontend/` |
| Playwright | Station-to-pickup navigation and a live three-client service flow | Navigation runs from the public tree. The opt-in live case requires the complete local backend |
| Live API smoke | Real WebSocket traffic and idempotent command workflow | Requires the complete local backend |

The public GitHub Actions workflow runs the Python suite with the forecasting and MILP extras on Ubuntu and runs frontend lint, formatting, Vitest, the production build and browser navigation in a second job. [CI workflow](../.github/workflows/ci.yml) · [Local commands](implementation.md#run-the-disclosed-components)

## Full application audit

The archived MVP 2 audit recorded 446 Python passes (272 unit and 174 integration), 29 frontend passes, and a separate two-case Playwright run against the full local backend. One opt-in Vitest smoke case was skipped. These figures describe the full local application audit. The source and tooling above cover the tests available in this distribution.
