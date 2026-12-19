import json
import uuid
from typing import Optional, AsyncIterator
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Depends, status, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from app.schemas.schemas import (
    AuraState,
    DocumentIngestRequest,
    DocumentIngestResponse,
    DocumentListItem,
    DocumentListResponse,
    DeleteDocumentResponse,
    SyncCampusDocsResponse,
    AuditReportListItem,
    AuditReportsListResponse,
    CampusMetricsResponse,
    AuditReportRequest,
    ComplianceAuditReport,
    AuditExportRequest,
    AuditExportResponse,
    LinkIngestRequest,
    PipelineConfig,
    DomainProfile,
    VerifyRequest,
    ReviewDecisionRequest,
    ReviewQueueResponse,
)
from app.core.config import settings
from app.core import policy_categories
from pydantic import BaseModel
from app.db.session import PERSISTENT
from app.orchestrator.graph import stream_aura_events
from app.core.compliance_service import compliance_service
from app.core.upload_guard import UploadRejected, validate_upload, read_limited
from app.core.upload_batcher import UploadBatcher
from app.core.rate_limit import verify_limit, upload_limit
from app.core.auth import (
    require_knowledge_admin,
    require_document_auditor,
    require_telemetry_viewer,
    require_history_viewer,
    require_exporter,
    require_reviewer,
    AuthenticatedUser,
    get_current_user
)
from app.api.v1.endpoints.auth_routes import router as auth_router
from app.api.v1.router import api_v1_router

app = FastAPI(
    title="AURA - Enterprise Agentic Reliability & Compliance Auditor",
    version="0.2.0",
    description="AURA System API Backend for Enterprise High-Stakes Document Auditing"
)

app.include_router(auth_router)


@app.on_event("startup")
def _seed_demo_accounts() -> None:
    if settings.ENVIRONMENT.lower() == "production":
        return
    from app.db.session import SessionLocal
    from app.db import crud
    from app.core.auth import hash_password

    db = SessionLocal()
    try:
        crud.ensure_default_org(db)
        for role, name in (("reviewer", "Demo Reviewer"), ("user", "Demo User")):
            email = f"{role}@demo.example"
            existing = crud.get_user_by_email(db, email)
            if not existing:
                crud.create_user(db, email, name, role, "default", password_hash=hash_password("demo-not-used"))
            elif not existing.password_hash:
                existing.password_hash = hash_password("demo-not-used")
                db.commit()
    finally:
        db.close()


# Policy uploads that arrive close together are ingested as one batch.
policy_upload_batcher = UploadBatcher(compliance_service.ingest_documents)


@app.exception_handler(UploadRejected)
async def _upload_rejected(_request, exc: UploadRejected):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def read_root():
    return {
        "status": "online",
        "system": "AURA Enterprise Agentic Unified Reliability & Compliance Auditor",
        "positioning": "Enterprise High-Stakes Report & Compliance Auditor"
    }

@app.get("/health")
def health_check():
    return {"status": "healthy", "persistent_storage": PERSISTENT}

@app.post("/v1/documents/ingest", response_model=DocumentIngestResponse)
def ingest_document(req: DocumentIngestRequest, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    """Reviewer only: adds a policy to the signed-in organization's library."""
    return compliance_service.ingest_document(req, org_id=user.org_id)

@app.post("/v1/documents/ingest_link", response_model=DocumentIngestResponse)
def ingest_link(req: LinkIngestRequest, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    """Reviewer only: adds a web link as a policy source for the signed-in organization."""
    return compliance_service.ingest_link(req, org_id=user.org_id)

@app.post("/v1/documents/upload_file", response_model=DocumentIngestResponse)
async def upload_file(
    file: UploadFile = File(...),
    domain: str = Form("general"),
    source_trust_tier: int = Form(1),
    user: AuthenticatedUser = Depends(require_knowledge_admin),
):
    """Ingests uploaded document file (CSV, PDF, TXT, MD) into knowledge base."""
    contents = await file.read()
    try:
        text_content = contents.decode("utf-8", errors="ignore")
    except Exception:
        text_content = f"Binary resource file: {file.filename} (Size: {len(contents)} bytes)"

    ingest_req = DocumentIngestRequest(
        title=file.filename or "Uploaded Resource File",
        domain=domain if domain in ("financial", "academic", "legal", "healthcare", "regulatory") else "general",
        content=text_content,
        source_trust_tier=source_trust_tier,
        metadata={"filename": file.filename or "file", "size_bytes": str(len(contents))}
    )
    return compliance_service.ingest_document(ingest_req, org_id=user.org_id)

@app.get("/v1/config/pipeline", response_model=PipelineConfig)
def get_pipeline_config(user: AuthenticatedUser = Depends(require_knowledge_admin)):
    """Gets configuration for every agent in the AURA pipeline."""
    return compliance_service.get_pipeline_config(org_id=user.org_id)

@app.post("/v1/config/pipeline", response_model=PipelineConfig)
def update_pipeline_config(config: PipelineConfig, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    """Updates configuration settings for every agent in the AURA pipeline."""
    return compliance_service.update_pipeline_config(config, org_id=user.org_id)

@app.post("/v1/audit/report", response_model=ComplianceAuditReport, dependencies=[Depends(verify_limit)])
def generate_audit_report(req: AuditReportRequest, user: AuthenticatedUser = Depends(require_document_auditor)):
    """Audits a document against the signed-in organization's policies."""
    return compliance_service.audit_report(req, org_id=user.org_id)

@app.post("/v1/audit/export", response_model=AuditExportResponse)
def export_audit_certificate(req: AuditExportRequest, user: AuthenticatedUser = Depends(require_exporter)):
    """Exports a cryptographically signed compliance audit certificate (JSON, Markdown, or PDF with QR)."""
    try:
        return _export(req, user)
    except LookupError:
        raise HTTPException(status_code=404, detail="Report not found.")


def _export(req: AuditExportRequest, user: AuthenticatedUser):
    if req.format == "pdf":
        pdf_bytes, cert_hash = compliance_service.export_audit_certificate_pdf(req, org_id=user.org_id)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="aura_audit_certificate_{req.trace_id}.pdf"',
                "X-AURA-Audit-Hash": cert_hash,
            },
        )
    return compliance_service.export_audit_certificate(req, org_id=user.org_id)


# ==============================================================================
# Ground-Truth Administration Endpoints (Officer Only - manage_knowledge_base)
# ==============================================================================

def _extract_policy_text(filename: str, data: bytes) -> str:
    """Readable text of an already-validated upload (PDFs are parsed, everything else is UTF-8 text)."""
    if filename.lower().endswith(".pdf"):
        text = ""
        try:
            import tempfile
            from pathlib import Path
            from app.retrieval.ingest import _extract_with_pypdf_fallback
            with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp:
                tmp.write(data)
                tmp.flush()
                doc = _extract_with_pypdf_fallback(Path(tmp.name), filename)
                if doc and doc.text:
                    text = doc.text.strip()
                if not text:
                    try:
                        import pypdfium2 as pdfium  # type: ignore
                        import pytesseract  # type: ignore
                        pdf = pdfium.PdfDocument(tmp.name)
                        ocr_pages = []
                        for page in pdf:
                            img = page.render(scale=2).to_pil()
                            ocr_pages.append(pytesseract.image_to_string(img) or "")
                        text = "\n\n".join(ocr_pages).strip()
                    except Exception:
                        text = ""
        except Exception:
            text = ""
        if not text:
            raise UploadRejected("No readable text could be extracted from this PDF.", 422)
        return text
    text = data.decode("utf-8", errors="replace")
    if filename.lower().endswith(".csv"):
        try:
            import csv, io
            from app.retrieval.ingest import _format_rows_as_markdown_table
            text = _format_rows_as_markdown_table(list(csv.reader(io.StringIO(text)))) or text  # rows keep their column names
        except Exception:
            pass
    return text


@app.post("/v1/documents/ground_truth/upload", response_model=DocumentIngestResponse, dependencies=[Depends(upload_limit)])
async def upload_ground_truth(
    file: UploadFile = File(...),
    domain: str = Form("academic"),
    source_trust_tier: int = Form(1),
    category_id: Optional[str] = Form(None),
    supersedes: Optional[str] = Form(None),
    user: AuthenticatedUser = Depends(require_knowledge_admin)
):
    """
    Officer-only endpoint: Ingests an official university policy document into authoritative ground truth.
    Only PDF, TXT, MD, CSV and JSON files are accepted. Files uploaded together are ingested as one batch:
    the request waits a few seconds for more files from the same organization before ingesting.
    """
    contents = await read_limited(file)
    validate_upload(file.filename or "", contents)
    if category_id and not policy_categories.exists(user.org_id, category_id):
        raise HTTPException(status_code=422, detail="Unknown category.")
    text_content = _extract_policy_text(file.filename or "", contents)

    ingest_req = DocumentIngestRequest(
        title=file.filename or "Official Campus Policy",
        domain=domain if domain in ("financial", "academic", "legal", "healthcare", "regulatory") else "academic",
        content=text_content,
        source_trust_tier=source_trust_tier,
        metadata={"filename": file.filename or "policy", "uploader_role": user.role, "size_bytes": str(len(contents)),
                  **({"category_id": category_id} if category_id else {})}
    )
    result = await policy_upload_batcher.submit(user.org_id, ingest_req)
    if supersedes:
        try:
            compliance_service.set_superseded_by(supersedes, result.doc_id, user.org_id)
        except ValueError as err:
            raise HTTPException(status_code=422, detail=f"Uploaded, but could not mark the old policy as replaced: {err}")
    return result


class CategoryBody(BaseModel):
    name: str


class DocumentCategoryBody(BaseModel):
    category_id: Optional[str] = None


class SupersessionBody(BaseModel):
    superseded_by: Optional[str] = None


def _category_names(org_id: str) -> dict:
    try:
        return {c["id"]: c["name"] for c in policy_categories.list_categories(org_id, {})}
    except HTTPException:
        return {}


@app.get("/v1/policies")
def list_policies(user: AuthenticatedUser = Depends(require_document_auditor)):
    """Read-only list of this organization's policies (for the sources page)."""
    return compliance_service.list_policies(user.org_id, _category_names(user.org_id))


@app.get("/v1/policies/{doc_id}")
def get_policy(doc_id: str, user: AuthenticatedUser = Depends(require_document_auditor)):
    """Read-only full text of one of this organization's policies, for previewing."""
    policy = compliance_service.get_policy(doc_id, user.org_id, _category_names(user.org_id))
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found.")
    return policy


@app.get("/v1/policy-categories")
def list_policy_categories(user: AuthenticatedUser = Depends(require_document_auditor)):
    """Categories of this organization with their document counts."""
    return policy_categories.list_categories(user.org_id, compliance_service.category_counts(user.org_id))


@app.post("/v1/policy-categories", status_code=201)
def create_policy_category(body: CategoryBody, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    return policy_categories.create(user.org_id, body.name)


@app.patch("/v1/policy-categories/{category_id}")
def rename_policy_category(category_id: str, body: CategoryBody, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    return policy_categories.rename(user.org_id, category_id, body.name, compliance_service.category_counts(user.org_id))


@app.delete("/v1/policy-categories/{category_id}", status_code=204)
def delete_policy_category(category_id: str, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    policy_categories.delete(user.org_id, category_id, compliance_service.category_counts(user.org_id).get(category_id, 0))
    return Response(status_code=204)


@app.patch("/v1/documents/ground_truth/{doc_id}/category")
def set_document_category(doc_id: str, body: DocumentCategoryBody, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    """Moves a policy into a category, or out of any category when category_id is null."""
    if body.category_id and not policy_categories.exists(user.org_id, body.category_id):
        raise HTTPException(status_code=422, detail="Unknown category.")
    if not compliance_service.set_document_category(doc_id, body.category_id, user.org_id):
        raise HTTPException(status_code=404, detail=f"Ground truth document '{doc_id}' not found.")
    return {"doc_id": doc_id, "category_id": body.category_id}


@app.patch("/v1/documents/ground_truth/{doc_id}/supersession")
def set_document_supersession(doc_id: str, body: SupersessionBody, user: AuthenticatedUser = Depends(require_knowledge_admin)):
    """Marks a policy as replaced by another policy, or active again when superseded_by is null."""
    try:
        compliance_service.set_superseded_by(doc_id, body.superseded_by, user.org_id)
    except ValueError as err:
        raise HTTPException(status_code=404 if "not found" in str(err) else 422, detail=str(err))
    return {"doc_id": doc_id, "superseded_by": body.superseded_by}


@app.get("/v1/documents/ground_truth/list", response_model=DocumentListResponse)
def list_ground_truth_documents(
    domain: Optional[str] = None,
    user: AuthenticatedUser = Depends(require_knowledge_admin)
):
    """Officer-only: Returns inventory of all active ground truth documents."""
    return compliance_service.list_ground_truth_documents(domain=domain, org_id=user.org_id)


@app.get("/v1/documents/ground_truth/{doc_id}", response_model=DocumentListItem)
def get_ground_truth_document(
    doc_id: str,
    user: AuthenticatedUser = Depends(require_knowledge_admin)
):
    """Officer-only: Retrieves metadata for a specific ground truth document."""
    doc = compliance_service.get_ground_truth_document(doc_id, org_id=user.org_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Ground truth document '{doc_id}' not found.")
    return doc


@app.delete("/v1/documents/ground_truth/{doc_id}", response_model=DeleteDocumentResponse)
def delete_ground_truth_document(
    doc_id: str,
    user: AuthenticatedUser = Depends(require_knowledge_admin)
):
    """Officer-only: Deactivates and removes a ground truth document from authoritative retrieval."""
    return compliance_service.delete_ground_truth_document(doc_id, org_id=user.org_id)


@app.post("/v1/documents/ground_truth/sync", response_model=SyncCampusDocsResponse)
def sync_ground_truth(
    user: AuthenticatedUser = Depends(require_knowledge_admin)
):
    """Officer-only: Idempotently reconciles ground truth policies from campus_docs directory."""
    return compliance_service.sync_ground_truth_documents(org_id=user.org_id)


# ==============================================================================
# Student & User Document Verification Endpoint (audit_documents)
# ==============================================================================

def _parse_ids(raw: str) -> Optional[list]:
    """Comma-separated category ids from a form field; empty means every category."""
    ids = [i.strip() for i in (raw or "").split(",") if i.strip()]
    return ids[:50] or None


@app.post("/v1/documents/verify_upload", response_model=ComplianceAuditReport, dependencies=[Depends(verify_limit)])
async def verify_uploaded_document(
    file: UploadFile = File(...),
    domain: str = Form("academic"),
    category_ids: str = Form(""),
    user: AuthenticatedUser = Depends(require_document_auditor)
):
    """
    Student / User endpoint: Parses an uploaded document and audits its claims against authoritative ground truth.
    CRITICAL INVARIANT: The submitted document is NEVER indexed or persisted as ground truth.
    """
    contents = await read_limited(file)
    validate_upload(file.filename or "", contents)
    return compliance_service.verify_uploaded_document(
        file_bytes=contents,
        filename=file.filename or "student_document",
        domain=domain if domain in ("financial", "academic", "legal", "healthcare", "regulatory") else "academic",
        org_id=user.org_id,
        category_ids=_parse_ids(category_ids),
    )


@app.post("/v1/documents/verify_upload/stream", dependencies=[Depends(verify_limit)])
async def verify_uploaded_document_stream(
    file: UploadFile = File(...),
    domain: str = Form("academic"),
    category_ids: str = Form(""),
    user: AuthenticatedUser = Depends(require_document_auditor),
):
    """
    SSE streaming endpoint for document upload verification (DEV4-R4).
    Audits each submission once, emits stage/claim progress events, then emits
    the final ComplianceAuditReport.
    """
    import asyncio

    contents = await read_limited(file)
    validate_upload(file.filename or "", contents)
    filename = file.filename or "student_document"
    resolved_domain = domain if domain in ("financial", "academic", "legal", "healthcare", "regulatory") else "academic"
    scope = _parse_ids(category_ids)

    async def event_generator() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()

        def on_claim_verified(item: dict) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, ("claim_update", item))

        async def run_audit() -> None:
            try:
                report = await asyncio.to_thread(
                    compliance_service.verify_uploaded_document,
                    file_bytes=contents,
                    filename=filename,
                    domain=resolved_domain,
                    on_claim_verified=on_claim_verified,
                    org_id=user.org_id,
                    category_ids=scope,
                )
                await queue.put(("completed", report))
            except Exception as exc:
                await queue.put(("failed", str(exc)))

        yield f"event: planning\ndata: {json.dumps({'stage': 'planning', 'status': 'active', 'detail': f'Parsing {filename}'})}\n\n"
        yield f"event: verifying\ndata: {json.dumps({'stage': 'verifying', 'status': 'active', 'detail': 'Auditing claims'})}\n\n"

        task = asyncio.create_task(run_audit())
        try:
            while True:
                kind, payload = await queue.get()
                if kind == "claim_update":
                    claim_evt = {
                        "stage": "claim_update",
                        "claim_id": payload.get("claim_id", ""),
                        "text": payload.get("text", ""),
                        "verdict": payload.get("verdict", "insufficient_evidence"),
                        "confidence": payload.get("confidence", 0.0),
                    }
                    yield f"event: claim_update\ndata: {json.dumps(claim_evt)}\n\n"
                elif kind == "completed":
                    yield f"event: planning\ndata: {json.dumps({'stage': 'planning', 'status': 'completed', 'detail': f'{payload.total_claims} claims'})}\n\n"
                    yield f"event: verifying\ndata: {json.dumps({'stage': 'verifying', 'status': 'completed', 'detail': f'{payload.total_claims} verified'})}\n\n"
                    yield f"event: completed\ndata: {json.dumps({'stage': 'completed', 'status': 'completed', 'report': payload.model_dump()})}\n\n"
                    break
                elif kind == "failed":
                    yield f"event: failed\ndata: {json.dumps({'stage': 'failed', 'status': 'failed', 'error': payload})}\n\n"
                    break
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


# ==============================================================================
# Audit History & Campus Telemetry Endpoints
# ==============================================================================

@app.get("/v1/audit/reports", response_model=AuditReportsListResponse)
def list_audit_reports(
    domain: Optional[str] = None,
    user: AuthenticatedUser = Depends(require_history_viewer)
):
    """Reviewer only: lists reports created in the signed-in organization."""
    return compliance_service.list_audit_reports(domain=domain, org_id=user.org_id)


@app.get("/v1/audit/metrics", response_model=CampusMetricsResponse)
def get_campus_metrics(
    user: AuthenticatedUser = Depends(require_telemetry_viewer)
):
    """Officer-only: Returns aggregated campus compliance metrics."""
    return compliance_service.get_campus_metrics(org_id=user.org_id)


@app.post("/v1/verify/stream", dependencies=[Depends(verify_limit)])
async def stream_verify(req: VerifyRequest, user: AuthenticatedUser = Depends(require_document_auditor)):
    """
    Asynchronous Server-Sent Events (SSE) endpoint streaming live AURA pipeline
    stage and claim-level progress events (DEV1-R1).
    """
    if not req.text or not req.text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Input text cannot be empty.",
        )

    trace_id = f"trace_{uuid.uuid4().hex[:12]}"
    initial_state = AuraState(
        mode=req.mode,
        original_text=req.text,
        org_id=user.org_id,
        max_iterations=settings.MAX_ITERATIONS,
        trace_id=trace_id,
    )

    async def event_generator() -> AsyncIterator[str]:
        async for event in stream_aura_events(initial_state):
            event_name = event.get("stage", "stage_update")
            yield f"event: {event_name}\ndata: {json.dumps(event)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-AURA-Trace-Id": trace_id,
        },
    )


# ==============================================================================
# Reviewer queue (review_claims)
# ==============================================================================

@app.get("/v1/reviews", response_model=ReviewQueueResponse)
def list_reviews(user: AuthenticatedUser = Depends(require_reviewer)):
    """Reviewer only: flagged statements in this organization that still need a decision."""
    items = compliance_service.list_review_queue(user.org_id)
    return ReviewQueueResponse(total=len(items), items=items)


@app.post("/v1/reviews/{trace_id}/{claim_id}")
def decide_review(
    trace_id: str,
    claim_id: str,
    req: ReviewDecisionRequest,
    user: AuthenticatedUser = Depends(require_reviewer),
):
    """Reviewer only: confirm a result, or override it with a new result and a reason."""
    try:
        return compliance_service.record_review(
            org_id=user.org_id, reviewer=user.email, trace_id=trace_id, claim_id=claim_id,
            decision=req.decision, reason=req.reason, new_verdict=req.new_verdict,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Statement not found.")
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))


# Mount legacy and core verification router at the end to ensure literal path routes take precedence
app.include_router(api_v1_router)




