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
