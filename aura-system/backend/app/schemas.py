"""
AURA System Core Schemas (Single Source of Truth)
"""

from typing import List, Dict, Optional, Literal
from pydantic import BaseModel, Field
from typing_extensions import TypedDict


class Claim(BaseModel):
    id: str = Field(..., description="Unique claim identifier, e.g. claim_001")
    text: str = Field(..., description="Verbatim text span of the claim extracted from original input")
    type: Literal["factual-atomic", "factual-compound", "citation", "subjective", "unverifiable"] = Field(
        ..., description="Taxonomy classification of the claim"
    )
    start_char: int = Field(..., ge=0, description="Start character index in original text")
    end_char: int = Field(..., ge=0, description="End character index in original text")
    depends_on: List[str] = Field(
        default_factory=list, description="IDs of sub-claims if decomposed from compound claim"
    )


class Evidence(BaseModel):
    source_id: str = Field(..., description="Unique ID or URL of the evidence source")
    text: str = Field(..., description="Evidence passage text")
    retrieval_method: Literal["vector", "graph"] = Field(..., description="Source engine")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Similarity or relationship score")
    source_trust_tier: int = Field(1, ge=1, le=3, description="1=curated, 2=secondary, 3=unvetted")
    last_verified: Optional[str] = Field(None, description="ISO timestamp for KG edge or doc verification")


class VerificationResult(BaseModel):
    claim_id: str = Field(..., description="Target claim ID")
    agent: Literal["fact", "citation", "contradiction"] = Field(..., description="Reporting agent type")
    verdict: Literal["supported", "contradicted", "insufficient_evidence", "invalid", "weak_attribution", "n/a"] = Field(
        ..., description="Verification verdict"
    )
    confidence: float = Field(..., ge=0.0, le=1.0, description="Verdict confidence score")
    evidence_refs: List[str] = Field(default_factory=list, description="IDs of evidence used")
    rationale: str = Field("", description="Rationale summary for audit logs")


class ReliabilityReport(BaseModel):
    score: float = Field(..., ge=0.0, le=1.0, description="Overall reliability score")
    bucket: Literal["reliable", "borderline", "unreliable", "unresolved"] = Field(
        ..., description="Final decision bucket"
    )
    contributing_agents: List[str] = Field(default_factory=list, description="Agents included in score calculation")


class EditItem(BaseModel):
    span: List[int] = Field(..., description="[start_char, end_char]")
    original: str = Field(..., description="Original claim text")
    replacement: str = Field(..., description="Replacement text")
    reason: str = Field(..., description="Reason for modification")


class AuraState(TypedDict):
    mode: Literal["generate_and_audit", "audit_only"]
    original_text: str
    claims: List[Claim]
    evidence: Dict[str, List[Evidence]]          # claim_id -> list[Evidence]
    verifications: Dict[str, VerificationResult]  # claim_id -> VerificationResult
    reliability: Optional[ReliabilityReport]
    iteration: int
    max_iterations: int
    trace_id: str
    unresolved_claims: List[str]                  # list of claim_ids marked unresolved
    refined_text: Optional[str]
    edits: List[EditItem]
