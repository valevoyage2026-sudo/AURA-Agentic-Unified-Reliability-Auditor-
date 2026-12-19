# AURA Accuracy re-verification

## Latest recorded checks

These results were reported from Swayam's local Docker stack during development. Re-run on the exact revision being signed off. Record the commit and any local diff because a Git SHA alone may omit uncommitted changes.

| Area | Reported evidence | Re-verification target |
|---|---|---|
| Backend and policy ingestion | Backend healthy; pypdf 7.4.0 importable after rebuild; 25/25 pack policies accepted. | Verify health, the PDF import, and all 25 uploads, including 21 PDFs. |
| Automated KVU baseline | Initial valid local run 27/37 in `eval_result_local.json`; final verifier run 35/37 in `eval_result_split_v5.json`. | Run all 37 cases and record per-case verdicts. Latest observed misses were Q19- and Q24-. |
| Test-pack error analysis | All 10 misses from the 27/37 run traced and grouped. | Use the saved run for historical comparison. The independent holdout analysis remains open. |
| Hybrid retrieval | On the 10 originally failed cases, collective passage coverage was 4/10, 7/10, and 9/10 at ranks 1, 3, and 5 after rechecking compound claims. | Use the same labels and report the denominator. BGE reranker was skipped in that Docker diagnostic. |
| Clause and table context | `test_segment_context.py`: 5 passed. | Verify table rows retain column and section context and verbatim snippets remain usable. |
| Supersession | Supersession and two retrieval files: 16 passed. Live term cases verified. | Verify dates before and on/after replacement, undated policies, both calendars, and reviewer-visible conflict with both sources. |
| NLI-first verification | Live ONNX support and contradiction smoke passed. Focused suite reached 38 passed. The final NLI stage scored 33/37. | Check scoped week rows, inclusive thresholds, compound evidence, uncovered-claim abstention, and borderline Ollama fallback. |
| Normalization | Focused suite reached 39 passed; `eval_result_norm.json` scored 34/37. | Verify ISO dates and same-policy compound evidence. Separately confirm broader number/unit equivalence and only/except/unless coverage before claiming full checklist coverage. |
| Claim splitting and subject grounding | Planner/workflow/guard suite previously 43 passed. Latest planner suite 19 passed. Live unmapped Merit Scholarship abstained and preserved offsets. | Test independent clauses, shared subjects, clear and ambiguous pronouns, award-scoped evidence, and exact original spans. |
| Numeric contradiction and remaining live misses | Q19- returns contradicted with both clauses supplied. Q24- returns contradicted with the exact fine rule supplied. | Use the normal audit API after Dev 2's retrieval change. See [Dev 2 handoff](DEV2_RETRIEVAL_HANDOFF.md). |

## Re-run on Swayam's Ubuntu laptop

From the **AURA repository root**, check the revision, container, and active Ollama model. The recorded setup used `qwen2.5:3b`, hybrid BM25 plus `nomic-embed-text` with Qdrant, and the cached NLI xsmall model. Confirm effective settings and availability before comparing runs.

```bash
git status --short --branch
git log -1 --oneline
curl -fsS http://localhost:8000/health
docker exec aura-backend printenv OLLAMA_MODEL
docker exec aura-backend python -c 'import pypdf; print(pypdf.__version__)'
docker exec aura-backend pytest tests/unit/test_planner.py -q
docker exec aura-backend pytest tests/unit/test_workflow.py tests/test_agent_guard.py -q
docker exec aura-backend pytest tests/test_segment_context.py tests/test_supersession.py -q
docker exec aura-backend pytest tests/test_retrieval.py tests/test_retrieval_algorithms.py -q
```

From **`aura-system/backend` on the laptop**, run the scorer with the same working Python environment used in the earlier local run. The command uses a fresh output filename; choose another name if it already exists. The scorer registers a test organization and uploads policies. Point it at the local test instance.

```bash
python3 scripts/eval_answer_key.py \
  --pack "$HOME/Downloads/Aura test/Policy test" \
  --out eval_result_reverify_2026-12-16.json
```

A valid run requires 25/25 successful policy ingestions and 37 valid audit responses. Record the output filename, test commands and counts, active model paths, category totals, wrong abstentions, false contradictions, uncovered-case errors, and p50/p95 latency. Report model fallback and API or ingestion failures separately.

## Open Accuracy work

Holdout-based confidence tuning and release sign-off await the independent holdout. Table-aware PDF upload and scan OCR remain a separate checklist item.

### Reviewer-override feedback verification

- `POST /v1/documents/verify_upload` (`grad_check.txt`) → `trace_audit_957146763ecd`, `claim_4c0fcd7686`, `insufficient_evidence`; `GET /v1/reviews` → `total: 1`.
- `POST /v1/reviews/trace_audit_957146763ecd/claim_4c0fcd7686` (`decision: "override"`, `new_verdict: "contradicted"`) → `200 OK` persisted.
- `export_override_candidates` + `approve_override_candidate` + re-export → `added: 0, skipped_duplicates: 1`, `approved_eval_count: 1` (`pending_excluded: 1`), `academic_holdout.json` untouched.
- `docker exec aura-backend pytest tests/test_override_feedback.py -q` → **1 passed** in `0.06s`.
- `docker exec aura-backend pytest tests/unit/test_planner.py -q` → **19 passed** in `0.14s`.
- Approved override case (`"Graduation requires 100 total credits."`, `want: contradicted`) scored via `/v1/verify` in a fresh org → `insufficient_evidence` (`Zero evidence retrieved across all sources (short-circuit).`).

### Table-aware PDF & Scan OCR check

- Added `pdfplumber>=0.11.0` to `aura-system/backend/requirements.txt` and rebuilt `aura-backend`.
- `curl -fsS http://localhost:8000/health` → `{"status":"healthy","persistent_storage":true}`; `OLLAMA_MODEL=qwen2.5:3b`; `docker exec aura-backend python -c "import pdfplumber; print(pdfplumber.__version__)"` → `0.11.11`.
- Wired `_extract_with_pypdf_fallback` (`pdfplumber` with `pypdf` fallback) into `_extract_policy_text` in `aura-system/backend/app/main.py`.
- `POST /v1/documents/ground_truth/upload` (`Withdrawal_and_Refund_Schedule_2026-2027.pdf`) → `200 OK`; retrieved rank-1 Week 3 passage: `Withdrawal_and_Refund_Schedule_2026-2027.pdf: Week of term: Week 3 | Fall 2026 dates: Sep 7 - Sep 13 | Spring 2027 dates: Feb 1 - Feb 7 | Tuition refund: 60%`.
- `docker exec aura-backend pytest tests/test_segment_context.py -q` → **5 passed** in `1.24s`.
- Added `tesseract-ocr` to `aura-system/backend/Dockerfile` and `pytesseract>=0.3.10` to `aura-system/backend/requirements.txt` (`pypdfium2` already installed via `pdfplumber`); rebuilt `aura-backend`.
- `POST /v1/documents/ground_truth/upload` (`scanned_fine.pdf`, image-only PDF with no text layer) → `200 OK` (`ocrtest__doc_academic_38895b5e0499`, `total_chunks: 1`); retrieved passage: `'scanned_fine.pdf: The late return fee is $5.00 per day, up toa maximum of $100.00.'`.
- `POST /v1/documents/ground_truth/upload` (`Withdrawal_and_Refund_Schedule_2026-2027.pdf`) → `200 OK` (`tablereg__doc_academic_4026e58a2e2f`); retrieved Week 3 passage: `'Withdrawal_and_Refund_Schedule_2026-2027.pdf: Week of term: Week 3 | Fall 2026 dates: Sep 7 - Sep 13 | Spring 2027 dates: Feb 1 - Feb 7 | Tuition refund: 60%'`.
- `docker exec aura-backend pytest tests/test_segment_context.py -q` → **5 passed** in `1.17s`.

---

## Update — 2026-12-19

### Implemented & Verified (`[x]`)
- [x] **Reviewer-override feedback integration** (`app/core/override_feedback.py`, `app/core/compliance_service.py`, `benchmarks/run_benchmark.py`, `tests/test_override_feedback.py`): PostgreSQL join (`ReviewDecisionDB` + `ComplianceAuditReportDB`) scoped by `org_id`, latest-override conflict resolution, safe skipping of missing records, `case_key` deduplication preserving existing approvals, CLI (`export`, `list`, `approve`), and `--overrides` approved-only evaluation leaving `academic_holdout.json` and `baseline.json` untouched.
- [x] **`MIN_COVERAGE`, NLI, and borderline-band calibration** (`app/agents/skills.py`, `app/agents/fact_agent.py`, `benchmarks/calibrate_weights.py`): Added optional keyword-only threshold parameters with production defaults unchanged (`MIN_COVERAGE=0.6`, `RERANK_CONFIDENCE_LOW/HIGH=0.45/0.65`, NLI `0.70`/`0.85`, `aggregate_verdicts` `0.50`/`0.80`). Implemented `ThresholdConfig`, `build_threshold_grid()` (17 configs), `capture_threshold_signals()`, `recompute_case_decision()`, and `compute_threshold_metrics()`.
- [x] **Deterministic date conflict detection** (`app/agents/skills.py`: `extract_full_dates()`, `detect_date_conflict()` wired into `deterministic_check()`): Compares full normalized calendar dates (ISO, full/abbreviated month names, day-first, cross-year) within matching term scope while skipping date ranges/multi-date passages and preserving `on <date>` event dates. Resolved `h-11` and `h-13`.
- [x] **Course-code normalization & applicability filtering** (`app/agents/skills.py`: `extract_course_codes()` in `content_terms()`; `app/agents/fact_agent.py`: `_filter_applicable_course_evidence()`): Normalizes `CS 480`/`CS480`/`CS-480` → `cs480`, preserves multi-course prerequisites, and abstains when retrieved evidence does not cover claimed course codes. Resolved `h-06`.
- [x] **Word-to-number NLI fallback correction** (`app/agents/skills.py`: `predict_nli_entailment()`): Prevents NLI `neutral` short-circuiting to `insufficient_evidence` when `claim_vals and single_seg_has_all_vals` (e.g., `"eighteen"` == `"18"`). Resolved `Q12+`.
- [x] **False policy conflict correction** (`app/agents/skills.py`: `assess_claim_against_evidence()`): Changed `contradicted_all` to `contradicted` (hits within `top - 0.15`) so loosely related secondary policies cannot trigger false `"Conflicting active policies"`. Resolved `Q14+`.
- [x] **Focused regression safety tests** (`tests/test_calibration.py`): Covers numeric/unit isolation, wrong word-form numbers, genuine policy conflicts, lower-ranked unrelated evidence, evidence-bound empty fallback, and intact date/course-code guards.

### Accuracy Progression (Development Benchmarks)
- **Academic development dataset (`benchmarks/academic_holdout.json`, 20 cases):** `17/20` (`0.850`) → `19/20` (`0.950`) → **`20/20` (`1.000`)**
- **KVU 37-case benchmark:** `35/37` (`eval_result_split_v5.json`) → `33/37` (`eval_result_course_code.json`) → **`35/37` (`eval_result_kvu_fixed.json`)**

### Latest Verified Metrics (2026-12-19)
*(These are **development** benchmark results, distinct from the pending independent release holdout.)*

| Metric | Value |
|---|---|
| Academic development accuracy (20 cases) | `100%` (`20/20`) |
| Academic Macro F1 | `1.000` |
| Academic Conflict Recall | `1.000` |
| Academic False Contradiction Rate | `0.000` |
| Academic Over-Abstention Rate | `0.000` |
| Academic Abstention Rate | `0.150` |
| KVU 37-case accuracy (`eval_result_kvu_fixed.json`) | `94.59%` (`35/37`) |
| KVU Match | `16/16` |
| KVU Conflict | `12/14` (`Q19-`, `Q24-` → `insufficient_evidence`) |
| KVU Not Covered | `7/7` |
| KVU Latency | `p50 0.2s`, `p95 2.5s` |
| Focused regression suite | **46 passed, 0 failed** (`11.24s`) |

### 17-Configuration Threshold Sweep & Defaults
- Ran `docker exec aura-backend python -m benchmarks.calibrate_weights --thresholds --dataset benchmarks/academic_holdout.json` across `MIN_COVERAGE` (`0.45`, `0.55`, `0.60`, `0.70`), `(NLI, Neu)` (`(0.60, 0.80)`, `(0.70, 0.85)`, `(0.75, 0.90)`), borderline bands (`0.40-0.75`, `0.50-0.85`, `0.55-0.80`), and rerank bands (`0.35-0.70`, `0.50-0.60`).
- **Result:** `production_default` (`MinCov=0.60`, `NLI=0.70`, `Neu=0.85`, `Band=0.50-0.80`, `Rerank=0.45-0.65`) scored `1.000` (`Recommended: production_default`). `MinCov=0.70` degraded to `0.950` (`OAR=0.059`, `Abst=0.200`). **Production defaults were retained.**

### Remaining Limitations (`[ ]`)
- [ ] Independent 100-case release holdout (`benchmarks/academic_independent_holdout.json`) pending.
- [ ] Minimum 20% second-reviewer verification on the independent holdout pending.
- [ ] Optional BGE reranker (`BAAI/bge-reranker-base`) implemented but model unavailable/not cached in `aura-backend` (reported as `unevaluated` when triggered).
- [ ] Final independent threshold validation pending.
- [ ] Dev 2 retrieval ranking fixes for `Q19-` and `Q24-` pending (see [Dev 2 handoff](DEV2_RETRIEVAL_HANDOFF.md)).
