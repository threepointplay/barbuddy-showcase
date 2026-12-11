"""Run with uvicorn barbuddy.api.main:app --host 127.0.0.1 --port 8000."""

import asyncio
import json
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from typing import Annotated
from uuid import uuid4

from anyio import CancelScope
from fastapi import APIRouter, Depends, FastAPI, Header, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from barbuddy.catalog import sample_catalog
from barbuddy.catalog.models import DrinkDefinition
from barbuddy.domain import BarState, Bartender, Equipment, TicketState, Zone
from barbuddy.domain.tickets import ServerTransfer
from barbuddy.execution.planning_telemetry import PlanningDecision, PlanningSummary
from barbuddy.execution.service import ApplicationService, CommandError, OptimizerReport

from .models import (
    Configuration,
    CurrentInstruction,
    EquipmentView,
    ErrorDetail,
    ErrorResponse,
    Health,
    Identifier,
    OperationalMetrics,
    SnapshotView,
    TicketIntake,
    TicketView,
    TransferAcceptance,
    TransferRequest,
    tickets_view,
)

router = APIRouter(
    prefix="/api/v1",
    responses={status: {"model": ErrorResponse} for status in (403, 404, 409, 422)},
)


def get_service(request: Request) -> ApplicationService:
    return request.app.state.service


Service = Annotated[ApplicationService, Depends(get_service)]


class Command:
    """HTTP command identity scoped to an operational session."""

    def __init__(
        self,
        request: Request,
        session_id: Annotated[str, Header(alias="X-BarBuddy-Session", min_length=1, max_length=64)],
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    ) -> None:
        self.session_id = session_id
        self.key = key
        self.path = request.url.path

    async def run(
        self, service: ApplicationService, change: Callable[[], object], *, payload: object = None
    ) -> SnapshotView:
        fingerprint = json.dumps([self.path, payload], sort_keys=True, separators=(",", ":"))
        snapshot = await service.execute(self.session_id, self.key, fingerprint, change)
        return SnapshotView.from_snapshot(snapshot)


CommandHeaders = Annotated[Command, Depends(Command)]


@router.get("/health")
async def health() -> Health:
    return Health()


@router.get("/state")
async def operational_state(service: Service) -> SnapshotView:
    return SnapshotView.from_snapshot(service.snapshot)


@router.get("/catalog")
async def catalog(service: Service) -> tuple[DrinkDefinition, ...]:
    return service.catalog.definitions


@router.get("/tickets")
async def tickets(service: Service) -> tuple[TicketView, ...]:
    return tickets_view(service.snapshot)


@router.get("/tickets/{ticket_id}")
async def ticket(ticket_id: Identifier, service: Service) -> TicketView:
    for result in tickets_view(service.snapshot):
        if result.id == ticket_id:
            return result
    raise CommandError(404, "not_found", f"Unknown ticket {ticket_id}")


@router.post("/tickets", status_code=201)
async def intake(body: TicketIntake, service: Service, command: CommandHeaders) -> SnapshotView:
    orders = tuple(
        (line.definition_id, line.modifiers) for line in body.drinks for _ in range(line.quantity)
    )
    return await command.run(
        service,
        lambda: service.admit(
            body.id,
            body.server_id,
            orders,
            display_number=body.display_number,
            pos_reference=body.pos_reference,
        ),
        payload=(body.id, body.server_id, orders, body.display_number, body.pos_reference),
    )


@router.get("/bartenders")
async def bartenders(service: Service) -> tuple[Bartender, ...]:
    return service.snapshot.state.bartenders


@router.post("/bartenders/{bartender_id}/clock-in")
async def clock_in(
    bartender_id: Identifier, service: Service, command: CommandHeaders
) -> SnapshotView:
    return await command.run(service, lambda: service.controller.clock_in(bartender_id))


@router.post("/bartenders/{bartender_id}/clock-out")
async def clock_out(
    bartender_id: Identifier, service: Service, command: CommandHeaders
) -> SnapshotView:
    return await command.run(service, lambda: service.controller.clock_out(bartender_id))


@router.get("/bartenders/{bartender_id}/instruction")
async def current_instruction(bartender_id: Identifier, service: Service) -> CurrentInstruction:
    snapshot = service.snapshot
    state = snapshot.state
    bartender = next((b for b in state.bartenders if b.id == bartender_id), None)
    if bartender is None:
        raise CommandError(404, "not_found", f"Unknown bartender {bartender_id}")
    instruction = next(
        (i for i in state.instructions if i.id == bartender.active_instruction_id), None
    )
    drink_ids = set(instruction.drink_ids) if instruction else set()
    return CurrentInstruction(
        session_id=snapshot.session_id,
        revision=snapshot.revision,
        instruction=instruction,
        drinks=tuple(d for t in state.tickets for d in t.drinks if d.id in drink_ids),
    )


@router.post("/bartenders/{bartender_id}/instructions/{instruction_id}/done")
async def done(
    bartender_id: Identifier, instruction_id: Identifier, service: Service, command: CommandHeaders
) -> SnapshotView:
    return await command.run(
        service, lambda: service.acknowledge(bartender_id, instruction_id, done=True)
    )


@router.post("/bartenders/{bartender_id}/instructions/{instruction_id}/skip")
async def skip(
    bartender_id: Identifier, instruction_id: Identifier, service: Service, command: CommandHeaders
) -> SnapshotView:
    return await command.run(
        service, lambda: service.acknowledge(bartender_id, instruction_id, done=False)
    )


@router.get("/pickup")
async def ready_for_pickup(service: Service) -> tuple[TicketView, ...]:
    return tuple(
        t
        for t in tickets_view(service.snapshot)
        if t.state is TicketState.READY and not t.collected
    )


@router.post("/tickets/{ticket_id}/collect")
async def collect(ticket_id: Identifier, service: Service, command: CommandHeaders) -> SnapshotView:
    return await command.run(service, lambda: service.collect(ticket_id))


@router.get("/zones")
async def zones(service: Service) -> tuple[Zone, ...]:
    return service.snapshot.state.zones


@router.post("/zones/{zone_id}/reserve/{ticket_id}")
async def reserve_zone(
    zone_id: Identifier, ticket_id: Identifier, service: Service, command: CommandHeaders
) -> SnapshotView:
    return await command.run(service, lambda: service.controller.reserve_zone(ticket_id, zone_id))


@router.post("/tickets/{ticket_id}/server-transfers")
async def request_transfer(
    ticket_id: Identifier, body: TransferRequest, service: Service, command: CommandHeaders
) -> SnapshotView:
    return await command.run(
        service,
        lambda: service.controller.request_server_transfer(
            ticket_id,
            server_id=body.server_id,
            transfer=ServerTransfer(uuid4().hex, body.receiving_server_id),
        ),
        payload=body.model_dump(),
    )


@router.post("/tickets/{ticket_id}/server-transfers/{transfer_id}/accept")
async def accept_transfer(
    ticket_id: Identifier,
    transfer_id: Identifier,
    body: TransferAcceptance,
    service: Service,
    command: CommandHeaders,
) -> SnapshotView:
    return await command.run(
        service,
        lambda: service.controller.accept_server_transfer(
            ticket_id, transfer_id=transfer_id, server_id=body.server_id
        ),
        payload=body.model_dump(),
    )


@router.get("/equipment")
async def equipment(service: Service) -> EquipmentView:
    return EquipmentView.from_state(service.snapshot.state)


@router.post("/equipment/skipped-starts/{instruction_id}/reconcile")
async def reconcile(
    instruction_id: Identifier, service: Service, command: CommandHeaders
) -> SnapshotView:
    return await command.run(
        service,
        lambda: service.controller.confirm_skipped_start_cleared(instruction_id, at=service.now()),
    )


@router.get("/metrics")
async def metrics(service: Service) -> OperationalMetrics:
    return OperationalMetrics.from_snapshot(service.snapshot, service.telemetry, service.now())


@router.get("/config")
async def configuration(service: Service) -> Configuration:
    return Configuration(
        demo_reset_enabled=service.demo_reset,
        optimizer=service.policy.config,
        objective=replace(
            service.policy.objective,
            estimated_pickup_delay_seconds=service.estimated_pickup_seconds,
            reserve_on_equipment_start=True,
        ),
        duration=service.duration_config,
        estimated_pickup_seconds=service.estimated_pickup_seconds,
    )


class OptimizerStatus(Health):
    session_id: str
    revision: int
    solver_unavailable_reason: str | None
    counters: dict[str, int]
    latest: OptimizerReport | None
    last_issued: OptimizerReport | None
    session_planning: PlanningSummary
    planning_history: list[PlanningDecision]


@router.get("/optimizer/diagnostics")
async def diagnostics(service: Service) -> OptimizerStatus:
    return OptimizerStatus(
        session_id=service.snapshot.session_id,
        revision=service.snapshot.revision,
        solver_unavailable_reason=service.policy.unavailable,
        counters=dict(service.dispatch_counts),
        latest=service.optimizer_report,
        last_issued=service.last_issued_report,
        session_planning=service.telemetry.planning.summary(),
        planning_history=list(service.telemetry.planning.history),
    )


@router.post("/demo/reset")
async def reset(service: Service, command: CommandHeaders) -> SnapshotView:
    return await command.run(service, service.reset)


@router.websocket("/ws")
async def synchronize(websocket: WebSocket) -> None:
    service: ApplicationService = websocket.app.state.service
    await websocket.accept()

    async def send() -> None:
        snapshot = service.snapshot
        while True:
            message = SnapshotView.from_snapshot(snapshot).model_dump_json()
            async with asyncio.timeout(5):
                await websocket.send_text(message)
            snapshot = await service.after_revision(snapshot.revision)

    async def receive() -> None:
        # Drain inbound frames to detect disconnects even when the bar is idle.
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass

    tasks = (asyncio.create_task(send()), asyncio.create_task(receive()))
    try:
        finished, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in finished:
            task.result()
    except TimeoutError:
        with suppress(WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
            async with asyncio.timeout(1):
                await websocket.close(code=1013, reason="Snapshot send timed out")
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        # ASGI test clients may cancel the handler while the workers unwind.
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)


def local_demo() -> ApplicationService:
    initial = BarState(
        bartenders=(Bartender("a", display_name="Alex"), Bartender("b", display_name="Jordan")),
        equipment=(Equipment("blender", "blender"),),
        zones=Zone.configure(12, 4),
    )
    return ApplicationService(
        initial,
        sample_catalog(),
        demo_reset=True,
        servers=(("alice", "Alice"), ("riley", "Riley"), ("sam", "Sam")),
    )


def create_app(service_factory: Callable[[], ApplicationService] = local_demo) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = service_factory()
        app.state.service.kick()
        try:
            yield
        finally:
            await app.state.service.close()

    app = FastAPI(title="BarBuddy Local Demo API", version="1.0.0", lifespan=lifespan)

    def error_response(
        status: int, code: str, message: str, issues: list[dict[str, object]] | None = None
    ) -> JSONResponse:
        body = ErrorResponse(error=ErrorDetail(code=code, message=message, issues=issues))
        return JSONResponse(body.model_dump(mode="json", exclude_none=True), status_code=status)

    @app.exception_handler(CommandError)
    async def command_error(request: Request, error: CommandError) -> JSONResponse:
        return error_response(error.status, error.code, str(error))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        issues = [
            {"location": issue["loc"], "type": issue["type"], "message": issue["msg"]}
            for issue in error.errors()
        ]
        return error_response(422, "invalid_request", "Request validation failed", issues)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        response = error_response(error.status_code, "http_error", str(error.detail))
        if error.headers:
            response.headers.update(error.headers)
        return response

    app.include_router(router)
    return app


app = create_app()
