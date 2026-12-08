from alembic import context
from sqlalchemy.exc import OperationalError

from traxis.config import ConfigError, database_url, db_engine
from traxis.db import Base


def run():
    if context.is_offline_mode():
        context.configure(dialect_name=database_url().get_backend_name(), target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = db_engine()
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata, include_schemas=True)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


try:
    run()
except ConfigError as error:
    raise SystemExit(str(error)) from None
except OperationalError:
    raise SystemExit("PostgreSQL migration connection failed. Check DATABASE_URL and network access.") from None
