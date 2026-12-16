"""Extractors for HTML and EML (email) files using Python standard library."""

from __future__ import annotations

import email
from email import policy
from html.parser import HTMLParser
from pathlib import Path

from core.chunker import chunk_text
from core.models import Chunk


class _VisibleTextParser(HTMLParser):
    """Strip scripts/styles and collect visible text from HTML."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag.lower() in {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            stripped = data.strip()
            if stripped:
                self._parts.append(stripped + " ")

    def get_text(self) -> str:
        return "".join(self._parts).strip()


def _html_to_text(raw_html: str) -> str:
    parser = _VisibleTextParser()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text()


def extract_html(path: str | Path) -> list[Chunk]:
    """Extract visible text from an HTML file."""
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw = p.read_text(encoding="latin-1", errors="replace")

    text = _html_to_text(raw)
    return chunk_text(
        text=text,
        file_path=str(p),
        file_type="html",
        page=1,
    )


def extract_eml(path: str | Path) -> list[Chunk]:
    """Extract headers (Subject, From, To, Date) and body from an .eml email file."""
    p = Path(path)
    with p.open("rb") as f:
        msg = email.message_from_binary_file(f, policy=policy.default)

    headers = []
    for key in ("Subject", "From", "To", "Date"):
        val = msg.get(key)
        if val:
            headers.append(f"{key}: {val}")

    body_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "")
            if "attachment" in disp.lower():
                continue
            if ctype == "text/plain":
                try:
                    body_parts.append(part.get_content().strip())
                except Exception:
                    pass
            elif ctype == "text/html" and not body_parts:
                try:
                    body_parts.append(_html_to_text(part.get_content()))
                except Exception:
                    pass
    else:
        try:
            content = msg.get_content()
            if msg.get_content_type() == "text/html":
                content = _html_to_text(content)
            body_parts.append(str(content).strip())
        except Exception:
            pass

    full_text = "\n\n".join(headers + [b for b in body_parts if b])
    return chunk_text(
        text=full_text,
        file_path=str(p),
        file_type="eml",
        page=1,
    )
