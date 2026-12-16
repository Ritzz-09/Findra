"""Paragraph-aware text chunker with word-count bounds and overlap."""

from __future__ import annotations

import re

from core.config import load_config
from core.models import Chunk

_PARA_SPLIT_RE = re.compile(r"\n\s*\n+")


def _split_long_paragraph(words: list[str], max_words: int, overlap_words: int) -> list[str]:
    """Split an oversized paragraph into overlapping word windows."""
    if len(words) <= max_words:
        return [" ".join(words)]

    step = max(1, max_words - overlap_words)
    parts: list[str] = []
    start = 0
    while start < len(words):
        end = min(len(words), start + max_words)
        parts.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        start += step
    return parts


def chunk_text(
    text: str,
    file_path: str,
    file_type: str,
    page: int = 1,
    start_chunk_idx: int = 0,
    min_words: int | None = None,
    target_words: int | None = None,
    max_words: int | None = None,
    overlap_words: int | None = None,
) -> list[Chunk]:
    """Split text into 200-300 word chunks with ~40 word overlap on paragraph boundaries."""
    cfg = load_config()
    min_w = min_words if min_words is not None else cfg.chunk_min_words
    target_w = target_words if target_words is not None else cfg.chunk_target_words
    max_w = max_words if max_words is not None else cfg.chunk_max_words
    overlap_w = overlap_words if overlap_words is not None else cfg.chunk_overlap_words

    cleaned = text.strip()
    if not cleaned:
        return []

    raw_paragraphs = [p.strip() for p in _PARA_SPLIT_RE.split(cleaned) if p.strip()]
    if len(raw_paragraphs) == 1 and len(raw_paragraphs[0].split()) > max_w:
        # Fallback to single-newline splitting if document has no blank lines
        line_paras = [p.strip() for p in cleaned.splitlines() if p.strip()]
        if len(line_paras) > 1:
            raw_paragraphs = line_paras

    # Expand any single paragraph that exceeds max_words
    paragraphs: list[list[str]] = []
    for para in raw_paragraphs:
        words = para.split()
        if len(words) > max_w:
            for sub in _split_long_paragraph(words, max_w, overlap_w):
                paragraphs.append(sub.split())
        elif words:
            paragraphs.append(words)

    chunks: list[Chunk] = []
    current_words: list[str] = []
    chunk_idx = start_chunk_idx

    for para_words in paragraphs:
        if not current_words:
            current_words = list(para_words)
            continue

        combined_len = len(current_words) + len(para_words)
        if combined_len <= max_w and (
            len(current_words) < min_w or combined_len <= target_w
        ):
            current_words.extend(para_words)
        else:
            chunks.append(
                Chunk(
                    file_path=file_path,
                    file_type=file_type,
                    page=page,
                    chunk_idx=chunk_idx,
                    text=" ".join(current_words),
                )
            )
            chunk_idx += 1
            overlap = current_words[-overlap_w:] if overlap_w > 0 else []
            if len(overlap) + len(para_words) <= max_w:
                current_words = overlap + para_words
            else:
                current_words = list(para_words)

    if current_words:
        chunks.append(
            Chunk(
                file_path=file_path,
                file_type=file_type,
                page=page,
                chunk_idx=chunk_idx,
                text=" ".join(current_words),
            )
        )

    return chunks
