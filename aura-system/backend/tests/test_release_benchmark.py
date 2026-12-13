import json
import os
import subprocess
import sys
from pathlib import Path

from benchmarks.run_benchmark import check_release


def _make_metrics(
    cases: int = 100,
    correct: int = 90,
    false_contradictions: int = 1,
    not_contradicted: int = 50,
    over_abstentions: int = 9,
    answerable: int = 90,
    fabrications: int = 0,
    out_of_policy: int = 10,
) -> dict:
    return {
        "cases": cases,
        "counts": {
            "correct": correct,
            "false_contradictions": false_contradictions,
            "not_contradicted": not_contradicted,
            "over_abstentions": over_abstentions,
            "answerable": answerable,
            "fabrications": fabrications,
            "out_of_policy": out_of_policy,
        },
    }


def test_release_exact_boundaries_pass():
    # Exact boundaries: 90.00% acc, 2.00% false contra (1/50), 0% fab, 10.00% over-abstain (9/90)
    metrics = _make_metrics()
    _, failures = check_release(metrics)
    assert failures == []


def test_release_unrounded_just_below_boundary_fails():
    # 899/1000 = 89.90% (would round to 0.900 at 3 decimals) must FAIL
    metrics = _make_metrics(cases=1000, correct=899, not_contradicted=500, false_contradictions=10, answerable=900, over_abstentions=90, out_of_policy=100, fabrications=0)
    _, failures = check_release(metrics)
    assert any("accuracy" in f for f in failures)


def test_release_nonzero_fabrication_fails():
    metrics = _make_metrics(fabrications=1, out_of_policy=100)
    _, failures = check_release(metrics)
    assert any("fabrication_rate" in f for f in failures)


def test_release_zero_denominator_fails():
    metrics = _make_metrics(out_of_policy=0, fabrications=0)
    _, failures = check_release(metrics)
    assert any("fabrication_rate" in f and "denominator is 0" in f for f in failures)


def test_release_cli_missing_and_undersized_and_failing(tmp_path: Path):
    backend_dir = Path(__file__).resolve().parent.parent
    env = os.environ.copy()

    # 1. Missing dataset -> nonzero exit code
    missing_res = subprocess.run(
        [sys.executable, "-m", "benchmarks.run_benchmark", "--release-check", "--dataset", str(tmp_path / "missing.json")],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
    )
    assert missing_res.returncode != 0

    # 2. Undersized dataset (<100 cases) -> nonzero exit code
    small_file = tmp_path / "small.json"
    small_file.write_text(json.dumps({"domain": "academic", "version": 1, "cases": [{"id": "s1", "claim": "CS 101 is 4 credits.", "expected": "supported"}]}))
    small_res = subprocess.run(
        [sys.executable, "-m", "benchmarks.run_benchmark", "--release-check", "--dataset", str(small_file)],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
    )
    assert small_res.returncode != 0
    assert "requires at least 100" in small_res.stdout

    # 3. Deliberately failing 100-case dataset -> nonzero exit code
    failing_cases = [
        {"id": f"f-{i:03d}", "claim": "CS 999 is a required underwater basket weaving course.", "expected": "supported"}
        for i in range(100)
    ]
    failing_file = tmp_path / "failing.json"
    failing_file.write_text(json.dumps({"domain": "academic", "version": 1, "cases": failing_cases}))
    fail_res = subprocess.run(
        [sys.executable, "-m", "benchmarks.run_benchmark", "--release-check", "--dataset", str(failing_file)],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
    )
    assert fail_res.returncode != 0
    assert "RELEASE CHECK RESULT: FAIL" in fail_res.stdout

