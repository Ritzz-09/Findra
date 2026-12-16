"""Command-line interface for indexing, searching, stats, and clearing the index."""

from __future__ import annotations

import argparse
from pathlib import Path


APP_NAME = "ssearch — Semantic File Search"
APP_VERSION = "0.1.0"
APP_TAGLINE = "Local multilingual (English + Tamil) semantic & hybrid file search."


def print_banner() -> None:
    """Print CLI tool name, version, and tagline."""
    print(f"{APP_NAME} v{APP_VERSION}")
    print(f"{APP_TAGLINE}")
    print("-" * len(APP_TAGLINE))


def _cmd_index(args: argparse.Namespace) -> None:
    from core.indexer import index_folder

    def _progress(fpath: str, done: int, total: int) -> None:
        print(f"[{done}/{total}] {Path(fpath).name}", flush=True)

    ignore_list: list[str] = []
    for item in args.ignore or []:
        ignore_list.extend(p.strip() for p in item.split(",") if p.strip())

    stats = index_folder(
        args.folder,
        progress_cb=_progress,
        ignore_folders=ignore_list,
        allow_root=args.allow_root,
    )
    print(
        f"\nDone in {stats.duration_seconds:.2f}s | "
        f"indexed={stats.indexed_files}, unchanged={stats.skipped_unchanged}, "
        f"protected={stats.skipped_protected}, removed={stats.removed_missing}, "
        f"failed={stats.failed_files}, chunks={stats.total_chunks}"
    )


def _cmd_search(args: argparse.Namespace) -> None:
    from core.models import SearchFilters
    from core.search import search

    filters = SearchFilters(file_types=[args.type]) if args.type else None
    results = search(args.query, k=args.k, filters=filters, mode=args.mode)
    if not results:
        print("No matching files found.")
        return

    for i, r in enumerate(results, start=1):
        print(f"\n{i}. {Path(r.file_path).name} (p. {r.page}) [{r.match_reason}] score={r.score:.4f}")
        print(f"   Path: {r.file_path}")
        print(f"   Snippet: {r.snippet}")


def _cmd_stats(_args: argparse.Namespace) -> None:
    from core.config import load_config
    from core.store import IndexStore

    store = IndexStore(load_config())
    try:
        s = store.get_stats()
        print(f"DB Path: {s['db_path']}")
        print(f"Files: {s['total_files']} | Chunks: {s['total_chunks']} | Protected skipped: {s['protected_files']}")
        print(f"Index size: {s['index_size_bytes']} bytes")
        print(f"By type: {s['by_type']}")
        print(f"Folders: {[f['folder'] for f in s['folders']]}")
    finally:
        store.close()


def _cmd_clear(_args: argparse.Namespace) -> None:
    from core.config import load_config
    from core.store import IndexStore

    store = IndexStore(load_config())
    try:
        store.clear_index()
        print("Index cleared.")
    finally:
        store.close()


def _cmd_reindex_all(args: argparse.Namespace) -> None:
    from core.indexer import index_all_saved_folders

    ignore_list: list[str] = []
    for item in args.ignore or []:
        ignore_list.extend(p.strip() for p in item.split(",") if p.strip())

    def _progress(fpath: str, done: int, total: int) -> None:
        print(f"[{done}/{total}] {Path(fpath).name}", flush=True)

    all_stats = index_all_saved_folders(progress_cb=_progress, ignore_folders=ignore_list)
    for s in all_stats:
        print(
            f"{s.folder}: indexed={s.indexed_files}, unchanged={s.skipped_unchanged}, "
            f"chunks={s.total_chunks}, time={s.duration_seconds:.2f}s"
        )


def _cmd_duplicates(args: argparse.Namespace) -> None:
    from core.config import load_config
    from core.store import IndexStore

    store = IndexStore(load_config())
    try:
        exact = store.find_exact_duplicates()
        near = store.find_near_duplicates(threshold=args.threshold)
        print(f"Exact duplicate groups: {len(exact)}")
        for i, grp in enumerate(exact, start=1):
            print(f"  Group {i}: {[g['path'] for g in grp]}")
        print(f"\nNear-duplicate pairs (>= {args.threshold:.0%}): {len(near)}")
        for pair in near:
            print(f"  {pair['similarity']:.1%}: {pair['file_a']} <-> {pair['file_b']}")
    finally:
        store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ssearch",
        description=f"{APP_NAME} (v{APP_VERSION})\n{APP_TAGLINE}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"{APP_NAME} v{APP_VERSION}"
    )
    sub = parser.add_subparsers(dest="command")

    p_idx = sub.add_parser("index", help="Index a folder")
    p_idx.add_argument("folder", help="Path to folder to index (use / with --allow-root for whole system)")
    p_idx.add_argument(
        "--ignore",
        action="append",
        default=[],
        help="Subfolder name or relative path to ignore (repeatable or comma-separated)",
    )
    p_idx.add_argument(
        "--allow-root",
        action="store_true",
        help="Allow scanning the filesystem root (skips /proc, /sys, /dev, /run, etc.)",
    )
    p_idx.set_defaults(func=_cmd_index)

    p_search = sub.add_parser("search", help="Search indexed files")
    p_search.add_argument("query", help="Search query")
    p_search.add_argument("-k", type=int, default=10, help="Number of results")
    p_search.add_argument("--type", default=None, help="Filter by file type (pdf, docx, txt, md, image)")
    p_search.add_argument(
        "--mode",
        choices=["hybrid", "keyword", "semantic"],
        default="hybrid",
        help="Retrieval mode",
    )
    p_search.set_defaults(func=_cmd_search)

    p_stats = sub.add_parser("stats", help="Show index statistics")
    p_stats.set_defaults(func=_cmd_stats)

    p_clear = sub.add_parser("clear", help="Delete all index data")
    p_clear.set_defaults(func=_cmd_clear)

    p_reall = sub.add_parser("reindex-all", help="Re-index all saved folders")
    p_reall.add_argument("--ignore", action="append", default=[], help="Subfolders to ignore")
    p_reall.set_defaults(func=_cmd_reindex_all)

    p_dups = sub.add_parser("duplicates", help="Find exact and near-duplicate files")
    p_dups.add_argument("--threshold", type=float, default=0.95, help="Near-duplicate similarity threshold")
    p_dups.set_defaults(func=_cmd_duplicates)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    print_banner()
    if not getattr(args, "command", None):
        parser.print_help()
        return
    args.func(args)


if __name__ == "__main__":
    main()
