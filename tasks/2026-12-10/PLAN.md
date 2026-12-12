# AURA — Implementation Plan

Scope lives in [`SCOPE.md`](../../docs/SCOPE.md). This file orders the work.

## Phase 0 — Cleanup (no behaviour change)
- Delete empty stub files: `core/security.py` (or implement per `SECURITY_RULES.md`), `scripts/init_db.py`, `scripts/seed_knowledge_graph.py`, `Makefile`, `infra/docker/nginx.conf`, frontend `hooks/*`, `services/api.ts`, `services/websocket.ts`, `types/api.ts`, `components/chat/*`.
- Untrack `__pycache__` and the committed `env_aura/` virtualenv; extend `.gitignore`.
- Resolve duplicates: `graph/` vs `orchestrator/`; remove `generator_agent.py` (no generate mode).
- Move non-academic sample data (`sample_responses.json`, `university_benchmarks.json`) out if unused.
- Update `AGENTS.md`, `Architecture.md`, `PRODUCT.md` to this scope (in-memory graph, audit-only, policy packs).

## Phase 1 — Trust foundation
1. Real auth: signed token, role claim, remove `X-AURA-Role` header and the role selector (dev flag only).
2. `org_id` isolation on policies, audits, users.
3. Persistent audit store wired in (`db/`); state persisted at every transition per `AGENTS.md`.
4. Immutable audit log; retention settings.
5. Prompt-injection hardening and tests.

## Phase 2 — Proof
1. Independent holdout, 100+ cases, authored by someone who did not tune the system.
2. Per-category metrics in `run_benchmark.py`; measure p95 latency.
3. CI gate on the v1 targets in `SCOPE.md`.
4. Reduce over-abstention (17.6% to ≤ 10%) without raising false contradictions.

## Phase 3 — Product
1. Policy pack interface; registrar as the single pack. Neutral engine wording.
2. Policy versioning; each audit records versions used.
3. Officer Review Queue with logged overrides.
4. Documented REST API.
5. Dashboard ROI metrics.
6. Frontend: single API client with config-driven base URL; hide Agent Config, Network canvas and Inspector behind the debug flag; plain-language verdicts with evidence quote and "not covered by policy, ask the Registrar" abstention text.

## Phase 4 — Validation (starts in parallel with Phase 1)
- Interview script and 10–15 interviews in one target industry.
- Pilot agreement; before/after time and override-rate measurement.
- Decide the second policy pack from interview results.

## v1.1 backlog
PDF certificate and verify page; workbench split; second policy pack; SSO; integrations; persistent graph store; OCR.

## Definition of done for v1
- All Phase 1–3 items complete; benchmark gate green on the holdout.
- One pilot running with real submissions.
- Docs match the code.
