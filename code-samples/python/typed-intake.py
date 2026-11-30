# BarBuddy v1.0.0-mvp excerpts from the API models, router and app factory.
# Imports, the ticket schema and the dependency implementations are omitted.

class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.post("/tickets", status_code=201)
async def intake(body: TicketIntake, service: Service, command: CommandHeaders) -> SnapshotView:
    # Redacted: order normalization, admission callback and command payload.
    return await command.run(service, ...)


# Shown outside its enclosing app factory.
@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    issues = [
        {"location": issue["loc"], "type": issue["type"], "message": issue["msg"]}
        for issue in error.errors()
    ]
    return error_response(422, "invalid_request", "Request validation failed", issues)
