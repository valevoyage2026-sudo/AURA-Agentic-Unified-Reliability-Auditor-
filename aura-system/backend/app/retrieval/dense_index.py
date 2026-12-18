"""
Dense policy-segment index: Ollama embeddings stored in Qdrant, always filtered by org_id.
Every method degrades to "no dense results" (never raises) so retrieval falls back to BM25 alone.
BM25 itself stays in process (compliance_service) and is fused with these hits by RRF.
"""

import logging
import uuid
from typing import Dict, List, Optional, Sequence, Tuple

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, FieldCondition, Filter, MatchValue, PayloadSchemaType, PointStruct, VectorParams,
)

from app.core.config import settings
from app.core.llm import llm_client

logger = logging.getLogger(__name__)

# nomic-embed-text expects a task prefix on each side.
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "
_EMBED_BATCH = 32


def point_id(doc_id: str, seg_index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}#{seg_index}"))


class DenseIndex:
    def __init__(self) -> None:
        self._client: Optional[QdrantClient] = None
        self._ready = False

    @property
    def enabled(self) -> bool:
        return bool(settings.DENSE_RETRIEVAL)

    @property
    def client(self) -> Optional[QdrantClient]:
        if self._client is None:
            try:
                self._client = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT, timeout=5.0)
            except Exception as err:
                logger.warning(f"Qdrant unavailable: {err}")
        return self._client

    def _ensure(self, size: int) -> bool:
        if self._ready:
            return True
        c = self.client
        if c is None:
            return False
        try:
            name = settings.QDRANT_SEGMENT_COLLECTION
            if name not in [x.name for x in c.get_collections().collections]:
                c.create_collection(name, vectors_config=VectorParams(size=size, distance=Distance.COSINE))
            c.create_payload_index(name, "org_id", PayloadSchemaType.KEYWORD)
            c.create_payload_index(name, "doc_id", PayloadSchemaType.KEYWORD)
            self._ready = True
        except Exception as err:
            logger.warning(f"Qdrant collection setup failed: {err}")
        return self._ready

    def _doc_filter(self, doc_id: str, org_id: str) -> Filter:
        return Filter(must=[FieldCondition(key="org_id", match=MatchValue(value=org_id)),
                            FieldCondition(key="doc_id", match=MatchValue(value=doc_id))])

    def has_document(self, doc_id: str, org_id: str) -> bool:
        c = self.client
        if not (self.enabled and c) or not self._ready and not self._probe():
            return False
        try:
            return c.count(settings.QDRANT_SEGMENT_COLLECTION, count_filter=self._doc_filter(doc_id, org_id),
                           exact=False).count > 0
        except Exception:
            return False

    def _probe(self) -> bool:
        """Mark ready when the collection already exists (its size is fixed at creation)."""
        c = self.client
        try:
            if c and settings.QDRANT_SEGMENT_COLLECTION in [x.name for x in c.get_collections().collections]:
                self._ready = True
        except Exception:
            pass
        return self._ready

    def delete_document(self, doc_id: str, org_id: str) -> None:
        c = self.client
        if not (self.enabled and c and (self._ready or self._probe())):
            return
        try:
            c.delete(settings.QDRANT_SEGMENT_COLLECTION, points_selector=self._doc_filter(doc_id, org_id))
        except Exception as err:
            logger.warning(f"Dense delete failed for {doc_id}: {err}")

    def index_document(self, doc_id: str, org_id: str, segments: Sequence[str], payload: Dict) -> bool:
        """Replaces all points of one document. `payload` carries tier, category_id, domain, timestamp."""
        if not self.enabled or not segments:
            return False
        vectors: List[List[float]] = []
        for i in range(0, len(segments), _EMBED_BATCH):
            part = llm_client.embed([DOC_PREFIX + s for s in segments[i:i + _EMBED_BATCH]])
            if not part:
                return False
            vectors.extend(part)
        if not self._ensure(len(vectors[0])):
            return False
        try:
            self.delete_document(doc_id, org_id)
            points = [
                PointStruct(id=point_id(doc_id, i), vector=v,
                            payload={**payload, "org_id": org_id, "doc_id": doc_id, "seg_index": i, "text": segments[i]})
                for i, v in enumerate(vectors)
            ]
            self.client.upsert(settings.QDRANT_SEGMENT_COLLECTION, points=points)
            return True
        except Exception as err:
            logger.warning(f"Dense indexing failed for {doc_id}: {err}")
            return False

    def search(self, query: str, org_id: str, limit: int = 20) -> List[Tuple[str, str, float]]:
        """(doc_id, segment_text, cosine) for one organization, best first. [] when unavailable."""
        c = self.client
        if not (self.enabled and org_id and c and (self._ready or self._probe())):
            return []
        vec = llm_client.embed([QUERY_PREFIX + query])
        if not vec:
            return []
        try:
            res = c.query_points(
                settings.QDRANT_SEGMENT_COLLECTION, query=vec[0], limit=limit,
                query_filter=Filter(must=[FieldCondition(key="org_id", match=MatchValue(value=org_id))]),
            ).points
            return [(p.payload["doc_id"], p.payload["text"], float(p.score))
                    for p in res if (p.payload or {}).get("org_id") == org_id]
        except Exception as err:
            logger.warning(f"Dense search failed: {err}")
            return []


dense_index = DenseIndex()
