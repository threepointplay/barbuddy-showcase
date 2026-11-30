# BarBuddy v1.0.0-mvp excerpt. Imports and service details are omitted.
# Two transport timeout values are redacted with ellipses.

@router.websocket("/ws")
async def synchronize(websocket: WebSocket) -> None:
    service: ApplicationService = websocket.app.state.service
    await websocket.accept()

    async def send() -> None:
        snapshot = service.snapshot
        while True:
            message = SnapshotView.from_snapshot(snapshot).model_dump_json()
            async with asyncio.timeout(...):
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
            async with asyncio.timeout(...):
                await websocket.close(code=1013, reason="Snapshot send timed out")
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        # ASGI test clients may cancel the handler while the workers unwind.
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)
