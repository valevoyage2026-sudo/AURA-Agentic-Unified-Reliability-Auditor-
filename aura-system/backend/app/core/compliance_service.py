"""
Enterprise Compliance Service for AURA Auditor.
Handles high-stakes document ingestion, domain-profile compliance evaluation,
cryptographic audit trail hash generation, and compliance certificate exporting.
"""

import hashlib
import math
import json
import uuid
import urllib.parse
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Callable

from app.schemas.schemas import (
    DomainProfile,
    DocumentIngestRequest,
    DocumentIngestResponse,
    DocumentListItem,
    DocumentListResponse,
    DeleteDocumentResponse,
    SyncCampusDocsResponse,
    AuditReportListItem,
    AuditReportsListResponse,
    CampusMetricsResponse,
    AuditReportRequest,
    ComplianceAuditReport,
    AuditExportRequest,
    AuditExportResponse,
    LinkIngestRequest,
    PipelineConfig,
    AuraState,
    Claim,
    Evidence,
    VerificationResult,
    ReliabilityReport
)
from app.graph.planner import decompose_claims, is_prompt_injection
from app.agents.fact_agent import FactVerificationAgent
from app.agents.citation_agent import CitationVerificationAgent
from app.agents.logic_agent import ContradictionAgent
from app.agents.evaluator_agent import EvaluatorAgent
from app.agents.skills import content_terms, extract_course_codes, extract_values, split_segments, is_degraded
from app.db.session import SessionLocal, init_db
import logging
import os
import re
import sys
from app.core.config import settings

MIN_RETRIEVAL_SCORE = 0.35  # lowest BM25 score (0..1) at which a passage is shown to the verifier
from app.db.models import IngestedDocumentDB, ComplianceAuditReportDB, DEFAULT_ORG_ID
from app.db import crud as db_crud

logger = logging.getLogger(__name__)
from app.retrieval.vector_store import VectorRetriever
from app.retrieval.dense_index import dense_index
from app.retrieval.reranker import rerank as rerank_scores

# Initialize PostgreSQL tables on startup if database is available
try:
    init_db()
except Exception:
    pass

# Initialize VectorRetriever for Qdrant storage
vector_retriever = VectorRetriever()

# In-memory compliance audit report storage for fallback trace lookup & certificate generation
COMPLIANCE_AUDIT_STORE: Dict[str, ComplianceAuditReport] = {}
INGESTED_DOCUMENTS_STORE: Dict[str, Dict[str, Any]] = {}

# Global active agent pipeline configuration instance
PIPELINE_CONFIGS: Dict[str, PipelineConfig] = {}  # one configuration per organization


def _scoped_doc_id(base_id: str, org_id: str) -> str:
    """Document ids are unique per organization; the default org keeps the plain id."""
    return base_id if org_id == DEFAULT_ORG_ID else f"{org_id}__{base_id}"


def _org_documents(org_id: str) -> Dict[str, Dict[str, Any]]:
    """Documents that belong to one organization. Nothing is shared between organizations."""
    return {k: d for k, d in INGESTED_DOCUMENTS_STORE.items() if d.get("org_id", DEFAULT_ORG_ID) == org_id}


_VOCAB_CACHE: Dict[str, tuple] = {}


def _library_vocab(org_id: str) -> set:
    """Every content term in one organization's policies (cached until its documents change)."""
    docs = _org_documents(org_id)
    key = tuple(sorted((d["doc_id"], len(d.get("content") or "")) for d in docs.values()))
    cached = _VOCAB_CACHE.get(org_id)
    if cached and cached[0] == key:
        return cached[1]
    vocab: set = set()
    for d in docs.values():
        vocab |= content_terms(f"{d.get('title') or ''} {d.get('content') or ''}")
    _VOCAB_CACHE[org_id] = (key, vocab)
    return vocab


def _outside_library(claim_text: str, org_id: str) -> List[str]:
    """
    Words that make a claim about something the policy library never mentions, or [] when it is in scope.
    Two unseen content words, or one unseen acronym / course code, is enough ("MBA", "parking ticket"): such a
    claim can be neither confirmed nor contradicted by policies that do not talk about its subject.
    """
    vocab = _library_vocab(org_id)
    if not vocab:
        return []
    unseen = sorted(t for t in content_terms(claim_text) if t not in vocab and not t.isdigit() and len(t) > 2)
    special = {m.lower() for m in re.findall(r"\b[A-Z]{3,}\b", claim_text)} | extract_course_codes(claim_text)
    strong = [t for t in unseen if t in special]
    return unseen if (len(unseen) >= 2 or strong) else []


_MONTH_RE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d", re.IGNORECASE)


def _is_header_like(seg: str) -> bool:
    """A short label or table header line: few words, no sentence punctuation, mostly non-numeric."""
    words = seg.split()
    if _MONTH_RE.search(seg):
        return False  # a dated line is a timeline row, not a header
    if not 2 <= len(words) <= 12 or seg.rstrip()[-1] in ".,;:" or seg[0].islower():
        return False
    if sum(any(ch.isdigit() for ch in w) for w in words) / len(words) >= 0.4:
        return False
    alpha = [w for w in words if w[0].isalpha()]
    return len(alpha) > 0 and sum(w[0].isupper() for w in alpha) >= 0.3 * len(alpha)  # headers are capitalised


def _doc_segments(doc: Dict[str, Any]) -> List[str]:
    """
    Retrievable segments of a policy, in order, each prefixed with its document title and the nearest
    preceding header line, so a table row such as "Week 3 ... 60%" keeps its column meaning.
    Injection-carrying passages are never served or indexed.
    """
    out: List[str] = []
    title = doc.get("title") or ""
    for chunk in doc["chunks"]:
        header = ""
        for seg in split_segments(chunk):
            if is_prompt_injection(seg) or len(seg) < 4:
                continue  # also drops stray page numbers
            if _is_header_like(seg):
                header = seg
                out.append(f"{title} | {seg}" if title else seg)
            else:
                ctx = " | ".join(x for x in (title, header) if x)
                out.append(f"{ctx}: {seg}" if ctx else seg)
    return out


def _original_text(text: str, chunks: List[str]) -> str:
    """Strips the title/header prefix added by _doc_segments: the longest suffix found in the policy text."""
    # Only the first separators can belong to the "title | header: " prefix; later ones are table cells.
    cuts = [0] + [m.end() for m in re.finditer(r"\| |: ", text)][:2]
    for cut in cuts:
        if any(text[cut:] in c for c in chunks):
            return text[cut:]
    return text


def _index_dense(doc: Dict[str, Any]) -> bool:
    segs = _doc_segments(doc)
    return dense_index.index_document(doc["doc_id"], doc.get("org_id", DEFAULT_ORG_ID), segs, {})


def reindex_missing_documents() -> int:
    """Embeds policies that have no points in the dense index yet (after a restart or a first run)."""
    done = 0
    if not dense_index.enabled:
        return done
    for doc in list(INGESTED_DOCUMENTS_STORE.values()):
        if not dense_index.has_document(doc["doc_id"], doc.get("org_id", DEFAULT_ORG_ID)):
            done += int(_index_dense(doc))
    return done


def _load_campus_docs(org_id: str = DEFAULT_ORG_ID):
    """Loads user-dropped .md/.txt files from data/campus_docs into one organization's policy library."""
    from pathlib import Path
    try:
        campus_dir = Path(__file__).resolve().parent.parent.parent / "data" / "campus_docs"
        if campus_dir.is_dir():
            for f in campus_dir.glob("*"):
                if f.is_file() and f.suffix.lower() in (".md", ".txt"):
                    text = f.read_text(encoding="utf-8", errors="ignore").strip()
                    if text:
                        doc_hash = hashlib.sha256(f"{f.stem}:{text[:80]}".encode('utf-8')).hexdigest()[:12]
                        doc_id = _scoped_doc_id(f"doc_academic_{doc_hash}", org_id)
                        raw_chunks = [p.strip() for p in text.split('\n\n') if p.strip()] or [text]
                        INGESTED_DOCUMENTS_STORE[doc_id] = {
                            "doc_id": doc_id,
                            "org_id": org_id,
                            "title": f.stem.replace('_', ' ').title(),
                            "domain": "academic",
                            "content": text,
                            "chunks": raw_chunks,
                            "source_trust_tier": 1,
                            "metadata": {"source": "data/campus_docs", "filename": f.name},
                            "timestamp": datetime.now(timezone.utc).isoformat()
                        }
    except Exception:
        pass

def load_state_from_db() -> Dict[str, int]:
    """
    Restores policies and audit reports from the audit store into the in-memory caches,
    so a restart does not lose them. The review queue is derived from the reports and the
    persisted reviewer decisions, so it is restored too. No-op on the in-memory SQLite fallback.
    """
    from app.db.session import PERSISTENT
    loaded = {"policies": 0, "reports": 0}
    if not PERSISTENT or SessionLocal is None:
        return loaded
    db = SessionLocal()
    try:
        for row in db.query(IngestedDocumentDB).all():
            INGESTED_DOCUMENTS_STORE[row.doc_id] = {
                "doc_id": row.doc_id,
                "org_id": row.org_id,
                "title": row.title,
                "domain": row.domain,
                "content": row.content,
                "chunks": row.chunks,
                "source_trust_tier": row.source_trust_tier,
                "metadata": row.metadata_json or {},
                "timestamp": row.timestamp,
            }
            loaded["policies"] += 1
        for row in db.query(ComplianceAuditReportDB).all():
            org_docs = _org_documents(row.org_id)
            versions = row.policy_versions or {}
            COMPLIANCE_AUDIT_STORE[row.trace_id] = ComplianceAuditReport(
                trace_id=row.trace_id,
                document_title=row.document_title,
                domain=row.domain,
                overall_score=row.overall_score,
                bucket=row.bucket,
                total_claims=row.total_claims,
                reliable_claims_count=row.reliable_claims_count,
                borderline_claims_count=row.borderline_claims_count,
                unreliable_claims_count=row.unreliable_claims_count,
                claims_breakdown=row.claims_breakdown,
                audit_hash=row.audit_hash,
                timestamp=row.timestamp,
                org_id=row.org_id,
                policy_versions=versions,
                referenced_documents=ComplianceAuditService._referenced_documents(
                    row.claims_breakdown, org_docs, versions),
            )
            loaded["reports"] += 1
    except Exception as err:
        logger.warning(f"Could not restore state from the audit store: {err}")
    finally:
        db.close()
    logger.info(f"Restored {loaded['policies']} policies and {loaded['reports']} reports from the audit store.")
    return loaded





_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_TEXT_DATE_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2}),?\s+(20\d{2})\b",
    re.IGNORECASE,
)
_MONTH_NUM = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


_AS_OF_PREFIX_RE = re.compile(r"\b(?:as of|effective(?: on)?|since)\s+", re.IGNORECASE)


def _extract_claim_date(text: str) -> Optional[str]:
    """
    The date a claim is stated "as of" (YYYY-MM-DD), used to pick which policy version was in force.
    Only dates introduced by "as of", "effective" or "since" count: any other date in a claim is a
    value to verify (the answer), not a reason to hide the policy that states it.
    """
    m = _AS_OF_PREFIX_RE.search(text)
    return _extract_claim_date_raw(text[m.end():]) if m else None


def _extract_claim_date_raw(text: str) -> Optional[str]:
    """First calendar date in `text` as YYYY-MM-DD (ISO or 'Month D, YYYY')."""
    m_iso = _ISO_DATE_RE.search(text)
    if m_iso:
        return m_iso.group(1)
    m_txt = _TEXT_DATE_RE.search(text)
    if m_txt:
        mon = _MONTH_NUM[m_txt.group(1)[:3].lower()]
        day = int(m_txt.group(2))
        year = int(m_txt.group(3))
        if 1 <= day <= 31:
            return f"{year:04d}-{mon:02d}-{day:02d}"
    return None


_POLICY_EFFECTIVE_RE = re.compile(r"\beffective(?:\s+date)?\s*[:\-]?\s*(?=[A-Za-z]{3,9}\.?\s+\d|20\d{2}-)", re.IGNORECASE)


def _effective_date_from_text(content: str) -> Optional[str]:
    """The policy's own 'Effective: August 1, 2026' header (first 2,000 characters), as YYYY-MM-DD."""
    head = content[:2000]
    m = _POLICY_EFFECTIVE_RE.search(head)
    return _extract_claim_date_raw(head[m.end():]) if m else None


class ComplianceAuditService:
    """
    Service layer providing document ingestion, high-stakes report compliance auditing,
    domain profile application, and cryptographic compliance audit export.
    """

    def get_pipeline_config(self, org_id: str) -> PipelineConfig:
        """Returns one organization's pipeline configuration (defaults if it never set one)."""
        return PIPELINE_CONFIGS.get(org_id) or PipelineConfig()

    def update_pipeline_config(self, config: PipelineConfig, org_id: str) -> PipelineConfig:
        """Updates one organization's pipeline configuration; other organizations are unaffected."""
        PIPELINE_CONFIGS[org_id] = config
        return config

    def ingest_link(self, request: LinkIngestRequest, org_id: str = DEFAULT_ORG_ID) -> DocumentIngestResponse:
        """Ingests external URL or regulatory reference link into knowledge repository."""
        doc_hash = hashlib.sha256(request.url.encode('utf-8')).hexdigest()[:12]
        doc_id = _scoped_doc_id(f"link_{request.domain}_{doc_hash}", org_id)
        title = request.title or f"Web Resource ({request.url})"
        content = f"Reference Link Resource: {request.url}. Registered web source for {request.domain} compliance audit."
        
        timestamp = datetime.now(timezone.utc).isoformat()
        INGESTED_DOCUMENTS_STORE[doc_id] = {
            "doc_id": doc_id,
            "org_id": org_id,
            "title": title,
            "domain": request.domain,
            "content": content,
            "chunks": [content],
            "source_trust_tier": request.source_trust_tier,
            "metadata": {"url": request.url, "type": "web_link"},
            "timestamp": timestamp
        }
        
        return DocumentIngestResponse(
            doc_id=doc_id,
            title=title,
            domain=request.domain,
            total_chunks=1,
            source_trust_tier=request.source_trust_tier,
            status="ingested_and_indexed",
            timestamp=timestamp
        )

    def ingest_document(self, request: DocumentIngestRequest, org_id: str = DEFAULT_ORG_ID) -> DocumentIngestResponse:
        """
        Parses and ingests a high-stakes report/document into the AURA knowledge repository.
        """
        doc_hash = hashlib.sha256(f"{request.title}:{request.content[:100]}".encode('utf-8')).hexdigest()[:12]
        doc_id = _scoped_doc_id(f"doc_{request.domain}_{doc_hash}", org_id)
        
        # Split into paragraph/clause chunks
        raw_chunks = [p.strip() for p in request.content.split('\n\n') if p.strip()]
        if not raw_chunks:
            raw_chunks = [request.content.strip()]
            
        timestamp = datetime.now(timezone.utc).isoformat()
        
        metadata = dict(request.metadata or {})
        if not metadata.get("effective_date"):
            eff = _effective_date_from_text(request.content)
            if eff:
                metadata["effective_date"] = eff  # the policy's own header; an uploader-set value always wins

        INGESTED_DOCUMENTS_STORE[doc_id] = {
            "doc_id": doc_id,
            "org_id": org_id,
            "title": request.title,
            "domain": request.domain,
            "content": request.content,
            "chunks": raw_chunks,
            "source_trust_tier": request.source_trust_tier,
            "metadata": metadata,
            "timestamp": timestamp
        }

        # 1. Persist to PostgreSQL Database if connected
        version = None
        if SessionLocal is not None:
            try:
                db = SessionLocal()
                db_doc = IngestedDocumentDB(
                    doc_id=doc_id,
                    org_id=org_id,
                    title=request.title,
                    domain=request.domain,
                    content=request.content,
                    chunks=raw_chunks,
                    source_trust_tier=request.source_trust_tier,
                    metadata_json=metadata,
                    timestamp=timestamp
                )
                db.merge(db_doc)
                db.commit()
                version = db_crud.record_policy_version(
                    db, doc_id=doc_id, title=request.title, content=request.content, org_id=org_id
                )
                db.close()
            except Exception as db_err:
                logger.warning(f"Policy persistence failed for {doc_id}: {db_err}")

        # 2. Dense index (best effort: BM25 retrieval still works if embeddings are unavailable)
        _index_dense(INGESTED_DOCUMENTS_STORE[doc_id])
        
        return DocumentIngestResponse(
            doc_id=doc_id,
            title=request.title,
            domain=request.domain,
            total_chunks=len(raw_chunks),
            source_trust_tier=request.source_trust_tier,
            status="ingested_and_indexed",
            timestamp=timestamp,
            version=version,
        )

    def ingest_documents(self, requests: List[DocumentIngestRequest], org_id: str = DEFAULT_ORG_ID) -> List[Any]:
        """Ingests several documents as one unit. Returns a result or an Exception per request, in order."""
        results: List[Any] = []
        for req in requests:
            try:
                results.append(self.ingest_document(req, org_id=org_id))
            except Exception as err:
                logger.warning(f"Batch ingest failed for '{req.title}': {err}")
                results.append(err)
        return results

    def _log_event(self, trace_id: str, org_id: str, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        """Persists a pipeline transition so a crashed run leaves a recoverable trace."""
        if SessionLocal is None:
            return
        try:
            db = SessionLocal()
            try:
                db_crud.log_trace(db, trace_id, event_type, {**(payload or {}), "org_id": org_id})
            finally:
                db.close()
        except Exception as err:
            logger.warning(f"Could not log {event_type} for {trace_id}: {err}")

    def _get_report(self, trace_id: str, org_id: str) -> Optional[ComplianceAuditReport]:
        """A report is visible only to the organization that created it."""
        report = COMPLIANCE_AUDIT_STORE.get(trace_id)
        if report is None or report.org_id != org_id:
            return None
        return report

    @staticmethod
    def _referenced_documents(claims_breakdown: List[Dict], org_docs: Dict[str, Dict[str, Any]], versions: Dict[str, int]) -> List[Dict[str, Any]]:
        """Policies this audit relied on, with their latest update date, so the user can re-check them."""
        used: Dict[str, Dict[str, Any]] = {}
        for claim in claims_breakdown:
            for ev in claim.get("evidence_details", []):
                doc_id = ev.get("source_id")
                doc = org_docs.get(doc_id)
                if not doc:
                    continue
                entry = used.setdefault(doc_id, {
                    "doc_id": doc_id,
                    "title": doc.get("title", doc_id),
                    "version": versions.get(doc_id),
                    "last_updated": doc.get("timestamp"),
                    "url": (doc.get("metadata") or {}).get("url"),
                    "statements_checked": 0,
                })
                entry["statements_checked"] += 1
        return sorted(used.values(), key=lambda d: d["statements_checked"], reverse=True)

    def _current_policy_versions(self, org_id: str) -> Dict[str, int]:
        """Active policy versions for an organization, recorded on every audit."""
        if SessionLocal is None:
            return {}
        try:
            db = SessionLocal()
            try:
                return db_crud.get_policy_versions(db, org_id)
            finally:
                db.close()
        except Exception as err:
            logger.warning(f"Could not read policy versions: {err}")
            return {}

    def find_policy_evidence(self, claim_text: str, org_id: str, domain: Optional[str] = None, limit: int = 3,
                             category_ids: Optional[List[str]] = None) -> List[Evidence]:
        """
        Best-matching passages from ONE organization's policy library for a claim.
        An empty org_id reads nothing. `domain` limits matching to that domain plus "general".
        """
        if not org_id:
            return []
        claim_terms = content_terms(claim_text)
        if not claim_terms:
            return []
        claim_vals = extract_values(claim_text)
        claim_date = _extract_claim_date(claim_text)
        org_docs = _org_documents(org_id)
        # Candidate segments from the org's policies (injection-carrying passages are never served).
        cands: List[tuple] = []
        for doc_id, doc in org_docs.items():
            if domain and doc["domain"] not in (domain, "general"):
                continue
            meta = doc.get("metadata") or {}
            if category_ids and meta.get("category_id") not in category_ids:
                continue
            eff = meta.get("effective_date")
            if claim_date and eff and claim_date < eff:
                continue  # not yet effective on the claimed date
            sup_by = meta.get("superseded_by")
            if sup_by:
                rep_eff = ((org_docs.get(sup_by) or {}).get("metadata") or {}).get("effective_date")
                if not (claim_date and rep_eff and claim_date < rep_eff):
                    continue  # replaced by a newer policy: never evidence
            for seg in _doc_segments(doc):
                cands.append((doc_id, seg, content_terms(seg), doc["source_trust_tier"], doc.get("timestamp")))
        if not cands:
            return []
        # BM25 over the candidates; divided by the sum of the claim terms' IDF so the score is 0..1.
        n = len(cands)
        avg_len = sum(len(c[2]) for c in cands) / n or 1.0
        k1, b = 1.5, 0.75
        idf = {}
        for t in claim_terms:
            df = sum(1 for c in cands if t in c[2])
            idf[t] = math.log(1 + (n - df + 0.5) / (df + 0.5))
        total_idf = sum(idf.values()) or 1.0
        # Dense hits for the same org (empty if embeddings or Qdrant are down: BM25 alone then decides).
        dense = {(d, t): sc for d, t, sc in dense_index.search(claim_text, org_id, limit=30)}
        rows: List[tuple] = []  # (bm25, cosine, val_bonus, doc_id, seg, tier, ts)
        for doc_id, seg, terms, tier, ts in cands:
            norm = 1 - b + b * len(terms) / avg_len
            raw = sum(idf[t] * (1 + k1) / (1 + k1 * norm) for t in claim_terms if t in terms)
            bm25 = min(raw / total_idf, 1.0)
            cos = dense.get((doc_id, seg), 0.0)
            if bm25 >= MIN_RETRIEVAL_SCORE or cos >= settings.DENSE_MIN_SCORE:
                # Rank passages whose identifiers/values match the claim first.
                bonus = len(claim_vals & extract_values(seg)) / len(claim_vals) if claim_vals else 0.0
                rows.append((bm25, cos, bonus, doc_id, seg, tier, ts))
        # Reciprocal rank fusion of the BM25 and dense rankings (k=60).
        fused: Dict[int, float] = {i: 0.0 for i in range(len(rows))}
        for pos, i in enumerate(sorted((i for i in fused if rows[i][0] > 0), key=lambda i: -rows[i][0])):
            fused[i] += 1.0 / (60 + pos)
        for pos, i in enumerate(sorted((i for i in fused if rows[i][1] > 0), key=lambda i: -rows[i][1])):
            fused[i] += 1.0 / (60 + pos)
        order = []
        for i in sorted(fused, key=lambda i: fused[i] + 0.02 * rows[i][2], reverse=True):
            order.append(i)
        top = order[:settings.RERANK_TOP_N]
        scores = rerank_scores(claim_text, [rows[i][4] for i in top])
        if scores:
            order = [i for _, i in sorted(zip(scores, top), key=lambda t: -t[0])] + order[len(top):]
        return [
            Evidence(
                source_id=rows[i][3],
                text=rows[i][4],
                retrieval_method="vector",
                confidence=round(min(0.5 + min(max(rows[i][0], rows[i][1]), 1.0) * 0.48, 0.98), 2),
                source_trust_tier=rows[i][5],
                last_verified=rows[i][6] or datetime.now(timezone.utc).isoformat(),
            )
            for i in order[:limit]
        ]

    def audit_report(
        self,
        request: AuditReportRequest,
        on_claim_verified: Optional[Callable[[Dict], None]] = None,
        org_id: str = DEFAULT_ORG_ID,
    ) -> ComplianceAuditReport:
        """
        Executes an enterprise compliance audit on a high-stakes document or report.
        """
        trace_id = f"trace_audit_{uuid.uuid4().hex[:12]}"
        
        self._log_event(trace_id, org_id, "AUDIT_STARTED", {"title": request.title})
        org_docs = _org_documents(org_id)

        # Step 1: Decompose report text into claims
        claims = decompose_claims(request.document_text)
        self._log_event(trace_id, org_id, "CLAIMS_DECOMPOSED", {"claims": len(claims)})

        # Step 2: Build evidence context (using ingested documents matching domain or direct claims)
        fact_agent = FactVerificationAgent()
        citation_agent = CitationVerificationAgent()
        contradiction_agent = ContradictionAgent()
        evaluator_agent = EvaluatorAgent()

        verifications: List[VerificationResult] = []
        claims_breakdown: List[Dict] = []
        
        # Synthetic evidence matching across ingested documents or inline references
        for claim in claims:
            query_text = claim.resolved_text or claim.text
            matched_evidence = self.find_policy_evidence(query_text, org_id, domain=request.domain, category_ids=request.category_ids)

            # Run appropriate agent verification (guarded: timeout, retry, defined fallback)
            def on_event(name, payload):
                self._log_event(trace_id, org_id, name, payload)

            if claim.type == "citation":
                v_res = citation_agent.execute(claim, matched_evidence, on_event)
            else:
                v_res = fact_agent.execute(claim, matched_evidence, on_event)
                
            verifications.append(v_res)

            unseen = _outside_library(query_text, org_id) if claim.type != "citation" else []
            if unseen and v_res.verdict in ("supported", "contradicted"):
                v_res.verdict = "insufficient_evidence"
                v_res.confidence = min(v_res.confidence, 0.3)
                v_res.rationale = f"Not covered: the policy library never mentions {', '.join(unseen)}."

            # Contradiction check against evidence
            c_res = contradiction_agent.execute(claim, matched_evidence, on_event) if not unseen else None
            if c_res is not None and c_res.verdict == "contradicted":
                verifications.append(c_res)
                v_res.verdict = "contradicted"
                if "Conflicting active policies" not in (v_res.rationale or ""):
                    v_res.rationale = f"Contradiction flagged by Logic Agent: {c_res.rationale}"
            
            # Build evidence details with human-readable titles & URLs
            evidence_details = []
            for ev in matched_evidence:
                source_id = ev.source_id or "unknown"
                stored_doc = org_docs.get(source_id) or {}
                snippet = _original_text(ev.text, stored_doc.get("chunks", []))
                evidence_details.append({
                    "source_id": source_id,
                    "title": stored_doc.get("title", source_id),
                    "url": (stored_doc.get("metadata") or {}).get("url"),
                    "last_updated": stored_doc.get("timestamp"),
                    "snippet": snippet,
                    "context": next((c[:1500] for c in stored_doc.get("chunks", []) if snippet in c), None),
                    "confidence": ev.confidence,
                    "trust_tier": ev.source_trust_tier
                })

            # Plain-English Score Explanation
            sources_summary = ", ".join([e["title"] for e in evidence_details[:2]]) if evidence_details else "No evidence sources"
            conf_pct = f"{v_res.confidence * 100:.0f}%"
            if v_res.verdict == "supported":
                human_exp = f"Why this score ({conf_pct})? Verified and awarded a high reliability score of {conf_pct} because the claim directly matches passage text in {sources_summary} with zero logical or numeric contradictions."
            elif v_res.verdict == "contradicted":
                if "Conflicting active policies" in (v_res.rationale or ""):
                    conflict_titles = ", ".join(
                        e["title"] for e in evidence_details if e["source_id"] in (v_res.evidence_refs or [])
                    ) or sources_summary
                    human_exp = (
                        f"Why this score ({conf_pct})? Flagged as a policy conflict because two applicable "
                        f"active policies disagree ({conflict_titles})."
                    )
                else:
                    human_exp = f"Why this score ({conf_pct})? Flagged with a low reliability score of {conf_pct} because stated numbers, dates, or factual metrics directly conflict with evidence from {sources_summary}."
            elif v_res.verdict == "weak_attribution":
                human_exp = f"Why this score ({conf_pct})? Assigned a moderate score of {conf_pct} because {sources_summary} is topically relevant but lacks passage-level proof."
            else:
                human_exp = f"Why this score (0%)? Assigned an unverified score of 0% because none of your organization's policies cover this statement."

            # Generate suggested repair for unverified or contradicted claims
            suggested_repair = None
            if v_res.verdict == "contradicted" and evidence_details:
                suggested_repair = f"{evidence_details[0]['snippet'][:160].rstrip('.')} [Replaced per verified evidence]."
            elif v_res.verdict in ("insufficient_evidence", "weak_attribution", "invalid"):
                suggested_repair = f"According to initial disclosures, {claim.text.strip('.')} [Subject to external verification]."

            claim_item = {
                "claim_id": claim.id,
                "text": claim.text,
                "type": claim.type,
                "char_span": list(claim.char_span) if hasattr(claim, "char_span") and claim.char_span else None,
                "verdict": v_res.verdict,
                "confidence": v_res.confidence,
                "evidence_refs": v_res.evidence_refs,
                "evidence_details": evidence_details,
                "rationale": v_res.rationale,
                "human_explanation": human_exp,
                "suggested_repair": suggested_repair,
                "degraded": is_degraded(v_res.rationale),
            }
            claims_breakdown.append(claim_item)
            if on_claim_verified is not None:
                on_claim_verified(claim_item)
            
        # Run internal claim-pair contradiction checks
        for i in range(len(claims)):
            for j in range(i + 1, len(claims)):
                pair_v = contradiction_agent.run_pair_check(claims[i], claims[j])
                if pair_v and pair_v.verdict == "contradicted":
                    verifications.append(pair_v)
                    # Mark affected claim as contradicted in breakdown
                    for cb in claims_breakdown:
                        if cb["claim_id"] == claims[i].id:
                            cb["verdict"] = "contradicted"
                            cb["rationale"] += f" (Contradicts claim {claims[j].id})"

        
        # Domain Profile Specific Rules Adjustment
        if request.domain in ("financial", "academic", "healthcare", "legal", "regulatory"):
            # Strict domain: Any contradiction automatically forces unreliability
            for v in verifications:
                if v.agent == "contradiction" and v.verdict == "contradicted":
                    v.confidence = 1.0

        if request.domain == "academic":
            # Academic policy guardrail: unverified policy statements or deadlines require registrar caveat
            for cb in claims_breakdown:
                if cb["verdict"] in ("insufficient_evidence", "weak_attribution"):
                    cb["rationale"] += " [Academic Registrar Notice: Requires direct verification against Student Handbook/Academic Calendar]"

        # Aggregate verdicts deterministically
        rel_report = evaluator_agent.evaluate(verifications)
        
        # Count buckets
        reliable_cnt = sum(1 for c in claims_breakdown if c["verdict"] in ("supported", "n/a"))
        borderline_cnt = sum(1 for c in claims_breakdown if c["verdict"] in ("weak_attribution", "insufficient_evidence"))
        unreliable_cnt = sum(1 for c in claims_breakdown if c["verdict"] in ("contradicted", "invalid"))
        
        self._log_event(trace_id, org_id, "EVALUATED", {"score": rel_report.score, "bucket": rel_report.bucket})
        timestamp = datetime.now(timezone.utc).isoformat()
        
        # Cryptographic Audit Certificate Hash
        _versions = self._current_policy_versions(org_id)
        _versions_json = json.dumps(_versions, sort_keys=True, separators=(",", ":"))
        hash_input = f"{trace_id}:{request.title}:{rel_report.score}:{rel_report.bucket}:{timestamp}:{_versions_json}"
        audit_hash = hashlib.sha256(hash_input.encode('utf-8')).hexdigest()
        
        report = ComplianceAuditReport(
            trace_id=trace_id,
            document_title=request.title or "Untitled Report",
            domain=request.domain,
            overall_score=rel_report.score,
            bucket=rel_report.bucket,
            total_claims=len(claims),
            reliable_claims_count=reliable_cnt,
            borderline_claims_count=borderline_cnt,
            unreliable_claims_count=unreliable_cnt,
            claims_breakdown=claims_breakdown,
            audit_hash=audit_hash,
            timestamp=timestamp,
            org_id=org_id,
            policy_versions=_versions,
            referenced_documents=self._referenced_documents(claims_breakdown, org_docs, _versions),
        )
        
        COMPLIANCE_AUDIT_STORE[trace_id] = report
        self._log_event(trace_id, org_id, "COMPLETED", {"total_claims": report.total_claims})

        # Persist audit trace report to PostgreSQL database if connected
        if SessionLocal is not None:
            try:
                db = SessionLocal()
                db_report = ComplianceAuditReportDB(
                    trace_id=report.trace_id,
                    document_title=report.document_title,
                    domain=report.domain,
                    overall_score=report.overall_score,
                    bucket=report.bucket,
                    total_claims=report.total_claims,
                    reliable_claims_count=report.reliable_claims_count,
                    borderline_claims_count=report.borderline_claims_count,
                    unreliable_claims_count=report.unreliable_claims_count,
                    claims_breakdown=report.claims_breakdown,
                    audit_hash=report.audit_hash,
                    timestamp=report.timestamp,
                    org_id=report.org_id,
                    policy_versions=report.policy_versions,
                )
                db.merge(db_report)
                db.commit()
                db.close()
            except Exception as db_err:
                logger.warning(f"Audit report persistence failed for {report.trace_id}: {db_err}")

        return report

    def export_audit_certificate(self, request: AuditExportRequest, org_id: str = DEFAULT_ORG_ID) -> AuditExportResponse:
        """
        Exports a signed compliance audit certificate in JSON or Markdown format.
        """
        report = self._get_report(request.trace_id, org_id)
        timestamp = datetime.now(timezone.utc).isoformat()
        
        if not report:
            raise LookupError(f"No audit report found for {request.trace_id}")

        cert_hash = report.audit_hash
        
        if request.format == "markdown":
            degraded_line = (
                f"- **Reduced confidence:** `{report.degraded_claims_count}` claim(s) were checked by the rule-based fallback "
                "(language model unavailable or an agent failed); have a person review them.\n"
                if report.degraded_claims_count else ""
            )
            content = f"""# 🛡️ AURA Enterprise Compliance Audit Certificate

**Document Title:** {report.document_title}  
**Trace ID:** `{report.trace_id}`  
**Audit Hash:** `{report.audit_hash}`  
**Timestamp:** {report.timestamp}  
**Domain Profile:** {report.domain.upper()}  

---

### Audit Summary
- **Overall Reliability Score:** `{report.overall_score * 100:.1f}%`
- **Reliability Bucket:** `{report.bucket.upper()}`
- **Total Claims Analyzed:** `{report.total_claims}`
- **Reliable Claims:** `{report.reliable_claims_count}`
- **Borderline Claims:** `{report.borderline_claims_count}`
- **Unreliable / Non-Compliant Claims:** `{report.unreliable_claims_count}`
{degraded_line}
---

### Claim Breakdown & Audit Lineage

"""
            for idx, item in enumerate(report.claims_breakdown, 1):
                content += f"#### Claim #{idx}: `{item['claim_id']}`\n"
                content += f"- **Text:** \"{item['text']}\"\n"
                content += f"- **Verdict:** `{item['verdict']}` (Confidence: {item['confidence'] * 100:.0f}%)\n"
                content += f"- **Rationale:** {item['rationale']}\n"
                if item['evidence_refs']:
                    content += f"- **Evidence References:** {', '.join(item['evidence_refs'])}\n"
                content += "\n"
            content += "---\n*Generated deterministically by AURA Enterprise Compliance Auditor.*"
        else:
            content = report.model_dump_json(indent=2)
            
        return AuditExportResponse(
            trace_id=report.trace_id,
            format=request.format,
            audit_certificate_hash=cert_hash,
            certificate_content=content,
            timestamp=timestamp
        )

    def export_audit_certificate_pdf(self, request: AuditExportRequest, org_id: str = DEFAULT_ORG_ID) -> tuple[bytes, str]:
        """
        Exports a compliance audit certificate as a downloadable, colour-coded PDF with an
        embedded QR code tied to the audit trace_id and SHA-256 audit hash.
        """
        from app.core.certificate_pdf import build_certificate_pdf

        report = self._get_report(request.trace_id, org_id)
        if not report:
            raise LookupError(f"No audit report found for {request.trace_id}")
        return build_certificate_pdf(report), report.audit_hash

    def list_ground_truth_documents(self, domain: Optional[str] = None, org_id: str = DEFAULT_ORG_ID) -> DocumentListResponse:
        """Lists active ground truth documents in the knowledge store."""
        items: List[DocumentListItem] = []
        for doc_id, doc in _org_documents(org_id).items():
            if domain and doc.get("domain") != domain:
                continue
            items.append(
                DocumentListItem(
                    doc_id=doc_id,
                    title=doc.get("title", doc_id),
                    domain=doc.get("domain", "general"),
                    total_chunks=len(doc.get("chunks", [])),
                    source_trust_tier=doc.get("source_trust_tier", 1),
                    status="INDEXED",
                    created_at=doc.get("timestamp", datetime.now(timezone.utc).isoformat()),
                    metadata=doc.get("metadata", {})
                )
            )
        return DocumentListResponse(total=len(items), documents=items)

    def get_ground_truth_document(self, doc_id: str, org_id: str = DEFAULT_ORG_ID) -> Optional[DocumentListItem]:
        """Retrieves metadata for a specific ground truth document."""
        doc = _org_documents(org_id).get(doc_id)
        if not doc:
            return None
        return DocumentListItem(
            doc_id=doc_id,
            title=doc.get("title", doc_id),
            domain=doc.get("domain", "general"),
            total_chunks=len(doc.get("chunks", [])),
            source_trust_tier=doc.get("source_trust_tier", 1),
            status="INDEXED",
            created_at=doc.get("timestamp", datetime.now(timezone.utc).isoformat()),
            metadata=doc.get("metadata", {})
        )

    def list_policies(self, org_id: str, category_names: Dict[str, str]) -> List[Dict[str, Any]]:
        """Read-only inventory of this organization's policies, for the sources page."""
        versions = self._current_policy_versions(org_id)
        items = []
        for doc_id, doc in _org_documents(org_id).items():
            cid = (doc.get("metadata") or {}).get("category_id")
            items.append({
                "doc_id": doc_id,
                "title": doc.get("title", doc_id),
                "category": category_names.get(cid) if cid else None,
                "version": versions.get(doc_id),
                "last_updated": doc.get("timestamp"),
                "sections": len(doc.get("chunks", [])),
                "superseded_by": (doc.get("metadata") or {}).get("superseded_by"),
            })
        return sorted(items, key=lambda d: d["title"].lower())

    def get_policy(self, doc_id: str, org_id: str, category_names: Dict[str, str]) -> Optional[Dict[str, Any]]:
        """One policy of this organization with its full text, for previewing. None if it is not theirs."""
        doc = _org_documents(org_id).get(doc_id)
        if doc is None:
            return None
        meta = doc.get("metadata") or {}
        return {
            "doc_id": doc_id,
            "title": doc.get("title", doc_id),
            "category": category_names.get(meta.get("category_id")) if meta.get("category_id") else None,
            "version": self._current_policy_versions(org_id).get(doc_id),
            "last_updated": doc.get("timestamp"),
            "url": meta.get("url"),
            "superseded_by": meta.get("superseded_by"),
            "content": (doc.get("content") or "")[:200_000],
        }

    def category_counts(self, org_id: str) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for doc in _org_documents(org_id).values():
            cid = (doc.get("metadata") or {}).get("category_id")
            if cid:
                counts[cid] = counts.get(cid, 0) + 1
        return counts

    def _set_metadata(self, doc_id: str, org_id: str, key: str, value: Optional[str]) -> bool:
        """Sets (or clears, when value is None) one metadata key of this org's policy, in memory and in the store."""
        doc = _org_documents(org_id).get(doc_id)
        if doc is None:
            return False
        meta = dict(doc.get("metadata") or {})
        if value:
            meta[key] = value
        else:
            meta.pop(key, None)
        doc["metadata"] = meta
        if SessionLocal is not None:
            db = SessionLocal()
            try:
                row = db.query(IngestedDocumentDB).filter_by(doc_id=doc_id, org_id=org_id).first()
                if row is not None:
                    row.metadata_json = meta
                    db.commit()
            finally:
                db.close()
        return True

    def set_document_category(self, doc_id: str, category_id: Optional[str], org_id: str) -> bool:
        """Moves a policy into a category (None = uncategorized). False if the document is not this org's."""
        return self._set_metadata(doc_id, org_id, "category_id", category_id)

    def set_superseded_by(self, doc_id: str, replacement_id: Optional[str], org_id: str) -> None:
        """
        Marks a policy as replaced by another policy of the same organization (None = active again).
        A superseded policy stays stored and visible but is never retrieved as evidence.
        Raises ValueError for an unknown document, a self-reference, or a replacement that is itself superseded
        by this policy (a loop would leave nothing active).
        """
        docs = _org_documents(org_id)
        if doc_id not in docs:
            raise ValueError("Policy not found.")
        if replacement_id:
            if replacement_id == doc_id:
                raise ValueError("A policy cannot replace itself.")
            if replacement_id not in docs:
                raise ValueError("Replacement policy not found.")
            if (docs[replacement_id].get("metadata") or {}).get("superseded_by") == doc_id:
                raise ValueError("That policy is already replaced by this one.")
        self._set_metadata(doc_id, org_id, "superseded_by", replacement_id)

    def delete_ground_truth_document(self, doc_id: str, org_id: str = DEFAULT_ORG_ID) -> DeleteDocumentResponse:
        """Deactivates and removes a ground truth document from authoritative retrieval."""
        if doc_id not in _org_documents(org_id):
            return DeleteDocumentResponse(doc_id=doc_id, status="NOT_FOUND", message=f"Policy '{doc_id}' was not found.")
        del INGESTED_DOCUMENTS_STORE[doc_id]
        dense_index.delete_document(doc_id, org_id)
        
        # Also delete from Postgres if connected
        if SessionLocal is not None:
            try:
                db = SessionLocal()
                db_doc = db.query(IngestedDocumentDB).filter(IngestedDocumentDB.doc_id == doc_id, IngestedDocumentDB.org_id == org_id).first()
                if db_doc:
                    org = db_doc.org_id
                    db.delete(db_doc)
                    db.commit()
                    db_crud.deactivate_policy(db, doc_id, org)
                db.close()
            except Exception as db_err:
                logger.warning(f"Policy removal persistence failed for {doc_id}: {db_err}")

        return DeleteDocumentResponse(
            doc_id=doc_id,
            status="DEACTIVATED",
            message=f"Ground truth policy '{doc_id}' successfully removed from active retrieval."
        )

    def sync_ground_truth_documents(self, org_id: str = DEFAULT_ORG_ID) -> SyncCampusDocsResponse:
        """Idempotently synchronizes ground truth policies from the starter corpus and campus_docs."""
        try:
            _load_campus_docs(org_id)
        except Exception:
            pass
        mine = _org_documents(org_id)
        active_titles = [doc.get("title", k) for k, doc in mine.items()]
        return SyncCampusDocsResponse(
            status="SYNCED",
            synced_count=len(mine),
            documents=active_titles
        )

    def verify_uploaded_document(
        self,
        file_bytes: bytes,
        filename: str,
        domain: DomainProfile = "academic",
        on_claim_verified: Optional[Callable[[Dict], None]] = None,
        org_id: str = DEFAULT_ORG_ID,
        category_ids: Optional[List[str]] = None,
    ) -> ComplianceAuditReport:
        """
        Parses a document submitted for verification and audits its claims against authoritative ground truth.
        CRITICAL INVARIANT: The submitted document is NEVER indexed or persisted as ground truth.
        """
        extracted_text = ""
        # 1. Check if binary PDF
        if filename.lower().endswith(".pdf") or file_bytes[:4] == b"%PDF":
            try:
                import io, pypdf
                reader = pypdf.PdfReader(io.BytesIO(file_bytes))
                parts = [p.extract_text() or "" for p in reader.pages]
                extracted_text = "\n\n".join(parts).strip()
            except Exception:
                pass

        # 2. Plain text fallback
        if not extracted_text:
            try:
                extracted_text = file_bytes.decode("utf-8", errors="ignore").strip()
            except Exception:
                extracted_text = f"Document content for {filename} (Size: {len(file_bytes)} bytes)"

        if not extracted_text or len(extracted_text) < 10:
            extracted_text = f"Sample text parsed from {filename}."

        # Audit against authoritative ground truth (Audit Only Mode)
        audit_req = AuditReportRequest(
            document_text=extracted_text,
            domain=domain,
            title=f"Verification: {filename}",
            mode="audit_only",
            category_ids=category_ids or None,
        )
        return self.audit_report(audit_req, on_claim_verified=on_claim_verified, org_id=org_id)

    def list_audit_reports(self, domain: Optional[str] = None, org_id: str = DEFAULT_ORG_ID) -> AuditReportsListResponse:
        """Lists executed audit reports within the caller's authorized scope."""
        items: List[AuditReportListItem] = []
        for trace_id, report in COMPLIANCE_AUDIT_STORE.items():
            if report.org_id != org_id or (domain and report.domain != domain):
                continue
            items.append(
                AuditReportListItem(
                    trace_id=report.trace_id,
                    document_title=report.document_title,
                    domain=report.domain,
                    overall_score=report.overall_score,
                    bucket=report.bucket,
                    total_claims=report.total_claims,
                    reliable_claims_count=report.reliable_claims_count,
                    unreliable_claims_count=report.unreliable_claims_count,
                    timestamp=report.timestamp,
                    audit_hash=report.audit_hash
                )
            )
        return AuditReportsListResponse(total=len(items), reports=items)

    def get_campus_metrics(self, org_id: str = DEFAULT_ORG_ID) -> CampusMetricsResponse:
        """Real usage numbers for one organization. Nothing is invented when there is no data yet."""
        reports = [r for r in COMPLIANCE_AUDIT_STORE.values() if r.org_id == org_id]
        total_audits = len(reports)
        total_claims = sum(r.total_claims for r in reports)
        overall_rate = (sum(r.overall_score for r in reports) / total_audits) if total_audits else 0.0
        contradictions = sum(r.unreliable_claims_count for r in reports)
        abstained = sum(
            1 for r in reports for c in r.claims_breakdown if c.get("verdict") == "insufficient_evidence"
        )

        decisions = []
        if SessionLocal is not None:
            try:
                db = SessionLocal()
                try:
                    decisions = db_crud.list_review_decisions(db, org_id)
                finally:
                    db.close()
            except Exception as err:
                logger.warning(f"Could not read review decisions: {err}")
        overrides = sum(1 for d in decisions if d.decision == "override")

        return CampusMetricsResponse(
            total_audits=total_audits,
            overall_reliability_rate=round(overall_rate, 3),
            total_claims_analyzed=total_claims,
            contradictions_intercepted=contradictions,
            ground_truth_documents_active=len(_org_documents(org_id)),
            academic_audits_count=sum(1 for r in reports if r.domain == "academic"),
            claims_per_audit=round(total_claims / total_audits, 1) if total_audits else 0.0,
            abstention_rate=round(abstained / total_claims, 3) if total_claims else 0.0,
            reviews_total=len(decisions),
            override_rate=round(overrides / len(decisions), 3) if decisions else 0.0,
        )

    # --- Reviewer queue -----------------------------------------------------------

    FLAGGED_VERDICTS = ("contradicted", "invalid", "insufficient_evidence", "weak_attribution")

    def list_review_queue(self, org_id: str) -> List[Dict[str, Any]]:
        """Flagged statements in this organization's reports that no reviewer has decided yet."""
        decided = set()
        if SessionLocal is not None:
            try:
                db = SessionLocal()
                try:
                    decided = {(d.trace_id, d.claim_id) for d in db_crud.list_review_decisions(db, org_id)}
                finally:
                    db.close()
            except Exception as err:
                logger.warning(f"Could not read review decisions: {err}")
        queue: List[Dict[str, Any]] = []
        for report in COMPLIANCE_AUDIT_STORE.values():
            if report.org_id != org_id:
                continue
            for claim in report.claims_breakdown:
                cid = claim.get("claim_id")
                if claim.get("verdict") in self.FLAGGED_VERDICTS and (report.trace_id, cid) not in decided:
                    queue.append({
                        "trace_id": report.trace_id,
                        "document_title": report.document_title,
                        "claim_id": cid,
                        "text": claim.get("text", ""),
                        "verdict": claim.get("verdict"),
                        "explanation": claim.get("human_explanation") or claim.get("rationale", ""),
                        "evidence_details": claim.get("evidence_details", []),
                        "timestamp": report.timestamp,
                    })
        return queue

    def record_review(
        self, org_id: str, reviewer: str, trace_id: str, claim_id: str,
        decision: str, reason: Optional[str] = None, new_verdict: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Logs a reviewer decision on one statement of one of this organization's reports."""
        report = self._get_report(trace_id, org_id)
        claim = next((c for c in (report.claims_breakdown if report else []) if c.get("claim_id") == claim_id), None)
        if claim is None:
            raise LookupError("statement not found")
        if SessionLocal is None:
            raise RuntimeError("audit store unavailable")
        db = SessionLocal()
        try:
            rec = db_crud.save_review_decision(
                db, trace_id=trace_id, claim_id=claim_id, reviewer=reviewer,
                original_verdict=str(claim.get("verdict")), decision=decision,
                reason=reason, new_verdict=new_verdict, org_id=org_id,
            )
            return {
                "trace_id": trace_id, "claim_id": claim_id, "decision": rec.decision,
                "new_verdict": rec.new_verdict, "reason": rec.reason,
                "reviewer": rec.reviewer, "created_at": rec.created_at.isoformat(),
            }
        finally:
            db.close()

    def export_reviewed_overrides(
        self,
        org_id: str = DEFAULT_ORG_ID,
        out_path: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Export persisted reviewer overrides for one organization into deduplicated candidates."""
        from app.core.override_feedback import (
            DEFAULT_CANDIDATES_PATH,
            collect_override_candidates_from_db,
            export_override_candidates,
        )

        if SessionLocal is None:
            raise RuntimeError("audit store unavailable")
        db = SessionLocal()
        try:
            candidates = collect_override_candidates_from_db(db, org_id=org_id)
        finally:
            db.close()
        return export_override_candidates(candidates, out_path=out_path or DEFAULT_CANDIDATES_PATH)


compliance_service = ComplianceAuditService()

load_state_from_db()
if settings.DENSE_RETRIEVAL and not os.environ.get("PYTEST_CURRENT_TEST") and "pytest" not in sys.modules:
    import threading
    threading.Thread(target=reindex_missing_documents, daemon=True, name="dense-reindex").start()
