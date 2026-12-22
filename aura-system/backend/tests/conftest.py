import pytest

from app.core.config import settings
from app.core.rate_limit import limiter


@pytest.fixture(autouse=True)
def _short_upload_batch_window(monkeypatch):
    """Production waits a few seconds for more files; tests don't need to."""
    monkeypatch.setattr(settings, "UPLOAD_BATCH_WINDOW_SECONDS", 0.05)


@pytest.fixture(autouse=True)
def _no_dense_index(monkeypatch):
    """Unit tests run on BM25 alone; no embeddings, no writes to the real Qdrant."""
    monkeypatch.setattr(settings, "DENSE_RETRIEVAL", False)
    monkeypatch.setattr(settings, "RERANK_MODEL", "")


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Counters are global; every test starts with a clean slate."""
    limiter.reset()
    yield
    limiter.reset()
