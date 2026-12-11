# BarBuddy backend

The complete application runs one local FastAPI process. It stores sessions, command receipts and history in memory. The local demo has no authentication. The source distribution preserves the transport, schema and lifecycle code. Launching the application requires its proprietary scheduling implementations. [FastAPI application](../src/barbuddy/api/main.py) · [Command service](../src/barbuddy/execution/service.py)

## Endpoints

All routes below start with `/api/v1`. All POST routes require `X-BarBuddy-Session` from `GET /state` and an `Idempotency-Key` unique to the intended action within that session. Successful commands return a full current snapshot. Intake returns HTTP 201. Retrying a successful command with its original key and payload returns the current snapshot without repeating its effect. Reusing an accepted key with different data returns HTTP 409. Retry failed requests with an appropriate correction. Clients that lose a response should retain the original key and payload.

| Method | Path | Operation |
| --- | --- | --- |
| GET | `/health`, `/state`, `/catalog` | Liveness, operational snapshot, and recipe definitions |
| GET | `/tickets`, `/tickets/{ticket_id}` | Ticket preparation, collection, responsibility, and staging |
| POST | `/tickets` | Admit an order with a stable ticket ID |
| GET | `/bartenders`, `/bartenders/{bartender_id}/instruction` | Shift and current committed work |
| POST | `/bartenders/{bartender_id}/clock-in`, `/bartenders/{bartender_id}/clock-out` | Enter or leave the shift |
| POST | `/bartenders/{bartender_id}/instructions/{instruction_id}/done` | Confirm the identified instruction |
| POST | `/bartenders/{bartender_id}/instructions/{instruction_id}/skip` | Resolve the identified instruction without completing the work |
| GET | `/pickup` | Ready, uncollected tickets with all pickup zones |
| POST | `/tickets/{ticket_id}/collect` | Confirm whole-ticket pickup and release its zones |
| GET | `/zones`, `/equipment` | Reservations, equipment jobs, and physical capacity |
| POST | `/zones/{zone_id}/reserve/{ticket_id}` | Reserve a free zone for a ticket, including reuse after pickup |
| POST | `/tickets/{ticket_id}/server-transfers` | Request responsibility transfer from `server_id` to `receiving_server_id` |
| POST | `/tickets/{ticket_id}/server-transfers/{transfer_id}/accept` | Accept the pending transfer as the specified `server_id` |
| POST | `/equipment/skipped-starts/{instruction_id}/reconcile` | Confirm physical clearance of an uncertain skipped start |
| GET | `/metrics`, `/config`, `/optimizer/diagnostics` | Realized outcomes, effective settings, and predicted planning results |
| POST | `/demo/reset` | Clear a demo session after work and physical reservations are cleared |
| WS | `/ws` | Receive full snapshots on connection and subsequent changes |

Instruction acknowledgments use the bartender and displayed instruction IDs in the URL. Repeating the same resolution is harmless, including after a newer instruction is issued. Acknowledging someone else's instruction, an unknown instruction, or a different terminal outcome yields HTTP 409. Tickets with the same normalized order and original server can be resent under the same ID. Error responses use `error.code` and `error.message`. Validation errors include field issues. Other notable statuses are 404 for unknown resources, 409 for transition or session conflicts, and 422 for invalid input or orders that cannot fit the configured bar.

Responsibility stays with the original server until the intended recipient accepts the matching transfer. Physical staging is released by confirmed pickup. Explicit reservation and dispatch both honor current ownership, drink positions, and immutable displayed destinations. Reset fails while any work is displayed or any equipment or staging is reserved. Reset discards pending unstaged demo tickets, clears demo history, and rotates the session ID.

## Synchronization and timing

WebSocket messages share the `GET /state` schema. Each carries `session_id`, `revision`, and UTC `published_at`. Revisions increase across publications within the process, including reset. Subscribe at `ws://127.0.0.1:8000/api/v1/ws`. Each connection starts with the current snapshot. A delayed client can skip intermediate revisions and receives the latest full state. On an established connection, apply only increasing revisions, including a reset snapshot with a new session ID. On reconnect, discard in-flight messages from the old connection and initialize from the new connection's first snapshot. Refresh the session header after a reset or restart.

The service records commands and publishes their transitions before waiting for dispatch. Planning uses immutable snapshots on a worker thread. Concurrent commands can supersede a planning pass, and every published instruction goes through the controller's atomic commitment. Failure or rejection can trigger a FIFO retry. The cooperative elapsed planning budget applies to each planning call. A dispatch pass can issue multiple instructions and can exceed one call's budget.

The equipment timer records an estimated milestone and wakes dispatch. The equipment status reports physical occupancy separately. Successful retrieval releases capacity. An uncertain skipped start requires explicit clearance. Operational metrics count confirmed final work and collections, and compute ready waits from ticket arrival to the last successful final instruction. Optimizer diagnostics report forecast costs and solver details separately. Pickup and duration forecasts remain estimates. The deterministic simulation budget remains available offline.

The snapshot includes the configured physical `zone_order`, bartender display
names, server names and recipe display names. Ticket intake accepts optional
`display_number` and `pos_reference` alongside the stable internal `id`. A
legacy order without a display number uses its existing ID as the label.
Ticket views report final drink READY counts and any recorded READY and
confirmed pickup timestamps.

## Session measurements

- Arrival-to-READY statistics include tickets with a confirmed final instruction
  timestamp for every drink. READY-to-pickup statistics include tickets with
  confirmed timestamps at both endpoints. Each reports its sample count.
- Throughput uses completed tickets or drinks over the elapsed session,
  including idle time. READY and collected counts describe distinct milestones.
- Utilization integrates committed time over clocked-in bartender time,
  occupied-slot time over configured equipment-slot time, and reserved-zone
  time over configured physical-zone time. All denominators are resource-seconds.
- The backlog series retains up to 512 changes in outstanding ticket or drink
  counts. Utilization totals cover the full session. Demo reset clears telemetry.
- Optimizer diagnostics expose `latest` and `last_issued` as well as
  `planning_history` and `session_planning`. History retains up to 512 recent
  decisions in pass sequence order. A pass ID combines the session ID and a
  sequence number. Distinct calls may use the same source revision. The service
  records decisions after the commitment attempt, including terminal rejections
  and failed planning calls. Superseded proposals have their own dispatch count
  and appear in history. They remain outside the original completed-pass and
  forecast aggregates. A reset clears history, totals, and pass numbering.
- Completed-pass counts and latency statistics cover successful planning calls
  that issued work or ended idle. Latency includes any FIFO retry. A successful
  policy call followed by a rejected proposal and a committed FIFO retry counts
  as completed. If planning itself raises an error, a successful FIFO retry
  contributes only to dispatch and failure/fallback counts. Selected-source,
  heuristic improvement, and MILP improvement counts use completed passes.
  Committed-source counts cover every instruction that was actually issued.
  Both live FIFO and the evaluated FIFO continuation roll up to FIFO in the
  totals. Fallback counts include attempts. Rejection counts track individual
  commitment attempts and passes ending in rejection separately.
- A pass is comparable when both independent full-continuation evaluations
  score the same nonempty ticket set with finite, nonnegative wait costs. Both
  evaluations use the same snapshot and forecasts. The signed wait cost
  difference is FIFO minus selected in ticket-seconds plus any configured
  lateness cost. The percentage is 100 times that difference divided by the FIFO
  cost, when the FIFO cost is positive and the result is finite.
- The improved-pass rate uses all comparable completed passes as its denominator,
  including valid pairs with a zero baseline. The numerator counts positive
  differences outside the optimizer's floating-point tie tolerance (relative
  1e-12, absolute 1e-9). The peak is the maximum signed percentage and the mean
  gives equal weight to each completed pass with a defined percentage. Both
  use `percentage_passes` and cover the full session regardless of history
  retention. A continuation can improve the weighted objective while predicting
  a higher wait cost. Preparation effort is estimated human seconds within
  each snapshot. Successive snapshots can score overlapping workloads, so
  the API provides no session sum of estimated wait cost or preparation savings.
- Each decision's `dispatch` records the checked authoritative revision, paired
  forecast values, selected action and predicted start offset in seconds, atomic
  commitment result, and any ordered FIFO fallbacks. When no selected action is
  eligible, the eligibility detail describes the first evaluated action skipped.
  It records the check that actually stopped that action. A future start leaves
  the underlying constraint unspecified. A commitment's rejection reason is the
  controller's exception text.
- `session_planning.dispatch` counts all observed heuristic and MILP selections,
  including those in superseded passes. Its fallback percentage is 100 times
  optimized selections with at least one FIFO invocation divided by all optimized
  selections. Each invocation has its own trigger and outcome, so one pass can
  contribute two invocations if a policy FIFO proposal is rejected and retried.
  A fallback stopped by a revision change before its commitment is counted as
  superseded. The other outcomes are committed or unsuccessful. The reason and
  outcome totals span all fallback invocations. Controller rejections count
  each rejected atomic attempt by its exact text.
- Dispatch source totals preserve `initial`, `live_fifo`, `heuristic` and `milp`
  as recorded at commitment. Equivalence totals cover successful FIFO fallback
  instructions following an optimized selection. Known equivalence uses the
  eligible proposals' assignment, ordered drink work, finalization,
  prerequisites, equipment job, grouping and staging commitments. Without an
  eligible optimized proposal the comparison is unknown. The dashboard's
  equivalence ratio divides equivalent instructions by known comparisons.

## Example ticket lifecycle in the full application

In Swagger UI, read `GET /api/v1/state` and copy the session ID into each POST's `X-BarBuddy-Session` field. Start a shift with `POST /api/v1/bartenders/a/clock-in`, then send `POST /api/v1/tickets` with a fresh idempotency key and this body.

```json
{"id":"demo-1","display_number":"104","server_id":"alice","drinks":[{"definition_id":"margarita","quantity":1,"modifiers":["no salt"]}]}
```

Read `GET /api/v1/bartenders/a/instruction`, perform the work, and submit DONE for that instruction. Read `GET /api/v1/pickup` to see its zone. After collection, submit `POST /api/v1/tickets/demo-1/collect`. The demo waits for explicit acknowledgments during ordinary operation.

From the repository root of the complete private application, with a fresh local server running, run `python examples/api_demo.py --cycles 15` for a scripted lifecycle and latency sample. The script explicitly submits DONE and collection commands for its demo tickets. It times loopback POST requests through response parsing, including planning and JSON serialization. Physical preparation time, WebSocket display latency, and production load are outside this measurement.
