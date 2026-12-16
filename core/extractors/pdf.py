"""PDF extractor using pdfplumber with per-page OCR fallback."""

from __future__ import annotations

from pathlib import Path

import pdfplumber

from core.chunker import chunk_text
from core.config import get_logger, load_config
from core.extractors.image_ocr import TesseractNotFoundError, ocr_pil_image
from core.models import Chunk


def extract_pdf(path: str | Path) -> list[Chunk]:
    """Extract text per page from PDF; OCR pages with fewer than ~50 characters."""
    cfg = load_config()
    logger = get_logger("pdf_extractor")
    p = Path(path)
    chunks: list[Chunk] = []

    with pdfplumber.open(str(p)) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            raw_text = (page.extract_text() or "").strip()

            if len(raw_text) < cfg.pdf_ocr_char_threshold:
                try:
                    page_img = page.to_image(resolution=cfg.pdf_ocr_resolution).original
                    ocr_text = ocr_pil_image(page_img)
                    if len(ocr_text) > len(raw_text):
                        raw_text = ocr_text
                except TesseractNotFoundError:
                    logger.warning(
                        "Tesseract unavailable for scanned PDF page %d of %s",
                        page_idx,
                        p.name,
                    )
                except Exception as exc:
                    logger.warning(
                        "OCR fallback failed for page %d of %s: %s",
                        page_idx,
                        p.name,
                        exc,
                    )

            if raw_text:
                page_chunks = chunk_text(
                    text=raw_text,
                    file_path=str(p),
                    file_type="pdf",
                    page=page_idx,
                    start_chunk_idx=0,
                )
                chunks.extend(page_chunks)

    return chunks
