"""Unit tests for core.scanner."""

from pathlib import Path
import pytest

from core.scanner import scan_folder


def test_scanner_skips_hidden_env_keys_and_unsupported(tmp_path: Path):
    (tmp_path / "good.txt").write_text("hello world", encoding="utf-8")
    (tmp_path / "notes.md").write_text("# heading", encoding="utf-8")
    (tmp_path / ".env").write_text("API_KEY=123", encoding="utf-8")
    (tmp_path / ".hidden_file.txt").write_text("secret", encoding="utf-8")
    (tmp_path / "private.key").write_text("KEY", encoding="utf-8")
    (tmp_path / "passwords.txt").write_text("pw", encoding="utf-8")
    (tmp_path / "archive.zip").write_bytes(b"PK\x03\x04")

    hidden_dir = tmp_path / ".git"
    hidden_dir.mkdir()
    (hidden_dir / "config.txt").write_text("git", encoding="utf-8")

    scanned, skipped = scan_folder(tmp_path)
    scanned_names = {Path(s.path).name for s in scanned}
    skipped_names = {Path(p).name for p, _ in skipped}

    assert scanned_names == {"good.txt", "notes.md"}
    assert {".env", ".hidden_file.txt", "private.key", "passwords.txt", "archive.zip"}.issubset(
        skipped_names
    )


def test_scanner_detects_encrypted_pdf(tmp_path: Path):
    enc_pdf = tmp_path / "locked.pdf"
    enc_pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Encrypt 2 0 R >>\nendobj\n%%EOF")

    scanned, skipped = scan_folder(tmp_path)
    assert len(scanned) == 1
    assert scanned[0].status == "skipped: protected"
    assert any(Path(p).name == "locked.pdf" and reason == "skipped: protected" for p, reason in skipped)


def test_scanner_ignores_specified_subfolders(tmp_path: Path):
    (tmp_path / "keep.txt").write_text("keep me", encoding="utf-8")
    sub_ignore = tmp_path / "node_modules"
    sub_ignore.mkdir()
    (sub_ignore / "pkg.txt").write_text("ignored", encoding="utf-8")

    nested = tmp_path / "work" / "archive"
    nested.mkdir(parents=True)
    (nested / "old.txt").write_text("old", encoding="utf-8")
    (tmp_path / "work" / "active.txt").write_text("active", encoding="utf-8")

    scanned, skipped = scan_folder(
        tmp_path, ignore_folders=["node_modules", "work/archive"]
    )
    scanned_names = {Path(s.path).name for s in scanned}
    assert scanned_names == {"keep.txt", "active.txt"}
    assert any(reason == "skipped: ignored folder" for _, reason in skipped)


def test_scanner_reads_searchignore(tmp_path: Path):
    (tmp_path / ".searchignore").write_text(
        "# Ignore temp and private folders\nprivate_stuff\nold/backups\n",
        encoding="utf-8",
    )
    (tmp_path / "keep.txt").write_text("ok", encoding="utf-8")
    (tmp_path / "private_stuff").mkdir()
    (tmp_path / "private_stuff" / "secret.txt").write_text("no", encoding="utf-8")
    (tmp_path / "old" / "backups").mkdir(parents=True)
    (tmp_path / "old" / "backups" / "b.txt").write_text("no", encoding="utf-8")

    scanned, skipped = scan_folder(tmp_path)
    assert [Path(s.path).name for s in scanned] == ["keep.txt"]
    assert any(r == "skipped: ignored folder" for _, r in skipped)


def test_scanner_refuses_filesystem_root():
    with pytest.raises(ValueError):
        scan_folder("/")
