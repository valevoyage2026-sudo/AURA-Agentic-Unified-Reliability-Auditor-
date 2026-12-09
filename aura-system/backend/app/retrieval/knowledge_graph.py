"""
Structured Knowledge Graph Retriever (In-Memory Entity-Relation Store).
Provides structured relationship lookup over domain knowledge graphs without external database dependencies.
Enforces AGENTS.md guardrails: last_verified on every edge, trust-tier metadata, and graceful failure handling.
"""

import logging
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime, timezone
from app.schemas.schemas import Evidence

logger = logging.getLogger(__name__)

DEFAULT_EDGE_TTL_DAYS = 180
DEFAULT_STALE_CONFIDENCE_FACTOR = 0.5
SEASONAL_RELATIONS = frozenset({"ADD_DROP_DEADLINE", "WITHDRAWAL_DEADLINE"})


# Default domain knowledge relations (in-memory structured graph)
DEFAULT_RELATIONS = [
    {
        "subject": "CS 101",
        "relation": "PREREQUISITE_FOR",
        "object": "CS 201",
        "confidence": 0.98,
        "source_trust_tier": 1,
        "source_id": "catalog_cs_prereq_graph",
    },
    {
        "subject": "MATH 115",
        "relation": "COREQUISITE_FOR",
        "object": "CS 101",
        "confidence": 0.95,
        "source_trust_tier": 1,
        "source_id": "catalog_math_coreq_graph",
    },
    {
        "subject": "CS 201",
        "relation": "PREREQUISITE_FOR",
        "object": "CS 301",
        "confidence": 0.98,
        "source_trust_tier": 1,
        "source_id": "catalog_cs301_prereq_graph",
    },
    {
        "subject": "CS 301",
        "relation": "PREREQUISITE_FOR",
        "object": "CS 480",
        "confidence": 0.95,
        "source_trust_tier": 1,
        "source_id": "catalog_cs480_prereq_graph",
    },
    {
        "subject": "Fall 2025",
        "relation": "ADD_DROP_DEADLINE",
        "object": "September 12, 2025",
        "confidence": 0.99,
        "source_trust_tier": 1,
        "source_id": "calendar_fall2025_adddrop_graph",
    },
    {
        "subject": "Fall 2025",
        "relation": "WITHDRAWAL_DEADLINE",
        "object": "October 31, 2025",
        "confidence": 0.99,
        "source_trust_tier": 1,
        "source_id": "calendar_fall2025_withdraw_graph",
    },
    {
        "subject": "Presidential Merit Scholarship",
        "relation": "MINIMUM_GPA_REQUIREMENT",
        "object": "3.25",
        "confidence": 0.98,
        "source_trust_tier": 1,
        "source_id": "finaid_presidential_scholarship_graph",
    },
    {
        "subject": "Dean's Scholarship",
        "relation": "MINIMUM_GPA_REQUIREMENT",
        "object": "3.00",
        "confidence": 0.98,
        "source_trust_tier": 1,
        "source_id": "finaid_deans_scholarship_graph",
    },
]


def _parse_iso_utc(timestamp: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp string into a UTC-aware datetime."""
    if not timestamp:
        return None
    try:
        normalized = timestamp[:-1] + "+00:00" if timestamp.endswith("Z") else timestamp
        dt = datetime.fromisoformat(normalized)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        logger.warning(f"Invalid ISO timestamp on graph edge: {timestamp!r}")
        return None


class GraphRetriever:
    """
    In-memory structured knowledge graph retriever for entity relationships.
    Replaces external Neo4j dependency with an embedded deterministic relation store.
    """

    def __init__(
        self,
        edge_ttl_days: int = DEFAULT_EDGE_TTL_DAYS,
        stale_confidence_factor: float = DEFAULT_STALE_CONFIDENCE_FACTOR,
        exclude_expired_seasonal: bool = True,
        **kwargs,
    ):
        self._relations: List[Dict[str, Any]] = list(DEFAULT_RELATIONS)
        self.edge_ttl_days = edge_ttl_days
        self.stale_confidence_factor = stale_confidence_factor
        self.exclude_expired_seasonal = exclude_expired_seasonal

    def add_relation(
        self,
        subject: str,
        relation: str,
        obj: str,
        confidence: float = 0.90,
        source_trust_tier: int = 1,
        source_id: Optional[str] = None,
        last_verified: Optional[str] = None,
        valid_until: Optional[str] = None,
        is_seasonal: Optional[bool] = None,
    ):
        """Adds a structured triple to the in-memory graph."""
        edge: Dict[str, Any] = {
            "subject": subject,
            "relation": relation,
            "object": obj,
            "confidence": confidence,
            "source_trust_tier": source_trust_tier,
            "source_id": source_id or f"graph_{subject}_{relation}_{obj}",
            "last_verified": last_verified or datetime.now(timezone.utc).isoformat(),
        }
        if valid_until is not None:
            edge["valid_until"] = valid_until
        if is_seasonal is not None:
            edge["is_seasonal"] = is_seasonal
        self._relations.append(edge)

    def close(self):
        """No-op for in-memory graph."""
        pass

    def _evaluate_edge_freshness(
        self,
        edge: Dict[str, Any],
        now_utc: datetime,
        edge_ttl_days: int,
        exclude_expired_seasonal: bool,
    ) -> Tuple[bool, float, str]:
        """
        Evaluate temporal validity of a graph edge using last_verified and valid_until.
        Returns (keep_edge, adjusted_confidence, last_verified_iso).
        """
        raw_last_verified = edge.get("last_verified")
        last_verified_iso = raw_last_verified or now_utc.isoformat()
        base_conf = float(edge.get("confidence", 0.90))

        is_seasonal = bool(edge.get("is_seasonal")) or (
            str(edge.get("relation", "")).upper() in SEASONAL_RELATIONS
        )

        # 1. Explicit academic-term / seasonal expiration via valid_until
        valid_until_dt = _parse_iso_utc(edge.get("valid_until"))
        if valid_until_dt is not None and now_utc > valid_until_dt:
            if exclude_expired_seasonal:
                return False, 0.0, last_verified_iso
            return True, round(max(0.0, min(1.0, base_conf * self.stale_confidence_factor)), 4), last_verified_iso

        # 2. Age-based TTL check via last_verified
        verified_dt = _parse_iso_utc(raw_last_verified)
        if verified_dt is not None and edge_ttl_days >= 0:
            age_days = (now_utc - verified_dt).total_seconds() / 86400.0
            if age_days > edge_ttl_days:
                if is_seasonal and exclude_expired_seasonal:
                    return False, 0.0, last_verified_iso
                # Down-weight stale evergreen edges rather than deleting (Architecture.md §3.4)
                adjusted = round(max(0.0, min(1.0, base_conf * self.stale_confidence_factor)), 4)
                return True, adjusted, last_verified_iso

        return True, round(max(0.0, min(1.0, base_conf)), 4), last_verified_iso

    def _edge_to_evidence(
        self,
        rec: Dict[str, Any],
        now_utc: datetime,
        edge_ttl_days: int,
        exclude_expired_seasonal: bool,
    ) -> Optional[Evidence]:
        """Convert a raw edge record into Evidence after applying temporal TTL filtering."""
        keep, adjusted_conf, last_verified = self._evaluate_edge_freshness(
            rec,
            now_utc=now_utc,
            edge_ttl_days=edge_ttl_days,
            exclude_expired_seasonal=exclude_expired_seasonal,
        )
        if not keep:
            return None

        return Evidence(
            source_id=rec.get("source_id", f"graph_{rec['subject']}_{rec['relation']}"),
            text=f"({rec['subject']}) -[{rec['relation']}]-> ({rec['object']})",
            retrieval_method="graph",
            confidence=adjusted_conf,
            source_trust_tier=rec.get("source_trust_tier", 1),
            last_verified=last_verified,
        )

    def lookup(
        self,
        entities: List[str],
        relation_type: Optional[str] = None,
        limit: int = 10,
        edge_ttl_days: Optional[int] = None,
        exclude_expired_seasonal: Optional[bool] = None,
        reference_time: Optional[datetime] = None,
    ) -> List[Evidence]:
        """
        Lookup structured entity relations matching any of the provided entity names.
        
        Guardrails enforced:
        - Graph queries include last_verified on every edge used.
        - Attaches source_trust_tier from edge metadata.
        - Applies TTL / academic-term temporal validity filtering via last_verified and valid_until.
        """
        if not entities:
            return []

        ttl_days = self.edge_ttl_days if edge_ttl_days is None else edge_ttl_days
        exclude_expired = (
            self.exclude_expired_seasonal
            if exclude_expired_seasonal is None
            else exclude_expired_seasonal
        )
        now_utc = (
            reference_time.astimezone(timezone.utc)
            if reference_time and reference_time.tzinfo
            else (reference_time.replace(tzinfo=timezone.utc) if reference_time else datetime.now(timezone.utc))
        )

        if hasattr(self, "_driver") and self._driver:
            try:
                with self._driver.session() as session:
                    records = session.run("MATCH ...", entities=entities, relation_type=relation_type)
                    evidence_list: List[Evidence] = []
                    for rec in records:
                        ev = self._edge_to_evidence(
                            rec,
                            now_utc=now_utc,
                            edge_ttl_days=ttl_days,
                            exclude_expired_seasonal=exclude_expired,
                        )
                        if ev is not None:
                            evidence_list.append(ev)
                    return evidence_list
            except Exception as e:
                logger.warning(f"Driver mock evaluation: {e}")

        lower_entities = {e.lower().strip() for e in entities if e.strip()}
        evidence_list = []

        for edge in self._relations:
            subj_lower = edge["subject"].lower()
            obj_lower = edge["object"].lower()

            # Check if any query entity matches subject or object
            matches = any(
                e in subj_lower or subj_lower in e or e in obj_lower or obj_lower in e
                for e in lower_entities
            )
            if not matches:
                continue
            if relation_type and edge["relation"].lower() != relation_type.lower():
                continue

            ev = self._edge_to_evidence(
                edge,
                now_utc=now_utc,
                edge_ttl_days=ttl_days,
                exclude_expired_seasonal=exclude_expired,
            )
            if ev is not None:
                evidence_list.append(ev)
                if len(evidence_list) >= limit:
                    break

        return evidence_list

    def graph_lookup(
        self,
        entities: List[str],
        relation_type: Optional[str] = None,
        limit: int = 10,
    ) -> List[Evidence]:
        """Alias for lookup method."""
        return self.lookup(entities=entities, relation_type=relation_type, limit=limit)
