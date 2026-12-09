# AURA — Scope (v1 / v1.1)

## Positioning
AURA is a **verifiable compliance-checking engine**: it checks a submitted document against an organization's own authoritative documents, returns evidence-cited verdicts per claim, abstains when evidence is missing, and produces a signed audit record. A human always makes the final decision.

- **Engine:** domain-neutral. A domain is a **policy pack** (documents, claim-type rules, trust tiers) loaded from config.
- **Reference pilot:** university registrar (petitions, appeals, aid requests). This is the first pack, the demo and the pilot, not the market.
- **Target market (to validate by interviews):** insurance claims/underwriting and financial-services communications review. Also considered: pharma claims, contract review, HR policy.

## Buyer value proposition
1. Every verdict traces to an exact source passage and policy version.
2. No evidence means abstain, never a guess and never a fabricated rule.
3. Advisory output with logged human overrides fits real liability.
4. Checks against the customer's own documents, not generic model knowledge.
5. Immutable, signed, exportable audit trail.
6. Easy to adopt: API-first, measurable time savings.

## v1 — In scope
1. Audit text and text-based PDF/DOCX in memory against officer-managed ground truth.
2. Evidence-bound verdicts: supported, contradicted, insufficient evidence, each with a citation.
3. Honest abstention. Out-of-policy claims never get a verdict.
4. Deterministic evaluator precedence; bounded self-repair (max 2 iterations).
5. Signed audit certificate (JSON, Markdown).
6. Officer Review Queue: confirm or override with a reason, fully logged.
7. Policy versions; every audit records the versions used.
8. Real authentication; role from a signed token.
9. **Organizations.** Every user and reviewer belongs to exactly one organization. Policies, audits, reviews and users are scoped to it and enforced in queries. Each organization has a profile (name, policy pack, logo, accent color) that customises what its people see. Roles are `user` and `reviewer`.
10. Documented REST API (submit document, get report) with token auth.
11. ROI metrics on the officer dashboard: override rate, abstention rate, claims per audit, time per review.
12. **Policy pack interface with one pack (registrar).** No plugin system until a second domain exists.
13. Prompt-injection resistance for uploaded text.
14. Accuracy benchmark in CI with published per-category metrics.
15. Neutral engine wording ("submission", "claim"); registrar wording only in that pack's UI.

## v1.1 — Deferred
- PDF certificate, QR code and public verify page.
- Split of `AuditWorkbench.tsx` into upload, claim list, claim detail and certificate panels.
- Second policy pack (the real test of the abstraction).
- Integrations (SIS, DMS, ticketing), SSO/SAML.
- Persistent graph store (Neo4j or equivalent) if scale requires it.
- OCR / handwriting.

## Non-goals
- No automatic approval or denial.
- No generate-and-audit mode (remove `generator_agent`).
- No web-search fallback, no verdicts from model memory.
- No agent-network visualisation in the product. Agent Config, Live Network canvas and Inspector sit behind an Engineer/Debug flag.
- No chat UI or WebSocket streaming unless the audit flow uses it.

## Success metrics (enforced in CI by `benchmarks/run_benchmark.py`)
| Metric | Now (tuned / holdout) | v1 target |
|---|---|---|
| Accuracy | 95.5% / 85% | ≥ 90% on an independently written holdout of 100+ cases |
| False-contradiction rate | 0% / 0% | ≤ 2% |
| Fabrication rate | 0% / 0% | 0% |
| Over-abstention rate | 5.6% / 17.6% | ≤ 10% |
| p95 audit latency, typical submission | not measured | ≤ 10 s |

Report holdout numbers first. Tuned-set numbers alone are not evidence.

## Business validation (parallel to build)
- Interview 10–15 practitioners in one target industry: current process, cost of a wrong answer, what they pay today.
- Land one pilot (paid or signed letter of intent).
- Measure the pilot: minutes per review before and after, officer override rate.
- Go/no-go on the industry pack only after the interviews.

## Documents kept as living specs (to update to this scope)
`AGENTS.md`, `Architecture.md`, `PRODUCT.md`, `DESIGN.md`, `SECURITY_RULES.md`, `CODING_STANDARDS.md`, `SKILLS.md`, `README.md`.
