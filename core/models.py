"""Core dataclasses for chunks, search results, filters, and indexing stats."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Chunk:
    """A single extracted and chunked unit of text from a file."""

    file_path: str
    file_type: str
    page: int
    chunk_idx: int
    text: str


@dataclass
class Result:
    """A grouped file-level search result returned to the UI or CLI."""

    file_path: str
    file_type: str
    page: int
    snippet: str
    highlight_spans: list[tuple[int, int]]
    score: float
    match_reason: str
    thumbnail_path: str | None = None


@dataclass
class SearchFilters:
    """Optional filters applied during search."""

    file_types: list[str] | None = None
    folder: str | None = None
    modified_after: float | None = None
    modified_before: float | None = None


@dataclass
class ScannedFile:
    """Metadata for a file discovered by the scanner."""

    path: str
    file_type: str
    mtime: float
    sha256: str
    status: str  # "ok", "skipped: protected", "skipped: hidden", etc.
    reason: str | None = None


@dataclass
class IndexStats:
    """Summary statistics from an indexing run."""

    folder: str
    total_scanned: int = 0
    indexed_files: int = 0
    skipped_unchanged: int = 0
    skipped_protected: int = 0
    skipped_unsupported: int = 0
    removed_missing: int = 0
    failed_files: int = 0
    total_chunks: int = 0
    duration_seconds: float = 0.0
    cancelled: bool = False
    file_counts_by_type: dict[str, int] = field(default_factory=dict)
    skipped_details: list[tuple[str, str]] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)
