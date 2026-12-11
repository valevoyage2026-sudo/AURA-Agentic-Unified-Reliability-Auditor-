"""Tenant isolation in retrieval: one organization must never read another organization's evidence."""
from unittest.mock import MagicMock

from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct

from app.graph.workflow import retrieve_node
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.knowledge_graph import GraphRetriever
from app.retrieval.vector_store import VectorRetriever
from app.schemas.schemas import AuraState, Claim

VEC = [1.0] + [0.0] * 383


def _store() -> VectorRetriever:
    """Real (in-memory) Qdrant holding one near-identical passage for each of two organizations."""
    r = VectorRetriever(collection_name="iso_test")
    r._client = QdrantClient(":memory:")
    assert r.ensure_collection()
    r._client.upsert("iso_test", points=[
        PointStruct(id=1, vector=VEC, payload={"org_id": "org_a", "source_id": "a_doc", "text": "A secret", "source_trust_tier": 1}),
        PointStruct(id=2, vector=VEC, payload={"org_id": "org_b", "source_id": "b_doc", "text": "B secret", "source_trust_tier": 1}),
        PointStruct(id=3, vector=VEC, payload={"source_id": "legacy", "text": "no owner", "source_trust_tier": 1}),
    ])
    return r


def _ids(evidence):
    return {e.source_id for e in evidence}


def test_vector_search_returns_only_own_org():
    r = _store()
    assert _ids(r.search(VEC, "q", org_id="org_a", min_similarity=0.1)) == {"a_doc"}
    assert _ids(r.search(VEC, "q", org_id="org_b", min_similarity=0.1)) == {"b_doc"}


def test_vector_search_without_org_reads_nothing():
    r = _store()
    assert r.search(VEC, "q", org_id=None, min_similarity=0.1) == []
    assert r.search(VEC, "q", org_id="", min_similarity=0.1) == []


def test_vector_search_unknown_org_reads_nothing():
    assert _store().search(VEC, "q", org_id="org_c", min_similarity=0.1) == []


def test_vector_search_drops_foreign_hits_even_if_filter_failed():
    """Defence in depth: a hit owned by another org (or by nobody) is discarded."""
    foreign, unowned = MagicMock(), MagicMock()
    foreign.id, foreign.score, foreign.payload = "f", 0.9, {"org_id": "org_b", "source_id": "b_doc", "text": "x"}
    unowned.id, unowned.score, unowned.payload = "u", 0.9, {"source_id": "legacy", "text": "x"}
    client = MagicMock()
    client.search.return_value = [foreign, unowned]
    r = VectorRetriever()
    r._client = client
    assert r.search(VEC, "q", org_id="org_a") == []


def test_graph_lookup_is_scoped_by_org():
    g = GraphRetriever()
    g.add_relation(org_id="org_a", subject="CS 101", relation="PREREQUISITE_FOR", obj="CS 201", source_id="a_edge")
    g.add_relation(org_id="org_b", subject="CS 101", relation="PREREQUISITE_FOR", obj="CS 999", source_id="b_edge")
    assert _ids(g.lookup(["CS 101"], org_id="org_a")) == {"a_edge"}
    assert _ids(g.lookup(["CS 101"], org_id="org_b")) == {"b_edge"}
    assert g.lookup(["CS 101"], org_id="org_c") == []


def test_graph_lookup_without_org_reads_nothing():
    g = GraphRetriever()
    g.add_relation(org_id="org_a", subject="CS 101", relation="PREREQUISITE_FOR", obj="CS 201")
    assert g.lookup(["CS 101"]) == []
    assert g.lookup(["CS 101"], org_id="") == []


def test_graph_has_no_builtin_relations_and_requires_org_to_write():
    g = GraphRetriever()
    assert g._relations == []
    try:
        g.add_relation(org_id="", subject="x", relation="R", obj="y")
    except ValueError:
        return
    raise AssertionError("add_relation must reject an empty org_id")


def test_hybrid_retriever_without_org_touches_no_store():
    vec, graph = MagicMock(), MagicMock()
    res = HybridRetriever(vector_retriever=vec, graph_retriever=graph).retrieve(query_text="CS 101 prerequisite")
    assert res["evidence"] == []
    vec.semantic_search.assert_not_called()
    vec.search.assert_not_called()
    graph.graph_lookup.assert_not_called()


def test_hybrid_retriever_passes_org_to_both_stores():
    vec, graph = MagicMock(), MagicMock()
    vec.client = MagicMock()
    vec.semantic_search.return_value, graph.graph_lookup.return_value = [], []
    HybridRetriever(vector_retriever=vec, graph_retriever=graph).retrieve(
        query_text="CS 101", org_id="org_a", entities=["CS 101"])
    assert vec.semantic_search.call_args.kwargs["org_id"] == "org_a"
    assert graph.graph_lookup.call_args.kwargs["org_id"] == "org_a"


def test_pipeline_retrieve_node_uses_state_org(monkeypatch):
    seen = []

    class Spy:
        def retrieve(self, query_text, **kw):
            seen.append(kw.get("org_id"))
            return {"evidence": []}

    monkeypatch.setattr("app.graph.workflow.HybridRetriever", Spy)
    claims = [Claim(id="c1", text="CS 101 is required.", type="factual-atomic", char_span=(0, 19))]
    retrieve_node(AuraState(original_text="CS 101 is required.", claims=claims, org_id="org_a"))
    retrieve_node(AuraState(original_text="CS 101 is required.", claims=claims))
    assert seen == ["org_a", ""]


def test_pipeline_uses_only_own_org_policies(monkeypatch):
    from app.core.compliance_service import compliance_service
    from app.schemas.schemas import DocumentIngestRequest

    class NoStores:
        def retrieve(self, query_text, **kw):
            return {"evidence": []}

    monkeypatch.setattr("app.graph.workflow.HybridRetriever", NoStores)
    for org, fee in (("pol_org_a", "$5"), ("pol_org_b", "$50")):
        compliance_service.ingest_document(
            DocumentIngestRequest(title=f"Fines {org}", content=f"Library fines are {fee} per day.", domain="academic"),
            org_id=org)

    text = "Library fines are $5 per day."
    claims = [Claim(id="c1", text=text, type="factual-atomic", char_span=(0, len(text)))]

    def run(org):
        out = retrieve_node(AuraState(original_text=text, claims=claims, org_id=org))
        return out["evidence"]["c1"]

    own = run("pol_org_a")
    assert own and all(e.source_id.startswith("pol_org_a__") for e in own)
    assert all("$50" not in e.text for e in own)
    assert run("pol_org_b") and all(e.source_id.startswith("pol_org_b__") for e in run("pol_org_b"))
    assert run("") == []
    assert run("pol_org_c") == []
