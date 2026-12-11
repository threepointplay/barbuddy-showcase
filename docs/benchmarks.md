# Optimization benchmarks

BarBuddy compares four policies on five synthetic workloads. The headline results compare the **hybrid policy** with Live FIFO on the same batching workload. The hybrid combines rolling-horizon heuristic search and mixed-integer linear programming (MILP). The measured difference belongs to the full policy comparison. The experiment does not isolate the contribution of MILP.

## Elapsed-time budget

**36.64% lower mean ticket wait** for the hybrid in Batching opportunity, from **461.09 s** to **292.14 s**. The weighted heuristic recorded **284.87 s** in the same workload, while the hybrid recorded the lowest p95 at **428.86 s**.

![Elapsed-time budget mean ticket wait for four policies across five workloads](../assets/charts/elapsed-mean-wait.svg)

![Elapsed-time budget p95 ticket wait for four policies across five workloads](../assets/charts/elapsed-p95-wait.svg)

## Deterministic budget

**38.22% lower mean ticket wait** for the hybrid in Batching opportunity, from **461.09 s** to **284.87 s**. The weighted heuristic tied the hybrid on both mean and p95 in that workload.

![Deterministic budget mean ticket wait for four policies across five workloads](../assets/charts/deterministic-mean-wait.svg)

![Deterministic budget p95 ticket wait for four policies across five workloads](../assets/charts/deterministic-p95-wait.svg)

## Weighted heuristic versus hybrid

The comparison below uses completion waits from the checked-in exports. Lower wait is better.

| Budget | Workload | Mean wait | p95 wait |
| --- | --- | --- | --- |
| Elapsed-time | Busy service | Heuristic leads | Hybrid leads |
| Elapsed-time | Batching opportunity | Heuristic leads | Hybrid leads |
| Elapsed-time | Equipment bottleneck | Heuristic leads | Tie |
| Deterministic | Busy service | Hybrid leads | Hybrid leads |
| Deterministic | Equipment bottleneck | Hybrid leads | Tie |
| Both | Light service and Staging bottleneck | Tie | Tie |
| Deterministic | Batching opportunity | Tie | Tie |

Greedy batching also matters. In Busy service it had the lowest deterministic mean and p95, and the lowest elapsed-time p95 across all four policies.

## Method and provenance

- **Outcome.** Ticket wait is simulated time from arrival until the ticket reaches READY. Pickup happens after the measurement endpoint. Each row gives the arithmetic mean and linearly interpolated 95th percentile of completed ticket waits. All 40 exported runs drained, so ticket and drink counts represent completed work and the full workload in these runs.
- **Paired runs.** For each workload the policies see the same synthetic arrival trace and shared duration inputs. Differences in actions can change resource contention and the resulting event order. Preparation, equipment processing, and pickup times use synthetic, uncalibrated assumptions with modeled variation.
- **Compute budgets.** The deterministic mode limits planning effort through work and solver operation counts. The elapsed-time mode adds cooperative wall-clock limits to model a time-sensitive planning setting. The policies can receive different budget allocations. Host conditions can affect elapsed-time results, and a cooperative deadline can overrun.
- **Canonical source.** The aggregate was derived from the two benchmark exports checked in at `v1.0.0-mvp`, which also supply the Optimization Lab through the disclosed, redacted JSONL files. An earlier simulation write-up reports different elapsed-budget outcomes for Busy service, Batching opportunity, and Equipment bottleneck. This showcase uses the release exports consistently for the tables, charts, and headline claims.
- **Export fields.** The CSV contains workload category, budget mode, policy, completed ticket and drink counts, mean and p95 in seconds, and FIFO-relative mean improvement in percent. Improvement is `(FIFO mean − policy mean) / FIFO mean × 100` within the same workload and mode. Positive values indicate shorter waits. Percentages use source precision before rounding. [Download the 40-row benchmark summary](../data/benchmark-summary.csv).
- **Scope.** These are recorded results from paired synthetic workloads. They characterize the tested configurations and durations. Field performance, production latency, and beverage quality require separate validation.
