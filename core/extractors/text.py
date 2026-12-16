"""Plain text and Markdown extractor."""

from __future__ import annotations

from pathlib import Path

from core.chunker import chunk_text
from core.models import Chunk


def extract_text(path: str | Path) -> list[Chunk]:
    """Extract and chunk a UTF-8 (or fallback) text/markdown file."""
    p = Path(path)
    file_type = "md" if p.suffix.lower() in {".md", ".markdown"} else "txt"
    try:
        content = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        content = p.read_text(encoding="latin-1", errors="replace")

    return chunk_text(
        text=content,
        file_path=str(p),
        file_type=file_type,
        page=1,
    )
