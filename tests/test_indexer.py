"""Unit tests for incremental indexing and clear_index."""

from pathlib import Path
import numpy as np

from core.config import Config
from core.indexer import index_folder
from core.store import IndexStore


class _FakeEmbedder:
    def __init__(self) -> None:
        self.embed_calls = 0

    def embed_passages(self, texts, batch_size=32):
        self.embed_calls += 1
        return np.ones((len(texts), 384), dtype=np.float32) / np.sqrt(384.0)

    def embed_query(self, query: str) -> np.ndarray:
        return np.ones(384, dtype=np.float32) / np.sqrt(384.0)


def _make_cfg(tmp_path: Path) -> Config:
    return Config(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "index.db",
        vectors_path=tmp_path / "data" / "vectors.faiss",
        thumbnails_dir=tmp_path / "data" / "thumbnails",
        log_path=tmp_path / "logs" / "app.log",
        model_name="fake",
        model_cache_dir=tmp_path / "models",
        chunk_min_words=200,
        chunk_target_words=250,
        chunk_max_words=300,
        chunk_overlap_words=40,
        embed_batch_size=32,
        pdf_ocr_char_threshold=50,
        pdf_ocr_resolution=200,
        ocr_lang="eng",
        ocr_engine="tesseract",
        rrf_k=60,
        offline_mode=True,
    )


def test_incremental_indexing_and_clear(tmp_path: Path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    f1 = docs_dir / "one.txt"
    f2 = docs_dir / "two.md"
    f1.write_text("First document about operating systems.", encoding="utf-8")
    f2.write_text("# Second\n\nAbout databases and SQLite.", encoding="utf-8")

    cfg = _make_cfg(tmp_path)
    store = IndexStore(cfg)
    embedder = _FakeEmbedder()
    try:
        # First index
        s1 = index_folder(docs_dir, cfg=cfg, store=store, embedder=embedder)
        assert s1.indexed_files == 2
        assert s1.skipped_unchanged == 0
        calls_after_first = embedder.embed_calls

        # Second index with no changes -> no re-embedding
        s2 = index_folder(docs_dir, cfg=cfg, store=store, embedder=embedder)
        assert s2.indexed_files == 0
        assert s2.skipped_unchanged == 2
        assert embedder.embed_calls == calls_after_first

        # Modify one file, delete another
        f1.write_text("Updated operating systems deadlock notes.", encoding="utf-8")
        f2.unlink()
        s3 = index_folder(docs_dir, cfg=cfg, store=store, embedder=embedder)
        assert s3.indexed_files == 1
        assert s3.removed_missing == 1

        # Clear index removes all data
        store.clear_index()
        stats = store.get_stats()
        assert stats["total_files"] == 0
        assert stats["total_chunks"] == 0
    finally:
        store.close()


def test_folder_recorded_early_and_orphans_pruned(tmp_path: Path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    doc_file = docs_dir / "note.txt"
    doc_file.write_text("Valid indexed document.", encoding="utf-8")

    orphan_dir = tmp_path / "other"
    orphan_dir.mkdir()
    orphan_file = orphan_dir / "stray.txt"
    orphan_file.write_text("Orphaned document from an unrecorded folder.", encoding="utf-8")

    cfg = _make_cfg(tmp_path)
    store = IndexStore(cfg)
    embedder = _FakeEmbedder()
    try:
        from core.models import Chunk

        orphan_text = orphan_file.read_text(encoding="utf-8")
        store.upsert_file_with_chunks(
            path=str(orphan_file.resolve()),
            file_type="txt",
            mtime=1.0,
            sha256="orphan_hash",
            status="ok",
            thumbnail_path=None,
            chunks=[
                Chunk(
                    file_path=str(orphan_file.resolve()),
                    file_type="txt",
                    page=1,
                    chunk_idx=0,
                    text=orphan_text,
                )
            ],
            vectors=embedder.embed_passages([orphan_text]),
        )
        store.rebuild_vector_index()

        recorded_during_loop: list[str] = []

        def _capture_folders(_fpath: str, _done: int, _total: int) -> None:
            recorded_during_loop.extend(
                f["folder"] for f in store.get_indexed_folders()
            )

        s = index_folder(
            docs_dir,
            progress_cb=_capture_folders,
            cfg=cfg,
            store=store,
            embedder=embedder,
        )
        assert str(docs_dir.resolve()) in recorded_during_loop
        assert s.indexed_files == 1
        assert s.removed_missing == 1
        assert store.get_file(str(orphan_file.resolve())) is None
        assert store.get_stats()["total_files"] == 1
    finally:
        store.close()


def test_index_folder_cancel_event(tmp_path: Path):
    import threading

    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "a.txt").write_text("First file content.", encoding="utf-8")
    (docs_dir / "b.txt").write_text("Second file content.", encoding="utf-8")

    cfg = _make_cfg(tmp_path)
    store = IndexStore(cfg)
    embedder = _FakeEmbedder()
    cancel_ev = threading.Event()
    try:
        def _cancel_after_first(_fpath: str, done: int, _total: int) -> None:
            if done >= 1:
                cancel_ev.set()

        s = index_folder(
            docs_dir,
            progress_cb=_cancel_after_first,
            cfg=cfg,
            store=store,
            embedder=embedder,
            cancel_event=cancel_ev,
        )
        assert s.cancelled is True
        assert s.indexed_files == 1
    finally:
        store.close()
