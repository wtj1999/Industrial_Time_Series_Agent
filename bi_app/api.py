"""Standalone FastAPI entry point for BI, NG, Control Plan and QMS."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from .analysis_runtime import close_analyzer
from .auth import BiAuthMiddleware, new_account_client
from .control_plan.api import router as control_plan_router
from .ng.api import close_ng_service, router as ng_router
from .production_bi.api import router as production_bi_router
from .qms.api import router as qms_router
from .session_store import get_bi_sessions
from .sessions import router as sessions_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_bi_sessions()
    async with new_account_client() as client:
        app.state.bi_account_client = client
        try:
            yield
        finally:
            app.state.bi_account_client = None
            close_ng_service()
            await close_analyzer()


app = FastAPI(
    title="Production BI Service",
    version="1.1.0",
    description="Remote production BI adapter and local NG analytics with resumable confirmation.",
    lifespan=lifespan,
)
app.include_router(production_bi_router)
app.include_router(ng_router)
app.include_router(control_plan_router)
app.include_router(qms_router)
app.include_router(sessions_router)
app.add_middleware(BiAuthMiddleware)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "production-bi"}
