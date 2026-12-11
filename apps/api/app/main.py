import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1 import admin as admin_router
from app.api.v1 import calendar as calendar_router
from app.api.v1 import client_documents as client_documents_router
from app.api.v1 import dashboard as dashboard_router
from app.api.v1 import data_explorer as data_explorer_router
from app.api.v1 import dev as dev_router
from app.api.v1 import help as help_router
from app.api.v1 import invitations as invitations_router
from app.api.v1 import leave as leave_router
from app.api.v1 import leave_approvals as leave_approvals_router
from app.api.v1 import leave_notifications as leave_notifications_router
from app.api.v1 import me as me_router
from app.api.v1 import merchandise as merchandise_router
from app.api.v1 import merchandise_catalogue as merchandise_catalogue_router
from app.api.v1 import public_config as public_config_router
from app.api.v1 import staff as staff_router
from app.api.v1 import version as version_router
from app.core.config import get_settings
from app.core.db import get_db
from app.core.middleware import CorrelationIdMiddleware
from app.services.scheduler import shutdown_scheduler, start_scheduler
from app.services.sync.db_retry import is_transient_azure_sql_error

# No log-level configuration existed anywhere in the app before this -
# every app.* logger (including the BambooHR scheduler's) inherits the
# root logger's default level, WARNING, so plain logger.info() calls were
# silently dropped and only ERROR-level output ever reached Azure's log
# stream. This must run before the app starts handling anything (still
# well before uvicorn actually serves a request) - basicConfig() is a
# no-op once the root logger already has a handler attached. It does not
# fight Uvicorn's own logging setup: Uvicorn configures its own named
# loggers ("uvicorn"/"uvicorn.error"/"uvicorn.access"), not the root
# logger.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_scheduler(settings)
    try:
        yield
    finally:
        shutdown_scheduler()


app = FastAPI(
    title="Diji Customer Portal API",
    version=settings.app_version,
    lifespan=lifespan,
    # Swagger/OpenAPI exposes the full route/schema map (every admin,
    # impersonation, and data-explorer endpoint signature) to any caller,
    # unauthenticated. Local dev and the Dev App Service (environment
    # "dev"/"azure-dev") keep it for development use; UAT and Prod never
    # do, regardless of any client input - this is the server's own
    # settings.environment, the same trust boundary is_dev_auth_available()
    # uses in app/core/dev_auth.py (note: dev_auth itself stays gated to
    # literal "dev" only - this docs toggle is deliberately a notch wider,
    # since exposing API docs on the Dev App Service carries none of the
    # identity-bypass risk that gates dev_auth).
    docs_url="/docs" if settings.environment in ("dev", "azure-dev") else None,
    redoc_url="/redoc" if settings.environment in ("dev", "azure-dev") else None,
    openapi_url="/openapi.json" if settings.environment in ("dev", "azure-dev") else None,
)


@app.middleware("http")
async def catch_unhandled_exceptions(request: Request, call_next):
    """
    Registering a handler via @app.exception_handler(Exception) looks like
    the obvious way to do this, but Starlette specifically special-cases a
    bare `Exception` handler into ServerErrorMiddleware rather than
    ExceptionMiddleware - and ServerErrorMiddleware sits OUTSIDE every
    user-added middleware, CORSMiddleware included. A response built there
    never passes back through CORSMiddleware's header-injecting `send`
    wrapper, so it carries no Access-Control-Allow-Origin at all (confirmed
    live against Azure SQL: a genuine backend bug surfaced in the browser
    as "blocked by CORS policy", not as a 500 - completely hiding the real
    error). Catching the exception here instead - in a middleware
    registered BEFORE (i.e. wrapped INSIDE) CORSMiddleware below - means
    our JSONResponse is a normal return value that CORSMiddleware sees and
    adds headers to like any other response.
    """
    try:
        return await call_next(request)
    except Exception as exc:
        correlation_id = getattr(request.state, "correlation_id", None)
        logger.exception("Unhandled exception", extra={"correlation_id": correlation_id})
        if is_transient_azure_sql_error(exc):
            # A confirmed-transient Azure SQL serverless auto-pause/resume
            # signature (same allowlist app/services/sync/db_retry.py's
            # do_connect retry already uses) surfaced mid-request instead
            # of at connection-open time - e.g. an already-checked-out
            # pooled connection getting reset while the request was still
            # running its later statements. Never blindly retried here
            # (this middleware wraps the whole request, including any
            # writes already issued - re-running it could double a side
            # effect like an audit event), but the caller deserves an
            # accurate, actionable 503 instead of an opaque 500 that looks
            # like a real bug. FLOW.md "informative, never silent" -
            # matches health_ready's own 503-on-DB-unavailable shape.
            return JSONResponse(
                status_code=503,
                headers={"Retry-After": "5"},
                content={
                    "detail": {
                        "error_code": "database_resuming",
                        "message": (
                            "The database is waking up after being idle. "
                            "Please try again in a few seconds."
                        ),
                    }
                },
            )
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.middleware("http")
async def default_no_store_cache_control(request: Request, call_next):
    """
    Every JSON API response defaults to Cache-Control: private, no-store
    unless the route handler has explicitly set its own Cache-Control
    header. This is a safety-net default, not the primary performance
    mechanism - it exists to guarantee personalized/scoped data (/me,
    /dashboard, /staff, /leave/*, every /admin/* route) is never
    accidentally cached by a browser or intermediary, now or by any future
    route added without thinking about this. The handful of routes that
    deliberately opt into caching (currently only GET /calendar/holidays,
    which is identical for every caller - see app/api/v1/calendar.py) set
    their own Cache-Control before returning, and this default only
    applies when no header is present yet, so it never overrides them.
    """
    response = await call_next(request)
    if "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """
    Baseline security headers on every response. This is a JSON API with
    no HTML templates of its own (the browsable/document-returning
    surfaces are the Swagger UI, now dev/azure-dev only, and the raw
    binary media/attachment downloads in dashboard.py/staff.py), so none
    of these can break existing functionality:
      - nosniff: stops a browser from MIME-sniffing a response (e.g. a
        stored media file) into something it executes.
      - frame-ancestors 'none' + X-Frame-Options DENY: this API is never
        meant to be framed: belt-and-suspenders clickjacking protection
        for the Swagger UI and any binary download response.
      - Referrer-Policy: no referrer data leaks to the Entra authority or
        any third party linked from a response.
      - HSTS: only meaningful over HTTPS, which is all three deployed
        environments; harmless on local http dev since browsers ignore
        it over plain HTTP.
      - Permissions-Policy: this API never needs camera/mic/geolocation.
    CSP is deliberately NOT set here: this app's actual script/style/
    connect origins (and the separate apps/web frontend's own CSP needs)
    have not been fully characterized yet - see the readiness report's
    deferred-risks section. Setting a guessed CSP risks silently breaking
    the Swagger UI or a future legitimate integration.
    """
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    # A route may ADD directives (e.g. client documents send `sandbox`);
    # frame-ancestors 'none' is always kept, so this only ever tightens.
    route_csp = response.headers.get("Content-Security-Policy")
    response.headers["Content-Security-Policy"] = (
        f"{route_csp}; frame-ancestors 'none'"
        if route_csp and "frame-ancestors" not in route_csp
        else "frame-ancestors 'none'"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Non-secret diagnostic headers the browser JS may read cross-origin
    # (DevTools shows response headers regardless; this is for a future
    # in-app perf panel and for X-Total-Count-driven pagination).
    expose_headers=[
        "X-Correlation-Id",
        "X-Response-Time",
        "X-Total-Count",
        "X-Page",
        "X-Page-Size",
        "X-Total-Pages",
        "X-Next-Cursor",
    ],
)


def _json_safe_validation_errors(exc: RequestValidationError) -> list[dict]:
    """
    Pydantic's raw error() dicts can carry a non-JSON-serializable object
    in ctx["error"] - specifically, the actual exception instance a
    custom `field_validator` raised (e.g. `raise ValueError("...")`),
    which json.dumps cannot encode. Every other error field is already a
    plain str/int; ctx values that are not JSON scalars are stringified.
    """
    errors = []
    for error in exc.errors():
        error = dict(error)
        ctx = error.get("ctx")
        if isinstance(ctx, dict):
            # ctx["error"] (an exception) and constraint values such as a
            # Decimal `gt`/`le` bound are not JSON-encodable; anything that is
            # not a plain JSON scalar is stringified.
            error["ctx"] = {
                k: v if isinstance(v, (str, int, float, bool)) or v is None else str(v) for k, v in ctx.items()
            }
        errors.append(error)
    return errors


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc: RequestValidationError):
    """Consistent {"detail": "...", "errors": [...]} shape for every 422, instead of FastAPI's bare errors list."""
    errors = _json_safe_validation_errors(exc)
    if request.url.path.startswith("/api/v1/help"):
        # Pydantic echoes the rejected value as "input". Help questions are
        # private, so these routes say only where and why validation failed.
        errors = [{k: e[k] for k in ("type", "loc", "msg") if k in e} for e in errors]
    return JSONResponse(
        status_code=422,
        content={"detail": "Request validation failed", "errors": errors},
    )


app.include_router(me_router.router, prefix="/api/v1")
app.include_router(help_router.router, prefix="/api/v1")
app.include_router(staff_router.router, prefix="/api/v1")
app.include_router(admin_router.router, prefix="/api/v1")
app.include_router(invitations_router.router, prefix="/api/v1")
app.include_router(data_explorer_router.router, prefix="/api/v1")
app.include_router(dashboard_router.router, prefix="/api/v1")
app.include_router(client_documents_router.router, prefix="/api/v1")
app.include_router(client_documents_router.admin_router, prefix="/api/v1")
app.include_router(merchandise_router.router, prefix="/api/v1")
app.include_router(merchandise_router.admin_router, prefix="/api/v1")
app.include_router(merchandise_catalogue_router.admin_router, prefix="/api/v1")
app.include_router(merchandise_catalogue_router.image_router, prefix="/api/v1")
app.include_router(calendar_router.router, prefix="/api/v1")
app.include_router(leave_router.router, prefix="/api/v1")
app.include_router(leave_approvals_router.router, prefix="/api/v1")
app.include_router(leave_notifications_router.router, prefix="/api/v1")
app.include_router(public_config_router.router, prefix="/api/v1")
app.include_router(version_router.router, prefix="/api/v1")
app.include_router(dev_router.router, prefix="/api/v1")


@app.get("/health/live")
def health_live():
    """
    Liveness only: confirms the process itself can respond, nothing else.
    No dependency checks (no DB, no storage) - always fast, always 200 if
    the process can respond at all. This is what an App Service health-
    check probe should hit for "is the container still alive".
    """
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready(request: Request, db: Session = Depends(get_db)):
    """
    Readiness: verifies required dependencies are actually reachable
    (currently just the database - a lightweight `SELECT 1`). Never
    exposes a connection string, access token, or raw exception/stack
    trace in the response body: a failed check reports only a fixed,
    generic reason string, and the real exception detail (which for a
    mssql driver error can otherwise embed the ODBC connection string)
    goes to the server log only, via logger.exception below, never to
    the client.
    """
    checks: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        correlation_id = getattr(request.state, "correlation_id", None)
        logger.exception(
            "Readiness check: database connection failed",
            extra={"correlation_id": correlation_id},
        )
        checks["database"] = "unavailable"

    overall_ok = all(value == "ok" for value in checks.values())
    return JSONResponse(
        status_code=status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "ok" if overall_ok else "unavailable", "checks": checks},
    )
