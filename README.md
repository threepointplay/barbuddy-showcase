# BarBuddy

### Let bartenders make drinks. Let software handle the planning.

**A real-time operations management and intelligent planning platform for multi-bartender environments.**

BarBuddy tells bartenders exactly which drinks to prepare next, removing the need to manually prioritize competing tickets, plan preparation sequences, and coordinate shared resources. Bartenders follow instructions on their workstations and focus on their craft, while BarBuddy handles the operational planning behind the scenes.

Conceived through firsthand industry experience, BarBuddy was independently designed and developed as a proprietary software product combining full-stack software engineering, mathematical optimization, and real-time operational analytics.

This repository showcases BarBuddy's product interfaces, engineering architecture, optimization performance, and selected implementation examples.

**Release: MVP 1.0**

| Up to 38.2% | 385 | 6 | 16+ |
| :---: | :---: | :---: | :---: |
| Lower simulated mean ticket wait | Passing automated tests | Application interfaces | Operational and optimization KPIs |

*Performance improvement measured against FIFO scheduling in controlled, deterministic-budget synthetic simulations.*

## Product Demonstration

See BarBuddy in action, from intelligent task allocation
and real-time service coordination to operational analytics
and optimization benchmarks.

[![Watch the BarBuddy product demonstration](assets/demo/thumbnail.png)](https://youtu.be/42BzI1JLZ08)

[Watch the full demonstration](https://youtu.be/42BzI1JLZ08)

**Technology stack**

Python · FastAPI · React · TypeScript · HTML · CSS · REST APIs · WebSockets · PuLP · HiGHS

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
| Full-stack development | Modular Python backend and React/TypeScript frontend with six application interfaces |
| Intelligent planning | Hybrid rolling-horizon optimization combining mixed-integer linear programming (MILP) and heuristic search |
| Resource scheduling | Coordinated allocation of staff, equipment, and staging capacity |
| Real-time communication | REST command interfaces and revisioned WebSocket state synchronization |
| Execution reliability | Validated instruction commitment and authoritative operational state management |
| Operational intelligence | Interactive dashboards, performance monitoring, and optimization telemetry |
| Software verification | Automated unit, integration, and multi-client browser testing |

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

The current MVP prioritizes ticket waiting time. Quality-aware optimization is supported, with model coefficients and objective weights remaining configurable for future empirical calibration.

### Benchmark Results

BarBuddy was evaluated through controlled discrete-event simulations across five representative workloads and four scheduling policies.

| Benchmark configuration | Maximum reduction in mean ticket wait |
| --- | ---: |
| Deterministic planning budget | **38.22%** |
| Elapsed-time planning budget | **36.64%** |

Both maximum improvements were observed in the synthetic batching workload relative to Live FIFO.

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
| Python unit tests | 197 passed |
| Python integration tests | 159 passed |
| Frontend automated tests | 29 passed |
| **Total automated tests** | **385 passed** |
| Live Playwright browser tests | 2 additional cases passed |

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

[Browse all implementation examples →](code-samples/README.md)

## Project Status

BarBuddy MVP 1.0 is a functional, locally deployed software product, integrating intelligent planning, operational execution, real-time communication, and performance analytics into a unified application.

Future commercial development includes empirical model calibration, production infrastructure, and external system integration.

## Source Availability

BarBuddy is independently developed proprietary software.

This repository showcases its product capabilities, engineering architecture, benchmark results, and selected implementation examples. The complete application and proprietary optimization engine remain private.

Additional source-code access and technical walkthroughs may be provided upon request.

[Proprietary notice](NOTICE.md)
