from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1 import admin as admin_router
from app.api.v1 import calendar as calendar_router
from app.api.v1 import dashboard as dashboard_router
from app.api.v1 import data_explorer as data_explorer_router
from app.api.v1 import dev as dev_router
from app.api.v1 import leave as leave_router
from app.api.v1 import me as me_router
from app.api.v1 import public_config as public_config_router
from app.api.v1 import staff as staff_router
from app.core.config import get_settings
from app.core.db import get_db
from app.core.middleware import CorrelationIdMiddleware

settings = get_settings()

app = FastAPI(title="Diji Customer Portal API", version="0.1.0")

app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _json_safe_validation_errors(exc: RequestValidationError) -> list[dict]:
    """
    Pydantic's raw error() dicts can carry a non-JSON-serializable object
    in ctx["error"] - specifically, the actual exception instance a
    custom `field_validator` raised (e.g. `raise ValueError("...")`),
    which json.dumps cannot encode. Every other error field is already a
    plain str/int, so only ctx["error"] needs stringifying.
    """
    errors = []
    for error in exc.errors():
        error = dict(error)
        ctx = error.get("ctx")
        if isinstance(ctx, dict) and "error" in ctx:
            error["ctx"] = {**ctx, "error": str(ctx["error"])}
        errors.append(error)
    return errors


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc: RequestValidationError):
    """Consistent {"detail": "...", "errors": [...]} shape for every 422, instead of FastAPI's bare errors list."""
    return JSONResponse(
        status_code=422,
        content={"detail": "Request validation failed", "errors": _json_safe_validation_errors(exc)},
    )


app.include_router(me_router.router, prefix="/api/v1")
app.include_router(staff_router.router, prefix="/api/v1")
app.include_router(admin_router.router, prefix="/api/v1")
app.include_router(data_explorer_router.router, prefix="/api/v1")
app.include_router(dashboard_router.router, prefix="/api/v1")
app.include_router(calendar_router.router, prefix="/api/v1")
app.include_router(leave_router.router, prefix="/api/v1")
app.include_router(public_config_router.router, prefix="/api/v1")
app.include_router(dev_router.router, prefix="/api/v1")


@app.get("/health/live")
def health_live():
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "database_unreachable", "detail": str(exc)},
        )
    return {"status": "ready"}
