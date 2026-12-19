"""Accuracy benchmark for the academic-policy audit pipeline.

Each labelled claim is audited on its own against the synced campus ground truth.
Usage (from backend/):
    ./venv/bin/python -m benchmarks.run_benchmark            # print metrics
    ./venv/bin/python -m benchmarks.run_benchmark --check    # fail if below baseline
    ./venv/bin/python -m benchmarks.run_benchmark --update-baseline
"""

import argparse
import json
import math
import sys
import time
from fractions import Fraction
from pathlib import Path

from typing import Optional

from app.core.compliance_service import compliance_service
from app.core.override_feedback import DEFAULT_CANDIDATES_PATH, load_approved_benchmark_cases
from app.db.models import DEFAULT_ORG_ID
from app.schemas.schemas import AuditReportRequest

HERE = Path(__file__).parent
CASES_FILE = HERE / "academic_cases.json"
BASELINE_FILE = HERE / "baseline.json"
RELEASE_HOLDOUT_FILE = HERE / "academic_independent_holdout.json"
LABELS = ("supported", "contradicted", "insufficient_evidence")
MIN_RELEASE_CASES = 100
RELEASE_TARGETS = {
    "accuracy": Fraction(90, 100),
    "false_contradiction_rate": Fraction(2, 100),
    "fabrication_rate": Fraction(0, 1),
    "over_abstention_rate": Fraction(10, 100),
}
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
MIN_CATEGORY_CASES = 5
PREFIX_CATEGORY_MAP = {
    "cal-": "calendar",
    "cat-": "catalog",
    "aid-": "financial_aid",
    "con-": "conduct",
}


def _resolve_category(case: dict) -> str:
    if case.get("category"):
        return str(case["category"])
    cid = str(case.get("id", ""))
    for prefix, cat in PREFIX_CATEGORY_MAP.items():
        if cid.startswith(prefix):
            return cat
    return "uncategorized"


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return round(ordered[idx], 2)


def _compute_slice_metrics(rows: list[dict]) -> dict:
    total = len(rows)
    correct = sum(r["expected"] == r["predicted"] for r in rows)
    not_contra = [r for r in rows if r["expected"] != "contradicted"]
    not_insuff = [r for r in rows if r["expected"] != "insufficient_evidence"]
    insuff_rows = [r for r in rows if r["expected"] == "insufficient_evidence"]

    false_contra = sum(r["predicted"] == "contradicted" for r in not_contra)
    over_abstain = sum(r["predicted"] == "insufficient_evidence" for r in not_insuff)
    fabrications = sum(r["predicted"] != "insufficient_evidence" for r in insuff_rows)

    return {
        "cases": total,
        "accuracy": round(correct / total, 3) if total else 0.0,
        "false_contradiction_rate": round(false_contra / len(not_contra), 3) if not_contra else None,
        "over_abstention_rate": round(over_abstain / len(not_insuff), 3) if not_insuff else None,
        "fabrication_rate": round(fabrications / len(insuff_rows), 3) if insuff_rows else None,
        "p95_latency_ms": _p95([r["latency_ms"] for r in rows]),
        "counts": {
            "correct": correct,
            "false_contradictions": false_contra,
            "not_contradicted": len(not_contra),
            "over_abstentions": over_abstain,
            "answerable": len(not_insuff),
            "fabrications": fabrications,
            "out_of_policy": len(insuff_rows),
        },
        "low_sample": total < MIN_CATEGORY_CASES or not not_contra or not not_insuff or not insuff_rows,
    }


def predict(claim: str, org_id: str = DEFAULT_ORG_ID) -> str:
    report = compliance_service.audit_report(
        AuditReportRequest(title="benchmark", domain="academic", document_text=claim),
        org_id=org_id,
    )
    verdicts = [VERDICT_MAP.get(c["verdict"], "insufficient_evidence") for c in report.claims_breakdown]
    if not verdicts:
        return "insufficient_evidence"
    # Worst verdict wins, mirroring the evaluator's precedence.
    for label in ("contradicted", "insufficient_evidence", "supported"):
        if label in verdicts:
            return label
    return "insufficient_evidence"


def run(
    cases_file: Path = CASES_FILE,
    *,
    cases_override: Optional[list[dict]] = None,
    org_id: str = DEFAULT_ORG_ID,
) -> dict:
    if org_id == DEFAULT_ORG_ID:
        compliance_service.sync_ground_truth_documents()
    cases = cases_override if cases_override is not None else json.loads(cases_file.read_text())["cases"]
    rows = []
    for c in cases:
        case_org = c.get("org_id", org_id)
        t0 = time.perf_counter()
        pred = predict(c["claim"], org_id=case_org)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        rows.append({
            **c,
            "category": _resolve_category(c),
            "predicted": pred,
            "latency_ms": latency_ms,
        })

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

    overall = _compute_slice_metrics(rows)
    categories = sorted({r["category"] for r in rows})
    per_category = {
        cat: _compute_slice_metrics([r for r in rows if r["category"] == cat])
        for cat in categories
    }

    metrics = {
        "cases": overall["cases"],
        "accuracy": overall["accuracy"],
        # Share of non-contradicted claims wrongly flagged as contradicted.
        "false_contradiction_rate": overall["false_contradiction_rate"] or 0.0,
        # Share of answerable claims where the system abstained.
        "over_abstention_rate": overall["over_abstention_rate"] or 0.0,
        # Out-of-policy claims that got a confident verdict (fabricated rule risk).
        "fabrication_rate": overall["fabrication_rate"] or 0.0,
        "p95_latency_ms": overall["p95_latency_ms"],
        "counts": overall["counts"],
        "per_label": per_label,
        "per_category": per_category,
    }
    wrong_abstentions = [
        r for r in rows
        if r["expected"] != "insufficient_evidence" and r["predicted"] == "insufficient_evidence"
    ]
    return {
        "metrics": metrics,
        "errors": [r for r in rows if r["expected"] != r["predicted"]],
        "wrong_abstentions": wrong_abstentions,
    }


def check(metrics: dict, baseline: dict) -> list:
    failures = []
    for key in ("accuracy",):
        if metrics[key] < baseline[key] - TOLERANCE:
            failures.append(f"{key} {metrics[key]} < baseline {baseline[key]}")
    for key in ("false_contradiction_rate", "fabrication_rate", "over_abstention_rate"):
        if metrics[key] > baseline[key] + TOLERANCE:
            failures.append(f"{key} {metrics[key]} > baseline {baseline[key]}")
    return failures


def check_release(metrics: dict, min_cases: int = MIN_RELEASE_CASES) -> tuple[list[str], list[str]]:
    """Evaluate unrounded release thresholds from raw counts.

    Returns (report_lines, failures). Any zero denominator or dataset < min_cases fails.
    """
    failures: list[str] = []
    report_lines: list[str] = []
    total = int(metrics.get("cases", 0))
    counts = metrics.get("counts", {})

    if total < min_cases:
        failures.append(f"dataset size {total} < required minimum {min_cases}")
    report_lines.append(f"cases: {total} (target >= {min_cases}) -> {'PASS' if total >= min_cases else 'FAIL'}")

    specs = [
        ("accuracy", counts.get("correct", 0), total, ">=", RELEASE_TARGETS["accuracy"]),
        ("false_contradiction_rate", counts.get("false_contradictions", 0), counts.get("not_contradicted", 0), "<=", RELEASE_TARGETS["false_contradiction_rate"]),
        ("fabrication_rate", counts.get("fabrications", 0), counts.get("out_of_policy", 0), "==", RELEASE_TARGETS["fabrication_rate"]),
        ("over_abstention_rate", counts.get("over_abstentions", 0), counts.get("answerable", 0), "<=", RELEASE_TARGETS["over_abstention_rate"]),
    ]

    for name, num, den, op, target in specs:
        if den <= 0:
            msg = f"{name}: cannot evaluate (denominator is 0, target {op} {float(target):.2%})"
            report_lines.append(msg)
            failures.append(msg)
            continue
        ratio = Fraction(num, den)
        if op == ">=":
            ok = ratio >= target
        elif op == "<=":
            ok = ratio <= target
        else:
            ok = ratio == target
        line = f"{name}: {float(ratio):.4%} ({num}/{den}) [target {op} {float(target):.2%}] -> {'PASS' if ok else 'FAIL'}"
        report_lines.append(line)
        if not ok:
            failures.append(line)

    return report_lines, failures


def load_release_dataset(dataset_path: Path) -> list[dict]:
    if not dataset_path.is_file():
        raise FileNotFoundError(f"Release dataset not found: {dataset_path}")
    try:
        payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in release dataset {dataset_path}: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError(f"Release dataset {dataset_path} must be a JSON object with a 'cases' list.")
    cases = payload["cases"]
    for idx, c in enumerate(cases):
        if not isinstance(c, dict) or not c.get("claim") or c.get("expected") not in LABELS:
            raise ValueError(f"Invalid case at index {idx} in {dataset_path}: requires 'claim' and valid 'expected' label.")
    return cases


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--holdout", action="store_true", help="run the earlier 20-case holdout set (report only)")
    ap.add_argument("--check", action="store_true", help="check development baseline with tolerance")
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--release-check", action="store_true", help="enforce strict SCOPE.md release thresholds (unrounded, >=100 cases)")
    ap.add_argument("--dataset", type=Path, default=None, help="override dataset path (for --release-check)")
    ap.add_argument("--overrides", action="store_true", help="evaluate only approved reviewer-override candidates separately")
    ap.add_argument("--overrides-file", type=Path, default=DEFAULT_CANDIDATES_PATH, help="override candidates JSON file")
    ap.add_argument("--org-id", default=None, help="optional org_id filter for --overrides")
    args = ap.parse_args()

    if args.overrides:
        approved_cases = load_approved_benchmark_cases(out_path=args.overrides_file, org_id=args.org_id)
        if not approved_cases:
            print(f"No approved override candidates in {args.overrides_file}.")
            return 0
        result = run(cases_override=approved_cases, org_id=args.org_id or DEFAULT_ORG_ID)
        print(json.dumps(result["metrics"], indent=2))
        for e in result["errors"]:
            print(f"MISS {e['id']} [{e['category']}]: expected={e['expected']} got={e['predicted']} | {e['claim']}")
        return 0

    if args.release_check:
        dataset_path = args.dataset or RELEASE_HOLDOUT_FILE
        try:
            cases = load_release_dataset(dataset_path)
        except (FileNotFoundError, ValueError) as exc:
            print(f"RELEASE CHECK FAIL: {exc}")
            return 1
        if len(cases) < MIN_RELEASE_CASES:
            print(f"RELEASE CHECK FAIL: {dataset_path} has {len(cases)} cases, requires at least {MIN_RELEASE_CASES}.")
            return 1
        result = run(dataset_path)
        metrics = result["metrics"]
        print(json.dumps(metrics, indent=2))
        report_lines, failures = check_release(metrics)
        print("\n=== RELEASE CHECK SUMMARY ===")
        for line in report_lines:
            print(line)
        if failures:
            print("RELEASE CHECK RESULT: FAIL")
            return 1
        print("RELEASE CHECK RESULT: PASS")
        return 0

    result = run(HERE / "academic_holdout.json" if args.holdout else CASES_FILE)
    metrics = result["metrics"]
    print(json.dumps(metrics, indent=2))
    for e in result["errors"]:
        print(f"MISS {e['id']} [{e['category']}]: expected={e['expected']} got={e['predicted']} | {e['claim']}")
    for w in result["wrong_abstentions"]:
        print(f"WRONG_ABSTENTION {w['id']} [{w['category']}]: expected={w['expected']} | {w['claim']}")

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
