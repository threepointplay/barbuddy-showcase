# BarBuddy v1.0.0-mvp excerpt. Imports and the demo service factory are omitted.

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

    # Excerpt omits the error-response helper and exception handlers.
    app.include_router(router)
    return app
