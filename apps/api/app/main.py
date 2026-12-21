import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__, telemetry
from app.agents.providers import clean_aws_env
from app.agents.router import router as agents_router
from app.agents.runner import fail_interrupted_runs
from app.config import get_settings
from app.db import Base, engine, ensure_columns
from app.evals import runner as eval_runner
from app.evals.router import router as evals_router
from app.factory import runner as factory_runner
from app.factory.router import router as factory_router
from app.governance import router as governance_router
from app.insights.observe import router as observe_router
from app.insights.release import router as release_router
from app.insights.router import router as insights_router
from app.insights.uptime import router as uptime_router
from app.integrations import jira_webhook
from app.observability import (
    LATENCY,
    REQUESTS,
    maybe_inject_fault,
    metrics_response,
    route_template,
)
from app.ops.dora_router import router as dora_router
from app.ops.logbuffer import LOGS, LogRecord
from app.ops.router import router as ops_router
from app.routers import health, tasks, telehealth

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("devpulse")

# Paths polled by dashboards/probes; kept out of the log buffer to avoid noise.
QUIET_PREFIXES = (
    "/metrics",
    "/ops/",
    "/insights/",
    "/agents/",
    "/governance",
    "/uptime",
    "/observability",
    "/health",
    "/ready",
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # For the demo we create tables on startup. Swap for Alembic migrations in production.
    Base.metadata.create_all(bind=engine)
    ensure_columns()
    clean_aws_env()  # blank AWS_* lines exported from .env would break boto3
    try:
        from app.ops.value import EVENTS

        EVENTS.hydrate()  # skill runs survive restarts (uvicorn --reload included)
    except Exception as e:  # noqa: BLE001
        logging.getLogger("devpulse.value").warning("skill runs not loaded: %s", e)
    stale = fail_interrupted_runs() + eval_runner.fail_interrupted()  # left by a previous API
    stale += factory_runner.fail_interrupted()
    if stale:
        logging.getLogger("devpulse.agents").warning(
            "marked %s interrupted agent run(s) failed", stale
        )
    yield


POLL_PREFIXES = (
    "/agents/runs",
    "/agents/stats",
    "/agents/compare",
    "/evals/runs",
    "/evals/leaderboard",
    "/factory/runs",
)


def _is_poll(method: str, path: str) -> bool:
    return method == "GET" and path.startswith(POLL_PREFIXES)


class _QuietPolls(logging.Filter):
    """Drops uvicorn access lines for successful screen polls (GET /agents/runs/1 ... 200)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args if isinstance(record.args, tuple) else ()
        if len(args) >= 5:
            method, path, status = args[1], str(args[2]), args[4]
            return not (_is_poll(str(method), path) and str(status).startswith(("2", "3")))
        return True


logging.getLogger("uvicorn.access").addFilter(_QuietPolls())


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def observe(request: Request, call_next):
        rid = request.headers.get("x-request-id", str(uuid.uuid4()))
        start = time.perf_counter()
        detail = ""
        try:
            fault = await maybe_inject_fault(request)
            if fault is not None:
                response = fault
                detail = "injected fault (chaos drill)"
            else:
                response = await call_next(request)
        except Exception as exc:  # unhandled -> 500, but keep the evidence for the analyzer
            log.exception("unhandled error rid=%s", rid)
            detail = f"{type(exc).__name__}: {exc}"[:300]
            response = JSONResponse({"detail": "internal error", "request_id": rid}, 500)

        elapsed = time.perf_counter() - start
        route = route_template(request)
        status = response.status_code
        level = "error" if status >= 500 else "warn" if status >= 400 else "info"

        REQUESTS.labels(request.method, route, str(status)).inc()
        LATENCY.labels(request.method, route).observe(elapsed)
        response.headers["x-request-id"] = rid

        rec = LogRecord(
            ts=time.time(),
            level=level,
            method=request.method,
            route=route,
            status=status,
            ms=round(elapsed * 1000, 1),
            request_id=rid,
            detail=detail,
        )
        if not request.url.path.startswith(QUIET_PREFIXES):
            LOGS.append(rec)
        # Structured JSON log line: easy for Claude (and Loki/Datadog) to grep and aggregate.
        # The Agent Trace screen polls every 2 s; successful polls stay out of the console so
        # the agent's own progress lines are readable.
        if not (_is_poll(request.method, request.url.path) and status < 400):
            log.info(json.dumps({k: v for k, v in rec.to_dict().items() if k != "extra"}))
        return response

    app.add_api_route("/metrics", metrics_response, include_in_schema=False)
    for r in (
        health.router,
        telehealth.router,
        tasks.router,
        jira_webhook.router,
        ops_router,
        dora_router,
        insights_router,
        agents_router,
        evals_router,
        release_router,
        governance_router,
        uptime_router,
        observe_router,
        factory_router,
    ):
        app.include_router(r)
    telemetry.instrument(app, engine)
    return app


app = create_app()
