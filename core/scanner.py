"""Directory scanner with privacy filters, hashing, and encrypted PDF detection."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from core.config import get_logger
from core.models import ScannedFile

SUPPORTED_EXTENSIONS: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".pptx": "pptx",
    ".xlsx": "xlsx",
    ".csv": "csv",
    ".html": "html",
    ".htm": "html",
    ".eml": "eml",
    ".txt": "txt",
    ".md": "md",
    ".markdown": "md",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
}

SENSITIVE_EXTENSIONS = {".key", ".pem", ".p12", ".pfx", ".kdbx", ".ppk", ".jks"}
SENSITIVE_EXACT_NAMES = {
    ".env",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
}
SENSITIVE_NAME_SUBSTRINGS = ("password", "passwd", "secret", "private_key", "apikey", "api_key")

SYSTEM_VIRTUAL_DIRS = {
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/tmp",
    "/var/run",
    "/var/lock",
    "/snap",
    "/lost+found",
}


def compute_sha256(path: Path, chunk_size: int = 65536) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def is_hidden_path(path: Path, root: Path) -> bool:
    """Return True if any path segment relative to root starts with a dot."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        rel = path
    return any(part.startswith(".") for part in rel.parts)


def is_sensitive_file(path: Path) -> bool:
    """Return True if the filename or extension indicates keys, secrets, or .env."""
    name_lower = path.name.lower()
    if name_lower in SENSITIVE_EXACT_NAMES or name_lower.startswith(".env"):
        return True
    if path.suffix.lower() in SENSITIVE_EXTENSIONS:
        return True
    if name_lower.startswith("id_rsa") or name_lower.startswith("id_ed25519"):
        return True
    stem_lower = path.stem.lower()
    if any(sub in stem_lower for sub in SENSITIVE_NAME_SUBSTRINGS):
        return True
    return False


def is_encrypted_pdf(path: Path) -> bool:
    """Detect whether a PDF is password-protected / encrypted."""
    try:
        from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
        from pdfminer.pdfparser import PDFParser

        with path.open("rb") as f:
            parser = PDFParser(f)
            try:
                doc = PDFDocument(parser)
                return bool(getattr(doc, "encryption", None))
            except PDFPasswordIncorrect:
                return True
    except Exception:
        # Fallback: check raw PDF trailer/header bytes for /Encrypt
        try:
            with path.open("rb") as f:
                tail = f.read(8192)
                f.seek(0, os.SEEK_END)
                size = f.tell()
                if size > 8192:
                    f.seek(max(0, size - 8192))
                    tail += f.read(8192)
                return b"/Encrypt" in tail
        except Exception:
            return False


def _matches_ignored_dir(
    dir_path: Path, root: Path, ignore_patterns: list[str]
) -> bool:
    """Return True if dir_path matches any user-specified ignore folder name or relative path."""
    if str(dir_path) in SYSTEM_VIRTUAL_DIRS:
        return True
    if not ignore_patterns:
        return False
    try:
        rel = dir_path.relative_to(root).as_posix()
    except ValueError:
        rel = dir_path.as_posix()
    name = dir_path.name
    for pat in ignore_patterns:
        cleaned = pat.strip().strip("/\\")
        if not cleaned:
            continue
        if name == cleaned or rel == cleaned or rel.startswith(cleaned + "/"):
            return True
        try:
            if dir_path.resolve() == Path(cleaned).expanduser().resolve():
                return True
        except Exception:
            pass
    return False


def _load_searchignore(root: Path) -> list[str]:
    """Read ignore patterns from <root>/.searchignore if it exists."""
    ignore_file = root / ".searchignore"
    if not ignore_file.is_file():
        return []
    patterns: list[str] = []
    try:
        for line in ignore_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                patterns.append(stripped)
    except OSError:
        pass
    return patterns


def scan_folder(
    folder: str | Path,
    ignore_folders: list[str] | None = None,
    allow_root: bool = False,
) -> tuple[list[ScannedFile], list[tuple[str, str]]]:
    """Walk a user-selected folder and return (supported_files, skipped_files).

    Refuses to scan filesystem roots unless allow_root=True.
    Also reads <folder>/.searchignore if present.
    """
    logger = get_logger("scanner")
    root = Path(folder).expanduser().resolve()
    ignore_list = [p.strip() for p in (ignore_folders or []) if p and p.strip()]
    ignore_list.extend(_load_searchignore(root))

    if not root.exists() or not root.is_dir():
        raise ValueError(f"Folder does not exist or is not a directory: {root}")

    if root == root.parent and not allow_root:
        raise ValueError(
            "Refusing to scan filesystem root without explicit opt-in (allow_root=True)."
        )

    results: list[ScannedFile] = []
    skipped: list[tuple[str, str]] = []

    for dirpath, dirnames, filenames in os.walk(root):
        current_dir = Path(dirpath)
        # Prune hidden directories, OS virtual dirs, and user-ignored subfolders in-place
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.startswith(".") or d == "__pycache__":
                continue
            sub_path = current_dir / d
            if _matches_ignored_dir(sub_path, root, ignore_list):
                skipped.append((str(sub_path), "skipped: ignored folder"))
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = current_dir / fname
            if fname.startswith(".") or is_hidden_path(fpath, root):
                skipped.append((str(fpath), "skipped: hidden"))
                continue

            if is_sensitive_file(fpath):
                skipped.append((str(fpath), "skipped: sensitive/key file"))
                logger.info("Skipped sensitive file: %s", fpath.name)
                continue

            ext = fpath.suffix.lower()
            file_type = SUPPORTED_EXTENSIONS.get(ext)
            if not file_type:
                skipped.append((str(fpath), "skipped: unsupported"))
                continue

            try:
                stat = fpath.stat()
                mtime = float(stat.st_mtime)
                sha256 = compute_sha256(fpath)
            except OSError as exc:
                skipped.append((str(fpath), f"skipped: unreadable ({exc})"))
                logger.warning("Failed to stat/hash %s: %s", fpath, exc)
                continue

            if file_type == "pdf" and is_encrypted_pdf(fpath):
                skipped.append((str(fpath), "skipped: protected"))
                results.append(
                    ScannedFile(
                        path=str(fpath),
                        file_type=file_type,
                        mtime=mtime,
                        sha256=sha256,
                        status="skipped: protected",
                        reason="Password-protected PDF",
                    )
                )
                logger.info("Skipped protected PDF: %s", fpath)
                continue

            results.append(
                ScannedFile(
                    path=str(fpath),
                    file_type=file_type,
                    mtime=mtime,
                    sha256=sha256,
                    status="ok",
                )
            )

    return results, skipped
