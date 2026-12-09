# AURA Architecture & 1-Week Implementation Plan {#aura-arch-plan}

AURA separates **probabilistic LLM verification** from **deterministic scoring and policy storage** across four layers, and the 1-week plan hardens streaming, OCR ingestion, borderline reranking, checkpointing, and load readiness without changing core contracts.

- **Zero-contamination boundary:** Student uploads verify in memory and never enter `Qdrant` or the canonical policy store.[](source:main-api)
- **Deterministic precedence:** `Evaluator` enforces `Invalid`, `Contradiction`, `Insufficient Evidence`, then weighted score in Python code.[](source:evaluator)
- **Bounded self-repair:** `Orchestrator` caps refinement loops at `MAX_ITERATIONS <= 2` before generating the final response.[](source:orchestrator)
- **Week 1 focus:** Five days of targeted upgrades add prompt-injection containment, SSE/WebSocket streaming, OCR, BGE reranking, Postgres checkpoints, and PDF QR certificates.

@answer scope="AURA ak_dev (582f6ae) · 74/74 backend tests passing · Week 1 scope"
@meta locale=en style=product repo_url=https://github.com/valevoyage2026-sudo/AURA-Agentic-Unified-Reliability-Auditor- repo_revision=582f6aef0898a67b153a94ca59bd82f54897aca6
@source main-api title="FastAPI Gateway & Upload Endpoints" path=aura-system/backend/app/main.py lines=1:120
@source orchestrator title="LangGraph Orchestrator" path=aura-system/backend/app/orchestrator/graph.py lines=1:80
@source planner title="Claim Decomposition Planner" path=aura-system/backend/app/graph/planner.py lines=1:90
@source retriever title="RRF Hybrid Retriever" path=aura-system/backend/app/retrieval/hybrid_retriever.py lines=1:80
@source evaluator title="Deterministic Reliability Evaluator" path=aura-system/backend/app/agents/evaluator_agent.py lines=1:80
@source compose title="Docker Compose Stack" path=compose.yml lines=1:90

## How do AURA's four layers fit together? {#system-overview}

@architecture id=aura-system-arch title="AURA System Architecture"
| role frontend | Portal & Workbench |
| role backend | Orchestration & Agents |
| role database | Vector, Graph & Audit Stores |
| role security | RBAC & Guardrails |
| ui | React Portals | frontend |
| gateway | FastAPI + RBAC | security |
| planner | Claim Planner | backend |
| orchestrator | LangGraph Orchestrator | backend |
| repair | Self-Repair Agent | backend |
| retriever | RRF Hybrid Retriever | backend |
| qdrant | Qdrant Vector DB | database |
| kg | Knowledge Graph | database |
| agents | Fact, Citation, Logic | backend |
| evaluator | Deterministic Evaluator | security |
| postgres | Postgres Audit Store | database |
| redis | Redis Cache | database |
| ui > gateway | HTTPS + JWT | security |
| gateway > orchestrator | Verify request | emphasis |
| orchestrator > planner | Decompose spans | default |
| planner > retriever | Atomic claims | default |
| retriever > qdrant | Dense search | default |
| retriever > kg | Prerequisite lookup | default |
| orchestrator > agents | Evidence bundle | emphasis |
| agents > evaluator | Verdicts | default |
| evaluator > repair | Borderline or unreliable | dashed |
| repair > agents | Re-check edits | dashed |
| orchestrator > postgres | Persist trace + SHA-256 | security |
| gateway > redis | Cache state | default |

@steps id=arch-walkthrough
| step-ui | React Portals | `OfficerPortal` manages canonical policies and `AuditWorkbench` submits student petitions for verification. | aura-system-arch | ui |
| step-gw | FastAPI + RBAC | Role checks in `auth.py` block unauthorized policy writes with `403 Forbidden`; Week 1 adds SSE/WebSocket streaming and PDF QR export. | aura-system-arch | gateway |
| step-plan | Claim Planner | `planner.py` extracts verbatim character spans and isolates `subjective` claims; Week 1 adds prompt-injection containment. | aura-system-arch | planner |
| step-ret | RRF Hybrid Retriever | Combines `Qdrant` semantic hits (`>= 0.75`) and `Knowledge Graph` edges; Week 1 adds OCR ingestion and edge TTL expiration. | aura-system-arch | retriever |
| step-eval | Deterministic Evaluator | Applies fixed precedence rules in Python; Week 1 adds BGE cross-encoder reranking for `0.45-0.65` borderline scores and weight calibration. | aura-system-arch | evaluator |
| step-pg | Postgres Audit Store | Persists audit lineage and SHA-256 digests; Week 1 adds LangGraph checkpointing for mid-pipeline recovery. | aura-system-arch | postgres |

## Section 1: Gateway, RBAC & React UI {#section-gateway-ui}

The API gateway (`main.py`) enforces role-based permissions (`manage_knowledge_base` vs. `audit_documents`) and routes student uploads strictly through an in-memory path.[](source:main-api)

| Capability | Current State (Done) | Week 1 Plan Addition |
| --- | --- | --- |
| Live audit progress | UI polls backend endpoints | `DEV4-R4`: WebSocket/SSE live claim updates in `AuditWorkbench.tsx` |
| Audit certificate | JSON + SHA-256 digest in `postgres.py` | `DEV4-R2`: Downloadable PDF certificate with QR code |
| Concurrency readiness | 74 functional tests pass | `DEV4-R3`: 500-user Locust/k6 stress test on `/v1/documents/verify_upload` |

## Section 2: Orchestration, Planning & Self-Repair {#section-orchestration}

@workflow id=orchestration-flow title="Orchestration & Bounded Self-Repair"
| lane intake | Intake & Plan |
| lane verify | Retrieve & Verify |
| lane decide | Evaluate & Repair |
| decompose | Plan verbatim claims | backend | intake |
| retrieve | Hybrid retrieval | backend | verify |
| check | Run 3 agents | backend | verify |
| score | Score reliability | backend | decide |
| loop | Reliable or max iter? | backend | decide |
| deliver | Generate final response | frontend | decide |
| rewrite | Repair unsafe claims | backend | decide |
| decompose > retrieve | non-subjective |
| retrieve > check | evidence list |
| check > score | verdicts |
| score > loop | report |
| loop > deliver | yes | emphasis |
| loop > rewrite | no | dashed |
| rewrite > check | re-verify edits | dashed |

@steps id=orch-steps
| orch-plan | Plan verbatim claims | `DEV1-R3` (Day 1) hardens `planner.py` against jailbreak directives inside uploaded petitions. | orchestration-flow | decompose |
| orch-stream | Run 3 agents | `DEV1-R1` (Day 2) streams node-by-node SSE progress events during retrieval and verification. | orchestration-flow | check |
| orch-ckpt | Score reliability | `DEV1-R4` (Day 4) saves LangGraph Postgres checkpoints at each transition for crash recovery. | orchestration-flow | score |

## Section 3: Knowledge Ingestion & Hybrid Retrieval {#section-retrieval}

`hybrid_retriever.py` merges `Qdrant` dense vector hits (`FastEmbed`, similarity `>= 0.75`) with in-memory `knowledge_graph.py` prerequisite paths using Reciprocal Rank Fusion, returning an explicit empty list when no hit crosses threshold.[](source:retriever)

| Component | Current State (Done) | Week 1 Plan Addition |
| --- | --- | --- |
| Document ingestion | Markdown/text chunking in `ingest.py` | `DEV2-R1` (Day 3): Docling / Surya OCR for scanned PDFs and tables |
| Knowledge graph | Course prerequisites + `last_verified` | `DEV2-R2` (Day 1): Automatic TTL expiration for stale academic-term edges |

## Section 4: Verification Cluster & Deterministic Evaluator {#section-verification}

Three specialized agents (`fact_agent.py`, `citation_agent.py`, `logic_agent.py`) feed into `evaluator_agent.py`, which computes reliability deterministically without LLM judgment.[](source:evaluator)

| Component | Current State (Done) | Week 1 Plan Addition |
| --- | --- | --- |
| Entailment scoring | Evidence-bound LLM verification | `DEV3-R2` (Day 3): Local BGE cross-encoder reranking for `0.45-0.65` scores |
| Evaluator weights | Fixed `0.5 / 0.2 / 0.3` weights | `DEV3-R3` (Day 4): Automated grid-search calibration against `university_benchmarks.json` |

## What does the 1-Week Plan execute each day? {#week1-roadmap}

| Day | Tasks Executed | Primary Files Touched |
| --- | --- | --- |
| Day 1 | Git cleanup, `DEV1-R3` injection containment, `DEV2-R2` graph TTL | `planner.py`, `knowledge_graph.py`, `test_graph.py` |
| Day 2 | `DEV1-R1` SSE streaming, `DEV4-R4` live WebSocket UI | `graph.py`, `workflow.py`, `main.py`, `AuditWorkbench.tsx` |
| Day 3 | `DEV2-R1` OCR ingestion, `DEV3-R2` BGE cross-encoder reranker | `ingest.py`, `skills.py`, `test_agents.py` |
| Day 4 | `DEV1-R4` Postgres checkpoints, `DEV3-R3` calibration, `DEV4-R2` PDF QR | `graph.py`, `benchmarks/`, `postgres.py`, `AuditWorkbench.tsx` |
| Day 5 | `DEV4-R3` 500-user load test, full regression, docs update | `compose.yml`, `TEAM_TASKS_README.md` |

@callout id=week2-note level=note title="Deferred to Week 2+"
| Heavy enterprise items (`DEV1-R2` multi-doc dependency graph, `DEV2-R3` 100k+ distributed graph DB, `DEV2-R4` Qdrant int8 quantization, `DEV3-R1` co-reference, `DEV3-R4` Title IV matrix, `DEV4-R1` SAML/OIDC SSO) stay in Week 2+ so Week 1 remains shippable. |

- [ ] Clean up uncommitted `README.md` / `Readme.md` / `TEAM_TASKS_README.md` state on `ak_dev`
- [ ] Implement Day 1–4 upgrades and keep all 74+ `pytest` cases green
- [ ] Run Day 5 500-user concurrency benchmark and verify `npm run build`
