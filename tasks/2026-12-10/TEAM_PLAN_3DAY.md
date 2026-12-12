# AURA — 3-Day Sprint Plan (4 Developers)

Source of truth for scope: [`SCOPE.md`](../../docs/SCOPE.md). Long-range order: [`PLAN.md`](PLAN.md). This file covers only what can realistically be done in **3 days** and who owns what.

## Sprint goal
By end of Day 3, AURA has **real authentication with org isolation, a persistent audit trail, a reviewer queue, and an accuracy benchmark enforced in CI**, so a pilot customer can safely try it. Anything not listed here is v1.1.

## Team and ownership

| Dev | Role | Owns |
|---|---|---|
| **Dev 1** | Security & Auth (backend) | Authentication, roles, `org_id` isolation, prompt-injection hardening |
| **Dev 2** | Data & Pipeline (backend) | Persistent audit store, policy versioning, reviewer API, removal of generate mode |
| **Dev 3** | Quality & Benchmark | Independent holdout set, per-category metrics, CI gate, over-abstention fix, latency |
| **Dev 4** | Frontend & Validation | Single API client, sign-in UI, reviewer queue UI, ROI overview, accessibility, interview script |

Rule: each dev edits only their own area. Cross-area changes go through the owner (see Handoffs).

## Out of scope (do not start)
PDF certificate and verify page, workbench component split, second policy pack, SSO/SAML, Neo4j, OCR, integrations (all v1.1).

## Agreed contracts (decide in the first 60 minutes of Day 1)
These let Dev 4 and Dev 2 work without waiting for Dev 1.
- **Organizations (Dev 2, done):** `organizations` and `users` tables exist; a user belongs to exactly one org. Dev 1 loads the user and org at login.
- **Token:** signed token carrying `sub`, `role` (`user` | `reviewer`), `org_id`, `exp`. Sent as `Authorization: Bearer <token>`. The `X-AURA-Role` header is removed.
- **Auth endpoints:** `POST /v1/auth/login` (email + password, returns token and profile), `GET /v1/auth/me` (returns the user and the org profile: name, policy pack, logo, accent color).
- **Reviewer endpoints (Dev 2):** `GET /v1/reviews` (flagged items for the org), `POST /v1/reviews/{audit_id}/{claim_id}` with `{decision: confirm|override, new_verdict?, reason}`.
- **Audit report fields added:** `org_id`, `policy_versions`, `report_id`.
- **Role naming:** backend value `officer` is renamed `reviewer` everywhere; the UI already says "Reviewer".
- Dev 1 publishes these as a short stub (OpenAPI or a mock) by end of Day 1 morning.

---

## Day 1 — Foundations

### Dev 1 — Security & Auth
- [ ] Implement token issue/verify in `backend/app/core/auth.py`; password hashing; `login` and `me` endpoints.
- [ ] Replace the `X-AURA-Role` header check with token verification on every route in `api/v1/endpoints/verify.py` and `main.py`.
- [ ] Add a dependency that returns `current_user` (`role`, `org_id`) for use by all other routes.
- [ ] Dev-only demo login behind an environment flag, off by default.
- [ ] Publish the contract stub (see above).

**Done when:** a request without a valid token gets 401; a `user` token cannot call reviewer or policy-admin routes (403); tests cover both.

### Dev 2 — Data & Pipeline
- [ ] Review `db/models.py`, `crud.py`, `session.py`: confirm what already persists. List gaps against "persist state at every transition" (`AGENTS.md`, Orchestrator).
- [x] Add `org_id` to policies, audits and users, plus `organizations` and `users` tables (done; see `db/models.py`, `db/crud.py`).
- [ ] Add policy versioning: a `PolicyVersion` record; ingestion creates a new version, never overwrites.
- [ ] Remove generate mode: delete `agents/generator_agent.py`, its use in `graph/workflow.py`, the `generate_and_audit` branch in `main.py`, and its tests. Mode is fixed to `audit_only`.

**Done when:** an ingested policy twice yields two versions; no code path references `generate_and_audit`; existing tests pass or are updated.

### Dev 3 — Quality & Benchmark
- [ ] Read `benchmarks/run_benchmark.py`, `academic_cases.json`, `academic_holdout.json`. Document the current case format.
- [ ] Write the **case-authoring guide** (one page): what makes a good case, the four verdict classes (supported, contradicted, insufficient, out-of-policy), required fields.
- [ ] Start the new holdout: target 100+ cases across all policy documents and claim types. **Authors must not be the people tuning the pipeline.** Aim for 40 cases by end of Day 1.
- [ ] Add per-category breakdown and p95 latency to `run_benchmark.py`.

**Done when:** the benchmark prints accuracy, false-contradiction rate, fabrication rate, over-abstention rate and p95 latency per category.

### Dev 4 — Frontend & Validation
- [ ] Create one API client (`src/services/apiClient.ts`): base URL from `VITE_API_URL`, token header, 401 handling (redirect to sign-in).
- [ ] Replace the hard-coded `http://localhost:8000` calls in `AuditWorkbench.tsx`, `OfficerPortal.tsx`, `MinimalDashboard.tsx` and `App.tsx` with the client.
- [ ] Sign-in screen against the agreed contract (use a mock until Dev 1 delivers). Remove the role picker from `LoginPage.tsx`. Show the organization's name and logo in the header and apply its accent color from `/v1/auth/me`.
- [ ] Draft the **interview script** (10 questions: current process, volume, cost of a wrong answer, tools, who signs off, what they pay today) and a target list of 15 people in insurance claims or financial-communications review.

**Done when:** no `localhost:8000` string remains in `src`; the app signs in against the mock and stores the token.

**End of Day 1 sync (15 min):** auth contract confirmed, migrations merged, 40 benchmark cases written, API client merged.

---

## Day 2 — Core features

### Dev 1 — Security & Auth
- [ ] Enforce `org_id` on every read and write (policies, audits, reports, reviews). Add a test that user A in org 1 cannot read org 2 data.
- [ ] Prompt-injection hardening: sanitize uploaded text before it reaches agent prompts; keep document text in a clearly delimited data block; add tests with hostile inputs ("ignore previous instructions", fake verdicts, fake evidence).
- [ ] Rate limit and size limit on uploads (10 MB already in UI; enforce on server).
- [ ] Secrets check: no credentials in repo; `.env.example` filled in for backend and frontend.

**Done when:** isolation tests and injection tests pass in CI.

### Dev 2 — Data & Pipeline
- [ ] Persist state at every orchestrator transition (plan, retrieve, verify, evaluate, repair, respond), keyed by `trace_id`; confirm a killed run leaves a recoverable record.
- [ ] Record `policy_versions` on every audit and return them in the report.
- [ ] Implement the reviewer API (`GET /v1/reviews`, `POST /v1/reviews/...`) with an append-only log: user, time, original verdict, decision, reason.
- [ ] Metrics endpoint: documents checked, match rate, conflict count, override rate, abstention rate, claims per audit.

**Done when:** a review decision is stored and visible in the audit record; metrics return real numbers from the database.

### Dev 3 — Quality & Benchmark
- [ ] Finish the holdout to 100+ cases; have a second person review a 20% sample for label errors.
- [ ] Run the benchmark on the new holdout; record baseline in `baseline.json`.
- [ ] Analyse over-abstention (17.6% on the old holdout): categorise each wrongly abstained case (retrieval miss, threshold too strict, claim split issue). Hand a ranked list to Dev 2 if a pipeline change is needed.
- [ ] Add the CI job (GitHub Actions) that runs unit tests and the benchmark and fails below the thresholds in `SCOPE.md`: accuracy at least 90%, false contradictions at most 2%, fabrication 0%, over-abstention at most 10%, p95 at most 10 s.

**Done when:** CI runs on every pull request and fails on a deliberately broken threshold.

### Dev 4 — Frontend & Validation
- [ ] Reviewer queue screen: list flagged claims, show statement, verdict, policy source; buttons "Confirm" and "Change result" with a required reason field. Plain-language labels only.
- [ ] Add the queue to the reviewer navigation; remove the unused `AgentConfig` import path.
- [ ] Overview page: replace placeholder numbers with the metrics endpoint (documents checked, match rate, conflicts, override rate, abstention rate).
- [ ] Start 3 to 5 interviews; keep notes in a shared file (`docs/interviews.md`).

**Done when:** a reviewer can open the queue, override a result with a reason, and see it reflected after refresh.

**End of Day 2 sync (15 min):** isolation and injection tests green, reviewer API merged, holdout at 100+, CI running.

---

## Day 3 — Tuning, hardening, release

### Dev 1 — Security & Auth
- [ ] Security review of the whole diff (`/security-review` or manual): token expiry, error messages that leak internals, CORS, file upload paths.
- [ ] Update `SECURITY_RULES.md` to match what was built.
- [ ] Remove the dev demo login from the production build; confirm the flag defaults off.
- [ ] Support Dev 2 and Dev 4 in end-to-end bugs.

### Dev 2 — Data & Pipeline
- [ ] Apply the over-abstention fixes from Dev 3's list (retrieval threshold, query rewrite, claim splitting) without raising false contradictions.
- [ ] Decide `graph/` versus `orchestrator/`: keep one, delete the other, update imports and tests.
- [ ] Update `Architecture.md` section 3.10 and `AGENTS.md` where behaviour changed.
- [ ] Remove empty or dead modules found along the way.

### Dev 3 — Quality & Benchmark
- [ ] Re-run the benchmark after each of Dev 2's changes; report the numbers in the pull request.
- [ ] Measure p95 latency on typical documents; flag any step over budget.
- [ ] Publish the metrics table in `README.md` (benchmark section instead of fixed test counts).
- [ ] Final regression run on the full test suite.

### Dev 4 — Frontend & Validation
- [ ] Accessibility pass on the user flow: keyboard-only walkthrough, focus order, contrast of status colors (green, amber, red must not rely on color alone), screen-reader labels.
- [ ] Check the new green and white theme in both light and dark.
- [ ] Final plain-language review of every screen with one non-technical person; fix anything they hesitate on.
- [ ] Finish interviews (target 10 total) and write a one-page summary: top pain point, cost of error, willingness to pay, recommended pilot domain.

**End of Day 3 sync (30 min):** run the demo script below, review the metrics, decide what ships.

---

## Handoffs and dependencies

| From | To | What | When |
|---|---|---|---|
| Dev 1 | Dev 2, Dev 4 | Token and endpoint contract stub | Day 1 morning |
| Dev 1 | Dev 4 | Working login endpoint | Day 1 end |
| Dev 2 | Dev 4 | Reviewer and metrics endpoints | Day 2 midday |
| Dev 3 | Dev 2 | Ranked list of over-abstention causes | Day 2 end |
| Dev 2 | Dev 3 | Pipeline fixes to re-measure | Day 3 morning |

If a handoff slips by more than half a day, the receiving dev works against a mock and the sender is unblocked first.

## Working agreements
- Branch per dev: `dev1-auth`, `dev2-data`, `dev3-bench`, `dev4-ui`. Merge to `ak_dev` through pull requests; at least one review from another dev.
- Small pull requests, merged at least once a day. No force-push to shared branches.
- Do not commit `env_aura/`, `__pycache__`, `node_modules`, `dist` or secrets (already in `.gitignore`).
- Tests for every new behaviour. A pull request that lowers a benchmark number says so in its description.
- Daily 15-minute sync at the same time each day; blockers raised immediately, not at the sync.

## Definition of done for the sprint
- [ ] Requests without a valid token are rejected; roles come from the token only.
- [ ] Org isolation tested; a user cannot read another org's data.
- [ ] Prompt-injection tests pass.
- [ ] Every audit is persisted step by step and records policy versions.
- [ ] Reviewers can confirm or override with a logged reason.
- [ ] Generate mode is gone from code and tests.
- [ ] Holdout of 100+ independently written cases; benchmark runs in CI and gates the thresholds in `SCOPE.md`.
- [ ] No `localhost:8000` in the frontend; one API client.
- [ ] Overview shows real metrics.
- [ ] Docs match the code (`Architecture.md`, `AGENTS.md`, `SECURITY_RULES.md`, `README.md`).
- [ ] At least 10 interviews done and summarised.

## Demo script (end of Day 3)
1. Sign in as a user. Paste a document. Press "Check my document". Show the three result types, the policy source and the next step.
2. Sign in as a reviewer. Open the queue, override one result with a reason.
3. Open Overview: documents checked, match rate, override rate.
4. Show the CI run and the benchmark table.
5. Try to read another org's report with the first user's token and show the 403.

## Risks and fallbacks
| Risk | Fallback |
|---|---|
| Holdout not finished in time | Ship the CI gate on the cases written so far, publish the count honestly, finish authoring in Week 2 |
| Over-abstention cannot reach 10% in 3 days | Keep the gate at the current measured value, record the gap in `SCOPE.md`, continue next sprint |
| Auth contract changes mid-sprint | Dev 4 keeps the client behind one module so only one file changes |
| Merge conflicts in `main.py` and `workflow.py` | Dev 2 owns both; Dev 1 changes only through the shared auth dependency |
| Interviews hard to schedule | Use warm contacts first; run shorter 15-minute calls; record at least 5 before Day 3 |

---

## Next session — to do (as of 2026-12-09)

### Unblock first
- [ ] Rebuild the backend container (`docker compose up -d --build backend`) or run the new backend locally on port 8001 and set `VITE_API_URL`. The old container has no auth, so sign-in does not work until then.
- [ ] Click through demo login, create organization and the reviewer queue in a browser. Nothing has been checked visually yet.
- [ ] Commit `AURA_IMPLEMENTATION.html` if it should live in the repo.

### Backend (Dev 1, Dev 2)
- [ ] Make `audit_hash` cover `policy_versions`.
- [ ] Reload policies, reports and the review queue from Postgres at startup.
- [ ] Filter Qdrant and the relationship graph by organization.
- [ ] Add prompt-injection tests, a server-side upload size limit and rate limiting.
- [ ] Add member list, deactivate and password change; add an invite code to sign-up.
- [ ] Log every step of the `/v1/verify` pipeline.
- [ ] Decide whether to re-check after a repair (the loop is dormant).
- [ ] Choose `graph/` or `orchestrator/`; add real migrations.

### Frontend (Dev 4)
- [ ] Apply the organization logo and accent colour.
- [ ] Show claims per audit, abstention rate and override rate on the Overview.
- [ ] Add a members screen.
- [ ] Accessibility pass and light/dark theme check.

### Proof and validation (Dev 3, Dev 4)
- [ ] Build the 100+ case holdout with per-category metrics and p95 latency.
- [ ] Add the CI gate; fix over-abstention.
- [ ] Run interviews and write the one-page summary.

### Later (not started)
- [ ] Let a user ask follow-up questions about an audit result (answers only from the org's policies and that report, with cited passages; says so when not covered).

### Housekeeping
- [ ] Update the README, `SECURITY_RULES.md`, DESIGN and `CODING_STANDARDS` to the new wording.
- [ ] Confirm `test_retrieval.py` and `test_retrieval_algorithms.py` still pass.
- [ ] Remove untracked skill files from earlier local commits, then push `ak_dev`.
- [ ] Remove the demo-login lines from `backend/.env` and `frontend/.env.local` before production.
