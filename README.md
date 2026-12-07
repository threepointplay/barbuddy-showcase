# BarBuddy

### Let bartenders make drinks. Let software handle the planning.

**A full-stack, real-time operations management platform for multi-bartender service, with mathematical optimization and AI demand forecasting.**

BarBuddy tells bartenders exactly which drinks to prepare next, removing the need to manually prioritize competing tickets, plan preparation sequences, and coordinate shared resources. Bartenders follow instructions on their workstations and focus on their craft, while BarBuddy handles the operational planning behind the scenes.

Conceived through firsthand hospitality experience, BarBuddy was independently designed and developed as a proprietary software product. Six React and TypeScript interfaces share a Python and FastAPI backend with typed REST commands, revisioned WebSocket updates, live analytics, and constraint-based scheduling. The forecasting research extends this system with short-term demand estimates and advisory resource projections.

| Up to 38.2% | 6 | 475+ | 1,409 |
| :---: | :---: | :---: | :---: |
| Lower simulated mean ticket wait | Integrated application interfaces | Passing automated tests | Unique simulated shifts in forecasting research |

*Wait improvement compares hybrid scheduling with Live FIFO in a controlled, deterministic-budget synthetic batching workload. Ticket wait runs from arrival to READY.*

[Product Demo](#product-demonstration) · [Application Interfaces](#application-interfaces) · [Engineering](#engineering-highlights) · [Optimization](#optimization-engine) · [AI Demand Forecasting](#ai-demand-forecasting) · [Code Samples](#selected-implementation-examples)

## Product Demonstration

See BarBuddy in action, from intelligent task allocation
and real-time service coordination to operational analytics
and optimization benchmarks.

[![Watch the BarBuddy product demonstration](assets/demo/thumbnail.jpg)](https://youtu.be/42BzI1JLZ08)

[Watch the full demonstration](https://youtu.be/42BzI1JLZ08)

**Technology stack**

| Area | Technologies |
| --- | --- |
| Frontend | React · TypeScript · HTML · CSS · Vite |
| Backend and APIs | Python · FastAPI · Pydantic · REST · WebSockets · OpenAPI-generated TypeScript types |
| Optimization | PuLP · HiGHS · mixed-integer linear programming · heuristic search |
| Forecasting | NumPy · SciPy · statsmodels · scikit-learn · XGBoost · PyTorch · PyTorch Forecasting |
| Verification | pytest · Ruff · Vitest · React Testing Library · Playwright · Git · GitHub Actions |

---

## The Problem

During busy restaurant service, bartenders are responsible for more than preparing drinks. They must simultaneously manage incoming orders, prioritize tickets, coordinate with other bartenders, identify preparation opportunities, and navigate limited equipment and staging capacity.

Traditional ticket-based workflows leave much of this planning to individual staff members, creating unnecessary cognitive overhead in an environment where speed, consistency, and beverage quality matter.

BarBuddy addresses this problem by transferring operational planning from individual bartenders to an intelligent scheduling platform.

## The Solution

BarBuddy transforms incoming orders into actionable preparation instructions through a continuously updated optimization engine.

- **Bartenders** receive clear instructions indicating what to prepare next, allowing them to focus on drink preparation instead of planning across outstanding tickets.
- **Pickup staff** see which orders are ready for collection and where they are located.
- **Managers** monitor service progress, workload, resource availability, and operational performance through integrated dashboards.

All three roles operate within the same synchronized service session. The platform continuously adapts its planning decisions as orders arrive, work is completed, and resource availability changes.

---

## Application Interfaces

BarBuddy delivers six application interfaces through a unified React and TypeScript frontend, supporting operational execution, management, and performance evaluation.

### Bartender Workstation

The core BarBuddy experience: an instruction-driven interface designed to minimize cognitive overhead during service.

Bartenders receive their current preparation instruction, including drink quantities, modifiers, and staging destinations. They confirm completed work directly from their workstation, allowing the platform to coordinate subsequent actions.

[![Bartender Workstation](assets/screenshots/bartender-workstation.png)](assets/screenshots/bartender-workstation.png)

### Live Operations Dashboard

A centralized management interface providing real-time visibility into outstanding orders, bartender activity, equipment availability, staging capacity, and service progress.

Managers can submit new orders, monitor the live workload, and oversee service coordination from a single interface.

[![Live Operations Dashboard](assets/screenshots/live-operations.png)](assets/screenshots/live-operations.png)

### Pickup Counter

A synchronized interface displaying completed orders and their physical staging locations.

Pickup staff can identify ready tickets and confirm collection, with operational updates automatically reflected across connected workstations.

[![Pickup Counter](assets/screenshots/pickup-counter.png)](assets/screenshots/pickup-counter.png)

### Service Performance

An integrated analytics dashboard tracking operational performance and optimization activity throughout the service session.

The interface provides visibility into ticket waiting times, throughput, resource utilization, backlog trends, and model-estimated scheduling improvements.

[![Service Performance Dashboard](assets/screenshots/service-performance.png)](assets/screenshots/service-performance.png)

### Optimization Lab & Station Selection

| Optimization Lab | Station Selection |
| --- | --- |
| [![Optimization Lab](assets/screenshots/optimization-lab.png)](assets/screenshots/optimization-lab.png) | [![Station Selection](assets/screenshots/station-selection.png)](assets/screenshots/station-selection.png) |
| Interactive comparison of scheduling algorithms, simulated workloads, and performance metrics. | Application entry point providing access to operational workstations and management interfaces. |

All screenshots were captured from the running application using synthetic demonstration data.

---

## Engineering Highlights

| Capability | Implementation |
| --- | --- |
| Full-stack development | Six responsive React/TypeScript interfaces, accessible reusable components, a shared operations store, and a modular Python backend |
| Intelligent planning | Hybrid rolling-horizon optimization combining mixed-integer linear programming (MILP) and heuristic search |
| Resource scheduling | Coordinated allocation of staff, equipment, and staging capacity |
| Real-time communication | REST command interfaces and revisioned WebSocket state synchronization |
| Execution reliability | Idempotent REST commands, revision-aware clients, and atomic validation of instruction and resource commitments |
| Operational intelligence | Interactive dashboards, performance monitoring, and optimization telemetry |
| Software verification | Automated unit, integration, and multi-client browser testing |
| Applied AI | Cutoff-safe temporal features, model-specific dataset adapters, persisted inference, resumable evaluation, and recipe-derived workload projection |

## System Architecture

BarBuddy is built as a modular, event-driven full-stack platform, separating operational execution, intelligent planning, client synchronization, and performance evaluation.

![BarBuddy System Architecture](assets/diagrams/architecture.svg)

The Python backend uses FastAPI to process operational commands and publish synchronized state updates. React and TypeScript provide role-specific application interfaces through shared client-side state management.

The optimization engine evaluates alternative schedules, while the execution layer validates operational actions before commitment. A separate discrete-event simulation framework supports controlled performance evaluation.

Key architectural characteristics include:

- Modular separation of planning, execution, communication, and analytics.
- Typed API contracts and request validation.
- Asynchronous WebSocket communication.
- Shared client state across application interfaces.
- Authoritative operational state management.
- Independent simulation and optimization evaluation.
- An advisory forecasting pathway that supplies experimental candidate scores while execution remains authoritative.

[Explore the system architecture →](docs/architecture.md)

---

## Optimization Engine

At the core of BarBuddy is a hybrid rolling-horizon optimization engine designed to make scheduling decisions in a dynamic, multi-resource environment.

The platform combines heuristic search with mixed-integer linear programming (MILP) to evaluate alternative schedules and identify improvements over conventional FIFO scheduling.

Its planning architecture supports:

- Dynamic task allocation and sequencing.
- Intelligent preparation coordination.
- Multi-resource scheduling.
- Continuously updated planning decisions.
- Multi-objective evaluation of ticket waiting time and beverage quality.

The deployed configuration prioritizes ticket waiting time. Quality-aware optimization is supported, with model coefficients and objective weights remaining configurable for future empirical calibration.

### Benchmark Results

BarBuddy was evaluated through controlled discrete-event simulations across five representative workloads and four scheduling policies.

| Hybrid benchmark configuration | Largest mean ticket wait reduction versus Live FIFO |
| --- | ---: |
| Deterministic planning budget | **38.22%** |
| Elapsed-time planning budget | **36.64%** |

Both hybrid results were recorded in the synthetic batching workload relative to Live FIFO.

[![Scheduling policy comparison under elapsed-time planning budgets](assets/charts/elapsed-mean-wait.svg)](docs/benchmarks.md)

The evaluation compares four scheduling approaches:

- Live FIFO.
- Greedy batching.
- Weighted heuristic search.
- Hybrid MILP and heuristic optimization.

All policies are evaluated using paired synthetic workload conditions, allowing comparative analysis across different operational scenarios.

Results demonstrate the potential of intelligent scheduling under controlled assumptions. They do not represent measured restaurant performance or an isolated contribution from the MILP component.

[Benchmark methodology and complete results →](docs/benchmarks.md) · [Aggregate benchmark dataset](data/benchmark-summary.csv)

---

## AI Demand Forecasting

The live optimizer schedules confirmed work. The forecasting subsystem estimates incoming demand from historical POS orders, recent ticket and drink-family counts, calendar and service context, observed seating, and reservation updates visible at the forecast cutoff. It produces expected ticket and drink-family counts across **ten 30-second buckets** over five minutes.

The research implements **13 individual methods and one ensemble**. Statistical methods include rolling average, time-of-day and contextual historical means, SARIMAX, additive Holt–Winters, and TSB. Classical ML includes Random Forest, RBF SVR, and XGBoost. Neural models include two MLP controls, LSTM, and Temporal Fusion Transformer. The ensemble blends XGBoost and LSTM.

![Forecasting pipeline from cutoff-safe observations to expected counts and advisory workload](assets/diagrams/forecasting-pipeline.svg)

![Actual and forecast cumulative ticket arrivals in a median-demand synthetic development window](assets/charts/forecast-vs-actual.svg)

Across **32,706 matched development forecast origins**, the **75% LSTM / 25% XGBoost** blend reduced all-cell Poisson deviance versus the contextual historical mean by **6.7% on familiar** and **4.1% on unseen** synthetic regimes. The blend also led on cumulative ticket MAE. LSTM alone had lower cumulative drink-family MAE in both cohorts.

[![Selected dense-grid forecasting comparisons by synthetic development cohort](assets/charts/forecast-model-comparison.svg)](docs/forecasting-benchmarks.md)

The evaluation uses simulated demand. Forecast scores measure count prediction, and restaurant validation requires empirical venue data.

[Forecasting architecture](docs/forecasting.md) · [Benchmarks and evaluation design](docs/forecasting-benchmarks.md)

## Predictive Optimization Research

BarBuddy extends demand forecasting into operational decision support through a deterministic resource projection layer. Predicted drink-family counts are translated into anticipated manual labor, equipment processing requirements, staging demand, and shared preparation opportunities.

An experimental forecast-aware heuristic evaluates candidate schedules against projected resource competition while protecting existing customers and preserving operational constraints.

Controlled scheduling experiments, including perfect-demand oracle comparisons, identified limitations in the initial predictive objective. Further research focuses on candidate differentiation, penalty saturation, and alignment between forecasting accuracy and operational outcomes.

Live service continues to use the established reactive scheduling engine. Forecasts remain advisory, while confirmed actions and atomic validation govern authoritative execution.

[Resource projection and predictive scheduling results](docs/predictive-optimization.md)

---

## Operational Analytics

BarBuddy integrates interactive management dashboards and performance monitoring directly into the operational workflow.

The platform tracks **16+ operational and optimization KPIs**, including:

| Category | Selected measurements |
| --- | --- |
| Workload | Outstanding tickets, outstanding drinks, ready orders awaiting pickup, oldest outstanding ticket age |
| Service performance | Ticket completion time, pickup waiting time, completed tickets and drinks, throughput |
| Resource utilization | Bartender, equipment, and staging utilization |
| Optimization performance | Predicted scheduling improvement, improved planning pass rate, and planning latency |

Confirmed operational measurements are distinguished from model-predicted optimization results.

Live operational views follow synchronized state updates, while analytical reports refresh throughout the service session.

[Explore KPI definitions and measurement methodology →](docs/analytics.md)

## Software Quality

BarBuddy was developed with an emphasis on modularity, execution correctness, maintainability, and regression testing.

| Verification | Results |
| --- | ---: |
| Python unit tests | 272 passed |
| Python integration tests | 174 passed |
| Frontend automated tests | 29 passed |
| **Total Python and frontend passes** | **475 passed** |
| Live Playwright browser tests | 2 cases passed against the local backend |

Development is supported by Git-based version control and GitHub Actions continuous integration for automated backend quality checks.

Live browser integration testing additionally verifies synchronized workflows across multiple application clients using the actual backend.

[Explore testing and engineering practices →](docs/testing.md)

---

## Selected Implementation Examples

Selected source excerpts demonstrate the software engineering practices used throughout BarBuddy.

| Example | Technical focus |
| --- | --- |
| [FastAPI Application Lifecycle](code-samples/python/app-lifecycle.py) | Backend architecture and lifecycle management |
| [Typed REST Interface](code-samples/python/typed-intake.py) | API design and validation |
| [WebSocket Synchronization](code-samples/python/websocket-sync.py) | Asynchronous communication |
| [React Operations Provider](code-samples/typescript/operations-provider.tsx) | TypeScript state management and component lifecycle |
| [Accessible UI Components](code-samples/typescript/accessible-table.tsx) | Reusable frontend engineering |
| [React Integration Test](code-samples/typescript/shared-connection.test.tsx) | Automated verification and lifecycle correctness |
| [Atomic Command Handling](code-samples/python/atomic-command.py) | Session ownership and idempotent mutation |
| [Forecast Contract and Temporal Features](code-samples/README.md#forecasting-and-resource-projection) | Immutable inference results and visibility cutoffs |
| [Direct Multi-Horizon LSTM](code-samples/python/multi-horizon-lstm.py) | PyTorch sequence encoding and per-horizon log rates |
| [Forecast Evaluation](code-samples/python/forecast-evaluation.py) | Count metrics and paired-origin validation |
| [Workload Projection](code-samples/python/resource-projection.py) | Fractional expected counts and recipe-weighted workload |

[Browse all implementation examples →](code-samples/README.md)

## Project Status

The locally deployed BarBuddy application integrates intelligent planning, operational execution, real-time communication, and performance analytics. MVP 2 adds a forecasting model portfolio, reproducible development benchmarks, and an advisory resource projector. Forecast-aware heuristic scoring has been evaluated offline.

### Future Development

- Refine the forecast-aware heuristic objective and test predictive integration with the hybrid planner.
- Validate against venue data, calibrate operational assumptions, and select forecast models using service outcomes.
- Develop Forecasting Lab and Predictive Operations interfaces, production infrastructure, and external integrations.

## Technical Documentation and Source Availability

[Architecture](docs/architecture.md) · [Optimization benchmarks](docs/benchmarks.md) · [Forecasting](docs/forecasting.md) · [Forecast evaluation](docs/forecasting-benchmarks.md) · [Predictive optimization](docs/predictive-optimization.md) · [Analytics](docs/analytics.md) · [Testing](docs/testing.md)

BarBuddy is independently developed proprietary software.

This repository showcases its product capabilities, engineering architecture, benchmark results, and selected implementation examples. The complete application, proprietary optimization engine, forecasting training pipelines, and model artifacts remain private.

Additional source-code access and technical walkthroughs may be provided upon request.

[Proprietary notice](NOTICE.md)
