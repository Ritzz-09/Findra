"""Public extractor interface dispatching by file extension."""

from __future__ import annotations

from pathlib import Path

from core.models import Chunk
from core.scanner import SUPPORTED_EXTENSIONS


def extract(path: str | Path) -> list[Chunk]:
    """Extract text chunks from a supported file path.

    Public interface: extract(path) -> list[Chunk]
    """
    p = Path(path)
    file_type = SUPPORTED_EXTENSIONS.get(p.suffix.lower())
    if file_type == "pdf":
        from core.extractors.pdf import extract_pdf

        return extract_pdf(p)
    if file_type == "docx":
        from core.extractors.docx import extract_docx

        return extract_docx(p)
    if file_type == "pptx":
        from core.extractors.office import extract_pptx

        return extract_pptx(p)
    if file_type == "xlsx":
        from core.extractors.office import extract_xlsx

        return extract_xlsx(p)
    if file_type == "csv":
        from core.extractors.office import extract_csv

        return extract_csv(p)
    if file_type == "html":
        from core.extractors.web_email import extract_html

        return extract_html(p)
    if file_type == "eml":
        from core.extractors.web_email import extract_eml

        return extract_eml(p)
    if file_type in {"txt", "md"}:
        from core.extractors.text import extract_text

        return extract_text(p)
    if file_type == "image":
        from core.extractors.image_ocr import extract_image

        return extract_image(p)
    raise ValueError(f"Unsupported file type: {p.suffix}")
