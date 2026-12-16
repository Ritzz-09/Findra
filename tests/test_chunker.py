"""Unit tests for core.chunker."""

from core.chunker import chunk_text


def test_chunker_bounds_and_overlap():
    # Build 6 paragraphs of ~90 words each (~540 words total)
    para = " ".join(f"word{i}" for i in range(90))
    text = "\n\n".join([para for _ in range(6)])

    chunks = chunk_text(
        text=text,
        file_path="doc.txt",
        file_type="txt",
        page=3,
        min_words=200,
        target_words=250,
        max_words=300,
        overlap_words=40,
    )

    assert len(chunks) >= 2
    for idx, ch in enumerate(chunks):
        assert ch.file_path == "doc.txt"
        assert ch.file_type == "txt"
        assert ch.page == 3
        assert ch.chunk_idx == idx
        assert len(ch.text.split()) <= 300


def test_chunker_oversized_single_paragraph():
    words = " ".join(f"tok{i}" for i in range(650))
    chunks = chunk_text(
        text=words,
        file_path="big.md",
        file_type="md",
        page=1,
        min_words=200,
        target_words=250,
        max_words=300,
        overlap_words=40,
    )
    assert len(chunks) >= 3
    for ch in chunks:
        assert len(ch.text.split()) <= 300


def test_chunker_empty_returns_empty():
    assert chunk_text("   \n\n  ", "empty.txt", "txt") == []
