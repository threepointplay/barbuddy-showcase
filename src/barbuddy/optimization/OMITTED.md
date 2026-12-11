# Operational planning

The full planner builds prospective work from an immutable bar snapshot, uses FIFO as a reference continuation, and evaluates alternatives from heuristic search and a restricted MILP. The application service owns dispatch fallback and authoritative commitment.

| Layer | Public source | Proprietary boundary |
| --- | --- | --- |
| Candidate work | [Candidate plan](candidates.py), [FIFO contracts](fifo.py) | Remaining-work and instruction generation, shared preparation and batching candidates, FIFO worker and staging choices |
| Hybrid coordination | [Hybrid contracts and diagnostics](hybrid.py), [planning budget](planning_budget.py) | Search allocation, restricted-scope selection, merging a candidate with its tail, and incumbent policy |
| Native optimization | [HiGHS adapter](milp_solver.py), [column validation](milp_solution.py) | MILP variables, resource rows and objective, operational decoding, and domain-specific secondary optimization |
| Independent evaluation | [Evaluator boundary](../evaluation/OMITTED.md) | Operational feasibility and scoring |

The adapter accepts an ordinary PuLP model. With the optional MILP dependencies, the adapter and column validator run without the BarBuddy formulation. The application-level recovery path remains visible in the [command service](../execution/service.py). [Implementation guide](../../../docs/implementation.md) · [Paired synthetic benchmarks](../../../docs/benchmarks.md)
