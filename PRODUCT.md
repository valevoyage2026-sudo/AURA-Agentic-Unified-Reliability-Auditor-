# Product

<!-- impeccable:product-schema 1 -->

> Scope and priorities live in `SCOPE.md`; the work order is in `PLAN.md`.

## Platform

web

## Users
- **Users**: people who submit a document (a request, claim, filing, appeal or report) and want to know whether each statement in it matches the organization's own policies before it goes further. They are not technical and should never need to understand how the checking works.
- **Reviewers**: people who own the policy library, review flagged results, confirm or override a verdict with a reason, and watch overall usage. They are accountable for the final decision.

First pilot domain: a university registrar's office (the "registrar" policy pack). Target industries to validate by interview: insurance claims and underwriting, and financial-services communications review.

## Product Purpose
AURA is a verifiable compliance-checking engine. It splits a submitted document into individual statements, checks each one against the organization's official documents, and returns a clear result per statement with the exact policy passage behind it. When the policies say nothing about a statement, AURA says so instead of guessing. A human always makes the final decision. Success means no statement is ever marked as matching or conflicting without a traceable source, and reviewers spend less time on routine checks.

## Positioning
Unlike a general chatbot or a simple search-and-answer tool, AURA treats evidence as binding: results come only from the organization's own documents, never from the model's memory. Rules for combining checks are fixed and testable, every result is recorded with the policy versions used, and the output is advisory, with human overrides logged.

## Operating Context
- One mode in v1: **audit only**. A user submits an existing document and receives a report. There is no generate-and-audit mode.
- Access: the web app, or a documented REST API with token authentication.
- Environment: desktop web browser connected to the AURA backend (FastAPI, LangGraph orchestration, PostgreSQL audit store, Qdrant vector store, in-memory relationship graph rebuilt at startup).

## Capabilities and Constraints
- Capabilities:
  - Statement-level checking with the exact quoted source and a plain-language "what to do next".
  - Three clear results per statement: matches policy, conflicts with policy, not covered by policy.
  - Honest abstention for anything the policies do not cover.
  - Policy library with versions; every report records the versions used.
  - Reviewer queue to confirm or override results, with a logged reason.
  - Signed report (JSON now; PDF with a verify page in v1.1).
  - Usage overview: documents checked, match rate, conflicts found, override and abstention rates.
  - Policy packs: a domain is a set of documents, statement rules and source levels loaded from configuration. Registrar is the first pack.
- Constraints:
  - Web platform (React + Vite + TypeScript frontend, FastAPI backend).
  - Strictly bound to retrieved evidence. No verdicts from model memory, no web-search fallback.
  - Maximum two automatic repair passes.
  - No dynamic code execution and no hard-coded credentials.
  - Real sign-in; the role comes from the server, not from the browser.
  - Plain language in every screen; technical wording only behind an Engineer/Debug flag.

## Brand Commitments
- Name: AURA.
- Personality: calm, clear, trustworthy, like a careful document reviewer. Avoid the "mission control" look for users; it is acceptable only in the debug view.
- Visual reference: `DESIGN.md`, softened toward a readable document-review style. The dark theme stays available as an option.

## Evidence on Hand
- Architecture and agent contracts: `Architecture.md`, `AGENTS.md`.
- Scope, plan and metrics: `SCOPE.md`, `PLAN.md`, `aura-system/backend/benchmarks/`.
- Design system: `DESIGN.md`.
- Frontend: `aura-system/frontend` (React 18, Vite, TypeScript, Tailwind CSS, Lucide icons).

## Product Principles
- **Evidence over belief**: no evidence means "not covered by policy", never "wrong". Model memory never overrides a policy.
- **Traceable**: every result points to an exact statement in the document and an exact passage in a policy.
- **Fixed rules**: the same document always gives the same result; invalid references and clear conflicts are never averaged away.
- **A person decides**: output is advice. Overrides are logged with a reason.
- **Plain language**: a non-technical person should understand every label without help.
- **Honest about limits**: say what could not be checked as clearly as what was.

## Accessibility & Inclusion
- WCAG AA contrast for text, status colors and labels; never rely on color alone for a result.
- Fully keyboard accessible, starting with the document-check flow.
- Short sentences and everyday words in every screen and message.
