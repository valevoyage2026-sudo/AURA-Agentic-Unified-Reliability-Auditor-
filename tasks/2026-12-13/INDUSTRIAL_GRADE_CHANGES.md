# Industrial-grade changes

To-do list added 2026-12-13: policy library and UI, accuracy, guardrails and company readiness. Done items are ticked.

**Policy library and UI**
- [x] Policy categories: create, rename, delete when empty, upload into a category (select or create), move documents, audit scope chips.
- [x] Plain wording in the policy table (Active, Source, sections); empty-state guide.
- [ ] Try categories in the browser; upload the 21 PDFs from the test pack into categories.
- [ ] Per-claim "Sources" view: document, passage and score for each result (the report already lists documents per audit).
- [ ] Review the screens not yet checked for technical wording: Overview, review queue, report detail. Test with a non-technical user (upload into a category, audit a document, read a result).
- [ ] Set the Ollama model name (compose `qwen3.5:latest` vs `.env` `qwen3.5-9b-64k`) and install it; check the 5 s LLM timeout is long enough.
- [ ] Add a `fastembed-cache` volume to compose so models download once.

**Accuracy** (ask before downloading models)
- [x] Score the test-pack answer key with an automated script for a baseline number.
- [x] Holdout error analysis by cause; track wrong verdicts, missed contradictions and over-abstention per category.
- [x] Hybrid retrieval (embeddings plus BM25), then optional reranker (`bge-reranker-base`, about 1.1 GB); measure recall at k.
- [x] Chunk by clause or table row and keep the section heading with each chunk.
- [x] Superseded policies: effective dates and "supersedes" metadata, prefer the current version, flag conflicts (revised grading policy, 2025-26 vs 2026-27 calendars).
- [x] NLI model for entailment, with the LLM only as a second opinion on borderline cases.
- [x] Normalise numbers, dates and units (`dateparser`, `word2number`, `pint`); check qualifiers (only, except, unless, term or year scope).
- [x] Better claim splitting (`pysbd`; resolve pronouns; keep verbatim spans).
- [ ] Tune `MIN_COVERAGE` and the borderline band on the holdout; abstain when unsure.
- [x] Feed reviewer overrides back into the holdout.
- [x] Table-aware PDF extraction (`pdfplumber`, OCR for scans); clearer error when the PDF parser is missing.

**Guardrails** (items 1 to 3 first, code only)
- [ ] 1. Agent wrapper: timeout, one retry, schema validation, defined failure value (`infra_failure`, `verification_error`) and a trace event on every fallback.
- [ ] 2. LLM output validation: strict JSON schema, rationale must cite retrieved IDs, verdicts with no `evidence_refs` rejected, deterministic numeric check overrides a conflicting LLM verdict; prompt-injection screening on submitted documents too.
- [ ] 3. Visible degraded mode: report says when the rule-based fallback was used.
- [ ] 4. Operations: shared store for rate limits and upload batches (multi-worker; may need Redis, decide first), per-org quotas, override audit log, log redaction.
- [ ] 5. Release gate: holdout in CI, fail the build on an accuracy or abstention drop.

**Company readiness**
- [ ] SSO (SAML or OIDC), token revocation, email invites, data retention and deletion controls, backups plan, security review.
- [ ] Test on real non-university policy sets (finance, legal, healthcare); run one pilot with a human reviewing every result.
