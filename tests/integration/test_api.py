# Inspection only: these application-level tests require the withheld live planner.
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import uuid4

import pytest
from anyio import CancelScope
from fastapi.testclient import TestClient

from barbuddy.api.main import app, create_app, local_demo
from barbuddy.catalog import DrinkCatalog, sample_catalog
from barbuddy.domain import BarState, Bartender, Equipment, Zone
from barbuddy.execution.controller import ExecutionController
from barbuddy.execution.planning_telemetry import PlanningTelemetry
from barbuddy.execution.service import ApplicationService
from barbuddy.execution.telemetry import SessionTelemetry
from barbuddy.optimization.hybrid import HybridOptimizer
from barbuddy.simulation.policies import Dispatch, HybridPolicy, LiveFifo

API = "/api/v1"


class BarClient:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.session = self.get("/state")["session_id"]

    def get(self, path: str):
        response = self.client.get(API + path)
        response.raise_for_status()
        return response.json()

    def post(self, path: str, body=None, *, key=None, code=200):
        response = self.client.post(
            API + path,
            json=body,
            headers={"X-BarBuddy-Session": self.session, "Idempotency-Key": key or uuid4().hex},
        )
        assert response.status_code == code, response.text
        return response.json()

    def order(self, ticket: str, recipe="margarita", *, quantity=1, **request):
        return self.post(
            "/tickets",
            {
                "id": ticket,
                "server_id": "alice",
                "drinks": [{"definition_id": recipe, "quantity": quantity}],
            },
            **({"code": 201} | request),
        )

    def instruction(self, bartender="a"):
        return self.get(f"/bartenders/{bartender}/instruction")["instruction"]

    def ack(self, instruction, action="done", bartender="a", **request):
        return self.post(
            f"/bartenders/{bartender}/instructions/{instruction['id']}/{action}", **request
        )


@pytest.fixture
def bar():
    with TestClient(app) as client:
        yield BarClient(client)


def test_ticket_lifecycle_and_realized_metrics(bar):
    assert bar.get("/health") == {"status": "ok"}
    assert "margarita" in {d["id"] for d in bar.get("/catalog")}
    assert bar.client.get("/docs").status_code == 200
    assert "/api/v1/tickets" in bar.client.get("/openapi.json").json()["paths"]

    bar.post("/bartenders/a/clock-in")
    intake = bar.order("t1")
    active = bar.instruction()
    assert active["state"] == "STARTED"
    assert active["displayed_at"] >= intake["tickets"][0]["arrived_at"]
    assert active["staging_destinations"] == [["t1:1", "Z1"]]
    assert bar.get("/zones")[0]["state"] == "ASSIGNED"
    assert bar.get("/optimizer/diagnostics")["latest"]["predicted_score"] is not None
    assert bar.post("/tickets/t1/collect", code=409)["error"]["code"] == "transition_conflict"
    assert bar.post("/bartenders/a/clock-out", code=409)["error"]["code"] == "transition_conflict"
    done = bar.ack(active)
    assert done["instructions"][0]["state"] == "DONE"
    assert done["instructions"][0]["resolved_at"] >= active["displayed_at"]
    assert bar.get("/pickup")[0]["zone_ids"] == ["Z1"]
    assert bar.get("/zones")[0]["state"] == "READY"
    collected = bar.post("/tickets/t1/collect", key="pickup")
    assert bar.post("/tickets/t1/collect", key="pickup") == collected
    assert bar.post("/tickets/t1/collect") == collected
    assert bar.get("/pickup") == []
    assert bar.get("/tickets/t1")["collected"]
    assert bar.get("/zones")[0]["state"] == "AVAILABLE"
    metrics = bar.get("/metrics")
    assert metrics["tickets_collected"] == metrics["tickets_ready"] == metrics["drinks_ready"] == 1
    assert metrics["total_ready_wait_seconds"] > 0
    assert bar.post("/bartenders/a/clock-out")["bartenders"][0]["clocked_in"] is False


def test_structured_errors_and_duplicate_intake(bar):
    assert bar.client.post(API + "/demo/reset").json()["error"]["code"] == "invalid_request"
    assert bar.get("/tickets") == []
    bar.order("t1", "not-in-catalog", code=422, key="intake")
    bar.order("t1", quantity=13, code=422)
    first = bar.order("t1", key="intake")
    assert bar.order("t1", key="intake") == first
    assert bar.order("t1") == first
    assert bar.order("t1", quantity=2, key="intake", code=409)["error"]["code"] == (
        "idempotency_conflict"
    )
    assert bar.order("t1", quantity=2, code=409)["error"]["code"] == "ticket_conflict"
    assert bar.post("/bartenders/unknown/clock-in", code=404)["error"]["code"] == "not_found"


def test_skips_and_stale_pedal_presses(bar):
    bar.post("/bartenders/a/clock-in")
    bar.order("t1")
    skipped = bar.instruction()
    bar.ack(skipped, "skip", key="skip")
    retry = bar.instruction()
    assert retry["id"] != skipped["id"]
    assert retry["staging_destinations"] == skipped["staging_destinations"]
    assert bar.get("/pickup") == []
    assert bar.ack(skipped, "skip", key="skip")["instructions"][-1] == retry
    assert bar.ack(skipped, "skip")["instructions"][-1] == retry
    assert bar.ack(skipped, code=409)["error"]["code"] == "stale_instruction"
    assert bar.ack(retry, bartender="b", code=409)["error"]["code"] == "stale_instruction"
    assert bar.instruction() == retry
    bar.ack(retry)


def test_concurrent_commands_deduplicate_without_acknowledging_next_instruction(bar):
    bar.post("/bartenders/a/clock-in")
    with ThreadPoolExecutor(max_workers=4) as pool:
        intakes = list(pool.map(lambda _: bar.order("t1", key="intake"), range(4)))
    assert len({r["revision"] for r in intakes}) == 1
    active = bar.instruction()
    bar.order("t2")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: bar.ack(active, key="pedal"), range(4)))
    assert len({r["revision"] for r in results}) == 1
    next_instruction = bar.instruction()
    assert next_instruction["id"] != active["id"]
    bar.ack(active)
    assert bar.instruction() == next_instruction
    assert [t["id"] for t in bar.get("/pickup")] == ["t1"]


def test_commands_progress_during_optimization_and_supersede_stale_plan():
    entered, release = Event(), Event()

    class PausedPolicy(HybridPolicy):
        def choose(self, context) -> Dispatch | None:
            if not entered.is_set():
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("test failed to release optimizer")
            return super().choose(context)

    def factory():
        service = local_demo()
        service.policy = PausedPolicy()
        return service

    with TestClient(create_app(factory)) as client, ThreadPoolExecutor(max_workers=2) as pool:
        bar = BarClient(client)
        bar.post("/bartenders/a/clock-in")
        intake = pool.submit(bar.order, "t1")
        try:
            assert entered.wait(3)
            clock_out = pool.submit(bar.post, "/bartenders/a/clock-out")
            with client.websocket_connect(API + "/ws") as socket:
                for _ in range(2):
                    frame = socket.receive_json()
                    if not frame["bartenders"][0]["clocked_in"]:
                        break
                assert not frame["bartenders"][0]["clocked_in"]
                assert not frame["instructions"]
                assert frame["tickets"][0]["id"] == "t1"
        finally:
            release.set()
        assert not clock_out.result(timeout=3)["instructions"]
        assert not intake.result(timeout=3)["instructions"]
        diagnostics = bar.get("/optimizer/diagnostics")
        assert diagnostics["counters"]["superseded"] == 1
        assert diagnostics["latest"]["outcome"] == "superseded"
        (decision,) = diagnostics["planning_history"]
        dispatch = decision["dispatch"]
        assert dispatch["reason"] == "superseded"
        assert dispatch["checked_revision"] > decision["planned_from_revision"]
        assert dispatch["selected_commitment"] is None
        assert dispatch["fifo_fallbacks"] == []
        assert diagnostics["session_planning"]["completed_passes"] == 0
        assert diagnostics["session_planning"]["dispatch"]["superseded_passes"] == 1


def short_equipment_demo():
    catalog = DrinkCatalog(
        tuple(
            replace(d, preparation=replace(d.preparation, estimated_unattended_seconds=0.15))
            if d.id == "pina-colada"
            else d
            for d in sample_catalog().definitions
        )
    )
    initial = BarState(
        bartenders=(Bartender("a", True), Bartender("b", True)),
        equipment=(Equipment("blender", "blender"),),
        zones=Zone.configure(2, 2),
    )
    return ApplicationService(initial, catalog, demo_reset=True)


def test_equipment_timer_wakes_dispatch_and_keeps_resources_occupied():
    with TestClient(create_app(short_equipment_demo)) as client:
        bar = BarClient(client)
        bar.order("f1", "pina-colada")
        start = bar.instruction()
        assert start["kind"] == "START_EQUIPMENT"
        bar.order("f2", "pina-colada")
        assert bar.instruction("b") is None
        with client.websocket_connect(API + "/ws") as socket:
            initial = socket.receive_json()
            after_start = bar.ack(start)
            assert after_start["equipment"]["free_slots_by_equipment_id"] == {"blender": 0}
            revisions = [initial["revision"]]
            for _ in range(3):
                frame = socket.receive_json()
                revisions.append(frame["revision"])
                active = [i for i in frame["instructions"] if i["state"] == "STARTED"]
                if active:
                    break
            assert revisions == sorted(set(revisions))
            assert frame["equipment"]["jobs"][0]["state"] == "DONE"
            assert frame["equipment"]["free_slots_by_equipment_id"] == {"blender": 0}
            assert frame["ready_for_pickup_ticket_ids"] == []
            (retrieval,) = active
            assert retrieval["kind"] == "RETRIEVE_AND_STAGE"
        # A skipped retrieval keeps capacity and reserves the same drink/destination.
        worker = retrieval["bartender_id"]
        bar.ack(retrieval, "skip", bartender=worker)
        assert bar.get("/equipment")["occupied_job_ids"] == ["job/f1:1"]
        (retry,) = [i for i in bar.get("/state")["instructions"] if i["state"] == "STARTED"]
        assert retry["id"] != retrieval["id"]
        assert retry["staging_destinations"] == retrieval["staging_destinations"]
        bar.ack(retry, bartender=retry["bartender_id"])
        assert bar.get("/pickup")[0]["id"] == "f1"
        assert bar.get("/equipment")["occupied_job_ids"] == ["job/f2:1"]


def test_explicit_reconciliation_releases_uncertain_start():
    with TestClient(create_app(short_equipment_demo)) as client:
        bar = BarClient(client)
        bar.order("f1", "pina-colada")
        start = bar.instruction()
        bar.ack(start, "skip")
        assert bar.get("/equipment")["uncertain_job_ids"] == ["job/f1:1"]
        assert bar.instruction() is None
        assert bar.post("/demo/reset", code=409)["error"]["code"] == "bar_in_use"
        cleared = bar.post(f"/equipment/skipped-starts/{start['id']}/reconcile", key="clear")
        assert cleared["reconciled_equipment_starts"][0][0] == start["id"]
        assert cleared["equipment"]["uncertain_job_ids"] == []
        assert bar.instruction()["id"] != start["id"]
        assert (
            bar.post(f"/equipment/skipped-starts/{start['id']}/reconcile", key="clear") == cleared
        )


def test_reassignment_after_pickup_and_server_acceptance(bar):
    bar.order("t1", quantity=4)
    bar.order("t2")
    bar.post("/zones/Z1/reserve/t1")
    bar.post("/zones/Z2/reserve/t1")
    assert bar.post("/zones/Z1/reserve/t2", code=409)["error"]["code"] == "transition_conflict"

    bar.post("/tickets/t1/server-transfers", {"server_id": "alice", "receiving_server_id": "bob"})
    ticket = bar.get("/tickets/t1")
    transfer = ticket["pending_server_transfer"]
    assert ticket["server_id"] == "alice"
    assert ticket["zone_ids"] == ["Z1", "Z2"]
    accept = f"/tickets/t1/server-transfers/{transfer['id']}/accept"
    bar.post(accept, {"server_id": "carol"}, code=409)
    bar.post(accept, {"server_id": "bob"}, key="accepted")
    bar.post(accept, {"server_id": "bob"}, key="accepted")
    updated = bar.get("/tickets/t1")
    assert updated["server_id"] == "bob"
    assert updated["zone_ids"] == ticket["zone_ids"]
    assert bar.order("t1", quantity=4)["tickets"][0]["server_id"] == "bob"

    bar.post("/bartenders/a/clock-in")
    for _ in range(5):
        instruction = bar.instruction()
        if instruction is None:
            break
        bar.ack(instruction)
    assert bar.get("/tickets/t1")["state"] == "READY"
    bar.post("/tickets/t1/collect")
    assert all(z["ticket_id"] != "t1" for z in bar.get("/zones"))
    # A new ticket can explicitly reserve the released capacity.
    bar.post("/bartenders/a/clock-out")
    bar.order("t3")
    assert bar.post("/zones/Z1/reserve/t3")["zones"][0]["ticket_id"] == "t3"


@pytest.mark.parametrize("fail_fifo", [False, True])
def test_optimizer_failure_preserves_admission_and_done(monkeypatch, fail_fifo):
    def fail(*args):
        raise RuntimeError("injected failure")

    with TestClient(app) as client:
        bar = BarClient(client)
        bar.post("/bartenders/a/clock-in")
        bar.order("t1")
        active = bar.instruction()
        bar.order("t2")
        monkeypatch.setattr(HybridPolicy, "choose", fail)
        if fail_fifo:
            monkeypatch.setattr(LiveFifo, "choose", fail)
        after = bar.ack(active)
        assert after["instructions"][0]["state"] == "DONE"
        assert after["tickets"][0]["state"] == "READY"
        assert after["tickets"][1]["id"] == "t2"
        assert (bar.instruction() is None) is fail_fifo
        diagnostics = bar.get("/optimizer/diagnostics")
        diag = diagnostics["latest"]
        assert diag["fallback_used"] and "injected failure" in diag["error"]
        assert diag["planning_failed"]
        assert diag["committed_source"] == (None if fail_fifo else "live_fifo")
        dispatch = diag["dispatch"]
        (attempt,) = dispatch["fifo_fallbacks"]
        assert dispatch["planning_error"] == "RuntimeError: injected failure"
        assert dispatch["selected_commitment"] is None
        assert attempt["trigger"] == "planning_exception"
        assert attempt["planning_error"] == (
            "RuntimeError: injected failure" if fail_fifo else None
        )
        assert (attempt["committed"] is None) is fail_fifo
        summary = diagnostics["session_planning"]["dispatch"]
        assert summary["successful_fallbacks"] == int(not fail_fifo)
        assert summary["unsuccessful_fallbacks"] == int(fail_fifo)
        assert diagnostics["session_planning"]["completed_passes"] == 1
        assert diagnostics["session_planning"]["failed_planning_passes"] == 1
        assert diagnostics["session_planning"]["committed_instructions"]["fifo"] == (
            1 if fail_fifo else 2
        )


@pytest.mark.parametrize("equivalent", [False, True])
def test_rejected_selected_proposal_retries_fifo_without_partial_commit(
    monkeypatch, bar, equivalent
):
    original = HybridPolicy.choose
    issue = ExecutionController.issue
    selected_instruction = []

    def choose(self, context):
        proposal = original(self, context)
        if proposal is None:
            return None
        self.last_diagnostics.selected_source = self.last_diagnostics.dispatch_source = "heuristic"
        selected_instruction.append(proposal.instruction)
        if equivalent:
            return proposal
        return replace(proposal, bartender_id="unknown")

    def reject_first(self, instruction, bartender, **kwargs):
        if equivalent and instruction is selected_instruction[0]:
            raise ValueError("Test rejection on unchanged snapshot")
        return issue(self, instruction, bartender, **kwargs)

    monkeypatch.setattr(HybridPolicy, "choose", choose)
    monkeypatch.setattr(ExecutionController, "issue", reject_first)
    bar.post("/bartenders/a/clock-in")
    snapshot = bar.order("t1")
    assert len(snapshot["instructions"]) == 1
    assert snapshot["instructions"][0]["bartender_id"] == "a"
    assert [zone["ticket_id"] for zone in snapshot["zones"]] == ["t1", None, None, None]
    diagnostics = bar.get("/optimizer/diagnostics")
    assert diagnostics["counters"]["commitment_rejections"] == 1
    assert diagnostics["latest"]["fallback_used"]
    decision = diagnostics["planning_history"][0]
    assert decision["selected_source"] == "heuristic"
    assert decision["committed_source"] == "live_fifo"
    assert decision["commitment_rejections"] == 1
    assert decision["comparison"]["wait_cost_improvement_percent"] == 0
    assert diagnostics["session_planning"]["committed_instructions"]["fifo"] == 1
    dispatch = decision["dispatch"]
    (fallback,) = dispatch["fifo_fallbacks"]
    rejection = (
        "Test rejection on unchanged snapshot" if equivalent else "Unknown bartender: unknown"
    )
    assert dispatch["selected_commitment"] == {
        "revision": decision["planned_from_revision"],
        "rejection_reason": rejection,
    }
    assert fallback["trigger"] == "commitment_rejected"
    assert fallback["committed"] == dispatch["issued_action"]
    assert fallback["equivalence"] == ("equivalent" if equivalent else "different")
    summary = diagnostics["session_planning"]["dispatch"]
    assert summary["optimized_commitment_attempts"] == 1
    assert summary["optimized_commitments"] == 0
    assert summary["optimized_fallback_percent"] == 100
    assert summary["controller_rejections"] == {rejection: 1}
    assert summary["fifo_equivalence"] == {fallback["equivalence"]: 1}


@pytest.mark.parametrize(
    ("status", "retry"),
    [("future_start", False), ("staging_reservation_rejected", False), ("future_start", True)],
)
def test_ineligible_selected_action_falls_back_before_commit(monkeypatch, bar, status, retry):
    optimize = HybridOptimizer.optimize

    def blocked(self, *args, **kwargs):
        result = optimize(self, *args, **kwargs)
        candidate = result.incumbent
        if status == "future_start":
            timings = tuple(
                replace(timing, start_seconds=10) for timing in candidate.evaluation.instructions
            )
            forecast = replace(
                candidate.evaluation,
                instructions=timings,
                score=candidate.evaluation.score * 0.9,
                time_cost=candidate.evaluation.time_cost * 1.05,
            )
            candidate = replace(candidate, evaluation=forecast)
        else:
            destinations = dict.fromkeys(candidate.proposed.zone_by_drink, "Z1")
            candidate = replace(
                candidate, proposed=replace(candidate.proposed, zone_by_drink=destinations)
            )
        result.diagnostics.selected_source = "heuristic"
        return replace(result, incumbent=candidate)

    bar.post("/bartenders/a/clock-in")
    if status == "staging_reservation_rejected":
        bar.order("occupied")
        bar.ack(bar.instruction())
        assert bar.get("/zones")[0]["ticket_id"] == "occupied"

    if retry:
        issue = ExecutionController.issue
        rejected = False

        def reject_first(self, *args, **kwargs):
            nonlocal rejected
            if not rejected:
                rejected = True
                raise ValueError("Test FIFO rejection")
            return issue(self, *args, **kwargs)

        monkeypatch.setattr(ExecutionController, "issue", reject_first)

    monkeypatch.setattr(HybridOptimizer, "optimize", blocked)
    bar.order("t1")
    diagnostics = bar.get("/optimizer/diagnostics")
    decision = diagnostics["planning_history"][-1]
    dispatch = decision["dispatch"]
    assert dispatch["reason"] == "selected_action_ineligible"
    assert dispatch["immediate_status"] == status
    assert dispatch["selected_commitment"] is None
    assert dispatch["predicted_start_seconds"] == (10 if status == "future_start" else 0)
    if status == "staging_reservation_rejected":
        assert dispatch["selected_action"]["staging_destinations"] == {"t1:1": "Z1"}
    attempts = dispatch["fifo_fallbacks"]
    assert len(attempts) == 1 + retry
    fallback = attempts[-1]
    assert fallback["equivalence"] == "unknown"
    assert fallback["committed"]["drink_ids"] == ["t1:1"]
    assert decision["committed_source"] == "live_fifo"
    summary = diagnostics["session_planning"]["dispatch"]
    assert summary["optimized_selections_without_immediate_work"] == 1
    assert summary["controller_rejections"] == ({"Test FIFO rejection": 1} if retry else {})
    if retry:
        assert attempts[0]["trigger"] == "selected_action_ineligible"
        assert attempts[0]["commitment"]["rejection_reason"] == "Test FIFO rejection"
        assert fallback["trigger"] == "commitment_rejected"
        assert summary["fallback_invocations_after_optimized_selection"] == 2
        assert summary["successful_fallbacks"] == summary["unsuccessful_fallbacks"] == 1
    if status == "future_start":
        assert dispatch["selected_objective"] < dispatch["fifo_objective"]
        assert decision["comparison"]["wait_cost_improvement_percent"] == pytest.approx(-5)


# A scenario exposing planner configuration or selection is withheld.


def test_no_feasible_continuation_reports_fifo_path_with_uncertain_equipment(bar):
    bar.post("/bartenders/a/clock-in")
    bar.order("equipment", "pina-colada")
    bar.ack(bar.instruction(), "skip")
    bar.order("independent", "bottled-beer")
    diagnostics = bar.get("/optimizer/diagnostics")
    decision = diagnostics["latest"]
    assert decision["selected_source"] is None
    assert decision["committed_source"] == "live_fifo"
    dispatch = decision["dispatch"]
    assert dispatch["reason"] == "no_feasible_continuation"
    assert dispatch["immediate_status"] is None
    assert "Equipment clearance required" in decision["planning"]["initial_error"]
    (fallback,) = dispatch["fifo_fallbacks"]
    assert fallback["committed"]["drink_ids"] == ["independent:1"]


def test_dispatch_loop_records_each_commit_and_totals_survive_history_eviction():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    demo = local_demo()
    initial = replace(demo.initial, bartenders=tuple(b.clock_in() for b in demo.initial.bartenders))
    service = ApplicationService(initial, demo.catalog, clock=lambda: now)
    service.telemetry.planning = PlanningTelemetry(history_limit=1)
    service.admit("a", "alice", (("old-fashioned", ()),))
    service.admit("b", "alice", (("draft-beer", ()),))
    service._publish()

    async def wait_for_dispatch() -> None:
        await asyncio.shield(service._dispatch_task)

    with TestClient(create_app(lambda: service)) as client:
        client.portal.call(wait_for_dispatch)
        bar = BarClient(client)
        assert bar.instruction("a") and bar.instruction("b")
        diagnostics = bar.get("/optimizer/diagnostics")
        (decision,) = diagnostics["planning_history"]
        assert decision["sequence"] == 2
        assert decision["planned_from_revision"] == 2
        summary = diagnostics["session_planning"]
        assert summary["completed_passes"] == 2
        assert sum(summary["dispatch"]["committed_instructions"].values()) == 2
        assert bar.get("/optimizer/diagnostics") == diagnostics


# A scenario exposing planner configuration or selection is withheld.


def test_distinct_idle_planning_calls_can_use_the_same_revision():
    class IdlePolicy(HybridPolicy):
        def choose(self, context):
            return None

    async def exercise():
        service = local_demo()
        service.policy = IdlePolicy()
        session = service.snapshot.session_id
        await service.execute(
            session, "clock-in", "clock-in", lambda: service.controller.clock_in("a")
        )

        def order():
            service.admit("t1", "alice", (("margarita", ()),))

        await service.execute(session, "order", "order", order)
        service.kick()
        await service.execute(session, "order", "order", order)
        await service.close()

        first, second = service.telemetry.planning.history
        assert first.planned_from_revision == second.planned_from_revision
        assert first.planning_pass_id != second.planning_pass_id
        summary = service.telemetry.planning.summary()
        assert summary.completed_passes == 2
        assert summary.comparable_passes == 0
        assert sum(summary.committed_instructions.values()) == 0

    asyncio.run(exercise())


def test_websocket_reconnect_and_demo_reset_session(bar):
    with bar.client.websocket_connect(API + "/ws") as socket:
        initial = socket.receive_json()
        order = bar.order("t1")
        assert socket.receive_json() == order
        reset = bar.post("/demo/reset", key="reset")
        update = socket.receive_json()
        assert update == reset
        assert initial["revision"] < order["revision"] < update["revision"]
        assert update["session_id"] != initial["session_id"]
        assert update["tickets"] == []
        assert bar.post("/demo/reset", key="reset") == reset
        assert bar.order("t1", code=409)["error"]["code"] == "stale_session"
    with bar.client.websocket_connect(API + "/ws") as socket:
        assert socket.receive_json() == reset == bar.get("/state")
    bar.session = update["session_id"]
    bar.order("t1")


def test_websocket_coalesces_updates_during_initial_send():
    started, release = Event(), Event()

    async def delayed_send(scope, receive, send):
        async def intercept(message):
            if message["type"] == "websocket.send" and not started.is_set():
                started.set()
                assert await asyncio.to_thread(release.wait, 5)
            await send(message)

        await app(scope, receive, intercept)

    with TestClient(delayed_send) as client:
        bar = BarClient(client)
        with client.websocket_connect(API + "/ws") as socket:
            try:
                assert started.wait(3)
                first = bar.order("t1")
                latest = bar.order("t2")
            finally:
                release.set()
            initial = json.loads(socket.receive_text())
            assert initial["revision"] < first["revision"] < latest["revision"]
            assert socket.receive_json() == latest


def test_cancelled_websocket_awaits_both_workers():
    """Force ASGI cancellation while send is blocked and its cleanup needs an await."""
    from starlette.websockets import WebSocket

    from barbuddy.api.main import synchronize

    async def exercise():
        sent, cleaned = asyncio.Event(), asyncio.Event()
        service = local_demo()
        asgi_app = create_app()
        asgi_app.state.service = service
        messages = asyncio.Queue()
        messages.put_nowait({"type": "websocket.connect"})

        async def send(message):
            if message["type"] == "websocket.send":
                sent.set()
                try:
                    await asyncio.Future()
                finally:
                    await asyncio.sleep(0)
                    cleaned.set()

        websocket = WebSocket({"type": "websocket", "app": asgi_app}, messages.get, send)
        with CancelScope() as scope:
            loop = asyncio.get_running_loop()

            async def cancel_during_send():
                await sent.wait()
                scope.cancel()

            cancellation = loop.create_task(cancel_during_send())
            await synchronize(websocket)
        await cancellation
        assert cleaned.is_set()
        assert asyncio.all_tasks() == {asyncio.current_task()}

    asyncio.run(exercise())


def test_session_measurements_use_command_time_and_reset():
    origin = datetime(2026, 1, 1, tzinfo=UTC)
    now = origin
    initial = local_demo().initial
    with TestClient(
        create_app(
            lambda: ApplicationService(
                initial,
                sample_catalog(),
                demo_reset=True,
                clock=lambda: now,
                servers=(("alice", "Alice"),),
            )
        )
    ) as client:
        bar = BarClient(client)
        now = origin + timedelta(seconds=1)
        bar.post("/bartenders/a/clock-in")
        now = origin + timedelta(seconds=2)
        order = {
            "id": "internal-5",
            "display_number": "104-A",
            "pos_reference": "pos/456",
            "server_id": "alice",
            "drinks": [{"definition_id": "margarita", "modifiers": ["no salt"]}],
        }
        state = bar.post("/tickets", order, code=201)
        ticket = state["tickets"][0]
        assert ticket["id"] == "internal-5" and ticket["display_number"] == "104-A"
        assert ticket["server_name"] == "Alice" and ticket["pos_reference"] == "pos/456"
        assert ticket["completed_drinks"] == 0 and ticket["ready_at"] is None
        assert state["zone_order"] == ["Z1", "Z2", "Z3", "Z4"]
        assert state["bartenders"][0]["display_name"] == "Alex"
        assert state["recipe_names"]["margarita"] == "Margarita"
        bar.post("/tickets", order | {"display_number": "other"}, code=409)

        report = bar.get("/optimizer/diagnostics")["last_issued"]
        assert report["planned_from_revision"] < state["revision"]
        comparison = report["comparison"]
        assert comparison["ticket_count"] == 1
        assert comparison["fifo_wait_cost"] == comparison["selected_wait_cost"]
        assert comparison["fifo_prep_seconds"] == comparison["selected_prep_seconds"] > 0

        now = origin + timedelta(seconds=7)
        ready = bar.ack(bar.instruction())["tickets"][0]
        assert ready["ready_at"] == "2026-01-01T00:00:07Z"
        assert ready["completed_drinks"] == 1 and ready["collected_at"] is None
        assert bar.get("/metrics")["ready_to_pickup_seconds"] is None
        now = origin + timedelta(seconds=11)
        pickup = bar.post("/tickets/internal-5/collect")["tickets"][0]
        assert pickup["collected_at"] == "2026-01-01T00:00:11Z"
        now = origin + timedelta(seconds=16)
        assert bar.post("/tickets/internal-5/collect")["tickets"][0] == pickup
        result = bar.get("/metrics")
        assert result["ready_wait_seconds"]["mean"] == result["ready_wait_seconds"]["p95"] == 5
        assert result["ready_to_pickup_seconds"]["mean"] == 4
        assert result["bartender_utilization"] == {"occupied_seconds": 5, "capacity_seconds": 15}
        assert result["equipment_utilization"] == {"occupied_seconds": 0, "capacity_seconds": 16}
        assert result["staging_utilization"] == {"occupied_seconds": 9, "capacity_seconds": 64}
        assert [(p["tickets"], p["drinks"]) for p in result["backlog"]] == [(0, 0), (1, 1), (0, 0)]
        bar.post("/demo/reset")
        reset = bar.get("/metrics")
        assert reset["started_at"] == reset["measured_at"] == "2026-01-01T00:00:16Z"
        assert reset["recorded_ready_waits"] == reset["recorded_pickup_waits"] == 0
        assert len(reset["backlog"]) == 1
        assert bar.get("/optimizer/diagnostics")["last_issued"] is None


def test_session_backlog_retention_is_bounded():
    from barbuddy.domain import Drink, Ticket

    origin = datetime(2026, 1, 1, tzinfo=UTC)
    empty = BarState()
    backlog = BarState(tickets=(Ticket("t", origin, (Drink("d", "t", "margarita"),)),))
    telemetry = SessionTelemetry(origin, empty)
    for second in range(1, 600):
        telemetry.record(origin + timedelta(seconds=second), backlog if second % 2 else empty)
    assert len(telemetry.backlog) == 512
    assert telemetry.backlog[-1].at == origin + timedelta(seconds=599)


def test_demo_reset_rejects_a_manually_reserved_zone(bar):
    bar.order("t1")
    reserved = bar.post("/zones/Z1/reserve/t1")["zones"][0]
    assert reserved["ticket_id"] == "t1" and reserved["drink_ids"] == ["t1:1"]
    assert bar.post("/demo/reset", code=409)["error"]["code"] == "bar_in_use"
