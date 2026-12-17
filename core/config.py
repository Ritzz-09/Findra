"""Configuration, paths, offline flags, and logging setup."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

# Disable Hugging Face telemetry immediately on import
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def _env_int(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    """Application configuration with sane defaults and env var overrides."""

    data_dir: Path
    db_path: Path
    vectors_path: Path
    thumbnails_dir: Path
    log_path: Path
    model_name: str
    model_cache_dir: Path
    chunk_min_words: int
    chunk_target_words: int
    chunk_max_words: int
    chunk_overlap_words: int
    embed_batch_size: int
    pdf_ocr_char_threshold: int
    pdf_ocr_resolution: int
    ocr_lang: str
    ocr_engine: str
    rrf_k: int
    offline_mode: bool


def load_config() -> Config:
    """Load configuration from environment variables with safe defaults."""
    data_dir = Path(os.getenv("SEMANTIC_SEARCH_DATA_DIR", BASE_DIR / "data")).resolve()
    db_path = Path(os.getenv("SEMANTIC_SEARCH_DB_PATH", data_dir / "index.db")).resolve()
    vectors_path = Path(
        os.getenv("SEMANTIC_SEARCH_VECTORS_PATH", data_dir / "vectors.faiss")
    ).resolve()
    thumbnails_dir = Path(
        os.getenv("SEMANTIC_SEARCH_THUMBNAILS_DIR", data_dir / "thumbnails")
    ).resolve()
    log_path = Path(
        os.getenv("SEMANTIC_SEARCH_LOG_PATH", BASE_DIR / "logs" / "app.log")
    ).resolve()
    model_cache_dir = Path(
        os.getenv("SEMANTIC_SEARCH_MODEL_CACHE", BASE_DIR / "models")
    ).resolve()

    return Config(
        data_dir=data_dir,
        db_path=db_path,
        vectors_path=vectors_path,
        thumbnails_dir=thumbnails_dir,
        log_path=log_path,
        model_name=os.getenv(
            "SEMANTIC_SEARCH_MODEL", "intfloat/multilingual-e5-small"
        ),
        model_cache_dir=model_cache_dir,
        chunk_min_words=_env_int("SEMANTIC_SEARCH_CHUNK_MIN_WORDS", 200),
        chunk_target_words=_env_int("SEMANTIC_SEARCH_CHUNK_TARGET_WORDS", 250),
        chunk_max_words=_env_int("SEMANTIC_SEARCH_CHUNK_MAX_WORDS", 300),
        chunk_overlap_words=_env_int("SEMANTIC_SEARCH_CHUNK_OVERLAP_WORDS", 40),
        embed_batch_size=_env_int("SEMANTIC_SEARCH_EMBED_BATCH_SIZE", 64),
        pdf_ocr_char_threshold=_env_int("SEMANTIC_SEARCH_PDF_OCR_THRESHOLD", 50),
        pdf_ocr_resolution=_env_int("SEMANTIC_SEARCH_PDF_OCR_RES", 200),
        ocr_lang=os.getenv("SEMANTIC_SEARCH_OCR_LANG", "tam+eng"),
        ocr_engine=os.getenv("SEMANTIC_SEARCH_OCR_ENGINE", "tesseract"),
        rrf_k=_env_int("SEMANTIC_SEARCH_RRF_K", 60),
        offline_mode=_env_bool("HF_HUB_OFFLINE", False),
    )


def is_model_cached(cfg: Config | None = None) -> bool:
    """Return True if the embedding model appears to be cached locally."""
    cfg = cfg or load_config()
    slug = f"models--{cfg.model_name.replace('/', '--')}"
    candidates = [
        cfg.model_cache_dir / slug,
        Path.home() / ".cache" / "huggingface" / "hub" / slug,
    ]
    for candidate in candidates:
        snapshots = candidate / "snapshots"
        if snapshots.exists() and any(snapshots.iterdir()):
            return True
    return False


def configure_offline_env(cfg: Config | None = None) -> bool:
    """Enable HF_HUB_OFFLINE=1 if explicitly requested or model is already cached."""
    cfg = cfg or load_config()
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if cfg.offline_mode or is_model_cached(cfg):
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        return True
    return False


def get_logger(name: str = "semantic_search", cfg: Config | None = None) -> logging.Logger:
    """Return a logger that writes metadata/errors to a local file (never document text)."""
    cfg = cfg or load_config()
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        cfg.log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(cfg.log_path, encoding="utf-8")
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.propagate = False
    return logger
