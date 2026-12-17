from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from traxis.readiness import HEADS, Readiness


class TestReadiness(TestCase):
    def test_failures_are_actionable_and_sanitized(self):
        engine, store = Mock(), Mock()
        engine.connect.side_effect = SQLAlchemyError("secret")
        self.assertEqual(Readiness(engine, store).check(), "database_unavailable")
        engine.connect.side_effect = None
        engine.connect.return_value = nullcontext(Mock())
        with patch("traxis.readiness.MigrationContext.configure") as context:
            context.return_value.get_current_heads.return_value = ["old"]
            self.assertEqual(Readiness(engine, store).check(), "schema_migration_required")
            context.return_value.get_current_heads.return_value = HEADS
            store.check_private_bucket.side_effect = HTTPException(503)
            self.assertEqual(Readiness(engine, store).check(), "private_storage_unavailable")
            store.check_private_bucket.side_effect = None
            self.assertEqual(Readiness(engine, store).check(), "ready")
