from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings
from app.services.sync.db_retry import call_with_db_resume_retry

# Token scope Azure SQL expects when authenticating via Entra ID / managed
# identity (this is a fixed, documented Azure resource ID - not a secret).
_AZURE_SQL_TOKEN_SCOPE = "https://database.windows.net/.default"

# pyodbc connection-attribute key for "pass this access token instead of a
# uid/pwd" (see Microsoft's pyodbc + Azure AD access token docs). Value is
# fixed by the ODBC driver, not something we choose.
_SQL_COPT_SS_ACCESS_TOKEN = 1256


class Base(DeclarativeBase):
    pass


def _is_mssql_url(database_url: str) -> bool:
    return database_url.startswith("mssql")


def _encode_access_token(token: str) -> bytes:
    """
    pyodbc's SQL_COPT_SS_ACCESS_TOKEN expects the token as a specifically
    packed byte string (UTF-16-LE, each 2-byte code unit preceded by its
    own 4-byte little-endian length prefix per the struct pyodbc/ODBC
    Driver 18 requires) - this is Microsoft's documented format, not
    something SQLAlchemy or pyodbc constructs for us.
    """
    token_bytes = token.encode("utf-16-le")
    return b"".join([bytes([b, 0, 0, 0]) for b in token_bytes])


def _attach_azure_sql_token_listener(engine: Engine) -> None:
    """
    Wires managed-identity authentication into every new physical pyodbc
    connection this engine opens - no SQL username/password anywhere.

    Registered on the "do_connect" event (not run once at import/startup):
    DefaultAzureCredential caches and refreshes its own token internally,
    so calling get_token() here is cheap and guarantees pooled connections
    and reconnects after a drop always present a fresh, non-expired token.
    Do not build a separate token cache on top of this - that would just
    duplicate (and risk fighting) the credential's own cache.
    """
    from azure.identity import DefaultAzureCredential

    credential = DefaultAzureCredential()

    @event.listens_for(engine, "do_connect")
    def _provide_access_token(dialect, conn_rec, cargs, cparams):
        token = credential.get_token(_AZURE_SQL_TOKEN_SCOPE)
        cparams["attrs_before"] = {
            **cparams.get("attrs_before", {}),
            _SQL_COPT_SS_ACCESS_TOKEN: _encode_access_token(token.token),
        }


def _attach_connect_resume_retry(engine: Engine) -> None:
    """
    Wraps every physical connection this engine opens with the same
    bounded retry+backoff already proven for the scheduled BambooHR sync
    (app/services/sync/db_retry.py) - confirmed-transient Azure SQL
    serverless auto-pause/resume errors only (40613, HYT00).

    Without this, whichever request happens to be first to hit a
    cold-resuming database - not just the scheduler, any endpoint using
    get_db() - surfaces a raw 500 instead of transparently waiting the
    few seconds a resume actually takes (confirmed live: /api/v1/me and
    /api/v1/staff both 500'd this way in Dev).

    Registered on "do_connect" like the token listener above: returning a
    connection object from a do_connect listener short-circuits
    SQLAlchemy's own dialect.connect() call, so this must call the DBAPI
    connect itself. If the token listener is also attached, it runs first
    (registration order) and only mutates cparams, so this still sees the
    token already in place.
    """

    @event.listens_for(engine, "do_connect")
    def _connect_with_retry(dialect, conn_rec, cargs, cparams):
        return call_with_db_resume_retry(lambda: dialect.dbapi.connect(*cargs, **cparams))


def _make_engine():
    settings = get_settings()
    database_url = settings.database_url
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    # Default pool_size=5/max_overflow=10 (SQLAlchemy's defaults) was too
    # small for a single page of the Assigned Team table: opening a
    # StaffTable page fires one photo request per visible row (up to the
    # page size) essentially simultaneously, each needing its own pooled
    # connection - live in Dev this pushed straight into overflow and
    # some of those connections landed while Azure SQL was still
    # stabilizing after a serverless resume (see db_retry.py's 08001
    # entry). Sized for one full page of concurrent photo lookups plus
    # normal request traffic, not for large-scale prod concurrency.
    pool_kwargs = {"pool_size": 15, "max_overflow": 15} if _is_mssql_url(database_url) else {}
    engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True, **pool_kwargs)
    if _is_mssql_url(database_url):
        # A URL carrying its own username (SQL auth, e.g. "mssql+pyodbc://user:pw@host/db")
        # authenticates via UID/PWD in the ODBC connection string - attaching an access
        # token on top of that is what the driver rejects with "Cannot use Access Token
        # with ... User, Password" (FA005). Only attach the token when there's no
        # username, i.e. the URL is relying on managed-identity/Entra auth instead.
        if not engine.url.username:
            _attach_azure_sql_token_listener(engine)
        _attach_connect_resume_retry(engine)
    return engine


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
