"""DOCX extractor using python-docx."""

from __future__ import annotations

from pathlib import Path

import docx

from core.chunker import chunk_text
from core.models import Chunk


def extract_docx(path: str | Path) -> list[Chunk]:
    """Extract paragraphs and tables from a DOCX file and chunk them."""
    p = Path(path)
    document = docx.Document(str(p))

    parts: list[str] = []
    for para in document.paragraphs:
        text = para.text.strip()
        if text:
            parts.append(text)

    for table in document.tables:
        for row in table.rows:
            row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if row_cells:
                parts.append(" | ".join(row_cells))

    full_text = "\n\n".join(parts)
    return chunk_text(
        text=full_text,
        file_path=str(p),
        file_type="docx",
        page=1,
    )
