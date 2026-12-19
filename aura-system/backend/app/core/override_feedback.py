"""
Reviewer-override feedback export.

Converts recorded reviewer overrides into deduplicated candidate evaluation cases
stored separately from the frozen independent release holdout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_CANDIDATES_PATH = Path(__file__).resolve().parents[2] / "benchmarks" / "override_candidates.json"

_VERDICT_TO_EXPECTED = {
    "supported": "supported",
    "n/a": "supported",
    "contradicted": "contradicted",
    "invalid": "contradicted",
    "insufficient_evidence": "insufficient_evidence",
    "weak_attribution": "insufficient_evidence",
}


def _candidate_key(claim_text: str, corrected_verdict: str, source_audit_id: str, org_id: str = "default") -> str:
    raw = f"{org_id}|{source_audit_id}|{claim_text.strip().lower()}|{corrected_verdict.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_override_candidate(
    *,
    trace_id: str,
    claim_id: str,
    claim_text: str,
    original_verdict: str,
    corrected_verdict: str,
    rationale: str,
    supporting_evidence: Optional[List[Dict[str, Any]]] = None,
    reviewer: str = "",
    org_id: str = "default",
) -> Dict[str, Any]:
    """Build one candidate evaluation case from a reviewed override."""
    return {
        "case_key": _candidate_key(claim_text, corrected_verdict, trace_id, org_id=org_id),
        "org_id": org_id,
        "source_audit_id": trace_id,
        "claim_id": claim_id,
        "claim": claim_text,
        "original_verdict": original_verdict,
        "corrected_verdict": corrected_verdict,
        "supporting_evidence": supporting_evidence or [],
        "rationale": rationale,
        "reviewer": reviewer,
        "label_status": "pending_review",
    }


def export_override_candidates(
    candidates: List[Dict[str, Any]],
    out_path: Path = DEFAULT_CANDIDATES_PATH,
) -> Dict[str, Any]:
    """
    Merge new override candidates into `out_path`, deduplicating by `case_key`
    and never touching the frozen independent release holdout.
    Existing approvals (`label_status == "approved"`) are preserved.
    """
    out_path = Path(out_path)
    existing: List[Dict[str, Any]] = []
    if out_path.is_file():
        data = json.loads(out_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            existing = data

    seen_keys = {item.get("case_key") for item in existing if item.get("case_key")}
    added = 0
    skipped_duplicates = 0
    for cand in candidates:
        key = cand.get("case_key")
        if not key or key in seen_keys:
            skipped_duplicates += 1
            continue
        seen_keys.add(key)
        existing.append(cand)
        added += 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
    return {
        "out_path": str(out_path),
        "added": added,
        "skipped_duplicates": skipped_duplicates,
        "total_candidates": len(existing),
    }


def approve_override_candidate(
    case_key: str,
    out_path: Path = DEFAULT_CANDIDATES_PATH,
) -> Dict[str, Any]:
    """Mark a candidate evaluation case as approved for separate evaluation."""
    out_path = Path(out_path)
    data = json.loads(out_path.read_text(encoding="utf-8"))
    for item in data:
        if item.get("case_key") == case_key:
            item["label_status"] = "approved"
            out_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            return item
    raise KeyError(f"Candidate {case_key} not found")


def collect_override_candidates_from_db(db: Any, org_id: str) -> List[Dict[str, Any]]:
    """
    Join persisted ReviewDecisionDB overrides with ComplianceAuditReportDB for `org_id`.
    Latest override per (trace_id, claim_id) wins; missing or malformed records are skipped safely.
    """
    from app.db import crud as db_crud
    from app.db.models import ComplianceAuditReportDB

    decisions = db_crud.list_review_decisions(db, org_id=org_id)
    latest_overrides: Dict[tuple[str, str], Any] = {}
    for rec in decisions:
        if rec.decision == "override" and rec.new_verdict:
            latest_overrides[(rec.trace_id, rec.claim_id)] = rec

    if not latest_overrides:
        return []

    trace_ids = sorted({tid for tid, _ in latest_overrides})
    reports = (
        db.query(ComplianceAuditReportDB)
        .filter(
            ComplianceAuditReportDB.org_id == org_id,
            ComplianceAuditReportDB.trace_id.in_(trace_ids),
        )
        .all()
    )
    by_trace = {r.trace_id: r for r in reports}

    candidates: List[Dict[str, Any]] = []
    for (trace_id, claim_id), rec in latest_overrides.items():
        report = by_trace.get(trace_id)
        if report is None or not isinstance(report.claims_breakdown, list):
            continue
        claim = next((c for c in report.claims_breakdown if isinstance(c, dict) and c.get("claim_id") == claim_id), None)
        if claim is None or not claim.get("text"):
            continue
        candidates.append(
            build_override_candidate(
                trace_id=trace_id,
                claim_id=claim_id,
                claim_text=str(claim["text"]),
                original_verdict=str(rec.original_verdict),
                corrected_verdict=str(rec.new_verdict),
                rationale=str(rec.reason or claim.get("rationale") or ""),
                supporting_evidence=claim.get("evidence_details") or [],
                reviewer=str(rec.reviewer or ""),
                org_id=org_id,
            )
        )
    return candidates


def list_candidates(
    out_path: Path = DEFAULT_CANDIDATES_PATH,
    status: Optional[str] = None,
    org_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List exported candidates, optionally filtered by `label_status` and `org_id`."""
    out_path = Path(out_path)
    if not out_path.is_file():
        return []
    data = json.loads(out_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if status and item.get("label_status") != status:
            continue
        if org_id and item.get("org_id") != org_id:
            continue
        out.append(item)
    return out


def load_approved_benchmark_cases(
    out_path: Path = DEFAULT_CANDIDATES_PATH,
    org_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return only `approved` override candidates formatted for `benchmarks.run_benchmark`."""
    approved = list_candidates(out_path=out_path, status="approved", org_id=org_id)
    cases: List[Dict[str, Any]] = []
    for item in approved:
        expected = _VERDICT_TO_EXPECTED.get(item.get("corrected_verdict", ""), item.get("corrected_verdict"))
        if expected not in ("supported", "contradicted", "insufficient_evidence"):
            continue
        cases.append({
            "id": item["case_key"],
            "claim": item["claim"],
            "expected": expected,
            "category": "override_feedback",
            "source_audit_id": item.get("source_audit_id", ""),
            "org_id": item.get("org_id", "default"),
        })
    return cases


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.core.override_feedback")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export", help="Export persisted overrides from PostgreSQL")
    p_exp.add_argument("--org-id", required=True)
    p_exp.add_argument("--out", type=Path, default=DEFAULT_CANDIDATES_PATH)

    p_list = sub.add_parser("list", help="List exported override candidates")
    p_list.add_argument("--status", choices=["pending_review", "approved"], default=None)
    p_list.add_argument("--org-id", default=None)
    p_list.add_argument("--out", type=Path, default=DEFAULT_CANDIDATES_PATH)

    p_app = sub.add_parser("approve", help="Approve a candidate by case_key")
    p_app.add_argument("case_key")
    p_app.add_argument("--out", type=Path, default=DEFAULT_CANDIDATES_PATH)

    args = ap.parse_args(argv)
    if args.cmd == "export":
        from app.core.compliance_service import compliance_service
        res = compliance_service.export_reviewed_overrides(org_id=args.org_id, out_path=args.out)
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "list":
        items = list_candidates(out_path=args.out, status=args.status, org_id=args.org_id)
        print(json.dumps(items, indent=2))
        return 0
    if args.cmd == "approve":
        item = approve_override_candidate(args.case_key, out_path=args.out)
        print(json.dumps(item, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
