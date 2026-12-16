"""Image OCR extractor using Pillow + Tesseract (tam+eng)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytesseract
from PIL import Image, ImageOps

from core.config import get_logger, load_config
from core.models import Chunk


class TesseractNotFoundError(RuntimeError):
    """Raised when Tesseract OCR binary is not installed or not on PATH."""


def check_tesseract_available() -> tuple[bool, list[str]]:
    """Return (is_installed, available_languages)."""
    if shutil.which("tesseract") is None:
        return False, []
    try:
        langs = pytesseract.get_languages(config="")
        return True, langs
    except Exception:
        return True, []


def preprocess_image_for_ocr(image: Image.Image) -> Image.Image:
    """Convert to grayscale, upscale small images, and apply light thresholding."""
    gray = ImageOps.grayscale(image)
    w, h = gray.size
    if w < 1200 or h < 1200:
        scale = 2 if max(w, h) >= 500 else 3
        gray = gray.resize((w * scale, h * scale), Image.Resampling.LANCZOS)

    gray = ImageOps.autocontrast(gray, cutoff=1)
    # Light threshold: keep dark text crisp while preserving anti-aliased edges
    thresholded = gray.point(lambda px: 255 if px > 185 else px)
    return thresholded


_EASYOCR_READER = None


def check_easyocr_available() -> bool:
    """Return True if the optional easyocr package is installed."""
    try:
        import easyocr  # noqa: F401

        return True
    except ImportError:
        return False


def _get_easyocr_reader():
    global _EASYOCR_READER
    if _EASYOCR_READER is None:
        import easyocr

        _EASYOCR_READER = easyocr.Reader(["ta", "en"], gpu=False, verbose=False)
    return _EASYOCR_READER


def easyocr_pil_image(image: Image.Image) -> str:
    """Run EasyOCR (ta+en) on a PIL Image."""
    import numpy as np

    reader = _get_easyocr_reader()
    rgb = image.convert("RGB")
    arr = np.asarray(rgb)
    lines = reader.readtext(arr, detail=0, paragraph=True)
    return "\n".join(str(line).strip() for line in lines if str(line).strip()).strip()


def ocr_pil_image(
    image: Image.Image,
    lang: str | None = None,
    engine: str | None = None,
) -> str:
    """Run OCR on a PIL Image with Tesseract (default) and optional EasyOCR fallback."""
    cfg = load_config()
    logger = get_logger("ocr")
    target_lang = lang or cfg.ocr_lang
    chosen_engine = (engine or cfg.ocr_engine or "tesseract").lower()

    if chosen_engine == "easyocr":
        if not check_easyocr_available():
            raise RuntimeError("EasyOCR is not installed. Run: pip install easyocr")
        return easyocr_pil_image(image)

    available, langs = check_tesseract_available()
    if not available:
        if chosen_engine == "auto" and check_easyocr_available():
            logger.info("Tesseract missing; falling back to EasyOCR.")
            return easyocr_pil_image(image)
        raise TesseractNotFoundError(
            "Tesseract is not installed. Install tesseract-ocr and tesseract-ocr-tam."
        )

    processed = preprocess_image_for_ocr(image)

    # Resolve language fallback if requested traineddata is missing
    chosen_lang = target_lang
    if langs:
        requested = [part.strip() for part in target_lang.split("+") if part.strip()]
        present = [part for part in requested if part in langs]
        if not present:
            chosen_lang = "eng" if "eng" in langs else langs[0]
            logger.warning(
                "Requested OCR languages %s not found; falling back to %s",
                target_lang,
                chosen_lang,
            )
        elif len(present) < len(requested):
            chosen_lang = "+".join(present)
            logger.warning(
                "Partial OCR languages available; using %s instead of %s",
                chosen_lang,
                target_lang,
            )

    try:
        text = pytesseract.image_to_string(processed, lang=chosen_lang).strip()
        if chosen_engine == "auto" and len(text) < 15 and check_easyocr_available():
            logger.info("Tesseract output too short (%d chars); trying EasyOCR fallback.", len(text))
            easy_text = easyocr_pil_image(image)
            if len(easy_text) > len(text):
                return easy_text
        return text
    except pytesseract.TesseractNotFoundError as exc:
        if chosen_engine == "auto" and check_easyocr_available():
            return easyocr_pil_image(image)
        raise TesseractNotFoundError(str(exc)) from exc


def create_thumbnail(
    image_path: str | Path, sha256: str, thumbnails_dir: Path | None = None
) -> str | None:
    """Create a PNG thumbnail for an image file and return its path."""
    cfg = load_config()
    thumb_dir = thumbnails_dir or cfg.thumbnails_dir
    thumb_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = thumb_dir / f"{sha256}.png"
    if thumb_path.exists():
        return str(thumb_path)

    try:
        with Image.open(image_path) as img:
            copy = img.convert("RGB")
            copy.thumbnail((360, 360), Image.Resampling.LANCZOS)
            copy.save(thumb_path, format="PNG")
        return str(thumb_path)
    except Exception:
        return None


def extract_image(path: str | Path) -> list[Chunk]:
    """OCR an entire image as ONE Chunk."""
    p = Path(path)
    with Image.open(p) as img:
        text = ocr_pil_image(img)

    if not text:
        return []

    return [
        Chunk(
            file_path=str(p),
            file_type="image",
            page=1,
            chunk_idx=0,
            text=text,
        )
    ]
