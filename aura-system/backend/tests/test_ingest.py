"""
Unit tests for Multimodal OCR & Policy Table Document Ingestion (DEV2-R1).
Covers Docling extraction, Surya OCR path, clean fallback when optional OCR
binaries are absent, and policy table extraction + Qdrant payload metadata.
"""

import builtins
import sys
import types
from unittest.mock import MagicMock, patch

from app.retrieval.ingest import (
    extract_document_multimodal,
    extract_markdown_tables,
    ingest_document_file,
)


def test_extract_markdown_tables_preserves_policy_table():
    """Markdown policy tables are extracted intact without splitting rows."""
    doc = (
        "# Tuition & Aid Schedule\n\n"
        "| Scholarship | Min GPA | Award |\n"
        "| --- | --- | --- |\n"
        "| Presidential | 3.25 | $15,000 |\n"
        "| Dean's | 3.00 | $8,000 |\n\n"
        "End of schedule."
    )
    tables = extract_markdown_tables(doc)
    assert len(tables) == 1
    assert "| Presidential | 3.25 | $15,000 |" in tables[0]
    assert "| Dean's | 3.00 | $8,000 |" in tables[0]


def test_docling_pdf_and_table_extraction(tmp_path):
    """Docling extraction returns Markdown text and preserves complex policy tables."""
    pdf_file = tmp_path / "academic_policy.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 mock binary content")

    fake_table = MagicMock()
    fake_table.export_to_markdown.return_value = (
        "| Deadline | Date |\n| --- | --- |\n| Add/Drop | Sept 12, 2025 |"
    )

    fake_doc = MagicMock()
    fake_doc.export_to_markdown.return_value = (
        "# Fall 2025 Policy\n\n"
        "| Deadline | Date |\n| --- | --- |\n| Add/Drop | Sept 12, 2025 |"
    )
    fake_doc.tables = [fake_table]

    fake_conv_result = MagicMock()
    fake_conv_result.document = fake_doc

    fake_converter = MagicMock()
    fake_converter.convert.return_value = fake_conv_result

    docling_pkg = types.ModuleType("docling")
    docling_conv_mod = types.ModuleType("docling.document_converter")
    docling_conv_mod.DocumentConverter = MagicMock(return_value=fake_converter)

    with patch.dict(
        sys.modules,
        {"docling": docling_pkg, "docling.document_converter": docling_conv_mod},
    ):
        extracted = extract_document_multimodal(pdf_file, source_id="policy_pdf_01")

    assert extracted.source_id == "policy_pdf_01"
    assert extracted.extraction_method == "docling"
    assert extracted.ocr_used is True
    assert "Fall 2025 Policy" in extracted.text
    assert len(extracted.tables) == 1
    assert "| Add/Drop | Sept 12, 2025 |" in extracted.tables[0]


def test_surya_ocr_scanned_image_extraction(tmp_path):
    """Scanned image/PDF ingestion routes through Surya OCR when prefer_ocr=True."""
    img_file = tmp_path / "scanned_calendar.png"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    fake_line = MagicMock()
    fake_line.text = "Final Withdrawal Deadline: October 31, 2025"
    fake_page_pred = MagicMock()
    fake_page_pred.text_lines = [fake_line]

    fake_pil_img = MagicMock()
    fake_pil_img.convert.return_value = fake_pil_img
    pil_mod = types.ModuleType("PIL")
    pil_image_mod = types.ModuleType("PIL.Image")
    pil_image_mod.open = MagicMock(return_value=fake_pil_img)

    surya_pkg = types.ModuleType("surya")
    surya_ocr_mod = types.ModuleType("surya.ocr")
    surya_det_mod = types.ModuleType("surya.detection")
    surya_det_mod.batch_text_detection = MagicMock(return_value=["det"])
    surya_rec_mod = types.ModuleType("surya.recognition")
    surya_rec_mod.batch_recognition = MagicMock(return_value=[fake_page_pred])
    surya_model_mod = types.ModuleType("surya.model")
    surya_det_model_mod = types.ModuleType("surya.model.detection.model")
    surya_det_model_mod.load_model = MagicMock(return_value="det_model")
    surya_det_model_mod.load_processor = MagicMock(return_value="det_proc")
    surya_rec_model_mod = types.ModuleType("surya.model.recognition.model")
    surya_rec_model_mod.load_model = MagicMock(return_value="rec_model")
    surya_rec_proc_mod = types.ModuleType("surya.model.recognition.processor")
    surya_rec_proc_mod.load_processor = MagicMock(return_value="rec_proc")

    with patch.dict(
        sys.modules,
        {
            "PIL": pil_mod,
            "PIL.Image": pil_image_mod,
            "surya": surya_pkg,
            "surya.ocr": surya_ocr_mod,
            "surya.detection": surya_det_mod,
            "surya.recognition": surya_rec_mod,
            "surya.model": surya_model_mod,
            "surya.model.detection": types.ModuleType("surya.model.detection"),
            "surya.model.detection.model": surya_det_model_mod,
            "surya.model.recognition": types.ModuleType("surya.model.recognition"),
            "surya.model.recognition.model": surya_rec_model_mod,
            "surya.model.recognition.processor": surya_rec_proc_mod,
        },
    ):
        extracted = extract_document_multimodal(img_file, prefer_ocr=True)

    assert extracted.extraction_method == "surya_ocr"
    assert extracted.ocr_used is True
    assert "October 31, 2025" in extracted.text


def test_pdf_clean_fallback_when_ocr_binaries_missing(tmp_path):
    """Missing docling/surya/pdfplumber/pypdf falls back cleanly without raising."""
    pdf_file = tmp_path / "scanned_policy.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 scanned")

    real_import = builtins.__import__
    blocked = {"docling", "surya", "pdfplumber", "pypdf"}

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name.split(".")[0] in blocked:
            raise ImportError(f"Simulated missing optional package: {name}")
        return real_import(name, globals, locals, fromlist, level)

    with patch("builtins.__import__", side_effect=guarded_import):
        extracted = extract_document_multimodal(pdf_file)

    assert extracted.extraction_method == "fallback"
    assert extracted.ocr_used is False
    assert extracted.text == ""
    assert len(extracted.warnings) == 1


def test_ingest_document_file_csv_table_and_qdrant_metadata(tmp_path):
    """CSV policy tables convert to Markdown and attach trust_tier + last_verified on upsert."""
    csv_file = tmp_path / "prereqs.csv"
    csv_file.write_text("Course,Prerequisite,MinGrade\nCS 201,CS 101,C\n", encoding="utf-8")

    mock_vec = MagicMock()
    mock_vec.collection_name = "aura_evidence"
    mock_vec.ensure_collection.return_value = True

    summary = ingest_document_file(
        csv_file,
        org_id="org_a",
        vector_retriever=mock_vec,
        source_id="catalog_prereq_csv",
        source_trust_tier=1,
    )

    assert summary["extraction_method"] == "csv_table"
    assert summary["table_count"] == 1
    assert summary["indexed_count"] == 1
    assert summary["source_trust_tier"] == 1
    assert summary["last_verified"]
    mock_vec.client.upsert.assert_called_once()
    upserted_points = mock_vec.client.upsert.call_args.kwargs["points"]
    assert upserted_points[0].payload["org_id"] == "org_a"
    assert upserted_points[0].payload["source_id"] == "catalog_prereq_csv"
    assert upserted_points[0].payload["source_trust_tier"] == 1
    assert "| CS 201 | CS 101 | C |" in upserted_points[0].payload["text"]

