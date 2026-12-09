import pytest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.db import session as db_session
from app.main import app


def test_production_refuses_memory_fallback():
    with patch.object(db_session.settings, "ENVIRONMENT", "production"), \
         patch.object(db_session.settings, "DATABASE_URL", "postgresql://x:y@127.0.0.1:1/none"):
        with pytest.raises(RuntimeError):
            db_session.get_engine()


def test_health_reports_storage_mode():
    body = TestClient(app).get("/health").json()
    assert body["status"] == "healthy"
    assert isinstance(body["persistent_storage"], bool)
