"""Extractors for PPTX, XLSX, and CSV files."""

from __future__ import annotations

import csv
from pathlib import Path

from core.chunker import chunk_text
from core.models import Chunk


def extract_pptx(path: str | Path) -> list[Chunk]:
    """Extract text from each slide of a PowerPoint (.pptx) file."""
    from pptx import Presentation

    p = Path(path)
    prs = Presentation(str(p))
    chunks: list[Chunk] = []

    for slide_idx, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    parts.append(txt)
            if getattr(shape, "has_table", False) and shape.table:
                for row in shape.table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
        slide_text = "\n\n".join(parts).strip()
        if slide_text:
            chunks.extend(
                chunk_text(
                    text=slide_text,
                    file_path=str(p),
                    file_type="pptx",
                    page=slide_idx,
                )
            )
    return chunks


def extract_xlsx(path: str | Path) -> list[Chunk]:
    """Extract cell values sheet-by-sheet from an Excel (.xlsx) workbook."""
    import openpyxl

    p = Path(path)
    wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
    chunks: list[Chunk] = []
    try:
        for sheet_idx, sheet_name in enumerate(wb.sheetnames, start=1):
            ws = wb[sheet_name]
            rows_text: list[str] = [f"Sheet: {sheet_name}"]
            for row in ws.iter_rows(values_only=True):
                vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if vals:
                    rows_text.append(" | ".join(vals))
            if len(rows_text) > 1:
                chunks.extend(
                    chunk_text(
                        text="\n".join(rows_text),
                        file_path=str(p),
                        file_type="xlsx",
                        page=sheet_idx,
                    )
                )
    finally:
        wb.close()
    return chunks


def extract_csv(path: str | Path) -> list[Chunk]:
    """Extract rows from a CSV file using Python's built-in csv module."""
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw = p.read_text(encoding="latin-1", errors="replace")

    lines: list[str] = []
    reader = csv.reader(raw.splitlines())
    for row in reader:
        vals = [cell.strip() for cell in row if cell.strip()]
        if vals:
            lines.append(" | ".join(vals))

    return chunk_text(
        text="\n".join(lines),
        file_path=str(p),
        file_type="csv",
        page=1,
    )
