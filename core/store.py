"""SQLite + FTS5 (word & trigram) + FAISS/NumPy vector store."""

from __future__ import annotations

import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Iterable

import numpy as np

from core.config import Config, get_logger, load_config
from core.models import Chunk, SearchFilters

try:
    import faiss  # type: ignore

    _HAS_FAISS = True
except ImportError:
    faiss = None
    _HAS_FAISS = False


class IndexStore:
    """Persistent storage for file metadata, FTS5 text indexes, and chunk vectors."""

    def __init__(self, cfg: Config | None = None) -> None:
        self.cfg = cfg or load_config()
        self.logger = get_logger("store", self.cfg)
        self._lock = threading.RLock()
        self.cfg.data_dir.mkdir(parents=True, exist_ok=True)
        self.cfg.thumbnails_dir.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.cfg.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._init_schema()
        self._faiss_index = None
        self._vector_ids: np.ndarray = np.zeros((0,), dtype=np.int64)
        self._vector_matrix: np.ndarray = np.zeros((0, 384), dtype=np.float32)
        self._load_or_rebuild_vectors()

    def close(self) -> None:
        """Close the SQLite connection."""
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS indexed_folders (
                    folder TEXT PRIMARY KEY,
                    last_indexed REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    file_type TEXT NOT NULL,
                    mtime REAL NOT NULL,
                    sha256 TEXT NOT NULL,
                    status TEXT NOT NULL,
                    thumbnail_path TEXT,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
                    file_path TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    page INTEGER NOT NULL,
                    chunk_idx INTEGER NOT NULL,
                    text TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunk_vectors (
                    chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
                    vector BLOB NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    text,
                    content='chunks',
                    content_rowid='id',
                    tokenize='unicode61'
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_trigram USING fts5(
                    text,
                    content='chunks',
                    content_rowid='id',
                    tokenize='trigram'
                );

                CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
                    INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
                    INSERT INTO chunks_trigram(rowid, text) VALUES (new.id, new.text);
                END;

                CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
                    INSERT INTO chunks_fts(chunks_fts, rowid, text)
                        VALUES('delete', old.id, old.text);
                    INSERT INTO chunks_trigram(chunks_trigram, rowid, text)
                        VALUES('delete', old.id, old.text);
                END;

                CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
                    INSERT INTO chunks_fts(chunks_fts, rowid, text)
                        VALUES('delete', old.id, old.text);
                    INSERT INTO chunks_trigram(chunks_trigram, rowid, text)
                        VALUES('delete', old.id, old.text);
                    INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
                    INSERT INTO chunks_trigram(rowid, text) VALUES (new.id, new.text);
                END;
                """
            )
            self._conn.commit()

    def _ids_path(self) -> Path:
        return self.cfg.vectors_path.with_suffix(".ids.npy")

    def _npy_path(self) -> Path:
        return self.cfg.vectors_path.with_suffix(".npy")

    def _load_or_rebuild_vectors(self) -> None:
        with self._lock:
            row_count = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunk_vectors"
            ).fetchone()["cnt"]
            if row_count == 0:
                self._faiss_index = None
                self._vector_ids = np.zeros((0,), dtype=np.int64)
                self._vector_matrix = np.zeros((0, 384), dtype=np.float32)
                return

            ids_path = self._ids_path()
            if _HAS_FAISS and self.cfg.vectors_path.exists() and ids_path.exists():
                try:
                    idx = faiss.read_index(str(self.cfg.vectors_path))
                    ids = np.load(str(ids_path))
                    if idx.ntotal == row_count and len(ids) == row_count:
                        self._faiss_index = idx
                        self._vector_ids = ids.astype(np.int64)
                        return
                except Exception as exc:
                    self.logger.warning("Rebuilding FAISS index after load error: %s", exc)

            self.rebuild_vector_index()

    def rebuild_vector_index(self) -> None:
        """Rebuild FAISS IndexFlatIP (or NumPy matrix) from SQLite chunk_vectors."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT chunk_id, vector FROM chunk_vectors ORDER BY chunk_id ASC"
            ).fetchall()

            if not rows:
                self._faiss_index = None
                self._vector_ids = np.zeros((0,), dtype=np.int64)
                self._vector_matrix = np.zeros((0, 384), dtype=np.float32)
                for p in (self.cfg.vectors_path, self._ids_path(), self._npy_path()):
                    if p.exists():
                        p.unlink()
                return

            ids = np.array([r["chunk_id"] for r in rows], dtype=np.int64)
            vecs = np.vstack(
                [np.frombuffer(r["vector"], dtype=np.float32) for r in rows]
            ).astype(np.float32)

            self._vector_ids = ids
            if _HAS_FAISS:
                dim = vecs.shape[1]
                idx = faiss.IndexFlatIP(dim)
                idx.add(vecs)
                self._faiss_index = idx
                faiss.write_index(idx, str(self.cfg.vectors_path))
                np.save(str(self._ids_path()), ids)
            else:
                self._vector_matrix = vecs
                np.save(str(self._npy_path()), vecs)
                np.save(str(self._ids_path()), ids)

    def record_folder(self, folder: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO indexed_folders(folder, last_indexed)
                VALUES (?, ?)
                ON CONFLICT(folder) DO UPDATE SET last_indexed = excluded.last_indexed
                """,
                (str(Path(folder).resolve()), time.time()),
            )
            self._conn.commit()

    def get_indexed_folders(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT folder, last_indexed FROM indexed_folders ORDER BY last_indexed DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def remove_folder(self, folder: str) -> None:
        """Remove a saved folder from indexed_folders (and its files)."""
        prefix = str(Path(folder).resolve())
        prefix_like = prefix + ("" if prefix.endswith(os.sep) else os.sep) + "%"
        with self._lock:
            self._conn.execute(
                "DELETE FROM indexed_folders WHERE folder = ?", (prefix,)
            )
            self._conn.execute(
                "DELETE FROM files WHERE path = ? OR path LIKE ?",
                (prefix, prefix_like),
            )
            self._conn.commit()
        self.rebuild_vector_index()

    def prune_orphaned_files(self) -> int:
        """Delete indexed files not under any recorded folder in indexed_folders."""
        with self._lock:
            folder_rows = self._conn.execute(
                "SELECT folder FROM indexed_folders"
            ).fetchall()
            if not folder_rows:
                return 0

            folders = [
                Path(os.path.normcase(str(Path(r["folder"]).resolve())))
                for r in folder_rows
            ]
            file_rows = self._conn.execute("SELECT id, path FROM files").fetchall()
            orphan_ids: list[tuple[int]] = []
            for row in file_rows:
                fpath = Path(os.path.normcase(str(Path(row["path"]).resolve())))
                if not any(fpath == fld or fpath.is_relative_to(fld) for fld in folders):
                    orphan_ids.append((row["id"],))

            if not orphan_ids:
                return 0

            self._conn.executemany("DELETE FROM files WHERE id = ?", orphan_ids)
            self._conn.commit()
            return len(orphan_ids)

    def get_file_chunks(self, file_path: str) -> list[dict]:
        """Return all extracted chunks for a file ordered by page and chunk_idx."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT page, chunk_idx, text
                FROM chunks
                WHERE file_path = ?
                ORDER BY page ASC, chunk_idx ASC
                """,
                (file_path,),
            ).fetchall()
            return [dict(r) for r in rows]

    def find_exact_duplicates(self) -> list[list[dict]]:
        """Return groups of indexed files that share the exact same SHA-256 hash."""
        with self._lock:
            dup_hashes = self._conn.execute(
                """
                SELECT sha256
                FROM files
                WHERE status = 'ok'
                GROUP BY sha256
                HAVING COUNT(*) > 1
                """
            ).fetchall()
            groups: list[list[dict]] = []
            for row in dup_hashes:
                files = self._conn.execute(
                    """
                    SELECT path, file_type, mtime, sha256
                    FROM files
                    WHERE sha256 = ? AND status = 'ok'
                    ORDER BY path ASC
                    """,
                    (row["sha256"],),
                ).fetchall()
                if len(files) > 1:
                    groups.append([dict(f) for f in files])
            return groups

    def find_near_duplicates(self, threshold: float = 0.95) -> list[dict]:
        """Return pairs of distinct-hash files with mean-chunk cosine similarity >= threshold."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT f.id AS file_id, f.path, f.sha256, cv.vector
                FROM files f
                JOIN chunks c ON c.file_id = f.id
                JOIN chunk_vectors cv ON cv.chunk_id = c.id
                WHERE f.status = 'ok'
                """
            ).fetchall()

        if not rows:
            return []

        by_file: dict[int, dict] = {}
        for r in rows:
            fid = r["file_id"]
            vec = np.frombuffer(r["vector"], dtype=np.float32)
            if fid not in by_file:
                by_file[fid] = {
                    "path": r["path"],
                    "sha256": r["sha256"],
                    "vecs": [vec],
                }
            else:
                by_file[fid]["vecs"].append(vec)

        file_list = []
        for entry in by_file.values():
            mean_v = np.mean(np.vstack(entry["vecs"]), axis=0)
            norm = np.linalg.norm(mean_v)
            if norm > 0:
                mean_v = mean_v / norm
            file_list.append(
                {
                    "path": entry["path"],
                    "sha256": entry["sha256"],
                    "vec": mean_v.astype(np.float32),
                }
            )

        if len(file_list) < 2:
            return []

        mat = np.vstack([f["vec"] for f in file_list])
        sim_mat = mat @ mat.T
        pairs: list[dict] = []
        n = len(file_list)
        for i in range(n):
            for j in range(i + 1, n):
                if file_list[i]["sha256"] == file_list[j]["sha256"]:
                    continue
                sim = float(sim_mat[i, j])
                if sim >= threshold:
                    pairs.append(
                        {
                            "file_a": file_list[i]["path"],
                            "file_b": file_list[j]["path"],
                            "similarity": round(sim, 4),
                        }
                    )
        pairs.sort(key=lambda x: x["similarity"], reverse=True)
        return pairs

    def get_file(self, path: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM files WHERE path = ?", (path,)
            ).fetchone()
            return dict(row) if row else None

    def get_files_under_folder(self, folder: str) -> list[dict]:
        prefix = str(Path(folder).resolve())
        if not prefix.endswith(os.sep):
            prefix_like = prefix + os.sep + "%"
        else:
            prefix_like = prefix + "%"
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM files WHERE path = ? OR path LIKE ?",
                (prefix, prefix_like),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_file(self, path: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM files WHERE path = ?", (path,))
            self._conn.commit()

    def upsert_file_with_chunks(
        self,
        path: str,
        file_type: str,
        mtime: float,
        sha256: str,
        status: str,
        thumbnail_path: str | None,
        chunks: list[Chunk],
        vectors: np.ndarray,
    ) -> None:
        """Atomically replace a file's metadata, chunks, FTS entries, and vectors."""
        with self._lock:
            now = time.time()
            self._conn.execute("DELETE FROM files WHERE path = ?", (path,))
            cur = self._conn.execute(
                """
                INSERT INTO files(path, file_type, mtime, sha256, status, thumbnail_path, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (path, file_type, mtime, sha256, status, thumbnail_path, now),
            )
            file_id = cur.lastrowid

            for i, chunk in enumerate(chunks):
                c_cur = self._conn.execute(
                    """
                    INSERT INTO chunks(file_id, file_path, file_type, page, chunk_idx, text)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        file_id,
                        chunk.file_path,
                        chunk.file_type,
                        chunk.page,
                        chunk.chunk_idx,
                        chunk.text,
                    ),
                )
                chunk_id = c_cur.lastrowid
                vec_bytes = np.asarray(vectors[i], dtype=np.float32).tobytes()
                self._conn.execute(
                    "INSERT INTO chunk_vectors(chunk_id, vector) VALUES (?, ?)",
                    (chunk_id, vec_bytes),
                )

            self._conn.commit()

    def _filter_clause(self, filters: SearchFilters | None) -> tuple[str, list]:
        if not filters:
            return "", []
        clauses: list[str] = []
        params: list = []

        if filters.file_types:
            placeholders = ",".join("?" for _ in filters.file_types)
            clauses.append(f"f.file_type IN ({placeholders})")
            params.extend(filters.file_types)

        if filters.folder:
            folder_str = str(Path(filters.folder).resolve())
            if not folder_str.endswith(os.sep):
                folder_str += os.sep
            clauses.append("f.path LIKE ?")
            params.append(folder_str + "%")

        if filters.modified_after is not None:
            clauses.append("f.mtime >= ?")
            params.append(float(filters.modified_after))

        if filters.modified_before is not None:
            clauses.append("f.mtime <= ?")
            params.append(float(filters.modified_before))

        if not clauses:
            return "", []
        return " AND " + " AND ".join(clauses), params

    def search_fts_word(
        self, fts_query: str, limit: int = 30, filters: SearchFilters | None = None
    ) -> list[dict]:
        """Run an FTS5 word/phrase query on chunks_fts."""
        if not fts_query.strip():
            return []
        where_extra, params = self._filter_clause(filters)
        sql = f"""
            SELECT c.id AS chunk_id, c.file_path, c.file_type, c.page, c.chunk_idx, c.text,
                   f.thumbnail_path, f.mtime, bm25(chunks_fts) AS bm25_score
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.rowid
            JOIN files f ON f.id = c.file_id
            WHERE chunks_fts MATCH ? {where_extra}
            ORDER BY bm25_score ASC
            LIMIT ?
        """
        with self._lock:
            try:
                rows = self._conn.execute(sql, [fts_query, *params, limit]).fetchall()
                return [dict(r) for r in rows]
            except sqlite3.OperationalError:
                return []

    def search_fts_trigram(
        self, fts_query: str, limit: int = 30, filters: SearchFilters | None = None
    ) -> list[dict]:
        """Run an FTS5 trigram query on chunks_trigram for typos and partial words."""
        if not fts_query.strip():
            return []
        where_extra, params = self._filter_clause(filters)
        sql = f"""
            SELECT c.id AS chunk_id, c.file_path, c.file_type, c.page, c.chunk_idx, c.text,
                   f.thumbnail_path, f.mtime, bm25(chunks_trigram) AS bm25_score
            FROM chunks_trigram
            JOIN chunks c ON c.id = chunks_trigram.rowid
            JOIN files f ON f.id = c.file_id
            WHERE chunks_trigram MATCH ? {where_extra}
            ORDER BY bm25_score ASC
            LIMIT ?
        """
        with self._lock:
            try:
                rows = self._conn.execute(sql, [fts_query, *params, limit]).fetchall()
                return [dict(r) for r in rows]
            except sqlite3.OperationalError:
                return []

    def search_vectors(
        self, query_vec: np.ndarray, limit: int = 30, filters: SearchFilters | None = None
    ) -> list[dict]:
        """Search top chunks by cosine similarity via FAISS IndexFlatIP (or NumPy)."""
        with self._lock:
            if len(self._vector_ids) == 0:
                return []

            q = np.asarray(query_vec, dtype=np.float32).reshape(1, -1)
            # Fetch extra candidates if filters are active
            search_k = min(
                len(self._vector_ids),
                limit * 4 if filters else limit,
            )

            if _HAS_FAISS and self._faiss_index is not None:
                scores, indices = self._faiss_index.search(q, search_k)
                cand_pairs = [
                    (int(self._vector_ids[idx]), float(sc))
                    for idx, sc in zip(indices[0], scores[0])
                    if idx >= 0
                ]
            else:
                sims = (self._vector_matrix @ q[0]).astype(np.float32)
                top_idx = np.argsort(-sims)[:search_k]
                cand_pairs = [
                    (int(self._vector_ids[idx]), float(sims[idx]))
                    for idx in top_idx
                ]

            if not cand_pairs:
                return []

            chunk_ids = [cid for cid, _ in cand_pairs]
            score_map = dict(cand_pairs)
            placeholders = ",".join("?" for _ in chunk_ids)
            where_extra, params = self._filter_clause(filters)
            sql = f"""
                SELECT c.id AS chunk_id, c.file_path, c.file_type, c.page, c.chunk_idx, c.text,
                       f.thumbnail_path, f.mtime
                FROM chunks c
                JOIN files f ON f.id = c.file_id
                WHERE c.id IN ({placeholders}) {where_extra}
            """
            rows = self._conn.execute(sql, [*chunk_ids, *params]).fetchall()
            results = []
            for r in rows:
                d = dict(r)
                d["cos_score"] = score_map.get(d["chunk_id"], 0.0)
                results.append(d)

            results.sort(key=lambda x: x["cos_score"], reverse=True)
            return results[:limit]

    def get_stats(self) -> dict:
        """Return index statistics for UI/CLI privacy & status display."""
        with self._lock:
            total_files = self._conn.execute(
                "SELECT COUNT(*) AS c FROM files WHERE status = 'ok'"
            ).fetchone()["c"]
            protected_files = self._conn.execute(
                "SELECT COUNT(*) AS c FROM files WHERE status = 'skipped: protected'"
            ).fetchone()["c"]
            total_chunks = self._conn.execute(
                "SELECT COUNT(*) AS c FROM chunks"
            ).fetchone()["c"]
            by_type_rows = self._conn.execute(
                "SELECT file_type, COUNT(*) AS c FROM files WHERE status = 'ok' GROUP BY file_type"
            ).fetchall()
            by_type = {r["file_type"]: r["c"] for r in by_type_rows}
            skipped_rows = self._conn.execute(
                "SELECT path, status FROM files WHERE status != 'ok'"
            ).fetchall()
            skipped = [(r["path"], r["status"]) for r in skipped_rows]
            folders = self.get_indexed_folders()

        db_size = self.cfg.db_path.stat().st_size if self.cfg.db_path.exists() else 0
        vec_size = (
            self.cfg.vectors_path.stat().st_size if self.cfg.vectors_path.exists() else 0
        )
        return {
            "total_files": total_files,
            "protected_files": protected_files,
            "total_chunks": total_chunks,
            "by_type": by_type,
            "skipped": skipped,
            "folders": folders,
            "index_size_bytes": db_size + vec_size,
            "db_path": str(self.cfg.db_path),
        }

    def clear_index(self) -> None:
        """Delete all indexed files, chunks, vectors, and thumbnails."""
        with self._lock:
            self._conn.executescript(
                """
                DELETE FROM chunk_vectors;
                DELETE FROM chunks;
                DELETE FROM files;
                DELETE FROM indexed_folders;
                """
            )
            self._conn.commit()
            self._faiss_index = None
            self._vector_ids = np.zeros((0,), dtype=np.int64)
            self._vector_matrix = np.zeros((0, 384), dtype=np.float32)

            for p in (self.cfg.vectors_path, self._ids_path(), self._npy_path()):
                if p.exists():
                    p.unlink()

            if self.cfg.thumbnails_dir.exists():
                shutil.rmtree(self.cfg.thumbnails_dir, ignore_errors=True)
                self.cfg.thumbnails_dir.mkdir(parents=True, exist_ok=True)
