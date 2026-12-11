# System architecture

BarBuddy runs locally as an application with six React interfaces backed by a modular FastAPI service. Bartender and pickup clients focus on station work. Managers use Live operations, Service performance, and the Optimization Lab. Station selection provides the entry point.

![Six React views share a TypeScript store and communicate with FastAPI. Benchmark exports feed the Optimization Lab, and forecasting informs an offline advisory pathway.](../assets/diagrams/architecture.svg)

## Live operation

The React application keeps one shared TypeScript operations store per browser client across route changes. Actions such as admitting tickets, confirming work, and confirming pickup use typed REST commands. The FastAPI layer handles input validation and delegates execution to the application service. The backend owns the session's in-memory state and publishes snapshots as the session advances.

Clients receive the current snapshot when the WebSocket connects and wait asynchronously for newer revisions. Each client reconciles published state and command responses against session identity and revision. When disconnected, operational views can show the last known snapshot with a stale indicator. Commands depend on a synchronized session.

Execution and validation are separate from planning. The rolling-horizon planner combines heuristic search and MILP over the work visible at a planning point. Execution governs changes to authoritative state. Session analytics combine confirmed events, time spent in resource states, and planning telemetry. The frontend uses revision-scoped REST reads for reports. [Analytics definitions and refresh behavior](analytics.md).

Commands apply against the current session, validate before commitment, and record idempotency receipts before awaiting replanning. Issued instructions stay fixed until acknowledgement. A bartender can hold one active instruction. Only successful final work makes a drink ready. Equipment stays reserved until successful acknowledgement of the retrieval-containing instruction. Staging zones, including multiple zones for oversized tickets, stay reserved until confirmed pickup.

## Advisory forecasting

Operational observations and historical records feed cutoff-safe features and the forecast provider contract. Expected counts go to a deterministic projector that estimates incoming labor, equipment, and staging workload. Offline scheduling experiments use those projections when evaluating complete candidate plans. The application commits executable work through its atomic validation path using confirmed events. Missing or unusable projections preserve the reactive scheduling path.

[Forecasting architecture](forecasting.md) · [Resource projection and predictive experiments](predictive-optimization.md)

## Offline evaluation

The simulator compares policies on paired synthetic workloads. Checked-in exports supply the Optimization Lab's filters, charts, and results. Those results are independent of the live session's tickets and resource measurements. [Benchmark methodology and aggregate results](benchmarks.md).

[Explore the source tree and runnable components](implementation.md)
