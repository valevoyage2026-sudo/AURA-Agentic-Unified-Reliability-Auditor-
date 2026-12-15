from app.core.compliance_service import _doc_segments, _original_text


def test_table_row_keeps_title_and_header():
    doc = {"title": "Refund Schedule", "chunks": ["Week of term Fall dates Tuition refund\nWeek 3 Sep 7 - Sep 13 60%"]}
    segs = _doc_segments(doc)
    assert segs[-1].startswith("Refund Schedule | Week of term Fall dates Tuition refund: Week 3")


def test_original_text_strips_the_prefix():
    chunks = ["Week 3 Sep 7 - Sep 13 60%"]
    assert _original_text("Refund Schedule | Week of term: Week 3 Sep 7 - Sep 13 60%", chunks) == "Week 3 Sep 7 - Sep 13 60%"


from app.agents.skills import normalize_layout, compare_claim_to_segment


def test_wrapped_lines_are_rejoined():
    text = ("A student may miss no more than twice the number of weekly credit hours of a course in a\n"
            "term; for example six absences.\nNext paragraph.")
    assert normalize_layout(text).split("\n")[0].endswith("in a term; for example six absences.")


def test_table_rows_become_column_value_pairs():
    text = "| fee | amount |\n| --- | --- |\n| Technology fee | 150.00 |"
    assert normalize_layout(text) == "fee: Technology fee | amount: 150.00"


def test_unaddressed_weak_negation_abstains():
    verdict, _ = compare_claim_to_segment(
        "Up to 15% similarity is accepted in a thesis without further review.",
        "A similarity score up to 15% (excluding references) is accepted")
    assert verdict is None
