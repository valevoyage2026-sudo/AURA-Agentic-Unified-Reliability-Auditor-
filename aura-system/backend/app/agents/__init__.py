"""
AURA Agents Package.
Exposes Verification Agents, Evaluator, Self-Repair Agent, and Response Generator.
"""

from app.agents.base import BaseVerificationAgent
from app.agents.fact_agent import FactVerificationAgent
from app.agents.citation_agent import CitationVerificationAgent
from app.agents.logic_agent import ContradictionAgent
from app.agents.evaluator_agent import EvaluatorAgent
from app.agents.self_repair import SelfRepairAgent
from app.agents.response_generator import ResponseGenerator
from app.agents.generator_agent import DraftGeneratorAgent
from app.agents.skills import (
    check_entailment,
    rerank_evidence_bge,
    check_citation_exists,
    detect_numeric_date_conflict,
    detect_logical_conflict,
    aggregate_verdicts,
    renormalize_weights,
)

__all__ = [
    "BaseVerificationAgent",
    "FactVerificationAgent",
    "CitationVerificationAgent",
    "ContradictionAgent",
    "EvaluatorAgent",
    "SelfRepairAgent",
    "ResponseGenerator",
    "DraftGeneratorAgent",
    "check_entailment",
    "rerank_evidence_bge",
    "check_citation_exists",
    "detect_numeric_date_conflict",
    "detect_logical_conflict",
    "aggregate_verdicts",
    "renormalize_weights",
]
