"""Nirmol API — application entrypoint."""
from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.routers import (
    analytics,
    auth,
    collection,
    dispatch,
    intelligence,
    registry,
    sts,
    ws,
)
from app.core.config import settings
from app.core.database import ping
from app.core.errors import AppError
from app.core.realtime import hub

logging.basicConfig(
    level=logging.INFO if not settings.DEBUG else logging.DEBUG,
    format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
)
logger = logging.getLogger("nirmol")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("starting %s (%s)", settings.APP_NAME, settings.APP_ENV)
    try:
        await ping()
        logger.info("database reachable")
    except Exception as exc:  # pragma: no cover - startup diagnostics
        logger.error("database unreachable: %s", exc)

    if settings.ai_configured:
        logger.info("ai provider configured: %s", "groq" if settings.GROQ_API_KEY else "gemini")
    else:
        logger.warning(
            "no AI key set — intelligent features run in deterministic fallback mode"
        )

    from app.core import scheduler

    scheduler.start()
    yield
    scheduler.shutdown()

    from app.ai.orchestrator import orchestrator

    await orchestrator.aclose()
    logger.info("shutdown complete")


app = FastAPI(
    title="Nirmol API",
    description=(
        "End-to-end municipal waste tracking for New Dhaka.\n\n"
        "House → Van → STS → Truck → Landfill, tracked as a single "
        "chain of custody with real-time visibility, constraint-aware "
        "optimisation and an AI intelligence layer."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Process-Time"],
)
app.add_middleware(GZipMiddleware, minimum_size=800)


# --------------------------------------------------------------------------
# Middleware
# --------------------------------------------------------------------------

_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@app.middleware("http")
async def observability(request: Request, call_next):
    """Request ID, timing header and a lightweight sliding-window rate limit."""
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    request.state.request_id = request_id
    started = time.perf_counter()

    if settings.RATE_LIMIT_ENABLED and request.url.path.startswith(settings.API_V1_PREFIX):
        client = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = _rate_buckets[client]
        window = settings.RATE_LIMIT_WINDOW_SECONDS
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= settings.RATE_LIMIT_REQUESTS:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "code": "RATE_LIMITED",
                    "message": "Too many requests. Please slow down.",
                    "retry_after": window,
                },
                headers={"Retry-After": str(window), "X-Request-ID": request_id},
            )
        bucket.append(now)

    response = await call_next(request)
    elapsed = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time"] = f"{elapsed:.2f}ms"
    if elapsed > 1000:
        logger.warning("slow request %s %s took %.0fms", request.method, request.url.path, elapsed)
    return response


# --------------------------------------------------------------------------
# Exception handlers — one consistent error shape for the whole API
# --------------------------------------------------------------------------

@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content=exc.detail)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "code": "VALIDATION_ERROR",
            "message": "Some fields are invalid",
            "details": {"errors": _clean_errors(exc.errors())},
        },
    )


def _clean_errors(errors: list[dict]) -> list[dict]:
    out = []
    for e in errors:
        out.append(
            {
                "field": ".".join(str(p) for p in e.get("loc", []) if p != "body"),
                "message": e.get("msg", "Invalid value"),
                "type": e.get("type"),
            }
        )
    return out


@app.exception_handler(IntegrityError)
async def integrity_handler(request: Request, exc: IntegrityError):
    text = str(getattr(exc, "orig", exc))
    message = "That operation violates a data-integrity rule"
    code = "INTEGRITY_ERROR"

    # Translate the database's own guardrails into human language.
    if "max_two_trips_per_day" in text:
        message = "A van may only make two trips per day"
        code = "TRIP_LIMIT_REACHED"
    elif "max_eight_hours_per_day" in text:
        message = "A truck may not drive more than eight hours in a day"
        code = "DRIVING_HOURS_EXCEEDED"
    elif "load_within_capacity" in text:
        message = "That would exceed the vehicle or station capacity"
        code = "OVER_CAPACITY"
    elif "unique" in text.lower() or "duplicate" in text.lower():
        message = "A record with that identifier already exists"
        code = "DUPLICATE"
    elif "foreign key" in text.lower():
        message = "A referenced record does not exist"
        code = "INVALID_REFERENCE"

    logger.warning("integrity error: %s", text[:300])
    return JSONResponse(status_code=409, content={"code": code, "message": message, "details": {}})


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):  # pragma: no cover
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "code": "INTERNAL_ERROR",
            "message": "Something went wrong on our side. The team has been notified.",
            "details": {"request_id": getattr(request.state, "request_id", None)},
        },
    )


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------

P = settings.API_V1_PREFIX
app.include_router(auth.router, prefix=P)
app.include_router(registry.router, prefix=P)
app.include_router(collection.router, prefix=P)
app.include_router(sts.router, prefix=P)
app.include_router(dispatch.router, prefix=P)
app.include_router(intelligence.router, prefix=P)
app.include_router(analytics.router, prefix=P)
app.include_router(ws.router)


@app.get("/", tags=["meta"])
async def root() -> dict:
    return {
        "name": settings.APP_NAME,
        "tagline": "The clean-city operating system for New Dhaka",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", tags=["meta"])
async def health() -> dict:
    from app.ai.orchestrator import orchestrator

    db_ok = True
    try:
        await ping()
    except Exception:
        db_ok = False

    return {
        "status": "healthy" if db_ok else "degraded",
        "environment": settings.APP_ENV,
        "database": "up" if db_ok else "down",
        "websocket": hub.stats,
        "ai": orchestrator.stats,
    }


@app.get("/metrics", tags=["meta"])
async def metrics() -> dict:
    from app.ai.orchestrator import orchestrator

    return {
        "websocket_connections": hub.stats["connections"],
        "websocket_topics": hub.stats["topics"],
        "ai_calls": orchestrator.calls,
        "ai_fallbacks": orchestrator.fallbacks,
        "rate_limit_buckets": len(_rate_buckets),
    }
