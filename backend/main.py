import asyncio
import traceback
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import structlog
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from shared.config import get_settings
from shared.logging_config import configure_logging, correlation_id_var

settings = get_settings()
configure_logging(service_name="backend", level=settings.log_level)
log = structlog.get_logger()


class CorrelationIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id_var.set(cid)
        structlog.contextvars.bind_contextvars(correlation_id=cid)
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            return response
        except Exception as exc:
            # BaseHTTPMiddleware re-raises before FastAPI handlers fire;
            # catch here so the 500 envelope is always returned.
            tb = traceback.format_exc()
            log.error(
                "unhandled_exception",
                path=str(request.url),
                method=request.method,
                exc_info=True,
            )
            if settings.is_production:
                await notify_operator(
                    f"{request.method} {request.url}\n\n{tb}"
                )
            return JSONResponse(
                status_code=500,
                content={"data": None, "error": "Internal server error"},
            )
        finally:
            structlog.contextvars.clear_contextvars()
            correlation_id_var.reset(token)


def _alembic_config() -> Config:
    """Build Alembic Config relative to this file (not CWD)."""
    backend_dir = Path(__file__).resolve().parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    # script_location in alembic.ini is relative — resolve it explicitly
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    return cfg


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("backend.startup", env=settings.env)
    # 1. Run Alembic migrations synchronously off the event loop (existing)
    cfg = _alembic_config()
    log.info("alembic.upgrade.start")
    await asyncio.to_thread(command.upgrade, cfg, "head")
    log.info("alembic.upgrade.complete")
    # 2. Start the Telethon polling task (Phase 1; no-op if credentials missing)
    # Local import: avoids early Telethon import on cold startup and keeps
    # backend.main importable for tests that don't have Telethon configured.
    from backend.ingestion.scheduler import start_polling_task  # noqa: PLC0415
    polling_task = await start_polling_task(app)
    # Start classification task (Phase 2)
    from backend.classification.scheduler import start_classification_task  # noqa: PLC0415
    classification_task = await start_classification_task(app)
    # Start matching task (Phase 3)
    from backend.matching.scheduler import start_matching_task  # noqa: PLC0415
    matching_task = await start_matching_task(app)
    try:
        yield
    finally:
        for task in (polling_task, classification_task, matching_task):
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        log.info("backend.shutdown")


app = FastAPI(title="TG Vacancy Monitor", lifespan=lifespan)
app.add_middleware(CorrelationIDMiddleware)

from backend.routers import sources as sources_router_mod  # noqa: E402
app.include_router(sources_router_mod.router)

from backend.routers import vacancies as vacancies_router_mod  # noqa: E402
app.include_router(vacancies_router_mod.router)

from backend.routers import users as users_router_mod  # noqa: E402
app.include_router(users_router_mod.router)


async def notify_operator(message: str) -> None:
    if not (settings.operator_chat_id and settings.telegram_bot_token):
        return
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                url,
                json={"chat_id": settings.operator_chat_id, "text": f"ERROR:\n{message[:3500]}"},
            )
    except Exception as e:  # never let alerting crash the handler
        log.error("operator_notify_failed", error=str(e))


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"data": None, "error": exc.detail},
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    tb = traceback.format_exc()
    log.error(
        "unhandled_exception",
        path=str(request.url),
        method=request.method,
        exc_info=True,
    )
    if settings.is_production:
        await notify_operator(f"{request.method} {request.url}\n\n{tb}")
    return JSONResponse(
        status_code=500,
        content={"data": None, "error": "Internal server error"},
    )


@app.get("/health")
async def health() -> dict:
    return {"data": {"status": "ok"}, "error": None}
