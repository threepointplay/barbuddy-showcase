# Schedule evaluation

The optimizer submits an immutable candidate and a proposed assignment to the schedule evaluator. This package sits between candidate generation and dispatch selection. Authoritative commitment remains in execution.

- [Evaluator contract and structural checks](evaluator.py) covers timestamps, candidate identities, action coverage and snapshot references.
- [Data contracts](models.py) covers proposed actions, projected resource use and evaluation results.

The full evaluator combines confirmed commitments with a speculative timeline, checks resource feasibility and derives an objective score. Its timing, feasibility, and scoring implementations and forecast-induced resource backlog calculations are withheld. [Planning boundary](../optimization/OMITTED.md) · [Application architecture](../../../docs/architecture.md)
