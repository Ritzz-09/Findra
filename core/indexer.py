"""Incremental folder indexer with background-thread support."""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from core.config import Config, get_logger, load_config
from core.embedder import Embedder
from core.extractors import extract
from core.extractors.image_ocr import create_thumbnail
from core.models import IndexStats
from core.scanner import scan_folder
from core.store import IndexStore

ProgressCallback = Callable[[str, int, int], None]


def index_folder(
    path: str | Path,
    progress_cb: ProgressCallback | None = None,
    cfg: Config | None = None,
    store: IndexStore | None = None,
    embedder: Embedder | None = None,
    ignore_folders: list[str] | None = None,
    allow_root: bool = False,
    cancel_event: threading.Event | None = None,
) -> IndexStats:
    """Scan, extract, chunk, embed, and store files from a user-selected folder.

    Public interface: index_folder(path, progress_cb) -> IndexStats
    """
    cfg = cfg or load_config()
    logger = get_logger("indexer", cfg)
    start_time = time.time()

    root = Path(path).expanduser().resolve()
    stats = IndexStats(folder=str(root))

    own_store = store is None
    store = store or IndexStore(cfg)

    try:
        scanned_files, skipped = scan_folder(
            root, ignore_folders=ignore_folders, allow_root=allow_root
        )
        stats.skipped_details.extend(skipped)
        for _, reason in skipped:
            if reason == "skipped: protected":
                stats.skipped_protected += 1
            elif reason == "skipped: unsupported":
                stats.skipped_unsupported += 1

        stats.total_scanned = len(scanned_files)

        # Record folder upfront so interrupted runs remain visible/removable in Saved folders
        store.record_folder(str(root))
        pruned_orphans = store.prune_orphaned_files()

        # Remove files that no longer exist on disk under this folder
        scanned_paths = {sf.path for sf in scanned_files}
        existing_rows = store.get_files_under_folder(str(root))
        for row in existing_rows:
            if row["path"] not in scanned_paths:
                store.delete_file(row["path"])
                stats.removed_missing += 1

        stats.removed_missing += pruned_orphans
        total = len(scanned_files)
        any_changes = stats.removed_missing > 0
        lazy_embedder: Embedder | None = embedder
        to_process = []

        for idx, sf in enumerate(scanned_files, start=1):
            if cancel_event is not None and cancel_event.is_set():
                stats.cancelled = True
                break

            if sf.status == "skipped: protected":
                existing = store.get_file(sf.path)
                if not existing or existing["status"] != "skipped: protected":
                    import numpy as np

                    store.upsert_file_with_chunks(
                        path=sf.path,
                        file_type=sf.file_type,
                        mtime=sf.mtime,
                        sha256=sf.sha256,
                        status="skipped: protected",
                        thumbnail_path=None,
                        chunks=[],
                        vectors=np.zeros((0, 384), dtype=np.float32),
                    )
                continue

            existing = store.get_file(sf.path)
            if (
                existing
                and existing["status"] == "ok"
                and abs(float(existing["mtime"]) - sf.mtime) < 1e-6
                and existing["sha256"] == sf.sha256
            ):
                stats.skipped_unchanged += 1
                stats.file_counts_by_type[sf.file_type] = (
                    stats.file_counts_by_type.get(sf.file_type, 0) + 1
                )
                continue

            # New or changed file: queue for parallel extraction/OCR
            to_process.append(sf)

        if to_process and not stats.cancelled:
            def _extract_one(sf_item):
                chunks = extract(sf_item.path)
                thumb_path = (
                    create_thumbnail(sf_item.path, sf_item.sha256, cfg.thumbnails_dir)
                    if sf_item.file_type == "image"
                    else None
                )
                return chunks, thumb_path

            max_workers = min(4, max(1, (os.cpu_count() or 2) // 2))
            pending_batch: list[tuple[object, list, str | None]] = []
            pending_chunks_count = 0

            def _flush_batch(done_so_far: int) -> None:
                nonlocal any_changes, lazy_embedder, pending_batch, pending_chunks_count
                if not pending_batch:
                    return
                all_texts = [c.text for _, chs, _ in pending_batch for c in chs]
                if all_texts:
                    if lazy_embedder is None:
                        lazy_embedder = Embedder(cfg)
                    all_vectors = lazy_embedder.embed_passages(
                        all_texts, batch_size=cfg.embed_batch_size
                    )
                else:
                    import numpy as np

                    all_vectors = np.zeros((0, 384), dtype=np.float32)

                offset = 0
                for b_idx, (b_sf, b_chunks, b_thumb) in enumerate(pending_batch):
                    if cancel_event is not None and cancel_event.is_set():
                        stats.cancelled = True
                        break
                    n = len(b_chunks)
                    if n:
                        vecs = all_vectors[offset : offset + n]
                        offset += n
                    else:
                        import numpy as np

                        vecs = np.zeros((0, 384), dtype=np.float32)

                    store.upsert_file_with_chunks(
                        path=b_sf.path,
                        file_type=b_sf.file_type,
                        mtime=b_sf.mtime,
                        sha256=b_sf.sha256,
                        status="ok",
                        thumbnail_path=b_thumb,
                        chunks=b_chunks,
                        vectors=vecs,
                    )
                    any_changes = True
                    stats.indexed_files += 1
                    stats.total_chunks += n
                    stats.file_counts_by_type[b_sf.file_type] = (
                        stats.file_counts_by_type.get(b_sf.file_type, 0) + 1
                    )
                    if progress_cb:
                        try:
                            progress_cb(
                                b_sf.path,
                                done_so_far - len(pending_batch) + b_idx + 1,
                                len(to_process),
                            )
                        except Exception:
                            pass

                pending_batch = []
                pending_chunks_count = 0

            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                future_map = {pool.submit(_extract_one, sf): sf for sf in to_process}
                for done_idx, fut in enumerate(as_completed(future_map), start=1):
                    sf = future_map[fut]
                    if cancel_event is not None and cancel_event.is_set():
                        stats.cancelled = True
                        for pending in future_map:
                            pending.cancel()
                        break
                    try:
                        chunks, thumb_path = fut.result()
                        pending_batch.append((sf, chunks, thumb_path))
                        pending_chunks_count += len(chunks)
                        if (
                            pending_chunks_count >= cfg.embed_batch_size
                            or len(pending_batch) >= 64
                        ):
                            _flush_batch(done_idx)
                    except Exception as exc:
                        stats.failed_files += 1
                        stats.errors.append((sf.path, str(exc)))
                        logger.error("Failed to index %s: %s", sf.path, exc)

                if not stats.cancelled:
                    _flush_batch(len(to_process))

        if any_changes:
            store.rebuild_vector_index()

        store.record_folder(str(root))
        stats.duration_seconds = time.time() - start_time
        return stats
    finally:
        if own_store:
            store.close()


def index_folder_async(
    path: str | Path,
    progress_cb: ProgressCallback | None = None,
    done_cb: Callable[[IndexStats | None, Exception | None], None] | None = None,
    cfg: Config | None = None,
    ignore_folders: list[str] | None = None,
    allow_root: bool = False,
    cancel_event: threading.Event | None = None,
) -> threading.Thread:
    """Run index_folder in a background daemon thread."""

    def _runner() -> None:
        try:
            res = index_folder(
                path=path,
                progress_cb=progress_cb,
                cfg=cfg,
                ignore_folders=ignore_folders,
                allow_root=allow_root,
                cancel_event=cancel_event,
            )
            if done_cb:
                done_cb(res, None)
        except Exception as exc:
            if done_cb:
                done_cb(None, exc)

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    return t


def index_all_saved_folders(
    progress_cb: ProgressCallback | None = None,
    cfg: Config | None = None,
    ignore_folders: list[str] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[IndexStats]:
    """Re-index all folders currently recorded in indexed_folders."""
    cfg = cfg or load_config()
    store = IndexStore(cfg)
    try:
        folders = [f["folder"] for f in store.get_indexed_folders()]
    finally:
        store.close()

    all_stats: list[IndexStats] = []
    for folder in folders:
        if cancel_event is not None and cancel_event.is_set():
            break
        if Path(folder).exists():
            s = index_folder(
                path=folder,
                progress_cb=progress_cb,
                cfg=cfg,
                ignore_folders=ignore_folders,
                allow_root=(Path(folder) == Path(folder).parent),
                cancel_event=cancel_event,
            )
            all_stats.append(s)
    return all_stats


def index_all_saved_folders_async(
    progress_cb: ProgressCallback | None = None,
    done_cb: Callable[[list[IndexStats] | None, Exception | None], None] | None = None,
    cfg: Config | None = None,
    ignore_folders: list[str] | None = None,
    cancel_event: threading.Event | None = None,
) -> threading.Thread:
    """Re-index all saved folders in a background daemon thread."""

    def _runner() -> None:
        try:
            res = index_all_saved_folders(
                progress_cb=progress_cb,
                cfg=cfg,
                ignore_folders=ignore_folders,
                cancel_event=cancel_event,
            )
            if done_cb:
                done_cb(res, None)
        except Exception as exc:
            if done_cb:
                done_cb(None, exc)

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    return t
