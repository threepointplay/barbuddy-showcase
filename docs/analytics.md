# Operational analytics

Live operations shows current work and resources. Service performance summarizes confirmed events for the current local session. Planning telemetry reports predicted wait-cost changes and planner runtime. The Optimization Lab is based on offline simulation exports.

## Confirmed operational measurements

| KPI | Implemented definition |
| --- | --- |
| Outstanding tickets | Tickets admitted and still short of READY. Live operations counts uncollected, non-READY tickets in the snapshot. Service performance reports tickets received minus READY tickets. |
| Outstanding drinks | Drinks still short of READY in outstanding tickets. Live operations sums each outstanding ticket's drink count minus its completed drink count. |
| Ready tickets awaiting pickup | READY tickets still awaiting confirmed collection. Live operations counts the snapshot's ready-for-pickup ticket IDs. |
| Oldest outstanding ticket age | Elapsed seconds since the earliest arrival among outstanding tickets. The live view uses the later of browser time and snapshot publication time, then freezes at snapshot publication time while stale. |
| Completed tickets | Session count of tickets that reached READY, including collected tickets. |
| Completed drinks | Session count of drinks that reached READY, including drinks on collected tickets. |
| Tickets per hour | Completed tickets divided by the full elapsed session in hours as of report time, including idle time. |
| Drinks per hour | Completed drinks divided by the full elapsed session in hours as of report time, including idle time. |
| Ticket completion time | Confirmed READY timestamp minus arrival, in seconds, for tickets with a READY timestamp. The report shows sample coverage, mean, interpolated p95, and maximum. |
| Pickup waiting time | Confirmed collection timestamp minus confirmed READY, in seconds, for tickets with both timestamps. The report shows sample coverage, mean, interpolated p95, and maximum. |
| Bartender utilization | Time with an active instruction summed across bartenders, divided by clocked-in bartender time. |
| Equipment utilization | Occupied equipment-slot time divided by configured equipment-slot time. |
| Staging utilization | Time that physical staging zones are unavailable divided by configured zone time. The unit is zone-seconds. |

Rates and utilization display an unavailable value when their denominator is zero. Utilization is integrated between authoritative publications and through the report's measurement time. The backlog chart samples changes in outstanding counts as they occur.

## Planning estimates and runtime

| KPI | Implemented definition |
| --- | --- |
| Predicted wait cost improvement | `100 × (FIFO predicted wait cost − selected predicted wait cost) / FIFO predicted wait cost` for a comparable pass with a positive FIFO cost. Both continuations cover the same remaining tickets. The session shows peak and arithmetic mean over passes with a defined percentage. |
| Improved planning pass rate | Completed comparable passes with a materially lower predicted wait cost divided by all completed comparable passes. A pass can count as comparable even when its FIFO cost is zero and a percentage improvement is unavailable. |
| Planning latency | Measured server elapsed time for a completed planning pass, from pass start through its recorded outcome. The session shows minimum, mean, and maximum in milliseconds. The aggregate excludes superseded, rejected, and failed planning passes. |

Predicted wait cost is an estimate over the remaining workload, which can overlap from pass to pass. Confirmed arrival-to-READY timing measures actual events in the local session. Planning latency measures backend pass time. It does not measure end-to-end client response time.

## Refresh behavior

- Workstation instructions, pickup readiness, and Live operations state are driven by revisioned WebSocket snapshots. The manager's visible age clock ticks every second locally when current. That timer does not request a new snapshot.
- Live operations fetches session metrics on synchronization and on snapshot revision changes. Service performance does the same and schedules a refresh 10 seconds after each report request settles while the revision remains current.
- The optimizer reporting panels in both manager views follow the same revision-scoped pattern, with a five-second refresh after each request settles. Report requests are canceled when their scope changes and resume on synchronization.
- The Optimization Lab filters precomputed data in the frontend. Live state and polling do not change its benchmark results.
