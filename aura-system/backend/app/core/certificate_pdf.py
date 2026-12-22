"""Builds the downloadable audit certificate PDF: branded header, colour-coded summary and results.

Core PDF fonts only (Latin-1), so text is normalised before it is written.
"""

import io
import json
from typing import Dict, List, Tuple

import qrcode
from fpdf import FPDF, XPos, YPos

from app.schemas.schemas import ComplianceAuditReport

# Brand and status colours (match the web app).
BRAND = (15, 63, 50)
GREEN = (30, 123, 94)
AMBER = (160, 100, 10)
RED = (180, 35, 24)
GREY = (91, 107, 100)
INK = (20, 44, 36)
LINE = (207, 226, 218)
PANEL = (240, 247, 244)

# verdict -> (plain label, colour, light tint)
VERDICTS: Dict[str, Tuple[str, Tuple[int, int, int], Tuple[int, int, int]]] = {
    "supported": ("Matches policy", GREEN, (232, 245, 239)),
    "contradicted": ("Conflicts with policy", RED, (252, 236, 234)),
    "insufficient_evidence": ("Not covered by policy", AMBER, (254, 244, 225)),
    "weak_attribution": ("Weak reference", AMBER, (254, 244, 225)),
    "invalid": ("Invalid reference", RED, (252, 236, 234)),
    "n/a": ("Not checked", GREY, (238, 242, 240)),
}
BUCKETS = {
    "reliable": ("RELIABLE", GREEN, (232, 245, 239)),
    "borderline": ("NEEDS A LOOK", AMBER, (254, 244, 225)),
    "unreliable": ("UNRELIABLE", RED, (252, 236, 234)),
    "unresolved": ("UNRESOLVED", GREY, (238, 242, 240)),
}

_ASCII = {
    "–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"',
    "…": "...", "•": "-", " ": " ", "→": "->", "≤": "<=", "≥": ">=",
}


def _safe(text) -> str:
    out = str(text if text is not None else "")
    for src, dst in _ASCII.items():
        out = out.replace(src, dst)
    return out.encode("latin-1", errors="replace").decode("latin-1")


class _Certificate(FPDF):
    def __init__(self, trace_id: str):
        super().__init__(format="A4")
        self.trace_id = trace_id
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(auto=True, margin=18)
        self.alias_nb_pages()

    def footer(self):
        self.set_y(-12)
        self.set_draw_color(*LINE)
        self.line(15, self.get_y(), self.w - 15, self.get_y())
        self.set_y(-10)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(*GREY)
        self.cell(0, 5, _safe(f"AURA Compliance Audit Certificate  |  {self.trace_id}"), align="L")
        self.set_x(15)
        self.cell(0, 5, f"Page {self.page_no()} of {{nb}}", align="R")


def _pill(pdf: FPDF, x: float, y: float, text: str, fill, h: float = 5.5, size: float = 7.5) -> float:
    pdf.set_font("Helvetica", "B", size)
    w = pdf.get_string_width(text) + 6
    pdf.set_fill_color(*fill)
    pdf.rect(x, y, w, h, style="F", round_corners=True, corner_radius=h / 2)
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(x, y)
    pdf.cell(w, h, text, align="C")
    return w


def _lines(pdf: FPDF, width: float, text: str, line_h: float) -> List[str]:
    return pdf.multi_cell(width, line_h, text, dry_run=True, output="LINES") or [""]


def build_certificate_pdf(report: ComplianceAuditReport) -> bytes:
    pdf = _Certificate(report.trace_id)
    pdf.add_page()
    left, right = 15.0, pdf.w - 15.0
    width = right - left

    # --- Header band -------------------------------------------------------
    pdf.set_fill_color(*BRAND)
    pdf.rect(0, 0, pdf.w, 30, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_xy(left, 7)
    pdf.cell(60, 9, "AURA")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_xy(left, 17)
    pdf.cell(0, 6, "Compliance Audit Certificate")
    pdf.set_font("Helvetica", "", 8)
    pdf.set_xy(left, 17)
    pdf.cell(width, 6, _safe(f"Trace ID: {report.trace_id}"), align="R")

    # --- Document title + metadata ----------------------------------------
    y = 38.0
    pdf.set_text_color(*INK)
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_xy(left, y)
    pdf.multi_cell(width, 7, _safe(report.document_title or "Untitled document"), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*GREY)
    pdf.set_x(left)
    pdf.cell(width, 5, _safe(f"Checked on {report.timestamp[:19].replace('T', ' ')} UTC  |  Subject area: {report.domain.title()}"),
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    y = pdf.get_y() + 5

    # --- Summary: score card, counts, QR -----------------------------------
    label, colour, tint = BUCKETS.get(report.bucket, BUCKETS["unresolved"])
    card_w, card_h = 58.0, 40.0
    pdf.set_fill_color(*tint)
    pdf.set_draw_color(*colour)
    pdf.rect(left, y, card_w, card_h, style="DF", round_corners=True, corner_radius=2.5)
    pdf.set_text_color(*colour)
    pdf.set_font("Helvetica", "B", 28)
    pdf.set_xy(left, y + 5)
    pdf.cell(card_w, 14, f"{report.overall_score * 100:.0f}%", align="C")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(*GREY)
    pdf.set_xy(left, y + 20)
    pdf.cell(card_w, 5, "Overall reliability", align="C")
    pill_w = pdf.get_string_width(label) + 14
    _pill(pdf, left + (card_w - pill_w) / 2, y + 28, label, colour, h=6.5, size=8)

    counts: Dict[str, int] = {}
    for item in report.claims_breakdown:
        counts[item.get("verdict", "n/a")] = counts.get(item.get("verdict", "n/a"), 0) + 1
    grouped = [
        ("Matches policy", GREEN, counts.get("supported", 0)),
        ("Conflicts with policy", RED, counts.get("contradicted", 0) + counts.get("invalid", 0)),
        ("Not covered / weak", AMBER, counts.get("insufficient_evidence", 0) + counts.get("weak_attribution", 0)),
        ("Not checked", GREY, counts.get("n/a", 0)),
    ]
    qr_w = 34.0
    cx = left + card_w + 8
    cw = right - qr_w - 8 - cx
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*INK)
    pdf.set_xy(cx, y)
    pdf.cell(cw, 5, f"{report.total_claims} statements checked")
    if report.degraded_claims_count:
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(*AMBER)
        pdf.set_xy(cx, y + 5)
        pdf.cell(cw, 4, f"{report.degraded_claims_count} checked in reduced-confidence mode: review by a person")
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(*INK)
    row_y = y + 8
    for name, col, n in grouped:
        pdf.set_fill_color(*col)
        pdf.rect(cx, row_y + 1, 3.2, 3.2, style="F", round_corners=True, corner_radius=0.8)
        pdf.set_text_color(*INK)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_xy(cx + 6, row_y)
        pdf.cell(cw - 18, 5.2, name)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(12, 5.2, str(n), align="R")
        row_y += 7.5

    qr_buffer = io.BytesIO()
    qrcode.make(json.dumps({"trace_id": report.trace_id, "audit_hash": report.audit_hash}, separators=(",", ":"))).save(qr_buffer, format="PNG")
    qr_buffer.seek(0)
    pdf.image(qr_buffer, x=right - qr_w, y=y, w=qr_w)
    pdf.set_font("Helvetica", "", 6.5)
    pdf.set_text_color(*GREY)
    pdf.set_xy(right - qr_w, y + qr_w + 0.5)
    pdf.cell(qr_w, 3.5, "Scan to verify", align="C")

    # --- Verification hash -------------------------------------------------
    y += card_h + 8
    pdf.set_fill_color(*PANEL)
    pdf.rect(left, y, width, 14, style="F", round_corners=True, corner_radius=2)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_text_color(*GREY)
    pdf.set_xy(left + 4, y + 2)
    pdf.cell(width - 8, 4, "AUDIT HASH (SHA-256) - proves this report has not been changed")
    pdf.set_font("Courier", "", 7.5)
    pdf.set_text_color(*INK)
    pdf.set_xy(left + 4, y + 7)
    pdf.cell(width - 8, 4, report.audit_hash)
    y += 20

    # --- Policies relied on ------------------------------------------------
    docs = report.referenced_documents or []
    if docs:
        pdf.set_xy(left, y)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*INK)
        pdf.cell(width, 6, "Policies this check relied on", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)
        for d in docs[:12]:
            version = f"  v{d['version']}" if d.get("version") else ""
            pdf.set_x(left)
            pdf.set_font("Helvetica", "B", 8.5)
            pdf.set_text_color(*BRAND)
            title = _safe(f"{d.get('title', d.get('doc_id', ''))}{version}")
            pdf.cell(width - 40, 5, title)
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_text_color(*GREY)
            pdf.cell(40, 5, f"{d.get('statements_checked', 0)} statements", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        y = pdf.get_y() + 6

    # --- Statement-by-statement results -----------------------------------
    pdf.set_xy(left, y)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(*INK)
    pdf.cell(width, 6, "Statement-by-statement results", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    pad, bar = 4.0, 1.6
    text_x = left + bar + pad
    text_w = width - bar - pad * 2
    for idx, item in enumerate(report.claims_breakdown, 1):
        label, colour, tint = VERDICTS.get(item.get("verdict", "n/a"), VERDICTS["n/a"])
        claim_text = _safe(item.get("text", ""))
        why = _safe(item.get("rationale", ""))
        sources = []
        for ev in item.get("evidence_details", []) or []:
            t = ev.get("title") or ev.get("source_id")
            if t and t not in sources:
                sources.append(t)

        pdf.set_font("Helvetica", "B", 9.5)
        claim_lines = _lines(pdf, text_w, claim_text, 4.8)
        pdf.set_font("Helvetica", "", 8.2)
        why_lines = _lines(pdf, text_w, f"Why: {why}", 4.2) if why else []
        src_lines = _lines(pdf, text_w, "Source: " + "; ".join(_safe(s) for s in sources[:3]), 4.2) if sources else []
        block_h = pad + 6.5 + len(claim_lines) * 4.8 + 1.5 + len(why_lines) * 4.2 + len(src_lines) * 4.2 + pad

        if pdf.get_y() + block_h > pdf.h - 20:
            pdf.add_page()
        by = pdf.get_y()
        pdf.set_fill_color(*tint)
        pdf.rect(left, by, width, block_h, style="F", round_corners=True, corner_radius=2)
        pdf.set_fill_color(*colour)
        pdf.rect(left, by, bar, block_h, style="F")

        pw = _pill(pdf, text_x, by + pad, label, colour)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(*GREY)
        pdf.set_xy(text_x + pw + 3, by + pad)
        pdf.cell(60, 5.5, f"Confidence {item.get('confidence', 0.0) * 100:.0f}%")
        pdf.set_xy(left, by + pad)
        pdf.cell(width - pad, 5.5, f"#{idx}", align="R")

        cy = by + pad + 7.5
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*INK)
        pdf.set_xy(text_x, cy)
        pdf.multi_cell(text_w, 4.8, claim_text, align="L", new_x=XPos.LEFT, new_y=YPos.NEXT)
        pdf.set_font("Helvetica", "", 8.2)
        if why_lines:
            pdf.set_text_color(*GREY)
            pdf.set_x(text_x)
            pdf.multi_cell(text_w, 4.2, f"Why: {why}", align="L", new_x=XPos.LEFT, new_y=YPos.NEXT)
        if src_lines:
            pdf.set_text_color(*BRAND)
            pdf.set_x(text_x)
            pdf.multi_cell(text_w, 4.2, "Source: " + "; ".join(_safe(s) for s in sources[:3]), align="L", new_x=XPos.LEFT, new_y=YPos.NEXT)
        pdf.set_y(by + block_h + 3)

    return bytes(pdf.output())
