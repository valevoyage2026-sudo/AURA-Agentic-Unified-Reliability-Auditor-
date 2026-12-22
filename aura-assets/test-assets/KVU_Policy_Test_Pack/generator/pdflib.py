"""Shared PDF builder for Kestrel Valley University test documents."""
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, ListFlowable, ListItem, KeepTogether)

UNI = "Kestrel Valley University"
NAVY = colors.HexColor("#1F3A5F")

_ss = getSampleStyleSheet()
S = {
    "title": ParagraphStyle("t", parent=_ss["Title"], fontName="Helvetica-Bold",
                            fontSize=17, leading=21, textColor=NAVY, spaceAfter=4, alignment=0),
    "meta": ParagraphStyle("m", parent=_ss["Normal"], fontName="Helvetica", fontSize=8.5,
                           leading=11, textColor=colors.HexColor("#444444")),
    "h": ParagraphStyle("h", parent=_ss["Heading2"], fontName="Helvetica-Bold", fontSize=11.5,
                        leading=14, textColor=NAVY, spaceBefore=10, spaceAfter=4, keepWithNext=1),
    "p": ParagraphStyle("p", parent=_ss["Normal"], fontName="Times-Roman", fontSize=11,
                        leading=14.5, spaceAfter=6),
    "cell": ParagraphStyle("c", parent=_ss["Normal"], fontName="Helvetica", fontSize=9, leading=11),
    "cellb": ParagraphStyle("cb", parent=_ss["Normal"], fontName="Helvetica-Bold", fontSize=9,
                            leading=11, textColor=colors.white),
    "note": ParagraphStyle("n", parent=_ss["Normal"], fontName="Helvetica-Oblique", fontSize=9,
                           leading=12, textColor=colors.HexColor("#333333"), spaceBefore=4,
                           spaceAfter=6, leftIndent=8, borderPadding=4),
}


def _header_footer(meta):
    def draw(c, doc):
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, letter[1] - 0.55 * inch, letter[0], 0.55 * inch, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(0.75 * inch, letter[1] - 0.35 * inch, UNI.upper())
        c.setFont("Helvetica", 8.5)
        c.drawRightString(letter[0] - 0.75 * inch, letter[1] - 0.35 * inch, meta.get("office", ""))
        c.setFillColor(colors.HexColor("#555555"))
        c.setFont("Helvetica", 8)
        c.drawString(0.75 * inch, 0.5 * inch,
                     f"{meta['number']}  |  {meta['title']}  |  Version {meta['version']}")
        c.drawRightString(letter[0] - 0.75 * inch, 0.5 * inch, f"Page {doc.page}")
        c.restoreState()
    return draw


def build_pdf(path, meta, blocks):
    """meta: number,title,version,issued,effective,office,owner,supersedes(optional)
    blocks: list of (kind, payload). kinds: h, p, bullets, table, note"""
    doc = SimpleDocTemplate(path, pagesize=letter, leftMargin=0.85 * inch,
                            rightMargin=0.85 * inch, topMargin=0.85 * inch,
                            bottomMargin=0.8 * inch, title=meta["title"],
                            author=f"{UNI} - {meta.get('owner', '')}",
                            subject=f"{meta['number']} v{meta['version']}")
    story = [Paragraph(meta["title"], S["title"])]
    lines = [f"<b>Policy number:</b> {meta['number']} &nbsp;&nbsp; <b>Version:</b> {meta['version']}",
             f"<b>Issued:</b> {meta['issued']} &nbsp;&nbsp; <b>Effective:</b> {meta['effective']}",
             f"<b>Responsible office:</b> {meta.get('owner', meta.get('office', ''))}"]
    if meta.get("supersedes"):
        lines.append(f"<b>Supersedes:</b> {meta['supersedes']}")
    for ln in lines:
        story.append(Paragraph(ln, S["meta"]))
    story.append(Spacer(1, 8))
    for kind, payload in blocks:
        if kind == "h":
            story.append(Paragraph(payload, S["h"]))
        elif kind == "p":
            story.append(Paragraph(payload, S["p"]))
        elif kind == "note":
            story.append(Paragraph(payload, S["note"]))
        elif kind == "bullets":
            items = [ListItem(Paragraph(b, S["p"]), leftIndent=14) for b in payload]
            story.append(ListFlowable(items, bulletType="bullet", start="•", leftIndent=14))
        elif kind == "table":
            header, *rows = payload
            data = [[Paragraph(str(x), S["cellb"]) for x in header]]
            data += [[Paragraph(str(x), S["cell"]) for x in r] for r in rows]
            t = Table(data, repeatRows=1, hAlign="LEFT")
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#999999")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF2F7")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            story.append(KeepTogether([t, Spacer(1, 8)]))
    doc.build(story, onFirstPage=_header_footer(meta), onLaterPages=_header_footer(meta))
