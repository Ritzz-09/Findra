"""Unit tests for RRF, phrase detection, highlighting, and hybrid search."""

from pathlib import Path
import numpy as np

from core.config import Config
from core.models import Chunk
from core.search import (
    build_snippet_and_highlights,
    compute_rrf,
    detect_phrase_query,
    parse_natural_filters,
    search,
)
from core.store import IndexStore


class _FakeEmbedder:
    """Deterministic lightweight embedder for fast offline unit tests."""

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(384, dtype=np.float32)
        for tok in text.lower().split():
            idx = sum(ord(c) for c in tok) % 384
            v[idx] += 1.0
        norm = np.linalg.norm(v)
        return v / norm if norm > 0 else v

    def embed_passages(self, texts, batch_size=32):
        return np.vstack([self._vec(t) for t in texts]).astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        return self._vec(query)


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


def test_detect_phrase_query():
    is_p, phrases = detect_phrase_query('"receipt for my laptop"')
    assert is_p is True
    assert phrases == ["receipt for my laptop"]

    is_p2, phrases2 = detect_phrase_query("one two three four five six seven")
    assert is_p2 is True
    assert len(phrases2) == 1

    is_p3, _ = detect_phrase_query("laptop repair")
    assert is_p3 is False


def test_compute_rrf():
    scores = compute_rrf({"word": [10, 20], "vector": [20, 10]}, rrf_k=60)
    assert abs(scores[10] - (1 / 61 + 1 / 62)) < 1e-9
    assert abs(scores[20] - (1 / 62 + 1 / 61)) < 1e-9


def test_highlight_snippet():
    snippet, spans = build_snippet_and_highlights(
        "Authorized Service Invoice for display replacement.", ["invoice", "display"]
    )
    assert len(spans) == 2
    highlighted = [snippet[s:e].lower() for s, e in spans]
    assert highlighted == ["invoice", "display"]


def test_natural_filter_parsing():
    cleaned, flt = parse_natural_filters("invoice pdf last month")
    assert cleaned == "invoice"
    assert flt is not None
    assert flt.file_types == ["pdf"]
    assert flt.modified_after is not None


def test_hybrid_search_phrase_and_trigram(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    store = IndexStore(cfg)
    embedder = _FakeEmbedder()
    try:
        docs = [
            ("a.txt", "Authorized Service Invoice for ThinkBook 14 display replacement."),
            ("b.txt", "CS301 Operating Systems lecture on Coffman deadlock conditions."),
        ]
        for fname, text in docs:
            p = str(tmp_path / fname)
            chunks = [Chunk(file_path=p, file_type="txt", page=1, chunk_idx=0, text=text)]
            vecs = embedder.embed_passages([text])
            store.upsert_file_with_chunks(p, "txt", 1.0, fname, "ok", None, chunks, vecs)
        store.rebuild_vector_index()

        # Exact phrase match
        res = search('"Coffman deadlock conditions"', store=store, embedder=embedder, cfg=cfg)
        assert len(res) >= 1
        assert Path(res[0].file_path).name == "b.txt"
        assert res[0].match_reason in {"Exact text match", "Both"}

        # Trigram typo match ("lnvoice" -> "Invoice")
        res_typo = search("lnvoice", store=store, embedder=embedder, cfg=cfg)
        assert len(res_typo) >= 1
        assert Path(res_typo[0].file_path).name == "a.txt"
    finally:
        store.close()


def test_semantic_match_beats_single_word_overlap(tmp_path: Path):
    """A strong semantic hit should outrank a file with only a 1-of-3 word overlap."""

    class _TargetedEmbedder:
        def embed_passages(self, texts, batch_size=32):
            vecs = []
            for t in texts:
                v = np.zeros(384, dtype=np.float32)
                if "display replacement" in t.lower():
                    v[0] = 0.98
                    v[1] = 0.20
                else:
                    v[0] = 0.90
                    v[2] = 0.43
                v /= np.linalg.norm(v)
                vecs.append(v)
            return np.vstack(vecs).astype(np.float32)

        def embed_query(self, query: str) -> np.ndarray:
            v = np.zeros(384, dtype=np.float32)
            v[0] = 1.0
            return v

    cfg = _make_cfg(tmp_path)
    store = IndexStore(cfg)
    embedder = _TargetedEmbedder()
    try:
        docs = [
            ("invoice_img.txt", "Authorized Service Invoice - Display Replacement INR 8450"),
            ("inventory.csv", "asset_id | item | ThinkBook 14 Laptop | Home Desk"),
        ]
        for fname, text in docs:
            p = str(tmp_path / fname)
            chunks = [Chunk(file_path=p, file_type="txt", page=1, chunk_idx=0, text=text)]
            vecs = embedder.embed_passages([text])
            store.upsert_file_with_chunks(p, "txt", 1.0, fname, "ok", None, chunks, vecs)
        store.rebuild_vector_index()

        res = search("laptop repair receipt", store=store, embedder=embedder, cfg=cfg)
        assert len(res) == 2
        assert Path(res[0].file_path).name == "invoice_img.txt"
    finally:
        store.close()


def test_unrelated_query_returns_empty(tmp_path: Path):
    """Queries with no keyword match and low semantic similarity should return []."""

    class _OrthogonalEmbedder:
        def embed_passages(self, texts, batch_size=32):
            v = np.zeros((len(texts), 384), dtype=np.float32)
            v[:, 0] = 1.0
            return v

        def embed_query(self, query: str) -> np.ndarray:
            v = np.zeros(384, dtype=np.float32)
            v[1] = 1.0
            return v

    cfg = _make_cfg(tmp_path)
    store = IndexStore(cfg)
    embedder = _OrthogonalEmbedder()
    try:
        p = str(tmp_path / "notes.txt")
        text = "Operating systems deadlock notes."
        chunks = [Chunk(file_path=p, file_type="txt", page=1, chunk_idx=0, text=text)]
        store.upsert_file_with_chunks(
            p, "txt", 1.0, "h1", "ok", None, chunks, embedder.embed_passages([text])
        )
        store.rebuild_vector_index()

        assert search("zzzzqqqq999", store=store, embedder=embedder, cfg=cfg) == []
    finally:
        store.close()
