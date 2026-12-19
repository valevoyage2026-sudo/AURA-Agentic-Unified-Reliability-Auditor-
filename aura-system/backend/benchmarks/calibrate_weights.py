"""
Evaluator Weight Calibration Benchmark for AURA (DEV3-R3).

Compares Fact / Citation / Contradiction weights:
- 0.50 / 0.30 / 0.20 (current production default)
- 0.50 / 0.20 / 0.30 (sprint plan candidate)
- Plus a simplex grid of candidate weights

Strict separation & reproducibility rules:
- Expected labels (expected_verdict, expected_bucket) are separated from inputs
  before any agent execution and are never used to derive VerificationResults.
- Per-agent VerificationResults are generated once deterministically and held fixed
  across every weight combination.
- Production EvaluatorAgent / aggregate_verdicts logic and guardrail precedence
  are reused directly without altering production defaults.
- Hand-authored multi-agent fixtures are evaluated separately and explicitly
  labeled as Fixture Validation.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

from app.agents.citation_agent import CitationVerificationAgent
from app.agents.evaluator_agent import EvaluatorAgent
from app.agents.fact_agent import FactVerificationAgent
from app.agents.logic_agent import ContradictionAgent
from app.graph.planner import decompose_claims
from app.retrieval.entity_resolver import resolve_entities
from app.retrieval.knowledge_graph import GraphRetriever
from app.schemas.schemas import Claim, Evidence, VerificationResult

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_BENCHMARK_PATH = BACKEND_DIR / "data" / "university_benchmarks.json"
CAMPUS_DOCS_DIR = BACKEND_DIR / "data" / "campus_docs"

CURRENT_DEFAULT_WEIGHTS: Dict[str, float] = {"fact": 0.50, "citation": 0.30, "contradiction": 0.20}
SPRINT_PLAN_WEIGHTS: Dict[str, float] = {"fact": 0.50, "citation": 0.20, "contradiction": 0.30}


@dataclass(frozen=True)
class BenchmarkInput:
    """Input-only representation with expected labels stripped."""

    case_id: str
    text: str
    claim_type: str
    category: str


@dataclass(frozen=True)
class ExpectedLabel:
    """Separated ground-truth labels used only for scoring evaluator outputs."""

    case_id: str
    expected_verdict: str
    expected_bucket: str


def load_university_cases(
    benchmark_path: Path = DEFAULT_BENCHMARK_PATH,
) -> Tuple[List[BenchmarkInput], Dict[str, ExpectedLabel]]:
    """Loads benchmark cases while strictly separating inputs from expected labels."""
    raw = json.loads(benchmark_path.read_text(encoding="utf-8"))
    inputs: List[BenchmarkInput] = []
    labels: Dict[str, ExpectedLabel] = {}

    for item in raw.get("test_cases", []):
        case_id = item["id"]
        inputs.append(
            BenchmarkInput(
                case_id=case_id,
                text=item["text"],
                claim_type=item["type"],
                category=item.get("category", ""),
            )
        )
        labels[case_id] = ExpectedLabel(
            case_id=case_id,
            expected_verdict=item["expected_verdict"],
            expected_bucket=item["expected_bucket"],
        )

    return inputs, labels


def _load_campus_passages(campus_dir: Path = CAMPUS_DOCS_DIR) -> List[Tuple[str, str]]:
    """Loads non-empty line/section passages from local campus policy markdown files."""
    passages: List[Tuple[str, str]] = []
    if not campus_dir.exists():
        return passages

    for md_file in sorted(campus_dir.glob("*.md")):
        source_id = md_file.stem
        for line in md_file.read_text(encoding="utf-8").splitlines():
            cleaned = line.strip().lstrip("#-* ").strip()
            if len(cleaned) >= 20:
                passages.append((source_id, cleaned))
    return passages


def _retrieve_offline_evidence(
    claim_text: str,
    passages: List[Tuple[str, str]],
    graph_retriever: GraphRetriever,
    top_k: int = 3,
) -> List[Evidence]:
    """
    Deterministic offline evidence lookup over campus_docs + GraphRetriever.
    Produces reproducible Evidence items without network or Qdrant dependencies.
    """
    stop_words = {
        "the", "a", "an", "is", "are", "was", "were", "in", "on", "at",
        "to", "for", "of", "and", "or", "by", "as", "with", "that", "this",
    }
    claim_tokens = set(re.findall(r"\w+", claim_text.lower())) - stop_words
    scored: List[Tuple[float, Evidence]] = []

    for source_id, text in passages:
        doc_tokens = set(re.findall(r"\w+", text.lower())) - stop_words
        if not claim_tokens or not doc_tokens:
            continue
        overlap = len(claim_tokens & doc_tokens) / max(len(claim_tokens), 1)
        if overlap >= 0.25:
            scored.append(
                (
                    overlap,
                    Evidence(
                        source_id=source_id,
                        text=text,
                        retrieval_method="vector",
                        confidence=round(min(0.95, 0.45 + overlap * 0.5), 2),
                        source_trust_tier=1,
                        last_verified="2026-01-01T00:00:00Z",
                    ),
                )
            )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    results = [ev for _, ev in scored[:top_k]]

    entities = resolve_entities(claim_text)
    if entities:
        results.extend(graph_retriever.graph_lookup(entities))

    return results


def generate_fixed_agent_results(
    input_cases: List[BenchmarkInput],
) -> Dict[str, List[VerificationResult]]:
    """
    Runs production verification agents once deterministically (with LLM calls
    bypassed for reproducibility) to produce fixed per-agent VerificationResults.
    """
    passages = _load_campus_passages()
    graph_retriever = GraphRetriever()
    fact_agent = FactVerificationAgent()
    citation_agent = CitationVerificationAgent()
    contradiction_agent = ContradictionAgent()

    fixed_results: Dict[str, List[VerificationResult]] = {}

    with patch("app.agents.skills.llm_client.generate", return_value=""), \
         patch("app.agents.fact_agent.rerank_evidence_bge", side_effect=RuntimeError("offline calibration")):
        for case in input_cases:
            claims: List[Claim] = decompose_claims(case.text)
            case_verifications: List[VerificationResult] = []

            for claim in claims:
                if claim.type in ("subjective", "unverifiable"):
                    continue

                ev_list = _retrieve_offline_evidence(claim.text, passages, graph_retriever)
                if claim.type == "citation":
                    case_verifications.append(citation_agent.run(claim, ev_list))
                elif claim.type in ("factual-atomic", "factual-compound"):
                    case_verifications.append(fact_agent.run(claim, ev_list))
                    if ev_list:
                        c_res = contradiction_agent.run(claim, ev_list)
                        if c_res.verdict == "contradicted":
                            case_verifications.append(c_res)

            if len(claims) > 1:
                for i in range(len(claims)):
                    for j in range(i + 1, len(claims)):
                        pair_res = contradiction_agent.run_pair_check(claims[i], claims[j])
                        if pair_res:
                            case_verifications.append(pair_res)

            fixed_results[case.case_id] = case_verifications

    graph_retriever.close()
    return fixed_results


def classify_case_sensitivity(verifications: List[VerificationResult]) -> str:
    """
    Classifies whether weights can affect aggregate_verdicts for a case,
    matching the exact guardrail precedence in skills.aggregate_verdicts.
    """
    if not verifications:
        return "guardrail_empty_or_unresolved"

    for v in verifications:
        if v.agent == "citation" and v.verdict == "invalid":
            return "guardrail_rule_1_invalid_citation"

    for v in verifications:
        if v.verdict == "contradicted" and v.confidence >= 0.7:
            return "guardrail_rule_2_high_conf_contradiction"

    non_empty = [v.verdict for v in verifications if v.verdict not in ("n/a",)]
    if not non_empty or all(verdict == "insufficient_evidence" for verdict in non_empty):
        return "guardrail_rule_3_unresolved"

    contributing_agents = {v.agent for v in verifications}
    if len(contributing_agents) < 2:
        return "single_agent_only"

    return "weight_sensitive"


def build_fixture_validation_cases() -> Tuple[Dict[str, List[VerificationResult]], Dict[str, ExpectedLabel]]:
    """
    Hand-authored multi-agent VerificationResult fixtures where >= 2 agents
    contribute outside guardrails so weight sensitivity can be validated.
    Explicitly labeled as Fixture Validation (separate from university_benchmarks.json).
    """
    fixtures: Dict[str, List[VerificationResult]] = {
        # Fact strongly supports (0.95), Citation weak (0.6*0.80=0.48), Contradiction n/a (0.5*0.85=0.425).
        # 0.50/0.30/0.20 -> 0.50*0.95 + 0.30*0.48 + 0.20*0.425 = 0.70 (borderline)
        # Heavy fact weights (e.g., 0.80/0.10/0.10) -> 0.85 (reliable)
        "fixture_001_fact_vs_weak_citation": [
            VerificationResult(
                claim_id="f1", agent="fact", verdict="supported",
                confidence=0.95, evidence_refs=["doc_1"], rationale="Supported by policy"
            ),
            VerificationResult(
                claim_id="f1", agent="citation", verdict="weak_attribution",
                confidence=0.80, evidence_refs=["doc_1"], rationale="Weak section match"
            ),
            VerificationResult(
                claim_id="f1", agent="contradiction", verdict="n/a",
                confidence=0.85, evidence_refs=["doc_1"], rationale="No conflict"
            ),
        ],
        # Fact supports (0.90), Citation supports (0.90), Contradiction low-conf (0.0*0.50=0.0, below 0.7 guardrail).
        # 0.50/0.30/0.20 -> 0.50*0.90 + 0.30*0.90 + 0.20*0.0 = 0.72 (borderline)
        # 0.50/0.20/0.30 -> 0.50*0.90 + 0.20*0.90 + 0.30*0.0 = 0.63 (borderline)
        # Low contradiction weight (0.70/0.20/0.10) -> 0.81 (reliable)
        "fixture_002_low_conf_contradiction_penalty": [
            VerificationResult(
                claim_id="f2", agent="fact", verdict="supported",
                confidence=0.90, evidence_refs=["doc_2"], rationale="Supported"
            ),
            VerificationResult(
                claim_id="f2", agent="citation", verdict="supported",
                confidence=0.90, evidence_refs=["doc_2"], rationale="Cited"
            ),
            VerificationResult(
                claim_id="f2", agent="contradiction", verdict="contradicted",
                confidence=0.50, evidence_refs=["doc_2"], rationale="Ambiguous numeric difference"
            ),
        ],
        # Fact insufficient (0.2*0.60=0.12), Citation supports (0.95), Contradiction n/a (0.5*0.80=0.40).
        # 0.50/0.30/0.20 -> 0.43 (unreliable)
        # 0.50/0.20/0.30 -> 0.37 (unreliable)
        # Citation-heavy (0.20/0.60/0.20) -> 0.67 (borderline)
        "fixture_003_citation_rescues_weak_fact": [
            VerificationResult(
                claim_id="f3", agent="fact", verdict="insufficient_evidence",
                confidence=0.60, evidence_refs=["doc_3"], rationale="Partial match"
            ),
            VerificationResult(
                claim_id="f3", agent="citation", verdict="supported",
                confidence=0.95, evidence_refs=["doc_3"], rationale="Direct citation"
            ),
            VerificationResult(
                claim_id="f3", agent="contradiction", verdict="n/a",
                confidence=0.80, evidence_refs=["doc_3"], rationale="No conflict"
            ),
        ],
        # Fact supports (0.85), Citation weak_attribution (0.6*0.85=0.51), Contradiction low-conf (0.0*0.40=0.0).
        # 0.50/0.30/0.20 -> 0.58 (borderline)
        # 0.50/0.20/0.30 -> 0.53 (borderline)
        # Contradiction-heavy (0.30/0.20/0.50) -> 0.36 (unreliable)
        "fixture_004_contradiction_weight_sensitivity": [
            VerificationResult(
                claim_id="f4", agent="fact", verdict="supported",
                confidence=0.85, evidence_refs=["doc_4"], rationale="Supported"
            ),
            VerificationResult(
                claim_id="f4", agent="citation", verdict="weak_attribution",
                confidence=0.85, evidence_refs=["doc_4"], rationale="Topical citation"
            ),
            VerificationResult(
                claim_id="f4", agent="contradiction", verdict="contradicted",
                confidence=0.40, evidence_refs=["doc_4"], rationale="Minor ambiguity"
            ),
        ],
    }

    labels = {
        "fixture_001_fact_vs_weak_citation": ExpectedLabel("fixture_001_fact_vs_weak_citation", "supported", "borderline"),
        "fixture_002_low_conf_contradiction_penalty": ExpectedLabel("fixture_002_low_conf_contradiction_penalty", "supported", "borderline"),
        "fixture_003_citation_rescues_weak_fact": ExpectedLabel("fixture_003_citation_rescues_weak_fact", "supported", "borderline"),
        "fixture_004_contradiction_weight_sensitivity": ExpectedLabel("fixture_004_contradiction_weight_sensitivity", "supported", "borderline"),
    }
    return fixtures, labels


def build_weight_grid() -> List[Tuple[str, Dict[str, float]]]:
    """
    Builds candidate weight combinations:
    - current_default (0.50 / 0.30 / 0.20)
    - sprint_plan (0.50 / 0.20 / 0.30)
    - 10%-step simplex grid with fact >= 0.20, citation >= 0.10, contradiction >= 0.10
    """
    candidates: List[Tuple[str, Dict[str, float]]] = [
        ("current_default", dict(CURRENT_DEFAULT_WEIGHTS)),
        ("sprint_plan", dict(SPRINT_PLAN_WEIGHTS)),
    ]
    seen = {
        (CURRENT_DEFAULT_WEIGHTS["fact"], CURRENT_DEFAULT_WEIGHTS["citation"], CURRENT_DEFAULT_WEIGHTS["contradiction"]),
        (SPRINT_PLAN_WEIGHTS["fact"], SPRINT_PLAN_WEIGHTS["citation"], SPRINT_PLAN_WEIGHTS["contradiction"]),
    }

    for f_step in range(2, 9):
        for c_step in range(1, 10 - f_step):
            k_step = 10 - f_step - c_step
            if k_step < 1:
                continue
            w = (round(f_step / 10, 2), round(c_step / 10, 2), round(k_step / 10, 2))
            if w in seen:
                continue
            seen.add(w)
            candidates.append((
                f"grid_{int(w[0]*100)}_{int(w[1]*100)}_{int(w[2]*100)}",
                {"fact": w[0], "citation": w[1], "contradiction": w[2]},
            ))

    return candidates


def evaluate_weight_set(
    evaluator: EvaluatorAgent,
    fixed_verifications: Dict[str, List[VerificationResult]],
    expected_labels: Dict[str, ExpectedLabel],
    weights: Dict[str, float],
) -> Dict[str, Any]:
    """Evaluates a single weight configuration against fixed VerificationResults."""
    total = len(fixed_verifications)
    bucket_matches = 0
    weight_sensitive_total = 0
    weight_sensitive_matches = 0
    scores: List[float] = []
    buckets: Dict[str, str] = {}

    for case_id, verifications in fixed_verifications.items():
        report = evaluator.evaluate(verifications, base_weights=weights)
        expected = expected_labels[case_id].expected_bucket
        matched = report.bucket == expected
        if matched:
            bucket_matches += 1

        sensitivity = classify_case_sensitivity(verifications)
        if sensitivity == "weight_sensitive":
            weight_sensitive_total += 1
            if matched:
                weight_sensitive_matches += 1

        scores.append(report.score)
        buckets[case_id] = report.bucket

    return {
        "weights": weights,
        "total_cases": total,
        "bucket_matches": bucket_matches,
        "bucket_accuracy": round(bucket_matches / total, 4) if total else 0.0,
        "weight_sensitive_cases": weight_sensitive_total,
        "weight_sensitive_matches": weight_sensitive_matches,
        "mean_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
        "buckets": buckets,
    }


def run_calibration(benchmark_path: Path = DEFAULT_BENCHMARK_PATH) -> Dict[str, Any]:
    """Runs the full calibration comparison on university_benchmarks.json and fixture validation."""
    evaluator = EvaluatorAgent()
    weight_grid = build_weight_grid()

    # 1. University benchmarks (reproducible fixed agent results, labels separated)
    input_cases, univ_labels = load_university_cases(benchmark_path)
    univ_verifications = generate_fixed_agent_results(input_cases)
    univ_breakdown: Dict[str, int] = {}
    for verifs in univ_verifications.values():
        cat = classify_case_sensitivity(verifs)
        univ_breakdown[cat] = univ_breakdown.get(cat, 0) + 1

    univ_results = [
        {"name": name, **evaluate_weight_set(evaluator, univ_verifications, univ_labels, w)}
        for name, w in weight_grid
    ]
    univ_best_acc = max(r["bucket_accuracy"] for r in univ_results)
    univ_tied = [r["name"] for r in univ_results if r["bucket_accuracy"] == univ_best_acc]

    # 2. Fixture validation (hand-authored multi-agent cases)
    fixture_verifications, fixture_labels = build_fixture_validation_cases()
    fixture_breakdown: Dict[str, int] = {}
    for verifs in fixture_verifications.values():
        cat = classify_case_sensitivity(verifs)
        fixture_breakdown[cat] = fixture_breakdown.get(cat, 0) + 1

    fixture_results = [
        {"name": name, **evaluate_weight_set(evaluator, fixture_verifications, fixture_labels, w)}
        for name, w in weight_grid
    ]
    fixture_best_acc = max(r["bucket_accuracy"] for r in fixture_results)
    fixture_tied = [r["name"] for r in fixture_results if r["bucket_accuracy"] == fixture_best_acc]

    return {
        "university_benchmarks": {
            "total_cases": len(input_cases),
            "sensitivity_breakdown": univ_breakdown,
            "weight_sensitive_cases": univ_breakdown.get("weight_sensitive", 0),
            "results": univ_results,
            "best_accuracy": univ_best_acc,
            "tied_top_configs": univ_tied,
            "distinguishes_weights": len(set(r["bucket_accuracy"] for r in univ_results)) > 1
            or len(set(r["mean_score"] for r in univ_results)) > 1,
        },
        "fixture_validation": {
            "total_cases": len(fixture_verifications),
            "sensitivity_breakdown": fixture_breakdown,
            "weight_sensitive_cases": fixture_breakdown.get("weight_sensitive", 0),
            "results": fixture_results,
            "best_accuracy": fixture_best_acc,
            "tied_top_configs": fixture_tied,
            "distinguishes_weights": len(set(r["bucket_accuracy"] for r in fixture_results)) > 1
            or len(set(r["mean_score"] for r in fixture_results)) > 1,
        },
    }


def _print_section(title: str, section: Dict[str, Any]) -> None:
    print("\n" + "=" * 76)
    print(title)
    print("=" * 76)
    print(f"Total cases: {section['total_cases']}")
    print(f"Weight-sensitive cases: {section['weight_sensitive_cases']}")
    print(f"Case breakdown: {section['sensitivity_breakdown']}")
    print(f"Distinguishes weights: {section['distinguishes_weights']}")
    print("-" * 76)
    print(f"{'Config':<20} | {'Fact/Cit/Con':<16} | {'Acc':<8} | {'Matches':<9} | {'MeanScore':<9}")
    print("-" * 76)

    # Show current_default, sprint_plan, and top/bottom grid entries
    results = section["results"]
    for r in results:
        w = r["weights"]
        w_str = f"{w['fact']:.2f}/{w['citation']:.2f}/{w['contradiction']:.2f}"
        matches = f"{r['bucket_matches']}/{r['total_cases']}"
        print(f"{r['name']:<20} | {w_str:<16} | {r['bucket_accuracy']:<8.4f} | {matches:<9} | {r['mean_score']:<9.4f}")

    print("-" * 76)
    print(f"Best accuracy: {section['best_accuracy']:.4f} | Tied top configs ({len(section['tied_top_configs'])}): {', '.join(section['tied_top_configs'][:8])}{'...' if len(section['tied_top_configs']) > 8 else ''}")


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--thresholds", action="store_true", help="sweep MIN_COVERAGE and borderline thresholds")
    ap.add_argument(
        "--dataset",
        type=Path,
        default=BACKEND_DIR / "benchmarks" / "academic_holdout.json",
        help="labeled dataset for --thresholds",
    )
    args = ap.parse_args()

    if args.thresholds:
        res = sweep_thresholds(args.dataset)
        print(f"Dataset: {args.dataset} ({res['total_cases']} cases)")
        print(
            f"{'Config':<26} | {'MinCov':<6} | {'NLI':<5} | {'Neu':<5} | {'Band':<9} | "
            f"{'Acc':<6} | {'MacF1':<6} | {'ConRec':<6} | {'FCR':<6} | {'OAR':<6} | {'Abst':<6} | {'Rerank'}"
        )
        print("-" * 130)
        for r in res["results"]:
            c = r["config"]
            band = f"{c['borderline_low']:.2f}-{c['borderline_high']:.2f}"
            print(
                f"{c['name']:<26} | {c['min_coverage']:<6.2f} | {c['nli_confident_threshold']:<5.2f} | "
                f"{c['nli_neutral_threshold']:<5.2f} | {band:<9} | {r['accuracy']:<6.3f} | {r['macro_f1']:<6.3f} | "
                f"{r['conflict_recall']:<6.3f} | {r['false_contradiction_rate']:<6.3f} | "
                f"{r['over_abstention_rate']:<6.3f} | {r['abstention_rate']:<6.3f} | {r['rerank_status']}"
            )
        print("Recommended:", res["recommended"])
        return

    report = run_calibration()
    _print_section("1. UNIVERSITY BENCHMARKS (data/university_benchmarks.json)", report["university_benchmarks"])
    _print_section("2. FIXTURE VALIDATION (Hand-Authored Multi-Agent Cases)", report["fixture_validation"])


@dataclass(frozen=True)
class ThresholdConfig:
    """Configurable threshold set (does not alter production defaults)."""

    name: str
    min_coverage: float = 0.60
    min_applicable_cov: float = 0.45
    nli_confident_threshold: float = 0.70
    nli_neutral_threshold: float = 0.85
    rerank_low: float = 0.45
    rerank_high: float = 0.65
    borderline_low: float = 0.50
    borderline_high: float = 0.80


def build_threshold_grid() -> List[ThresholdConfig]:
    """Candidate MIN_COVERAGE, NLI, rerank band, and final borderline band configs (includes production default)."""
    configs: List[ThresholdConfig] = [ThresholdConfig(name="production_default")]
    for min_cov in (0.45, 0.55, 0.60, 0.70):
        for nli_conf, nli_neu in ((0.60, 0.80), (0.70, 0.85), (0.75, 0.90)):
            if (min_cov, nli_conf, nli_neu) == (0.60, 0.70, 0.85):
                continue
            configs.append(
                ThresholdConfig(
                    name=f"cov{min_cov:.2f}_nli{nli_conf:.2f}_neu{nli_neu:.2f}",
                    min_coverage=min_cov,
                    nli_confident_threshold=nli_conf,
                    nli_neutral_threshold=nli_neu,
                )
            )
    # Borderline bucket band variations (affect aggregate_verdicts)
    for b_low, b_high in ((0.40, 0.75), (0.50, 0.85), (0.55, 0.80)):
        configs.append(
            ThresholdConfig(
                name=f"band_{b_low:.2f}_{b_high:.2f}",
                borderline_low=b_low,
                borderline_high=b_high,
            )
        )
    # Rerank band variations (affect FactVerificationAgent rerank trigger; never downloads models)
    for r_low, r_high in ((0.35, 0.70), (0.50, 0.60)):
        configs.append(
            ThresholdConfig(
                name=f"rerank_{r_low:.2f}_{r_high:.2f}",
                rerank_low=r_low,
                rerank_high=r_high,
            )
        )
    return configs


def compute_threshold_metrics(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute Accuracy, Macro F1, Conflict Recall, FCR, OAR, and Abstention Rate."""
    labels = ("supported", "contradicted", "insufficient_evidence")
    total = len(rows)
    correct = sum(r["expected"] == r["predicted"] for r in rows)

    f1s: List[float] = []
    recalls: Dict[str, float] = {}
    for lab in labels:
        tp = sum(r["expected"] == lab and r["predicted"] == lab for r in rows)
        fp = sum(r["expected"] != lab and r["predicted"] == lab for r in rows)
        fn = sum(r["expected"] == lab and r["predicted"] != lab for r in rows)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        recalls[lab] = rec
        f1s.append((2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0)

    not_contra = [r for r in rows if r["expected"] != "contradicted"]
    not_insuff = [r for r in rows if r["expected"] != "insufficient_evidence"]
    false_contra = sum(r["predicted"] == "contradicted" for r in not_contra)
    over_abstain = sum(r["predicted"] == "insufficient_evidence" for r in not_insuff)
    abstained = sum(r["predicted"] == "insufficient_evidence" for r in rows)

    return {
        "cases": total,
        "accuracy": round(correct / total, 4) if total else 0.0,
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "conflict_recall": round(recalls["contradicted"], 4),
        "false_contradiction_rate": round(false_contra / len(not_contra), 4) if not_contra else 0.0,
        "over_abstention_rate": round(over_abstain / len(not_insuff), 4) if not_insuff else 0.0,
        "abstention_rate": round(abstained / total, 4) if total else 0.0,
    }


def recompute_case_decision(
    signal: Dict[str, Any],
    cfg: ThresholdConfig,
    reranker_fn: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Recompute verdict, confidence, reliability bucket, and rerank status for `cfg`.
    Never downloads a reranker model: if a confidence falls inside [rerank_low, rerank_high]
    and no reranker is already cached/supplied, reports rerank_status="unevaluated".
    """
    from app.agents.skills import (
        _BGE_RERANKER_CACHE,
        _has_applicable_evidence,
        aggregate_verdicts,
        compare_claim_to_segment,
        deterministic_check,
        predict_nli_entailment,
        split_segments,
    )

    claim_text: str = signal["claim"]
    evidence: List[Evidence] = signal["evidence"]
    rerank_status = "not_triggered"
    if not evidence:
        return {"verdict": "insufficient_evidence", "confidence": 0.0, "bucket": "unresolved", "rerank_status": rerank_status}

    if signal.get("policy_conflict"):
        verdict, confidence = "contradicted", 0.9
    elif not _has_applicable_evidence(claim_text, evidence, min_applicable_cov=cfg.min_applicable_cov):
        verdict, confidence = "insufficient_evidence", 0.3
    else:
        nli_res = predict_nli_entailment(
            claim_text,
            evidence,
            nli_confident_threshold=cfg.nli_confident_threshold,
            nli_neutral_threshold=cfg.nli_neutral_threshold,
        )
        if nli_res is not None:
            verdict, confidence = nli_res[0], nli_res[1]
        elif signal.get("llm_verdict"):
            verdict = signal["llm_verdict"]
            confidence = float(signal.get("llm_confidence", 0.6))
        else:
            hits = []
            for ev in evidence:
                for seg in (split_segments(ev.text) if "\n" in ev.text else [ev.text]):
                    v, cov = compare_claim_to_segment(claim_text, seg, min_coverage=cfg.min_coverage)
                    if v:
                        hits.append((cov, v, ev.confidence))
            if not hits:
                verdict, confidence = "insufficient_evidence", 0.3
            else:
                hits.sort(key=lambda x: -x[0])
                verdict, confidence = hits[0][1], float(hits[0][2])

        if cfg.rerank_low <= confidence <= cfg.rerank_high:
            has_reranker = reranker_fn is not None or bool(_BGE_RERANKER_CACHE)
            if not has_reranker:
                rerank_status = "unevaluated"
            elif reranker_fn is not None:
                reranked = reranker_fn(claim_text, evidence)
                rerank_status = "evaluated"
                if reranked and reranked != evidence:
                    nli2 = predict_nli_entailment(
                        claim_text,
                        reranked,
                        nli_confident_threshold=cfg.nli_confident_threshold,
                        nli_neutral_threshold=cfg.nli_neutral_threshold,
                    )
                    if nli2 is not None:
                        verdict, confidence = nli2[0], nli2[1]

    final_v, note = deterministic_check(claim_text, verdict, evidence)
    if note:
        confidence = min(confidence, 0.5) if final_v == "insufficient_evidence" else max(confidence, 0.9)

    report = aggregate_verdicts(
        [
            VerificationResult(
                claim_id=str(signal.get("id", "c")),
                agent="fact",
                verdict=final_v,
                confidence=confidence,
                evidence_refs=[e.source_id for e in evidence if e.source_id],
                rationale="calibration",
            )
        ],
        borderline_low=cfg.borderline_low,
        borderline_high=cfg.borderline_high,
    )
    return {
        "verdict": final_v,
        "confidence": confidence,
        "bucket": report.bucket,
        "rerank_status": rerank_status,
    }


def recompute_case_verdict(signal: Dict[str, Any], cfg: ThresholdConfig) -> str:
    """Recompute verdict from captured intermediate evidence/NLI/LLM/numeric signals for `cfg`."""
    return recompute_case_decision(signal, cfg)["verdict"]


def capture_threshold_signals(cases_file: Path) -> List[Dict[str, Any]]:
    """Capture retrieved evidence, coverage, and baseline signals once per case."""
    from app.agents.skills import assess_claim_against_evidence, content_terms
    from app.core.compliance_service import compliance_service

    compliance_service.sync_ground_truth_documents()
    raw = json.loads(cases_file.read_text(encoding="utf-8"))
    cases = raw.get("cases", [])
    signals: List[Dict[str, Any]] = []
    for c in cases:
        ev = compliance_service.find_policy_evidence(c["claim"], org_id="default")
        c_terms = content_terms(c["claim"])
        max_cov = max((len(c_terms & content_terms(e.text)) / len(c_terms) for e in ev), default=0.0) if c_terms else 0.0
        rv, _, rrat = assess_claim_against_evidence(c["claim"], ev) if ev else ("insufficient_evidence", [], "")
        signals.append({
            "id": c["id"],
            "claim": c["claim"],
            "expected": c["expected"],
            "evidence": ev,
            "max_coverage": round(max_cov, 4),
            "policy_conflict": rv == "contradicted" and rrat.startswith("Conflicting active policies:"),
            "llm_verdict": None,
        })
    return signals


def evaluate_threshold_config(
    signals: List[Dict[str, Any]],
    cfg: ThresholdConfig,
    reranker_fn: Optional[Any] = None,
) -> Dict[str, Any]:
    """Score one ThresholdConfig over pre-captured signals."""
    decisions = [recompute_case_decision(s, cfg, reranker_fn=reranker_fn) for s in signals]
    rows = [
        {"id": s["id"], "expected": s["expected"], "predicted": d["verdict"]}
        for s, d in zip(signals, decisions)
    ]
    metrics = compute_threshold_metrics(rows)
    bucket_counts: Dict[str, int] = {}
    rerank_unevaluated = 0
    rerank_evaluated = 0
    for d in decisions:
        b = d["bucket"]
        bucket_counts[b] = bucket_counts.get(b, 0) + 1
        if d["rerank_status"] == "unevaluated":
            rerank_unevaluated += 1
        elif d["rerank_status"] == "evaluated":
            rerank_evaluated += 1
    if rerank_unevaluated:
        rerank_summary = f"unevaluated ({rerank_unevaluated} in band)"
    elif rerank_evaluated:
        rerank_summary = f"evaluated ({rerank_evaluated} in band)"
    else:
        rerank_summary = "not_triggered"
    return {
        "config": {
            "name": cfg.name,
            "min_coverage": cfg.min_coverage,
            "min_applicable_cov": cfg.min_applicable_cov,
            "nli_confident_threshold": cfg.nli_confident_threshold,
            "nli_neutral_threshold": cfg.nli_neutral_threshold,
            "rerank_low": cfg.rerank_low,
            "rerank_high": cfg.rerank_high,
            "borderline_low": cfg.borderline_low,
            "borderline_high": cfg.borderline_high,
        },
        "bucket_counts": bucket_counts,
        "rerank_status": rerank_summary,
        **metrics,
    }


def sweep_thresholds(
    cases_file: Path = BACKEND_DIR / "benchmarks" / "academic_holdout.json",
    grid: Optional[List[ThresholdConfig]] = None,
    signals: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Sweep threshold configurations without modifying production defaults."""
    sigs = signals if signals is not None else capture_threshold_signals(cases_file)
    cfgs = grid if grid is not None else build_threshold_grid()
    results = [evaluate_threshold_config(sigs, cfg) for cfg in cfgs]
    results.sort(key=lambda r: (-r["accuracy"], -r["macro_f1"], r["false_contradiction_rate"], r["over_abstention_rate"]))

    recommended = None
    if len(sigs) >= 20 and results:
        top = results[0]
        if top["false_contradiction_rate"] <= 0.05:
            recommended = top["config"]

    return {
        "total_cases": len(sigs),
        "results": results,
        "recommended": recommended,
    }


if __name__ == "__main__":
    main()

