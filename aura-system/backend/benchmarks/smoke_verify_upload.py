"""
Repeatable Smoke & Load Test for AURA POST /v1/documents/verify_upload (DEV4-R3).

Usage (1-user smoke test against local Docker stack):
  cd aura-system/backend
  PYTHONPATH=. ../../env_aura/bin/python -m benchmarks.smoke_verify_upload \
    --base-url http://localhost:8000 \
    --file data/sample_student_docs/2_problematic_academic_appeal.txt \
    --users 1 --requests 1
"""

from __future__ import annotations

import argparse
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SAMPLE_FILE = BACKEND_DIR / "data" / "sample_student_docs" / "2_problematic_academic_appeal.txt"
REQUIRED_AUDIT_FIELDS = ("trace_id", "audit_hash", "overall_score", "bucket", "total_claims", "claims_breakdown")


def _is_valid_audit_payload(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    return all(field in data for field in REQUIRED_AUDIT_FIELDS) and bool(data.get("trace_id"))


def _run_single_upload(
    base_url: str,
    file_path: Path,
    domain: str,
    timeout: float,
) -> Dict[str, Any]:
    url = f"{base_url.rstrip('/')}/v1/documents/verify_upload"
    file_bytes = file_path.read_bytes()
    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                url,
                headers={"X-AURA-Role": "user"},
                data={"domain": domain},
                files={"file": (file_path.name, file_bytes, "text/plain")},
            )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        payload = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else None
        valid_audit = resp.status_code == 200 and _is_valid_audit_payload(payload)
        return {
            "status_code": resp.status_code,
            "elapsed_ms": elapsed_ms,
            "valid_audit": valid_audit,
            "error": None if resp.status_code == 200 else f"HTTP {resp.status_code}",
            "trace_id": payload.get("trace_id") if isinstance(payload, dict) else None,
            "bucket": payload.get("bucket") if isinstance(payload, dict) else None,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "status_code": 0,
            "elapsed_ms": elapsed_ms,
            "valid_audit": False,
            "error": f"{type(exc).__name__}: {exc}",
            "trace_id": None,
            "bucket": None,
        }


def run_smoke_test(
    base_url: str,
    file_path: Path,
    domain: str = "academic",
    users: int = 1,
    requests_per_user: int = 1,
    timeout: float = 30.0,
) -> Dict[str, Any]:
    total_requests = users * requests_per_user
    results: List[Dict[str, Any]] = []

    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=users) as pool:
        futures = [
            pool.submit(_run_single_upload, base_url, file_path, domain, timeout)
            for _ in range(total_requests)
        ]
        for fut in as_completed(futures):
            results.append(fut.result())
    duration_s = max(time.perf_counter() - t_start, 1e-6)

    success_latencies = sorted(r["elapsed_ms"] for r in results if r["valid_audit"])
    errors = [r["error"] for r in results if r["error"]]
    valid_audits = len(success_latencies)

    def _percentile(sorted_vals: List[float], pct: float) -> float:
        if not sorted_vals:
            return 0.0
        idx = max(0, min(len(sorted_vals) - 1, int(len(sorted_vals) * pct) - 1))
        return round(sorted_vals[idx], 2)

    p50 = round(statistics.median(success_latencies), 2) if success_latencies else 0.0
    p95 = _percentile(success_latencies, 0.95)
    p99 = _percentile(success_latencies, 0.99)

    return {
        "target": f"{base_url.rstrip('/')}/v1/documents/verify_upload",
        "sample_file": str(file_path),
        "duration_s": round(duration_s, 3),
        "users": users,
        "total_requests": total_requests,
        "valid_audits": valid_audits,
        "error_count": len(errors),
        "errors": errors,
        "throughput_rps": round(total_requests / duration_s, 2),
        "latency_ms": {
            "min": success_latencies[0] if success_latencies else 0.0,
            "p50": p50,
            "p95": p95,
            "p99": p99,
            "max": success_latencies[-1] if success_latencies else 0.0,
        },
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke/load test for POST /v1/documents/verify_upload")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--file", type=Path, default=DEFAULT_SAMPLE_FILE)
    parser.add_argument("--domain", default="academic")
    parser.add_argument("--users", type=int, default=1)
    parser.add_argument("--requests", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    summary = run_smoke_test(
        base_url=args.base_url,
        file_path=args.file,
        domain=args.domain,
        users=args.users,
        requests_per_user=args.requests,
        timeout=args.timeout,
    )
    print(f"Target: {summary['target']}")
    print(f"Sample: {summary['sample_file']}")
    print(f"Duration (s): {summary['duration_s']} | Throughput (req/s): {summary['throughput_rps']}")
    print(f"Users: {summary['users']} | Requests: {summary['total_requests']}")
    print(f"Valid audits: {summary['valid_audits']}/{summary['total_requests']}")
    print(f"Errors: {summary['error_count']}")
    print(f"Successful audit latency (ms): {summary['latency_ms']}")
    if summary["errors"]:
        print("Error details:", summary["errors"])


if __name__ == "__main__":
    main()

