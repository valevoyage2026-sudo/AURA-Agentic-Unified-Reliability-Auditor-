"""Optional cross-encoder rerank of the best retrieval candidates (fastembed, local ONNX; never downloads unless enabled)."""
import logging
from pathlib import Path
from typing import List, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)
_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "rerank"
_model = None
_failed = False


def rerank(query: str, passages: List[str]) -> Optional[List[float]]:
    """One relevance score per passage, or None when the reranker is off or unavailable (callers keep their order)."""
    global _model, _failed
    if not settings.RERANK_MODEL or _failed or len(passages) < 2:
        return None
    try:
        if _model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            _model = TextCrossEncoder(settings.RERANK_MODEL, cache_dir=str(_CACHE))
        return [float(x) for x in _model.rerank(query, passages)]
    except Exception as err:  # degrade to the fused order, never fail retrieval
        _failed = True
        logger.warning(f"Reranker unavailable, using fused order: {err}")
        return None
