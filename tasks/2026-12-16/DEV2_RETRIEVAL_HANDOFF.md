# AURA retrieval handoff

**Date:** 2026-12-16  
**Status:** Dev 3 verification passed with supplied evidence. Dev 2 retrieval changes and Dev 3 end-to-end retest are pending.

The local development baseline is 35/37 in `aura-system/backend/eval_result_split_v5.json`. It recorded 16/16 supported cases, 12/14 contradiction cases, and 7/7 uncovered cases. These are reported local results. The independent holdout and release sign-off remain open.

| Case | Required evidence | Current behavior | Acceptance check |
|---|---|---|---|
| Q19- | The graduation policy says “A minimum of 120 credits in total” and separately specifies a minimum cumulative GPA of 2.00. | The credit passage ranked fifth. Supplying both passages produced `contradicted` via the numeric check. The live audit abstained. | Both applicable clauses reach verification. The API returns `contradicted` and cites the 120-credit rule. Q19+ remains supported. |
| Q24- | The applicable library overdue-fines rule states $5 per day with a $100 maximum. | The exact rule ranked fifth. Supplying it produced `contradicted` via NLI. The live audit abstained. | The exact rule reaches verification. The API returns `contradicted` and cites that rule. Q24+ remains supported. |

## Handoff and retest

1. **Dev 2** traces the recorded ranking on the final checkout and adjusts retrieval if confirmed. Record exact passages, ranks, and what the standard audit sends to the verifier. Add focused retrieval regression coverage for both rules.
2. **Dev 3** verifies both claims through the ordinary live audit path without injecting evidence. Check verdicts, citations, and the corresponding positive controls.
3. **Dev 3** reruns the 37-case KVU pack using the same models and verifier settings. Save a separate result and report changed verdicts, false contradictions, definitive verdicts on uncovered cases, and latency against the 35/37 baseline.

Keep claim splitting checked in the local checklist. Track the retrieval dependency as open until the integrated retest passes. Keep holdout-based tuning open until the independent holdout is available.

---

## Update — 2026-12-19

**Latest benchmark:** `aura-system/backend/eval_result_kvu_fixed.json` — **35/37 (`94.59%`)** (`match` **16/16**, `conflict` **12/14**, `not_covered` **7/7**, `p50 0.2s`, `p95 2.5s`).  
**Academic development holdout:** `benchmarks/academic_holdout.json` — **20/20 (`100%`)**.

### Resolved Cases (`[x]`)
- [x] **`h-06`:** Course-code normalization (`extract_course_codes()` in `content_terms()`) and `_filter_applicable_course_evidence()` (`app/agents/skills.py`, `app/agents/fact_agent.py`). Fixed `contradicted` → **`supported`**.
- [x] **`h-11`:** Full calendar-date conflict detection (`extract_full_dates()`, `detect_date_conflict()` in `deterministic_check()`, `app/agents/skills.py`). Fixed `supported` → **`contradicted`**.
- [x] **`h-13`:** Cross-year degree conferral date conflict (`2026-01-05` vs `2025-12-20`) caught by `detect_date_conflict()`. Fixed `supported` → **`contradicted`**.
- [x] **`Q12+`:** Written-number (`"eighteen"` == `"18"`) NLI neutral guard in `predict_nli_entailment()` (`app/agents/skills.py`). Restored `insufficient_evidence` → **`supported`**.
- [x] **`Q14+`:** Fixed false `"Conflicting active policies"` by using `contradicted` (`close` hits within `top - 0.15`) instead of `contradicted_all` in `assess_claim_against_evidence()` (`app/agents/skills.py`). Restored `contradicted` → **`supported`**.

### Remaining Dev 2 Retrieval Issues (`[ ]`)

| Case | Claim | Expected | Actual (`eval_result_kvu_fixed.json`) | Historical Rank (2026-12-16) | Root Cause & Deciding Evidence |
|---|---|---|---|---|---|
| `Q19-` | `Graduation requires 100 total credits and a cumulative GPA of at least 2.00.` | `contradicted` | `insufficient_evidence` | Rank **5** (outside top 3) | Deciding passage (`Graduation_Requirements_Policy.pdf: Credit Requirements ... A minimum of 120 credits in total.`) falls outside `limit=3`. When supplied, verifier returns **`contradicted`** via `deterministic_check()` (`100 credit` vs `120 credit`). |
| `Q24-` | `The late return fee is $25.00 per day, with no maximum.` | `contradicted` | `insufficient_evidence` | Rank **5** (outside top 3) | Exact overdue-fines rule (`Library_and_Lab_Access_Rules.txt: OVERDUE FINES ... $5.00 per day, up to a maximum of $100.00.`) falls outside `limit=3`. When supplied, verifier returns **`contradicted`** via NLI (`0.999`). |

### Relevant Source Files & Functions
- `app/core/compliance_service.py`: `find_policy_evidence()`, `_doc_segments()`
- `app/retrieval/dense_index.py`: `DenseIndex.search()`
- `app/agents/skills.py`: `content_terms()`, `extract_values()`, `predict_nli_entailment()`, `deterministic_check()`
- `app/agents/fact_agent.py`: `FactVerificationAgent.run()`

### Recommended Retrieval Investigation (No Hardcoded Cases)
1. Trace BM25 + dense RRF scores (`k=60`, `0.02 * bonus`) for `Q19-` and `Q24-` on the current checkout to confirm why the deciding passages remain below rank 3 (historical finding: both ranked 5th).
2. Measure **Recall@3** and **Recall@5** across the KVU pack and `academic_holdout.json` before and after any general-purpose ranking change (e.g., query-term weighting, compound-clause coverage, or candidate depth).
3. Keep verifier thresholds, model settings, and award/course-code guards unchanged; do not hardcode benchmark-specific rules.

### Regression Prevention & Benchmark Commands
```bash
# Focused regression suite (target: 46+ passed, 0 failed)
docker exec aura-backend pytest tests/test_calibration.py tests/test_release_benchmark.py tests/test_override_feedback.py tests/unit/test_planner.py tests/test_retrieval.py tests/test_retrieval_algorithms.py -q

# Academic 20-case holdout sweep (target: 20/20, 1.000)
docker exec aura-backend python -m benchmarks.calibrate_weights --thresholds --dataset benchmarks/academic_holdout.json

# Full 37-case KVU pack (from aura-system/backend; save to a fresh filename)
python3 scripts/eval_answer_key.py --pack "$HOME/Downloads/Aura test/Policy test" --out eval_result_kvu_dev2.json
```

### Acceptance Criteria (`[ ]`)
- [ ] `Q19-` and `Q24-` deciding passages reach the verifier via the normal audit API (`limit=3` or justified general-purpose change) and return **`contradicted`** with accurate citations.
- [ ] `Q19+`, `Q24+`, and all currently passing KVU cases (35/37) remain correct (target **37/37**, `not_covered` **7/7**, zero false contradictions).
- [ ] `benchmarks/academic_holdout.json` remains **20/20 (`1.000`)** and focused regression tests remain green.
