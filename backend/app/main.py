"""DataPilot AI - Enterprise Natural Language Business Intelligence Platform Main Entry Point."""

from contextlib import asynccontextmanager
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger, request_id_ctx
from app.db.seed import seed_warehouse
from app.db.session import admin_engine, readonly_connection
from app.security.auth import authenticate_request
from app.security.permissions import governance_tracker

settings = get_settings()
configure_logging()
logger = get_logger("datapilot.main")


_SEED_CHECKED = False


def _ensure_seeded_once() -> None:
    global _SEED_CHECKED
    if not _SEED_CHECKED:
        try:
            seed_warehouse(force=False)
            _SEED_CHECKED = True
        except Exception as exc:
            logger.error(f"Warehouse seed check warning: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION} (DEMO_MODE={settings.DEMO_MODE})")
    _ensure_seeded_once()
    yield
    logger.info("Shutting down DataPilot AI backend")


app = FastAPI(
    title="DataPilot AI — Business Data MCP & Natural Language Business Analyst",
    description=(
        "Enterprise AI Business Intelligence Platform featuring a governed Semantic Metrics Layer, "
        "Official Python MCP Server, 12-Node LangGraph NL2SQL Engine, SQLGlot Security Engine, "
        "and Dedicated Read-Only PostgreSQL Warehouse Execution."
    ),
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_and_rate_limit_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:12]}"
    token = request_id_ctx.set(req_id)
    client_ip = request.client.host if request.client else "local"

    # API key / Bearer authentication check
    principal, auth_error = authenticate_request(request)
    if auth_error is not None or principal is None:
        request_id_ctx.reset(token)
        return JSONResponse(
            status_code=401,
            content={
                "detail": auth_error or "Unauthorized",
                "request_id": req_id,
            },
        )
    request.state.principal = principal

    allowed, remaining = governance_tracker.check_rate_limit(client_ip)
    if not allowed:
        request_id_ctx.reset(token)
        return JSONResponse(
            status_code=429,
            content={
                "detail": "Rate limit exceeded. Please wait before issuing additional requests.",
                "request_id": req_id,
            },
        )

    t0 = time.perf_counter()
    _ensure_seeded_once()
    try:
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Execution-Time-Ms"] = str(elapsed_ms)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-Auth-Method"] = principal.auth_method
        return response
    finally:
        request_id_ctx.reset(token)


@app.get("/health", tags=["System Health"])
def health_check():
    """Verifies database connectivity for both admin and dedicated datapilot_readonly roles."""
    admin_ok = False
    readonly_ok = False
    readonly_user = "unknown"
    order_count = 0

    try:
        with admin_engine.connect() as conn:
            admin_ok = conn.execute(text("SELECT 1")).scalar() == 1
    except Exception:
        admin_ok = False

    try:
        with readonly_connection() as conn:
            readonly_ok = conn.execute(text("SELECT 1")).scalar() == 1
            readonly_user = str(conn.execute(text("SELECT current_user")).scalar())
            order_count = int(conn.execute(text("SELECT COUNT(*) FROM public.orders")).scalar() or 0)
    except Exception:
        readonly_ok = False

    return {
        "status": "healthy" if (admin_ok and readonly_ok) else "degraded",
        "app_name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "demo_mode": settings.DEMO_MODE,
        "dataset_label": settings.DATASET_LABEL,
        "llm_provider": settings.LLM_PROVIDER,
        "database": {
            "admin_connection_ok": admin_ok,
            "readonly_connection_ok": readonly_ok,
            "readonly_active_role": readonly_user,
            "warehouse_orders_count": order_count,
        },
    }


app.include_router(v1_router)
