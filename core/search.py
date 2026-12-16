"""Hybrid search pipeline: phrase + FTS5 word + FTS5 trigram + vector + RRF."""

from __future__ import annotations

import re
import time
from collections import defaultdict
from pathlib import Path

from core.config import Config, load_config
from core.embedder import Embedder
from core.models import Result, SearchFilters
from core.store import IndexStore
from core.tanglish import expand_tanglish_query

# Matches English/ASCII words and Tamil Unicode words (U+0B80..U+0BFF)
_TOKEN_RE = re.compile(r"[\w\u0B80-\u0BFF]+", re.UNICODE)
_QUOTED_RE = re.compile(r'"([^"]+)"')
_STOPWORDS = {
    "a",
    "an",
    "and",
    "at",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "my",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}

_FILE_TYPE_ALIASES = {
    "pdf": "pdf",
    "pdfs": "pdf",
    "docx": "docx",
    "doc": "docx",
    "word": "docx",
    "txt": "txt",
    "text": "txt",
    "md": "md",
    "markdown": "md",
    "image": "image",
    "images": "image",
    "png": "image",
    "jpg": "image",
    "jpeg": "image",
    "photo": "image",
    "photos": "image",
}


def tokenize_query(text: str) -> list[str]:
    """Extract clean word tokens (English, digits, Tamil) from a query."""
    return [tok for tok in _TOKEN_RE.findall(text) if tok.strip()]


def detect_phrase_query(query: str) -> tuple[bool, list[str]]:
    """Return (is_phrase, phrase_strings) for quoted or >6-word queries."""
    quoted = [q.strip() for q in _QUOTED_RE.findall(query) if q.strip()]
    if quoted:
        return True, quoted

    tokens = tokenize_query(query)
    if len(tokens) > 6:
        return True, [" ".join(tokens)]

    return False, []


def parse_natural_filters(
    query: str, base_filters: SearchFilters | None = None
) -> tuple[str, SearchFilters | None]:
    """Parse optional natural-language filter hints like 'invoice pdf last month'."""
    if base_filters is not None:
        return query, base_filters

    working = query.strip()
    file_types: list[str] | None = None
    modified_after: float | None = None

    now = time.time()
    date_patterns = [
        (r"\btoday\b", 1),
        (r"\byesterday\b", 2),
        (r"\blast\s+week\b", 7),
        (r"\bpast\s+week\b", 7),
        (r"\blast\s+month\b", 30),
        (r"\bpast\s+month\b", 30),
        (r"\blast\s+year\b", 365),
    ]
    for pat, days in date_patterns:
        if re.search(pat, working, flags=re.IGNORECASE):
            modified_after = now - days * 86400
            working = re.sub(pat, " ", working, flags=re.IGNORECASE).strip()
            break

    # Only extract explicit type:<ext> or trailing file type token if other words remain
    type_prefix = re.search(r"\btype:([a-zA-Z]+)\b", working, flags=re.IGNORECASE)
    if type_prefix:
        alias = _FILE_TYPE_ALIASES.get(type_prefix.group(1).lower())
        if alias:
            file_types = [alias]
            working = (
                working[: type_prefix.start()] + " " + working[type_prefix.end() :]
            ).strip()
    else:
        tokens = working.split()
        if len(tokens) >= 2 and tokens[-1].lower() in _FILE_TYPE_ALIASES:
            file_types = [_FILE_TYPE_ALIASES[tokens[-1].lower()]]
            working = " ".join(tokens[:-1]).strip()

    if not working:
        working = query.strip()

    if file_types is None and modified_after is None:
        return query.strip(), None

    return working, SearchFilters(
        file_types=file_types,
        modified_after=modified_after,
    )


def _fts_quote(term: str) -> str:
    escaped = term.replace('"', '""')
    return f'"{escaped}"'


def build_fts_word_query(tokens: list[str]) -> str:
    """Build a safe FTS5 OR query from word tokens."""
    if not tokens:
        return ""
    return " OR ".join(_fts_quote(t) for t in tokens)


def _char_trigrams(token: str) -> list[str]:
    if len(token) <= 3:
        return [token] if len(token) == 3 else []
    return [token[i : i + 3] for i in range(len(token) - 2)]


def build_fts_trigram_query(tokens: list[str]) -> str:
    """Build a safe FTS5 trigram OR query across 3-char slices for typo tolerance."""
    grams: list[str] = []
    seen: set[str] = set()
    for t in tokens:
        if len(t) < 3:
            continue
        for g in _char_trigrams(t):
            gl = g.lower()
            if gl not in seen:
                seen.add(gl)
                grams.append(g)
    if not grams:
        return ""
    return " OR ".join(_fts_quote(g) for g in grams[:40])


def _trigram_match_score(text: str, tokens: list[str]) -> float:
    """Return best single-word trigram overlap ratio for typo/OCR tolerance."""
    doc_words = [w.lower() for w in tokenize_query(text) if len(w) >= 3]
    if not doc_words:
        return 0.0
    best = 0.0
    for tok in tokens:
        tl = tok.lower()
        if len(tl) < 3:
            continue
        if len(tl) == 3:
            if any(tl in w for w in doc_words):
                best = max(best, 1.0)
            continue
        grams = _char_trigrams(tl)
        needed = max(2, (len(grams) + 1) // 2)
        for w in doc_words:
            if abs(len(w) - len(tl)) > max(3, len(tl) // 2):
                continue
            hits = sum(1 for g in grams if g in w)
            if hits >= needed:
                best = max(best, hits / len(grams))
    return best


def compute_rrf(
    ranked_lists: dict[str, list[int]],
    rrf_k: int = 60,
    weights: dict[str, float] | None = None,
) -> dict[int, float]:
    """Compute Reciprocal Rank Fusion scores: sum(weight / (rrf_k + rank))."""
    weights = weights or {}
    scores: dict[int, float] = defaultdict(float)
    for list_name, item_ids in ranked_lists.items():
        w = weights.get(list_name, 1.0)
        for rank, item_id in enumerate(item_ids, start=1):
            scores[item_id] += w / (rrf_k + rank)
    return dict(scores)


def build_snippet_and_highlights(
    text: str, terms: list[str], max_len: int = 420
) -> tuple[str, list[tuple[int, int]]]:
    """Extract a concise snippet centered on matches and return highlight spans."""
    if not text:
        return "", []

    clean_terms = sorted(
        {t.strip() for t in terms if len(t.strip()) >= 2},
        key=len,
        reverse=True,
    )

    first_pos = -1
    if clean_terms:
        pattern = re.compile(
            "|".join(re.escape(t) for t in clean_terms), flags=re.IGNORECASE
        )
        m = pattern.search(text)
        if m:
            first_pos = m.start()
    else:
        pattern = None

    if len(text) <= max_len:
        snippet = text
    else:
        if first_pos == -1:
            snippet = text[:max_len].rstrip() + "..."
        else:
            half = max_len // 3
            start = max(0, first_pos - half)
            end = min(len(text), start + max_len)
            if start > 0:
                # Snap to word boundary
                space_idx = text.find(" ", start)
                if 0 <= space_idx < first_pos:
                    start = space_idx + 1
            prefix = "..." if start > 0 else ""
            suffix = "..." if end < len(text) else ""
            snippet = prefix + text[start:end].strip() + suffix

    spans: list[tuple[int, int]] = []
    if pattern is not None:
        for match in pattern.finditer(snippet):
            spans.append((match.start(), match.end()))

    return snippet, spans


def _compute_token_coverage(
    text: str,
    orig_tokens: list[str],
    tanglish_terms: list[str],
) -> float:
    """Return fraction of query tokens present in text (0.0..1.0)."""
    if not orig_tokens:
        return 1.0
    doc_tokens = {t.lower() for t in tokenize_query(text)}
    matched = sum(1 for t in orig_tokens if t.lower() in doc_tokens)
    if tanglish_terms:
        tanglish_words = {
            sub.lower() for term in tanglish_terms for sub in tokenize_query(term)
        }
        matched += sum(1 for w in tanglish_words if w in doc_tokens)
    return min(1.0, matched / len(orig_tokens))


def search(
    query: str,
    k: int = 10,
    filters: SearchFilters | None = None,
    store: IndexStore | None = None,
    embedder: Embedder | None = None,
    mode: str = "hybrid",
    cfg: Config | None = None,
) -> list[Result]:
    """Run hybrid search (FTS5 phrase/word/trigram + vector + RRF) grouped by file.

    Public interface: search(query, k=10, filters=None) -> list[Result]
    """
    if not query or not query.strip():
        return []

    cfg = cfg or load_config()
    own_store = store is None
    store = store or IndexStore(cfg)

    try:
        effective_query, effective_filters = parse_natural_filters(query, filters)
        tokens = tokenize_query(effective_query)
        tanglish_terms = expand_tanglish_query(effective_query)
        non_stop = [t for t in tokens if t.lower() not in _STOPWORDS]
        orig_content_tokens = non_stop if non_stop else tokens
        fts_tokens = orig_content_tokens + [
            t for t in tanglish_terms if t not in orig_content_tokens
        ]
        is_phrase, phrases = detect_phrase_query(effective_query)

        chunk_meta: dict[int, dict] = {}
        ranked_lists: dict[str, list[int]] = {}
        weights: dict[str, float] = {
            "phrase": 2.5,
            "trigram": 0.65,
            "vector": 1.8,
        }

        phrase_hits: set[int] = set()
        keyword_hits: set[int] = set()
        vector_hits: set[int] = set()
        word_ids: list[int] = []
        cos_scores: dict[int, float] = {}

        if mode in {"hybrid", "keyword"}:
            if is_phrase and phrases:
                phrase_ids: list[int] = []
                for p in phrases:
                    p_rows = store.search_fts_word(
                        _fts_quote(p), limit=30, filters=effective_filters
                    )
                    for row in p_rows:
                        cid = row["chunk_id"]
                        chunk_meta[cid] = row
                        if cid not in phrase_ids:
                            phrase_ids.append(cid)
                        phrase_hits.add(cid)
                        keyword_hits.add(cid)
                if phrase_ids:
                    ranked_lists["phrase"] = phrase_ids

            word_q = build_fts_word_query(fts_tokens)
            if word_q:
                w_rows = store.search_fts_word(
                    word_q, limit=30, filters=effective_filters
                )
                for row in w_rows:
                    cid = row["chunk_id"]
                    chunk_meta[cid] = row
                    word_ids.append(cid)
                    keyword_hits.add(cid)

            # Use trigram strictly as a fallback when exact word FTS missed a chunk
            word_set = set(word_ids)
            tri_q = build_fts_trigram_query(fts_tokens)
            if tri_q:
                t_rows = store.search_fts_trigram(
                    tri_q, limit=50, filters=effective_filters
                )
                tri_candidates: list[tuple[float, dict]] = []
                for row in t_rows:
                    cid = row["chunk_id"]
                    if cid in word_set:
                        continue
                    t_score = _trigram_match_score(row["text"], fts_tokens)
                    if t_score > 0.0:
                        tri_candidates.append((t_score, row))
                tri_candidates.sort(key=lambda item: item[0], reverse=True)
                tri_ids = []
                for _, row in tri_candidates[:30]:
                    cid = row["chunk_id"]
                    chunk_meta[cid] = row
                    tri_ids.append(cid)
                    keyword_hits.add(cid)
                if tri_ids:
                    ranked_lists["trigram"] = tri_ids

        if mode in {"hybrid", "semantic"}:
            embedder = embedder or Embedder(cfg)
            sem_query = (
                f"{effective_query} {' '.join(tanglish_terms)}"
                if tanglish_terms
                else effective_query
            )
            q_vec = embedder.embed_query(sem_query)
            v_rows = store.search_vectors(q_vec, limit=30, filters=effective_filters)
            vec_ids = []
            for row in v_rows:
                cid = row["chunk_id"]
                chunk_meta[cid] = row
                vec_ids.append(cid)
                vector_hits.add(cid)
                cos_scores[cid] = max(0.0, float(row.get("cos_score", 0.0)))
            if vec_ids:
                ranked_lists["vector"] = vec_ids

        if not ranked_lists and not word_ids:
            return []

        rrf_scores = compute_rrf(ranked_lists, rrf_k=cfg.rrf_k, weights=weights)
        for rank, cid in enumerate(word_ids, start=1):
            cov = _compute_token_coverage(
                chunk_meta[cid]["text"], orig_content_tokens, tanglish_terms
            )
            # Scale word RRF by coverage^2 so single-word overlap doesn't outscore semantic #1
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (cov * cov) / (cfg.rrf_k + rank)

        # Group by file_path, keeping the highest-scoring chunk per file
        if "multilingual-e5" in cfg.model_name.lower():
            min_semantic_sim = 0.81 if len(orig_content_tokens) <= 1 else 0.825
        else:
            min_semantic_sim = 0.25
        best_by_file: dict[str, tuple[float, dict]] = {}
        for cid, score in rrf_scores.items():
            # Filter out weak pure-vector noise so unrelated queries return no results
            if cid not in keyword_hits and cos_scores.get(cid, 0.0) < min_semantic_sim:
                continue
            row = chunk_meta[cid]
            # Extra boost for exact phrase matches and semantic similarity margin
            final_score = (
                score
                + (0.05 if cid in phrase_hits else 0.0)
                + 0.25 * cos_scores.get(cid, 0.0)
            )
            fpath = row["file_path"]
            if fpath not in best_by_file or final_score > best_by_file[fpath][0]:
                best_by_file[fpath] = (final_score, row)

        sorted_files = sorted(
            best_by_file.values(), key=lambda item: item[0], reverse=True
        )[:k]

        highlight_terms = list(phrases) + fts_tokens
        results: list[Result] = []
        for score, row in sorted_files:
            cid = row["chunk_id"]
            in_kw = cid in keyword_hits
            in_vec = cid in vector_hits
            if in_kw and in_vec:
                match_reason = "Both"
            elif in_kw:
                match_reason = "Exact text match"
            else:
                match_reason = "Meaning match"

            snippet, spans = build_snippet_and_highlights(row["text"], highlight_terms)
            results.append(
                Result(
                    file_path=row["file_path"],
                    file_type=row["file_type"],
                    page=int(row["page"]),
                    snippet=snippet,
                    highlight_spans=spans,
                    score=round(float(score), 6),
                    match_reason=match_reason,
                    thumbnail_path=row.get("thumbnail_path"),
                )
            )

        return results
    finally:
        if own_store:
            store.close()
