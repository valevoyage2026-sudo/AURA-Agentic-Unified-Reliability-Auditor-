# Dev 1 — Orchestrator & Planner Tracking & Documentation

**Role:** Layer 1 Owner — LangGraph State Machine, Claim Decomposition (Planner), Loop Control & Orchestration Workflows.  
**Branch:** `feature/week1-dev1-orchestrator`

---

## Week 1 Overview

Dev 1 is responsible for the central state machine and claim extraction layer of AURA:
1. **Planner / Claim Decomposition Agent**: Extracting atomic, typed claims with verbatim character spans from LLM outputs.
2. **LangGraph Orchestrator**: Stateful graph execution, conditional edge routing (`reliable`, `borderline`, `unreliable`, `unresolved`), and bounded loop safety (`max_iterations` cap).
3. **Zero-Evidence Short-Circuit**: Routing claims with no retrieved evidence directly to `unresolved` caveats.

---

## Day 1 Implementation Plan & Task Status

### Objective
Scaffold Layer 1 modules (`app/orchestrator/` and `app/graph/`), build the LangGraph workflow skeleton with node stubs, implement verbatim claim decomposition with claim-type tagging in `planner.py`, and write initial unit tests.

---

### Day 1 Task Checklist

- [x] **Task 1.1: Scaffolding Layer 1 Structure & Schemas**
  - Created `app/schemas.py` and `app/core/state.py` re-exporting Pydantic contracts (`AuraState`, `Claim`, `Evidence`, `VerificationResult`, `ReliabilityReport`).

- [x] **Task 1.2: LangGraph Orchestrator Graph Skeleton (`app/graph/workflow.py`)**
  - Defined `StateGraph(AuraState)` with node functions: `planner`, `retrieval`, `verification`, `evaluation`, `refinement`.
  - Configured conditional edge routing logic for loop termination checking (`iteration <= max_iterations`).
  - Added short-circuit handling for zero-evidence claims (routing directly to `insufficient_evidence` / `unresolved`).

- [x] **Task 1.3: Claim Decomposition Agent (`app/graph/planner.py`)**
  - Implemented claim extraction supporting 5 taxonomy types:
    - `factual-atomic`
    - `factual-compound`
    - `citation`
    - `subjective`
    - `unverifiable`
  - Enforced **verbatim span matching**: exact character offset mapping `[start_char, end_char]` to the original text.
  - Implemented routing exclusion: `subjective` and `unverifiable` claims bypass verification agents.
  - Implemented robust fallback: malformed LLM outputs treat the response as a single `factual-compound` claim instead of failing.

- [x] **Task 1.4: Unit Tests (`tests/unit/test_planner.py` & `tests/unit/test_workflow.py`)**
  - Tested exact character span matching against original input text (Passed).
  - Tested claim type classification and routing table filters (Passed).
  - Tested fallback handling on malformed/ambiguous inputs (Passed).
  - Tested graph state transitions and loop cap logic (Passed).

---

## Verification & Test Command Reference

Run all Dev 1 unit tests:
```bash
cd aura-system/backend
python3 -m pytest tests/unit/test_planner.py tests/unit/test_workflow.py -v
```

### Test Results
```text
tests/unit/test_planner.py::test_verbatim_span_extraction PASSED         [ 14%]
tests/unit/test_planner.py::test_claim_type_taxonomy PASSED              [ 28%]
tests/unit/test_planner.py::test_verifiable_claims_filtering PASSED      [ 42%]
tests/unit/test_planner.py::test_fallback_on_empty_or_malformed_input PASSED [ 57%]
tests/unit/test_workflow.py::test_workflow_execution PASSED              [ 71%]
tests/unit/test_workflow.py::test_iteration_cap_enforcement PASSED       [ 85%]
tests/unit/test_workflow.py::test_zero_evidence_short_circuit PASSED     [100%]

7 passed in 0.30s
```
