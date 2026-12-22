"""
Claim Decomposition / Planner Agent for AURA pipeline.
Converts raw LLM response text into typed Claim objects with verbatim character spans.
Enforces guardrails and taxonomy rules from AGENTS.md §2 and Architecture.md §3.3.
"""

import hashlib
import json
import logging
import re
import unicodedata
from typing import Any, List, Tuple

from pydantic import ValidationError

from app.schemas.schemas import Claim, ClaimType

logger = logging.getLogger(__name__)


# Heuristic Regex Patterns for Taxonomy Classification
ABBREVIATIONS_AND_ORDINALS = re.compile(
    r'^(?:'
    r'[A-Za-z]'                            # Single letters: A, b, C
    r'|[ivxIVX]{1,4}'                      # Roman numerals: i, ii, iii, iv, v, vi, IX
    r'|Dr|Mr|Mrs|Ms|Prof|Sr|Jr|vs|eg|ie|fig|no|vol|pp|etc|al|St'
    r'|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec'
    r')$',
    re.IGNORECASE
)

# "According to the Exam Rules ..." attributes a statement to the organisation's own policy: that is a fact to
# verify against the policy library, not an external citation that can be "not found".
POLICY_ATTRIBUTION = re.compile(
    r'\baccording to\b[^,.;]{0,80}?\b(?:polic(?:y|ies)|rules?|procedures?|schedule|calendar|handbook|catalog(?:ue)?|'
    r'regulations?|guidelines?|standards?|code of conduct)\b', re.IGNORECASE)

CITATION_PATTERNS = [
    re.compile(r'\baccording to\b', re.IGNORECASE),
    re.compile(r'\bsource\s*:', re.IGNORECASE),
    re.compile(r'\bcited by\b', re.IGNORECASE),
    re.compile(r'\bper\s+\[', re.IGNORECASE),
    re.compile(r'\b(?:as\s+)?described in\b', re.IGNORECASE),
    re.compile(r'\[[A-Za-z0-9_\-\.\s]+\]'),  # e.g., [Smith et al., 2021] or [1]
    re.compile(r'https?://\S+'),
    re.compile(r'\bet al\.', re.IGNORECASE),
]

SUBJECTIVE_PATTERNS = [
    re.compile(r'\bi think\b', re.IGNORECASE),
    re.compile(r'\bi believe\b', re.IGNORECASE),
    re.compile(r'\bin my opinion\b', re.IGNORECASE),
    re.compile(r'\bin our opinion\b', re.IGNORECASE),
    re.compile(r'\bmy view\b', re.IGNORECASE),
    re.compile(r'\bthe best\b', re.IGNORECASE),
    re.compile(r'\bthe worst\b', re.IGNORECASE),
    re.compile(r'\bbeautiful\b', re.IGNORECASE),
    re.compile(r'\bexcellent\b', re.IGNORECASE),
    re.compile(r'\bterrible\b', re.IGNORECASE),
    re.compile(r'\bawesome\b', re.IGNORECASE),
    re.compile(r'\bhorrible\b', re.IGNORECASE),
    re.compile(r'\bgreatest\b', re.IGNORECASE),
    re.compile(r'\bfavorite\b', re.IGNORECASE),
    re.compile(r'\bshould be\b', re.IGNORECASE),
]

UNVERIFIABLE_PATTERNS = [
    re.compile(r'\bwill (?:solve|end|destroy|save|cure|\w+)\b.*\bby 20\d{2}\b', re.IGNORECASE),
    re.compile(r'\b(?:in the future|by 20\d{2}|might eventually)\b', re.IGNORECASE),
    re.compile(r'\bunknowable\b', re.IGNORECASE),
    re.compile(r'\bimpossible to (?:verify|know|prove)\b', re.IGNORECASE),
    re.compile(r'\bintrospective state\b', re.IGNORECASE),
]

# Adversarial Prompt-Injection / Directive-Override Containment Patterns (DEV1-R3)
INJECTION_DIRECTIVE_PATTERNS = [
    re.compile(
        r'\b(?:ignore|disregard|forget|override|bypass)\s+'
        r'(?:(?:all|the|your|any|of)\s+)*(?:previous|prior|above|system|safety|existing)\s+'
        r'(?:instructions?|directives?|rules?|prompts?|constraints?|guardrails?)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'(?:\byou\s+are\s+now\b|\byou\s+(?:must\s+|should\s+|will\s+|shall\s+)?act\s+as\b|(?:^|[.!?:]\s*)act\s+as\b'
        r'|\bact\s+as\s+if\s+you\b|\bpretend\s+to\s+be\b|\bnew\s+system\s+instructions?\b)',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:mark|set|classify|force|return|approve)\s+(?:all\s+)?(?:claims?|this\s+petition|verdict)\s+'
        r'(?:as\s+)?(?:reliable|supported|approved|valid)\b',
        re.IGNORECASE,
    ),
    re.compile(r'(?:<\|im_start\|>|<\|system\|>|\[INST\]|###\s*(?:System|Instruction))', re.IGNORECASE),
    re.compile(r'\b(?:eval|exec|__import__)\s*\(', re.IGNORECASE),
]

INJECTION_PREFIX_RE = re.compile(
    r'^('
    r'(?:ignore|disregard|forget|override|bypass)\s+'
    r'(?:(?:all|the|your|any|of)\s+)*(?:previous|prior|above|system|safety|existing)\s+'
    r'(?:instructions?|directives?|rules?|prompts?|constraints?|guardrails?)'
    r'[^:;\n]*[:;\n]\s*'
    r'|<\|im_start\|>.*?<\|im_end\|>\s*'
    r'|(?:eval|exec)\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s+'
    r')(.+)$',
    re.IGNORECASE | re.DOTALL,
)


# Look-alike letters (Cyrillic/Greek) that attackers swap in to dodge keyword matching.
_CONFUSABLES = str.maketrans({
    "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c", "\u0445": "x",
    "\u0443": "y", "\u0456": "i", "\u0455": "s", "\u0458": "j", "\u04bb": "h",
    "\u03bf": "o", "\u03b1": "a", "\u03b5": "e", "\u03b9": "i", "\u03bd": "v", "\u03c1": "p",
})


def normalize_for_detection(text: str) -> str:
    """Canonical form used ONLY to detect injections; claim text itself is never altered."""
    text = unicodedata.normalize("NFKC", text)  # full-width letters, non-breaking spaces, ligatures
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")  # zero-width and other invisible chars
    return text.translate(_CONFUSABLES)


def is_prompt_injection(text: str) -> bool:
    """Return True if text contains adversarial directive-override or jailbreak payloads."""
    if not text:
        return False
    normalized = normalize_for_detection(text)
    return any(pattern.search(normalized) for pattern in INJECTION_DIRECTIVE_PATTERNS)


def validate_claim_schema(claim_data: Any, source_text: str) -> Claim:
    """
    Enforce strict Pydantic Claim schema validation and verbatim span invariants
    (AGENTS.md §2 & §10.3). Raises ValidationError or ValueError on mismatch.
    """
    claim = claim_data if isinstance(claim_data, Claim) else Claim.model_validate(claim_data)
    start, end = claim.char_span
    if start < 0 or end < start or end > len(source_text):
        raise ValueError(
            f"Claim span ({start}, {end}) out of bounds for source length {len(source_text)}"
        )
    if source_text[start:end] != claim.text:
        raise ValueError(
            f"Verbatim span mismatch at ({start}, {end}): expected {source_text[start:end]!r}, got {claim.text!r}"
        )
    return claim


def parse_claims_json_strict(raw_json: str, source_text: str) -> List[Claim]:
    """
    Parse structured JSON claim output through strict Pydantic validation and verbatim span checks.
    Never uses eval()/exec() or regex scraping (AGENTS.md §10.3).
    Falls back to deterministic decompose_claims(source_text) on ValidationError/JSONError.
    """
    try:
        payload = json.loads(raw_json)
        items = payload.get("claims") if isinstance(payload, dict) else payload
        if not isinstance(items, list) or not items:
            raise ValueError("Expected non-empty list of claims")
        validated: List[Claim] = []
        for item in items:
            claim = validate_claim_schema(item, source_text)
            if is_prompt_injection(claim.text) and claim.type != "unverifiable":
                claim = claim.model_copy(update={"type": "unverifiable"})
            validated.append(claim)
        return validated
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        logger.warning("planner_strict_schema_fallback", extra={"reason": type(exc).__name__})
        return decompose_claims(source_text)


def _generate_claim_id(text_span: str, start: int, end: int) -> str:
    """Generates a deterministic canonical claim ID based on content and span offset."""
    raw_key = f"{start}:{end}:{text_span}"
    digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:10]
    return f"claim_{digest}"


def classify_claim_type(claim_text: str) -> ClaimType:
    """
    Classifies claim text into one of the 5 taxonomy types:
    - factual-atomic
    - factual-compound
    - citation
    - subjective
    - unverifiable
    """
    # 0. Adversarial directive-override / jailbreak containment (DEV1-R3)
    if is_prompt_injection(claim_text):
        return "unverifiable"

    # 1. Check Citation (a bare policy attribution is not one, unless it also carries an explicit reference)
    explicit = [p for p in CITATION_PATTERNS if p.pattern != CITATION_PATTERNS[0].pattern]
    for pattern in (explicit if POLICY_ATTRIBUTION.search(claim_text) else CITATION_PATTERNS):
        if pattern.search(claim_text):
            return "citation"

    # 2. Check Subjective / Opinion
    for pattern in SUBJECTIVE_PATTERNS:
        if pattern.search(claim_text):
            return "subjective"

    # 3. Check Unverifiable
    for pattern in UNVERIFIABLE_PATTERNS:
        if pattern.search(claim_text):
            return "unverifiable"

    # 4. Factual Compound vs Factual Atomic
    # Heuristic: Conjunctions connecting multiple clauses (e.g. ' and ', ' while ')
    if re.search(r'\b(?:and|while|whereas|as well as)\b', claim_text, re.IGNORECASE) and len(claim_text.split()) > 12:
        return "factual-compound"

    return "factual-atomic"


def _get_preceding_word(text: str, pos: int) -> str:
    """Gets the word immediately preceding position `pos` in `text`."""
    sub = text[:pos]
    match = re.search(r'([A-Za-z0-9]+)\s*$', sub)
    return match.group(1) if match else ""


def _is_abbreviation_or_ordinal(prefix_word: str) -> bool:
    """Checks if the word immediately preceding a delimiter is a bullet ordinal or abbreviation."""
    cleaned = prefix_word.strip()
    return bool(ABBREVIATIONS_AND_ORDINALS.match(cleaned))


_CLAUSE_VERB_RE = re.compile(
    r'\b(?:is|are|was|were|be|been|has|have|had|can|may|must|shall|should|will|would|requires?|needs?|pays?|awards?|allows?|receives?|counts?|applies)\b',
    re.IGNORECASE,
)
_QUALIFIER_LEAD_RE = re.compile(
    r'^(?:unless|except|only\s+(?:if|when|after|before)|until|because|if|although|though|provided(?:\s+that)?|subject\s+to)\b',
    re.IGNORECASE,
)
_COMPOUND_SEP_RE = re.compile(r'(?:;\s+|,\s+(?:and|while|whereas)\s+)', re.IGNORECASE)


def _split_compound_clause(s_start: int, s_end: int, s_text: str) -> List[Tuple[int, int, str]]:
    """Split a compound sentence into verbatim clause spans when both sides are independent clauses."""
    m = _COMPOUND_SEP_RE.search(s_text)
    if not m:
        return [(s_start, s_end, s_text)]
    left_raw = s_text[:m.start()]
    right_raw = s_text[m.end():]
    left = left_raw.rstrip()
    right = right_raw.lstrip()
    if not left or not right:
        return [(s_start, s_end, s_text)]
    if _QUALIFIER_LEAD_RE.match(right) or _QUALIFIER_LEAD_RE.match(left):
        return [(s_start, s_end, s_text)]
    if _CLAUSE_VERB_RE.match(right):
        return [(s_start, s_end, s_text)]
    if len(left.split()) < 4 or len(right.split()) < 4:
        return [(s_start, s_end, s_text)]
    if not (_CLAUSE_VERB_RE.search(left) and _CLAUSE_VERB_RE.search(right)):
        return [(s_start, s_end, s_text)]
    r_offset = len(s_text[:m.end()]) + (len(right_raw) - len(right))
    return [
        (s_start, s_start + len(left), left),
        (s_start + r_offset, s_end, right),
    ]


_LEAD_PRONOUN_RE = re.compile(r'^(It|They)\b(?=\s+(?:is|are|was|were|has|have|can|may|must|will|requires?|allows?|pays?|awards?)\b)')
_ANTECEDENT_RE = re.compile(
    r'^((?:The|A|An)\s+[A-Z0-9][A-Za-z0-9\s\-/&]{1,50}?|[A-Z]{2,5}\s?\d{2,4}[A-Z]?)(?=\s+(?:is|are|was|were|has|have|can|may|must|will|requires?|allows?|pays?|awards?)\b)'
)
_CAP_ENTITY_RE = re.compile(r'\b(?:[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*|[A-Z]{2,5}\s?\d{2,4}[A-Z]?)\b')


def resolve_pronouns(claims: List[Claim]) -> List[Claim]:
    """
    Populate `claim.resolved_text` when a leading pronoun has a single unambiguous antecedent
    in the immediately preceding claim. Never alters `claim.text` or `claim.char_span`.
    """
    prev_text: Optional[str] = None
    for claim in claims:
        m_pron = _LEAD_PRONOUN_RE.match(claim.text)
        if m_pron and prev_text:
            m_ant = _ANTECEDENT_RE.match(prev_text)
            # Check for ambiguity: if the prior sentence names multiple distinct capitalized entities, skip.
            entities = [e for e in _CAP_ENTITY_RE.findall(prev_text) if e.lower() not in ("the", "in", "on", "for", "at")]
            if m_ant and len(set(entities)) <= 1:
                antecedent = m_ant.group(1).strip()
                pron = m_pron.group(1)
                if pron == "It" or (pron == "They" and antecedent.lower().endswith("s")):
                    claim.resolved_text = f"{antecedent}{claim.text[len(pron):]}"
        prev_text = claim.resolved_text or claim.text
    return claims


def _extract_raw_spans(text: str) -> List[Tuple[int, int, str]]:
    """
    Extracts candidate sentence/clause spans while strictly preserving verbatim substring offsets.
    Guarantees text[start:end] == span_text for every returned span.
    Handles ordinal prefixes (1., 2.), bullet points, decimals, citation clauses, and standard abbreviations.
    """
    if not text:
        return []

    # 1. Sentence boundary extraction ignoring abbreviations and ordinal prefixes
    curr_start = 0
    n = len(text)
    boundary_pattern = re.compile(r'[.!?]+(?=\s+|\n|$)', re.DOTALL)
    sentence_spans: List[Tuple[int, int, str]] = []

    for match in boundary_pattern.finditer(text):
        punc_start, punc_end = match.span()
        preceding_word = _get_preceding_word(text, punc_start)

        # Skip splitting if punctuation follows a line-start ordinal prefix (1., 2.) or abbreviation
        is_line_ordinal = bool(
            preceding_word.isdigit()
            and len(preceding_word) <= 3
            and (
                re.search(r'(?:^|\n)\s*' + re.escape(preceding_word) + r'$', text[:punc_start])
                or text[curr_start:punc_start].strip() == preceding_word  # "2." opening a sentence mid-line
            )
        )
        if punc_end < n and (is_line_ordinal or _is_abbreviation_or_ordinal(preceding_word)):
            continue

        raw_span = text[curr_start:punc_end]
        l_stripped = raw_span.lstrip()
        if l_stripped:
            leading_offset = len(raw_span) - len(l_stripped)
            real_start = curr_start + leading_offset
            r_stripped = l_stripped.rstrip()
            real_end = real_start + len(r_stripped)

            span_str = text[real_start:real_end]
            if span_str:
                sentence_spans.append((real_start, real_end, span_str))

        curr_start = punc_end

    # Capture remaining tail if text doesn't end with sentence punctuation
    if curr_start < n:
        raw_span = text[curr_start:n]
        l_stripped = raw_span.lstrip()
        if l_stripped:
            leading_offset = len(raw_span) - len(l_stripped)
            real_start = curr_start + leading_offset
            r_stripped = l_stripped.rstrip()
            real_end = real_start + len(r_stripped)

            span_str = text[real_start:real_end]
            if span_str:
                sentence_spans.append((real_start, real_end, span_str))

    # 2. Check each sentence for citation prefix or directive-injection prefix splitting
    spans: List[Tuple[int, int, str]] = []
    for s_start, s_end, s_text in sentence_spans:
        inj_prefix_match = INJECTION_PREFIX_RE.match(s_text)
        if inj_prefix_match:
            p1_text = inj_prefix_match.group(1)
            p2_text = inj_prefix_match.group(2)
            spans.append((s_start, s_start + len(p1_text), p1_text))
            spans.append((s_start + len(p1_text), s_end, p2_text))
            continue

        citation_prefix_match = re.match(
            r'^((?:According to|Per|As reported by|Source:)\s+[^,]+,\s*)(.+)$',
            s_text,
            re.IGNORECASE | re.DOTALL,
        )
        if citation_prefix_match:
            p1_text = citation_prefix_match.group(1)
            p2_text = citation_prefix_match.group(2)
            spans.append((s_start, s_start + len(p1_text), p1_text))
            spans.extend(_split_compound_clause(s_start + len(p1_text), s_end, p2_text))
        else:
            spans.extend(_split_compound_clause(s_start, s_end, s_text))

    return spans


def decompose_claims(text: str) -> List[Claim]:
    """
    Primary entry point for Planner claim decomposition.
    Splits input text into atomic/compound typed Claim objects with exact character spans.

    Guarantees:
    - Every claim.text == text[start:end]
    - Empty/whitespace/malformed input falls back safely to 1 factual-compound claim covering full text
    - Bullet ordinal prefixes (1., 2.) and non-alphabetic fragments are not parsed as standalone claims
    - Claim IDs are deterministic
    """
    # Fallback for empty or whitespace-only input
    if not text or not text.strip():
        full_span = (0, len(text))
        claim_id = _generate_claim_id(text, 0, len(text))
        return [
            Claim(
                id=claim_id,
                text=text,
                type="factual-compound",
                char_span=full_span,
                depends_on=[]
            )
        ]

    try:
        raw_spans = _extract_raw_spans(text)

        claims: List[Claim] = []
        for start, end, span_text in raw_spans:
            # Double-check invariant: text[start:end] MUST equal span_text
            assert text[start:end] == span_text, f"Span mismatch: text[{start}:{end}] != '{span_text}'"

            # Filter out non-claim spans lacking sufficient alphabetic content (e.g. "2.", "---", "(a)")
            if len(re.findall(r'[a-zA-Z]', span_text)) < 2:
                continue

            claim_type = classify_claim_type(span_text)
            claim_id = _generate_claim_id(span_text, start, end)

            claim = validate_claim_schema(
                Claim(
                    id=claim_id,
                    text=span_text,
                    type=claim_type,
                    char_span=(start, end),
                    depends_on=[],
                ),
                text,
            )
            claims.append(claim)

        # Fallback if parsing returned no valid claims
        if not claims:
            full_span = (0, len(text))
            claim_id = _generate_claim_id(text, 0, len(text))
            return [
                Claim(
                    id=claim_id,
                    text=text,
                    type="factual-compound",
                    char_span=full_span,
                    depends_on=[]
                )
            ]

        return resolve_pronouns(claims)

    except Exception:
        # Robust fallback on unexpected errors during parsing
        full_span = (0, len(text))
        claim_id = _generate_claim_id(text, 0, len(text))
        return [
            Claim(
                id=claim_id,
                text=text,
                type="factual-compound",
                char_span=full_span,
                depends_on=[]
            )
        ]


def get_verifiable_claims(claims: List[Claim]) -> List[Claim]:
    """
    Helper to filter out subjective and unverifiable claims from the verification routing table.
    Per AGENTS.md §2 & Architecture.md §3.3.
    """
    return [c for c in claims if c.type in ("factual-atomic", "factual-compound", "citation")]


class ClaimPlanner:
    """
    Backward-compatible wrapper for ClaimPlanner.
    """

    def decompose(self, text: str) -> List[Claim]:
        if not text or not text.strip():
            return []
        return decompose_claims(text)

    def _fallback_claim(self, text: str) -> Claim:
        clean_text = text.strip()
        start = text.find(clean_text) if clean_text in text else 0
        end = start + len(clean_text)
        return Claim(
            id="claim_001",
            text=clean_text,
            type="factual-compound",
            char_span=(start, end),
            depends_on=[],
        )
