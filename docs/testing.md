# Software quality and testing

## Accepted MVP audit

**385 automated Python and frontend tests passed** in the evidence audit for `v1.0.0-mvp`.

| Suite | Audit result | Scope |
| --- | ---: | --- |
| Python unit | 197 passed | Domain behavior, planning and estimation components, and telemetry. |
| Python integration | 159 passed | API behavior, execution, optimization, and simulation across components. |
| Python total | 356 passed | Unit and integration combined. |
| Frontend | 29 passed | Client transport, shared state, routes, and behavior in React components. |
| Opt-in frontend smoke | 1 skipped | Requires a running local FastAPI demo. |
| Playwright | 2 discovered | Station-to-pickup navigation and a live multi-client workflow. |

## Current verification

The private implementation passed **446 Python tests** (272 unit and 174 integration) with the forecasting dependencies installed. The frontend run passed **29 tests**, with one opt-in backend smoke test skipped. Backend Ruff lint and formatting checks also passed.

Forecasting coverage includes immutable contracts, report-time cutoffs, leakage prevention, independent shift boundaries, checkpoint round trips, aligned scoring, and finite nonnegative forecasts. Resource projection tests exercise recipe composition and invalid or stale forecasts. Predictive scheduling tests cover candidate scoring, protections for current orders, reactive fallback, and operational regressions. The deterministic MVP 1 benchmark was also checked against its pre-projection reference.

## Showcase verification

Both Playwright cases passed against the local application in the original showcase audit and the MVP 2 rerun, with the live-backend case enabled. That case exercised ticket intake, synchronized instructions, multi-zone collection, equipment work, performance reporting, benchmark navigation, and demo reset. The browser run is separate from the 385 audit passes.

## Continuous integration

The private source uses Git-based development. The GitHub Actions workflow runs the backend quality job on pushes and pull requests. It sets up the project's Python version on Ubuntu, installs the project with development dependencies, runs Ruff lint and format checks, and runs pytest. The frontend and Playwright suites have separate local commands and are outside this workflow's scope.
