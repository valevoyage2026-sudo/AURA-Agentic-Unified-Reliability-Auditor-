"""
Claim Decomposition Agent (Planner)
Extracts atomic, typed claims with exact verbatim character spans from text.
"""

import re
import uuid
import logging
from typing import List, Optional
from app.schemas import Claim

logger = logging.getLogger(__name__)


class ClaimPlanner:
    """
    Decomposes LLM text into atomic, typed claims while ensuring verbatim span matching.
    """

    def decompose(self, text: str) -> List[Claim]:
        """
        Decomposes the input text into a list of typed Claim objects.
        Guarantees verbatim character span offsets.
        """
        if not text or not text.strip():
            return []

        try:
            claims = self._rule_based_decomposition(text)
            if not claims:
                claims = [self._fallback_claim(text)]
            return claims
        except Exception as e:
            logger.warning(f"Decomposition failed with error {e}, applying fallback claim.")
            return [self._fallback_claim(text)]

    def _rule_based_decomposition(self, text: str) -> List[Claim]:
        """
        Rule-based heuristic claim extraction that extracts exact sentence/clause spans,
        classifies their taxonomy, and records exact start_char and end_char.
        """
        claims: List[Claim] = []
        # Split into sentence-like spans with character positions
        sentence_matches = list(re.finditer(r"[^.!?\n]+[.!?\n]*", text))
        
        claim_counter = 1

        for match in sentence_matches:
            span_text = match.group(0).strip()
            if not span_text or len(span_text) < 3:
                continue

            start_char = match.start() + match.group(0).find(span_text)
            end_char = start_char + len(span_text)

            # Assert verbatim matching
            assert text[start_char:end_char] == span_text, "Span mismatch in verbatim claim extraction"

            claim_type = self._classify_claim_type(span_text)
            
            claim_id = f"claim_{claim_counter:03d}"
            claim_counter += 1

            claims.append(
                Claim(
                    id=claim_id,
                    text=span_text,
                    type=claim_type,
                    start_char=start_char,
                    end_char=end_char,
                    depends_on=[],
                )
            )

        return claims

    def _classify_claim_type(self, span_text: str) -> str:
        """
        Classifies span into taxonomy types:
        - citation
        - subjective
        - unverifiable
        - factual-compound
        - factual-atomic
        """
        lower = span_text.lower()

        # Check for citation
        if re.search(r"according to|cited in|source:|\[\d+\]|http[s]?://", lower):
            return "citation"

        # Check for subjective/opinion
        if re.search(r"\b(i think|i believe|in my opinion|best|worst|beautiful|amazing|should|ought to)\b", lower):
            return "subjective"

        # Check for unverifiable (e.g. future predictions)
        if re.search(r"\b(will happen|by 2050|in the future|predict|might eventually)\b", lower):
            return "unverifiable"

        # Check for compound factual claims (multiple clauses connected by conjunctions)
        if re.search(r"\b(and|because|leading to|resulting in|caused by)\b", lower) and len(span_text.split()) > 10:
            return "factual-compound"

        return "factual-atomic"

    def _fallback_claim(self, text: str) -> Claim:
        """Fallback claim wrapping entire text on parse failure or edge cases."""
        clean_text = text.strip()
        start = text.find(clean_text) if clean_text in text else 0
        end = start + len(clean_text)
        return Claim(
            id="claim_001",
            text=clean_text,
            type="factual-compound",
            start_char=start,
            end_char=end,
            depends_on=[],
        )


def get_verifiable_claims(claims: List[Claim]) -> List[Claim]:
    """
    Helper to filter out subjective and unverifiable claims from the verification routing table.
    Per AGENTS.md §2 & Architecture.md §3.3.
    """
    return [c for c in claims if c.type in ("factual-atomic", "factual-compound", "citation")]
