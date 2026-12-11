# BarBuddy frontend

BarBuddy's local demo provides station selection, bartender workstations, a shared
pickup counter, manager live operations and performance, and the Optimization Lab.

## Build and inspect the interface

Use Node.js 22.22.2+, 24.15+, or 26+, with npm 10 or newer. From this directory:

```powershell
npm ci
npm run dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173) to navigate the interface and use the
Optimization Lab with archived synthetic benchmark data. Live station work and report reads
require the complete BarBuddy backend. The original client remains configured for a loopback
API with Vite’s same-origin proxy. [Backend contracts](../docs/backend.md)

## Directory structure

| Directory                      | Responsibility                                                                                         |
| ------------------------------ | ------------------------------------------------------------------------------------------------------ |
| `src/api`                      | Generated OpenAPI contracts, runtime validation, Fetch client, command identities, WebSocket transport |
| `src/operations`               | Pure state reducer, store and React provider, selectors, command and report hooks                      |
| `src/components`, `src/styles` | Shared feedback, accessible primitives, and responsive design tokens                                   |
| `src/layouts`, `src/pages`     | Entry, bartender, pickup, manager, performance, and lab views                                          |
| `src/data`                     | Checked-in synthetic benchmark exports                                                                 |
| `src/tests`                    | Client and component tests, Playwright multi-client workflow, and opt-in FastAPI smoke test            |

## Operational synchronization

One provider above routing owns the store and live connection. The pure reducer
accepts backend snapshots and publishes store updates to React via
`useSyncExternalStore`. Selectors read physical ownership, equipment occupancy,
pickup readiness, and the single committed instruction from accepted snapshots.

Each connection starts in a synchronizing state. A complete, validated snapshot
establishes the live session. Same-session revisions increase, can skip values,
and preserve the existing snapshot on duplicates. The backend increments its
process-wide revision across a reset on the same socket. A fresh connection can
establish a new session at a lower revision after a backend restart. Socket
generations and retired session IDs prevent late data from restoring previous
sessions. A session change clears pending commands and remounts route content
that can hold session-specific selections.

REST refreshes and successful command snapshots can advance the current session
only when the request's session and connection generation still match. A REST
response reporting a different current session triggers WebSocket
resynchronization. Reports are selected using their session and revision
without updating the operational snapshot.

The client preserves the last accepted snapshot with a stale notice on
disconnect. Native close/error events and browser network events signal loss of
the connection. A five-second initial snapshot deadline covers stalled
connections. Reconnect attempts back off from 500 ms up to 10 seconds and reset
after a valid snapshot. A quiet connection can remain healthy indefinitely
between publications. Cleanup closes the active socket, cancels retry timers,
and aborts outstanding operational requests.

## Command identity and retry

Pass the session ID from the view that initiated the action to `useCommands().execute`.
For DONE and SKIP, also pass the displayed instruction ID. The store checks that
the instruction is still committed and blocks conflicting commands sharing a
bartender, instruction, ticket, or zone. Reset conflicts with all pending commands.
Every POST carries `X-BarBuddy-Session` and `Idempotency-Key` and keeps the
original serialized payload and target for the lifetime of that identity.

A structured backend rejection preserves its code, message, and validation
issues. A lost or invalid command response can leave the outcome uncertain.
The store reconnects for a fresh snapshot, and the operator can retry the saved
identity only once the original session is live again. The backend can return
the existing receipt or evaluate the original action against its current state.
Pending commands are held in memory. Command feedback is independent of
authoritative outcomes displayed by the snapshot.

## Regenerate API contracts

With a complete local BarBuddy backend, run `npm run api:types` from this directory.
The generator reads `/openapi.json` and regenerates `src/api/schema.d.ts` via
`openapi-typescript` and `src/api/runtime-schema.json` for runtime checks.
This distribution retains the generated contract shapes and omits selected planning configuration metadata.
Successful output validators require the default and nullable fields serialized
by FastAPI. Request fields retain the optionality in OpenAPI. The generator
fails on unsupported validation keywords so contract changes can be reviewed.
The generator also accepts a local OpenAPI JSON file, for example `npm run api:types -- ./openapi.json`. Review generated contracts against the showcase source boundary before publishing them. The WebSocket
message type uses the same `SnapshotView` as the state endpoint.

## Checks

```powershell
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

The standalone browser navigation case runs from the public tree. The opt-in checks below require a full local BarBuddy backend.

Run `npm run test:smoke` against a fresh local demo backend with no tickets. The
test clocks bartender `a` in, posts and fulfills a demo order, confirms pickup,
and clocks the bartender out. It verifies real WebSocket publications and
idempotency. It leaves the collected ticket in the demo history. Set
`VITE_API_ORIGIN` for a different loopback port.

With a fresh, idle demo backend on port 8000, set `$env:BARBUDDY_BROWSER_LIVE = '1'`
before `npm run test:browser` to exercise three Chromium clients against FastAPI.
The workflow covers modifier display, multi-zone pickup, the full equipment
lifecycle, and demo reset. It saves screenshots under `test-results/`.

## Measurements and benchmark provenance

Performance shows confirmed events in the current in-memory session. The
optimizer impact cards compare two continuations for one planning snapshot and
report modeled wait and preparation differences. Reports document their
measurement windows and units. [Backend metrics](../docs/backend.md)

The lab loads archived simulator results after removing optimizer-specific configuration and native solver details from the JSONL files. The archive covers five scenarios and four policies, with arrival seed 24 and duration seed 71. Benchmark outcomes, simulation provenance, and the aggregate CSV are available for inspection. [Paired benchmarks](../docs/benchmarks.md)
