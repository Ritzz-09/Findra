"""Local multilingual embedding model wrapper (intfloat/multilingual-e5-small)."""

from __future__ import annotations

import os
import threading
from typing import Sequence

import numpy as np

from core.config import Config, configure_offline_env, get_logger, load_config

_MODEL_LOCK = threading.Lock()
_CACHED_MODEL: object | None = None
_CACHED_MODEL_NAME: str | None = None


class Embedder:
    """Thread-safe wrapper around SentenceTransformer for E5 embeddings."""

    def __init__(self, cfg: Config | None = None) -> None:
        self.cfg = cfg or load_config()
        self.logger = get_logger("embedder", self.cfg)
        self._model = self._get_or_load_model()

    def _get_or_load_model(self):
        global _CACHED_MODEL, _CACHED_MODEL_NAME
        with _MODEL_LOCK:
            if _CACHED_MODEL is not None and _CACHED_MODEL_NAME == self.cfg.model_name:
                return _CACHED_MODEL

            offline = configure_offline_env(self.cfg)
            os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
            os.environ.setdefault("TQDM_DISABLE", "1")
            self.logger.info(
                "Loading embedding model %s (offline=%s)",
                self.cfg.model_name,
                offline,
            )
            from sentence_transformers import SentenceTransformer

            self.cfg.model_cache_dir.mkdir(parents=True, exist_ok=True)
            model = SentenceTransformer(
                self.cfg.model_name,
                cache_folder=str(self.cfg.model_cache_dir),
                local_files_only=offline,
            )
            _CACHED_MODEL = model
            _CACHED_MODEL_NAME = self.cfg.model_name
            return model

    def embed_passages(
        self, texts: Sequence[str], batch_size: int | None = None
    ) -> np.ndarray:
        """Embed document chunks using the E5 'passage: ' prefix and L2 normalization."""
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)

        bs = batch_size or self.cfg.embed_batch_size
        prefixed = [f"passage: {t}" for t in texts]
        vectors = self._model.encode(
            prefixed,
            batch_size=bs,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return np.asarray(vectors, dtype=np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        """Embed a search query with 'query: ' prefix, or directly for long passages."""
        cleaned = query.strip()
        if len(cleaned.split()) > 30:
            text_to_encode = cleaned
        else:
            text_to_encode = f"query: {cleaned}"

        vec = self._model.encode(
            [text_to_encode],
            batch_size=1,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return np.asarray(vec[0], dtype=np.float32)
