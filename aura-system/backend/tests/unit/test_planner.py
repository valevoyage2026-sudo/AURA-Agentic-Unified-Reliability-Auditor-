"""
Unit Tests for Claim Decomposition Agent (Planner)
"""

import pytest
from app.graph.planner import ClaimPlanner, get_verifiable_claims


def test_verbatim_span_extraction():
    planner = ClaimPlanner()
    text = "The Eiffel Tower was completed in 1889. It is located in Paris, France."
    claims = planner.decompose(text)

    assert len(claims) >= 2
    for claim in claims:
        # Assert exact verbatim character span match in original text
        extracted_span = text[claim.start_char:claim.end_char]
        assert extracted_span == claim.text
        assert claim.text in text


def test_claim_type_taxonomy():
    planner = ClaimPlanner()
    text = (
        "According to source [1], the Eiffel Tower was completed in 1889. "
        "In my opinion, it is the most beautiful structure. "
        "In the future, robots will build all towers by 2050."
    )
    claims = planner.decompose(text)

    types = {c.type for c in claims}
    assert "citation" in types or any(c.type == "citation" for c in claims)
    assert "subjective" in types or any(c.type == "subjective" for c in claims)
    assert "unverifiable" in types or any(c.type == "unverifiable" for c in claims)


def test_verifiable_claims_filtering():
    planner = ClaimPlanner()
    text = "Paris is the capital of France. In my opinion it is great. According to census data, population is 2M."
    claims = planner.decompose(text)

    verifiable = get_verifiable_claims(claims)
    for claim in verifiable:
        assert claim.type in ("factual-atomic", "factual-compound", "citation")
        assert claim.type not in ("subjective", "unverifiable")


def test_fallback_on_empty_or_malformed_input():
    planner = ClaimPlanner()
    
    # Test empty string
    empty_claims = planner.decompose("")
    assert empty_claims == []

    # Test single-word input
    short_claims = planner.decompose("Hello")
    assert len(short_claims) == 1
    assert short_claims[0].text == "Hello"
