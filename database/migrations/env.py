import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context

# Make the FastAPI app's "app" package importable (apps/api is the sibling
# directory that owns the models, per the FLOW.md §11 repo layout).
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "api"))

from app.core.config import get_settings  # noqa: E402
from app.core.db import Base  # noqa: E402
from app import models  # noqa: E402,F401  (imported for side effect: registers all models on Base.metadata)

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# set_main_option() writes through to a raw configparser section, whose
# BasicInterpolation treats any literal "%" as the start of a %(...)s
# reference and raises - a real DATABASE_URL routinely contains one (a
# URL-encoded special character in the password, e.g. "%21" for "!").
# Escaping to "%%" is configparser's own documented way to represent a
# literal percent sign; this changes nothing about the URL alembic
# actually connects with, only how it survives this one config.set call.
config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))

target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    Reuses the app's own engine (app.core.db.engine) rather than building a
    fresh one from the ini/url here. This matters for Azure SQL: that
    engine already has the managed-identity access-token "do_connect"
    listener attached (app/core/db.py) - a bare engine_from_config(url)
    would connect with no credential at all and fail. For SQLite this is
    exactly the same engine the app itself uses, so behavior is unchanged.
    """
    from app.core.db import engine as connectable

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
