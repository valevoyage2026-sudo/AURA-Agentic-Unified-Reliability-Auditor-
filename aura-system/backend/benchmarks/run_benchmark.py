"""Accuracy benchmark for the academic-policy audit pipeline.

Each labelled claim is audited on its own against the synced campus ground truth.
Usage (from backend/):
    ./venv/bin/python -m benchmarks.run_benchmark            # print metrics
    ./venv/bin/python -m benchmarks.run_benchmark --check    # fail if below baseline
    ./venv/bin/python -m benchmarks.run_benchmark --update-baseline
"""

import argparse
import json
import sys
from pathlib import Path

from app.core.compliance_service import compliance_service
from app.schemas.schemas import AuditReportRequest

HERE = Path(__file__).parent
CASES_FILE = HERE / "academic_cases.json"
BASELINE_FILE = HERE / "baseline.json"
LABELS = ("supported", "contradicted", "insufficient_evidence")
# Evaluator buckets collapse to the three benchmark labels.
VERDICT_MAP = {
    "supported": "supported",
    "n/a": "supported",
    "contradicted": "contradicted",
    "invalid": "contradicted",
    "insufficient_evidence": "insufficient_evidence",
    "weak_attribution": "insufficient_evidence",
}
TOLERANCE = 0.02


def predict(claim: str) -> str:
    report = compliance_service.audit_report(
        AuditReportRequest(title="benchmark", domain="academic", document_text=claim)
    )
    verdicts = [VERDICT_MAP.get(c["verdict"], "insufficient_evidence") for c in report.claims_breakdown]
    if not verdicts:
        return "insufficient_evidence"
    # Worst verdict wins, mirroring the evaluator's precedence.
    for label in ("contradicted", "insufficient_evidence", "supported"):
        if label in verdicts:
            return label
    return "insufficient_evidence"


def run(cases_file: Path = CASES_FILE) -> dict:
    compliance_service.sync_ground_truth_documents()
    cases = json.loads(cases_file.read_text())["cases"]
    rows = [{**c, "predicted": predict(c["claim"])} for c in cases]

    per_label = {}
    for lab in LABELS:
        tp = sum(r["expected"] == lab and r["predicted"] == lab for r in rows)
        fp = sum(r["expected"] != lab and r["predicted"] == lab for r in rows)
        fn = sum(r["expected"] == lab and r["predicted"] != lab for r in rows)
        per_label[lab] = {
            "precision": round(tp / (tp + fp), 3) if tp + fp else 0.0,
            "recall": round(tp / (tp + fn), 3) if tp + fn else 0.0,
            "support": sum(r["expected"] == lab for r in rows),
        }
    not_contra = [r for r in rows if r["expected"] != "contradicted"]
    not_insuff = [r for r in rows if r["expected"] != "insufficient_evidence"]
    metrics = {
        "cases": len(rows),
        "accuracy": round(sum(r["expected"] == r["predicted"] for r in rows) / len(rows), 3),
        # Share of non-contradicted claims wrongly flagged as contradicted.
        "false_contradiction_rate": round(
            sum(r["predicted"] == "contradicted" for r in not_contra) / len(not_contra), 3
        ),
        # Share of answerable claims where the system abstained.
        "over_abstention_rate": round(
            sum(r["predicted"] == "insufficient_evidence" for r in not_insuff) / len(not_insuff), 3
        ),
        # Out-of-policy claims that got a confident verdict (fabricated rule risk).
        "fabrication_rate": round(
            sum(r["predicted"] != "insufficient_evidence" for r in rows if r["expected"] == "insufficient_evidence")
            / max(1, sum(r["expected"] == "insufficient_evidence" for r in rows)),
            3,
        ),
        "per_label": per_label,
    }
    return {"metrics": metrics, "errors": [r for r in rows if r["expected"] != r["predicted"]]}


def check(metrics: dict, baseline: dict) -> list:
    failures = []
    for key in ("accuracy",):
        if metrics[key] < baseline[key] - TOLERANCE:
            failures.append(f"{key} {metrics[key]} < baseline {baseline[key]}")
    for key in ("false_contradiction_rate", "fabrication_rate", "over_abstention_rate"):
        if metrics[key] > baseline[key] + TOLERANCE:
            failures.append(f"{key} {metrics[key]} > baseline {baseline[key]}")
    return failures


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--holdout", action="store_true", help="run the holdout set (report only)")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--update-baseline", action="store_true")
    args = ap.parse_args()

    result = run(HERE / "academic_holdout.json" if args.holdout else CASES_FILE)
    metrics = result["metrics"]
    print(json.dumps(metrics, indent=2))
    for e in result["errors"]:
        print(f"MISS {e['id']}: expected={e['expected']} got={e['predicted']} | {e['claim']}")

    if args.update_baseline:
        BASELINE_FILE.write_text(json.dumps(metrics, indent=2) + "\n")
        print(f"baseline written to {BASELINE_FILE}")
    if args.check:
        failures = check(metrics, json.loads(BASELINE_FILE.read_text()))
        for f in failures:
            print("FAIL:", f)
        return 1 if failures else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
