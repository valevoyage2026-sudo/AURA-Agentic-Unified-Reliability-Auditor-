"""
Sample Corpus & Multimodal Document Ingestion for AURA Knowledge & Retrieval Layer.
Populates Qdrant vector database and structured knowledge graph with domain evidence.
Supports Docling / Surya OCR extraction for scanned PDFs and complex policy tables
with clean fallbacks when optional OCR binaries are not installed.
Attaches source_trust_tier and last_verified metadata at ingestion time.
"""

import csv
import hashlib
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from qdrant_client.models import PointStruct

from app.retrieval.knowledge_graph import GraphRetriever
from app.retrieval.vector_store import VectorRetriever

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_TABLE_BLOCK_RE = re.compile(
    r"(?:^\|[^\n]+\|\n\|[\s:\-|]+\|\n(?:\|[^\n]+\|\n?)+)",
    re.MULTILINE,
)


@dataclass
class ExtractedDocument:
    """Structured result from multimodal document / OCR extraction."""

    source_id: str
    text: str
    tables: List[str] = field(default_factory=list)
    extraction_method: str = "plain_text"
    ocr_used: bool = False
    warnings: List[str] = field(default_factory=list)


def extract_markdown_tables(text: str) -> List[str]:
    """Extract Markdown table blocks intact so policy tables are not split mid-row."""
    if not text:
        return []
    return [match.strip() for match in _TABLE_BLOCK_RE.findall(text) if match.strip()]


def _format_rows_as_markdown_table(rows: List[List[Any]]) -> str:
    """Format 2D cell rows into a Markdown table string."""
    cleaned_rows = [
        [str(cell or "").replace("\n", " ").strip() for cell in row]
        for row in rows
        if row and any(str(c or "").strip() for c in row)
    ]
    if not cleaned_rows:
        return ""
    col_count = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (col_count - len(r)) for r in cleaned_rows]
    header = "| " + " | ".join(padded[0]) + " |"
    separator = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return "\n".join([header, separator, *body])


def _extract_with_docling(file_path: Path, source_id: str) -> Optional[ExtractedDocument]:
    """Attempt extraction via Docling DocumentConverter (PDFs + complex policy tables)."""
    try:
        from docling.document_converter import DocumentConverter  # type: ignore
    except ImportError:
        return None

    try:
        converter = DocumentConverter()
        conv_result = converter.convert(str(file_path))
        doc = conv_result.document
        md_text = doc.export_to_markdown() if hasattr(doc, "export_to_markdown") else str(doc)
        tables = extract_markdown_tables(md_text)

        # Also collect explicit Docling table exports if present and not already captured
        for tbl in getattr(doc, "tables", []) or []:
            tbl_md = tbl.export_to_markdown() if hasattr(tbl, "export_to_markdown") else ""
            if tbl_md and tbl_md.strip() not in tables:
                tables.append(tbl_md.strip())

        return ExtractedDocument(
            source_id=source_id,
            text=md_text.strip(),
            tables=tables,
            extraction_method="docling",
            ocr_used=True,
        )
    except Exception as exc:
        logger.warning(f"Docling extraction failed for {file_path.name}: {exc}")
        return None


def _extract_with_surya(file_path: Path, source_id: str) -> Optional[ExtractedDocument]:
    """Attempt OCR extraction via Surya for scanned PDFs/images when installed."""
    try:
        from PIL import Image  # type: ignore
        import surya.ocr  # type: ignore  # noqa: F401
        from surya.detection import batch_text_detection  # type: ignore
        from surya.model.detection.model import (  # type: ignore
            load_model as load_det_model,
            load_processor as load_det_processor,
        )
        from surya.model.recognition.model import load_model as load_rec_model  # type: ignore
        from surya.model.recognition.processor import (  # type: ignore
            load_processor as load_rec_processor,
        )
        from surya.recognition import batch_recognition  # type: ignore
    except ImportError:
        return None

    try:
        images: List[Any] = []
        if file_path.suffix.lower() == ".pdf":
            try:
                import pypdfium2 as pdfium  # type: ignore

                pdf = pdfium.PdfDocument(str(file_path))
                for page in pdf:
                    bitmap = page.render(scale=2.0)
                    images.append(bitmap.to_pil())
            except ImportError:
                logger.warning("pypdfium2 not installed; cannot rasterize PDF for Surya OCR.")
                return None
        else:
            images.append(Image.open(file_path).convert("RGB"))

        if not images:
            return None

        det_processor, det_model = load_det_processor(), load_det_model()
        rec_model, rec_processor = load_rec_model(), load_rec_processor()
        langs = [["en"]] * len(images)

        det_preds = batch_text_detection(images, det_model, det_processor)
        rec_preds = batch_recognition(images, langs, rec_model, rec_processor, det_preds)

        page_texts: List[str] = []
        for page_pred in rec_preds:
            lines = [line.text for line in getattr(page_pred, "text_lines", []) if getattr(line, "text", "").strip()]
            if lines:
                page_texts.append("\n".join(lines))

        full_text = "\n\n".join(page_texts).strip()
        return ExtractedDocument(
            source_id=source_id,
            text=full_text,
            tables=extract_markdown_tables(full_text),
            extraction_method="surya_ocr",
            ocr_used=True,
        )
    except Exception as exc:
        logger.warning(f"Surya OCR extraction failed for {file_path.name}: {exc}")
        return None


def _extract_with_pypdf_fallback(file_path: Path, source_id: str) -> Optional[ExtractedDocument]:
    """Lightweight PDF + table fallback using pdfplumber or pypdf when OCR backends are absent."""
    try:
        import pdfplumber  # type: ignore

        text_parts: List[str] = []
        tables: List[str] = []
        with pdfplumber.open(str(file_path)) as pdf:
            for page in pdf.pages:
                page_text = (page.extract_text() or "").strip()
                if page_text:
                    text_parts.append(page_text)
                for raw_table in page.extract_tables() or []:
                    md_table = _format_rows_as_markdown_table(raw_table)
                    if md_table:
                        tables.append(md_table)

        combined = "\n\n".join(text_parts).strip()
        if tables:
            combined = (combined + "\n\n" + "\n\n".join(tables)).strip()
        return ExtractedDocument(
            source_id=source_id,
            text=combined,
            tables=tables,
            extraction_method="pdfplumber",
            ocr_used=False,
        )
    except ImportError:
        pass

    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(file_path))
        text_parts = [(page.extract_text() or "").strip() for page in reader.pages]
        combined = "\n\n".join(p for p in text_parts if p).strip()
        return ExtractedDocument(
            source_id=source_id,
            text=combined,
            tables=extract_markdown_tables(combined),
            extraction_method="pypdf",
            ocr_used=False,
        )
    except ImportError:
        return None


def extract_document_multimodal(
    file_path: Union[str, Path],
    source_id: Optional[str] = None,
    prefer_ocr: bool = False,
) -> ExtractedDocument:
    """
    Extract text and structured policy tables from PDFs, scanned images, CSVs, or Markdown/text.
    Uses Docling / Surya OCR when available and falls back cleanly if optional OCR binaries
    are not installed.
    """
    path = Path(file_path)
    resolved_id = source_id or path.stem

    if not path.exists():
        raise FileNotFoundError(f"Document file not found: {path}")

    suffix = path.suffix.lower()

    if suffix in {".pdf", ".png", ".jpg", ".jpeg", ".tiff", ".bmp"}:
        extractors = (
            [_extract_with_surya, _extract_with_docling]
            if prefer_ocr
            else [_extract_with_docling, _extract_with_surya]
        )
        if suffix == ".pdf":
            extractors.append(_extract_with_pypdf_fallback)

        for extractor in extractors:
            result = extractor(path, resolved_id)
            if result is not None and (result.text or result.tables):
                return result

        warning_msg = (
            f"Optional OCR/PDF backends (docling, surya, pdfplumber, pypdf) unavailable or "
            f"extracted no text for '{path.name}'; using clean fallback."
        )
        logger.warning(warning_msg)
        return ExtractedDocument(
            source_id=resolved_id,
            text="",
            tables=[],
            extraction_method="fallback",
            ocr_used=False,
            warnings=[warning_msg],
        )

    raw_text = path.read_text(encoding="utf-8", errors="replace")

    if suffix == ".csv":
        rows = list(csv.reader(io.StringIO(raw_text)))
        md_table = _format_rows_as_markdown_table(rows)
        return ExtractedDocument(
            source_id=resolved_id,
            text=md_table or raw_text.strip(),
            tables=[md_table] if md_table else [],
            extraction_method="csv_table",
            ocr_used=False,
        )

    return ExtractedDocument(
        source_id=resolved_id,
        text=raw_text.strip(),
        tables=extract_markdown_tables(raw_text),
        extraction_method="plain_text",
        ocr_used=False,
    )


def _deterministic_placeholder_vector(text: str, vector_size: int = 384) -> List[float]:
    """Deterministic unit-range vector used when no embedding model is supplied."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return [round(digest[i % len(digest)] / 255.0, 6) for i in range(vector_size)]


def ingest_document_file(
    file_path: Union[str, Path],
    vector_retriever: Optional[VectorRetriever] = None,
    source_id: Optional[str] = None,
    source_trust_tier: int = 1,
    prefer_ocr: bool = False,
) -> Dict[str, Any]:
    """
    Extract a document (PDF/image/CSV/Markdown) and prepare/upsert Qdrant passages
    with ingestion-time source_trust_tier and last_verified metadata.
    """
    extracted = extract_document_multimodal(
        file_path=file_path,
        source_id=source_id,
        prefer_ocr=prefer_ocr,
    )
    now_iso = datetime.now(timezone.utc).isoformat()

    passages: List[str] = []
    if extracted.text:
        passages.append(extracted.text)
    for tbl in extracted.tables:
        if tbl and tbl not in passages:
            passages.append(tbl)

    indexed_count = 0
    if passages and vector_retriever is not None and vector_retriever.ensure_collection(vector_size=384):
        points = []
        for idx, chunk in enumerate(passages):
            point_id = int(
                hashlib.sha256(f"{extracted.source_id}:{idx}".encode("utf-8")).hexdigest()[:12],
                16,
            )
            points.append(
                PointStruct(
                    id=point_id,
                    vector=_deterministic_placeholder_vector(chunk, vector_size=384),
                    payload={
                        "source_id": extracted.source_id,
                        "text": chunk,
                        "source_trust_tier": source_trust_tier,
                        "last_verified": now_iso,
                        "extraction_method": extracted.extraction_method,
                        "ocr_used": extracted.ocr_used,
                    },
                )
            )
        vector_retriever.client.upsert(
            collection_name=vector_retriever.collection_name,
            points=points,
        )
        indexed_count = len(points)

    return {
        "source_id": extracted.source_id,
        "extraction_method": extracted.extraction_method,
        "ocr_used": extracted.ocr_used,
        "table_count": len(extracted.tables),
        "tables": extracted.tables,
        "text": extracted.text,
        "passage_count": len(passages),
        "indexed_count": indexed_count,
        "source_trust_tier": source_trust_tier,
        "last_verified": now_iso,
        "warnings": extracted.warnings,
    }


SAMPLE_PASSAGES = [
    {
        "id": 1,
        "vector": [0.1] * 384,
        "source_id": "doc_sec_10k_2024",
        "text": "AURA is an Agentic Unified Reliability Auditor designed to verify LLM response accuracy.",
        "source_trust_tier": 1,
        "last_verified": datetime.now(timezone.utc).isoformat(),
    },
    {
        "id": 2,
        "vector": [0.2] * 384,
        "source_id": "doc_wiki_aura",
        "text": "The AURA architecture uses a 4-layer verification pipeline including LangGraph and Neo4j.",
        "source_trust_tier": 2,
        "last_verified": datetime.now(timezone.utc).isoformat(),
    },
    {
        "id": 3,
        "vector": [0.3] * 384,
        "source_id": "unvetted_blog_post",
        "text": "AURA was invented in 1990 by ancient computer scientists.",
        "source_trust_tier": 3,
        "last_verified": datetime.now(timezone.utc).isoformat(),
    },
]


def ingest_qdrant(vector_retriever: VectorRetriever):
    if not vector_retriever.ensure_collection(vector_size=384):
        logger.warning("Skipping Qdrant ingestion: store unavailable")
        return

    points = [
        PointStruct(
            id=item["id"],
            vector=item["vector"],
            payload={
                "source_id": item["source_id"],
                "text": item["text"],
                "source_trust_tier": item["source_trust_tier"],
                "last_verified": item["last_verified"],
            },
        )
        for item in SAMPLE_PASSAGES
    ]

    try:
        vector_retriever.client.upsert(
            collection_name=vector_retriever.collection_name,
            points=points,
        )
        logger.info(f"Successfully ingested {len(points)} points into Qdrant collection: {vector_retriever.collection_name}")
    except Exception as e:
        logger.error(f"Failed to upsert points into Qdrant: {e}")


def ingest_graph(graph_retriever: GraphRetriever):
    """Populates structured graph retriever with sample entity relations."""
    try:
        graph_retriever.add_relation(
            subject="AURA",
            relation="USES",
            obj="LangGraph",
            confidence=0.95,
            source_trust_tier=1,
            source_id="graph_spec_01"
        )
        graph_retriever.add_relation(
            subject="AURA",
            relation="EXPOSES",
            obj="FastAPI",
            confidence=0.98,
            source_trust_tier=1,
            source_id="graph_spec_02"
        )
        logger.info("Successfully ingested sample entity graph relations")
    except Exception as e:
        logger.error(f"Failed to ingest entity relations: {e}")


def main():
    logger.info("Starting Dev 2 Knowledge & Retrieval ingestion pipeline...")
    vec_retriever = VectorRetriever()
    graph_retriever = GraphRetriever()

    ingest_qdrant(vec_retriever)
    ingest_graph(graph_retriever)
    graph_retriever.close()
    logger.info("Ingestion complete.")



if __name__ == "__main__":
    main()
