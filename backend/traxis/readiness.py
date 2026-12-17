"""Read-only release probes. Keep liveness independent of downstream services."""
import os
from pathlib import Path
from threading import Lock
from time import monotonic

from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

HEADS = set(ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations")).get_heads())
BUILD = os.getenv("RENDER_GIT_COMMIT") or os.getenv("TRAXIS_BUILD_SHA", "local")


class Readiness:
    def __init__(self, engine, store):
        self.engine, self.store = engine, store
        self.lock = Lock()
        self.expires = 0
        self.status = "starting"

    def probe(self):
        with self.lock:
            if monotonic() >= self.expires:
                self.status = self.check()
                self.expires = monotonic() + 10
            return {"status": self.status, "build": BUILD}

    def check(self):
        try:
            with self.engine.connect() as connection:
                current = set(MigrationContext.configure(connection).get_current_heads())
                if current != HEADS:
                    return "schema_migration_required"
        except SQLAlchemyError:
            return "database_unavailable"
        try:
            self.store.check_private_bucket()
        except (HTTPException, ValueError):
            return "private_storage_unavailable"
        return "ready"
