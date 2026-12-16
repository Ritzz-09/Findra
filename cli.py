"""Interactive & subcommand CLI for Local Multilingual Semantic File Search."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

APP_VERSION = "0.1.0"
APP_TAGLINE = "Local Multilingual (English + Tamil) Semantic File Search"

# ANSI color helpers (zero external dependencies)
_CYAN = "\033[96m"
_MAGENTA = "\033[95m"
_GREEN = "\033[92m"
_YELLOW = "\033[93m"
_RED = "\033[91m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
_RESET = "\033[0m"

_BANNER = f"""{_CYAN}{_BOLD}
╔══════════════════════════════════════════════════════════════╗
║   ____  ____  _____    _    ____   ____ _   _                ║
║  / ___|/ ___|| ____|  / \\  |  _ \\ / ___| | | |               ║
║  \\___ \\\\___ \\|  _|   / _ \\ | |_) | |   | |_| |               ║
║   ___) |___) | |___ / ___ \\|  _ <| |___|  _  |               ║
║  |____/|____/|_____/_/   \\_\\_| \\_\\\\____|_| |_|  v{APP_VERSION}       ║
╚══════════════════════════════════════════════════════════════╝{_RESET}
  {_MAGENTA}{_BOLD}{APP_TAGLINE}{_RESET}
"""


def print_banner() -> None:
    """Print the ASCII art tool banner and tagline."""
    print(_BANNER)


def _print_menu() -> None:
    print(
        f"""{_CYAN}┌─────┬──────────────────────────────────────────┐
│ {_BOLD}No.{_RESET}{_CYAN} │ {_BOLD}Action{_RESET}{_CYAN}                                   │
├─────┼──────────────────────────────────────────┤
│  {_YELLOW}1{_CYAN}  │ Index a Folder                           │
│  {_YELLOW}2{_CYAN}  │ Search Files                             │
│  {_YELLOW}3{_CYAN}  │ Re-index All Saved Folders               │
│  {_YELLOW}4{_CYAN}  │ Find Duplicate / Near-Duplicate Files    │
│  {_YELLOW}5{_CYAN}  │ View Index Stats                         │
│  {_YELLOW}6{_CYAN}  │ Launch Web UI (Streamlit)                │
│  {_YELLOW}7{_CYAN}  │ Clear / Delete Index                     │
├─────┼──────────────────────────────────────────┤
│  {_RED}0{_CYAN}  │ Exit                                     │
└─────┴──────────────────────────────────────────┘{_RESET}"""
    )


def _cmd_index(args: argparse.Namespace) -> None:
    from core.indexer import index_folder

    def _progress(fpath: str, done: int, total: int) -> None:
        print(f"  {_DIM}[{done}/{total}]{_RESET} {Path(fpath).name}", flush=True)

    ignore_list: list[str] = []
    for item in args.ignore or []:
        ignore_list.extend(p.strip() for p in item.split(",") if p.strip())

    print(f"{_CYAN}[INFO]{_RESET} Indexing {_BOLD}{args.folder}{_RESET}...")
    stats = index_folder(
        args.folder,
        progress_cb=_progress,
        ignore_folders=ignore_list,
        allow_root=args.allow_root,
    )
    print(
        f"\n{_GREEN}[DONE]{_RESET} {stats.duration_seconds:.2f}s | "
        f"indexed={stats.indexed_files}, unchanged={stats.skipped_unchanged}, "
        f"protected={stats.skipped_protected}, removed={stats.removed_missing}, "
        f"failed={stats.failed_files}, chunks={stats.total_chunks}"
    )


def _cmd_search(args: argparse.Namespace) -> None:
    from core.models import SearchFilters
    from core.search import search

    filters = SearchFilters(file_types=[args.type]) if args.type else None
    print(f"{_CYAN}[INFO]{_RESET} Searching for {_BOLD}{args.query}{_RESET}...")
    results = search(args.query, k=args.k, filters=filters, mode=args.mode)
    if not results:
        print(f"{_YELLOW}[INFO]{_RESET} No matching files found.")
        return

    for i, r in enumerate(results, start=1):
        print(
            f"\n{_GREEN}{i}. {Path(r.file_path).name}{_RESET} "
            f"(p. {r.page}) [{_MAGENTA}{r.match_reason}{_RESET}] score={r.score:.4f}"
        )
        print(f"   {_DIM}Path:{_RESET} {r.file_path}")
        print(f"   {_DIM}Snippet:{_RESET} {r.snippet}")


def _cmd_stats(_args: argparse.Namespace) -> None:
    from core.config import load_config
    from core.store import IndexStore

    store = IndexStore(load_config())
    try:
        s = store.get_stats()
        print(f"{_CYAN}┌──────────────────────┬────────────────────────────────────────┐{_RESET}")
        print(f"{_CYAN}│{_RESET} DB Path              {_CYAN}│{_RESET} {s['db_path']}")
        print(f"{_CYAN}│{_RESET} Indexed Files        {_CYAN}│{_RESET} {s['total_files']} (chunks: {s['total_chunks']})")
        print(f"{_CYAN}│{_RESET} Protected Skipped    {_CYAN}│{_RESET} {s['protected_files']}")
        print(f"{_CYAN}│{_RESET} Index Size           {_CYAN}│{_RESET} {s['index_size_bytes']} bytes")
        print(f"{_CYAN}│{_RESET} By Type              {_CYAN}│{_RESET} {s['by_type']}")
        print(f"{_CYAN}│{_RESET} Saved Folders        {_CYAN}│{_RESET} {[f['folder'] for f in s['folders']]}")
        print(f"{_CYAN}└──────────────────────┴────────────────────────────────────────┘{_RESET}")
    finally:
        store.close()


def _cmd_clear(_args: argparse.Namespace) -> None:
    from core.config import load_config
    from core.store import IndexStore

    store = IndexStore(load_config())
    try:
        store.clear_index()
        print(f"{_GREEN}[DONE]{_RESET} Index cleared.")
    finally:
        store.close()


def _cmd_reindex_all(args: argparse.Namespace) -> None:
    from core.indexer import index_all_saved_folders

    ignore_list: list[str] = []
    for item in args.ignore or []:
        ignore_list.extend(p.strip() for p in item.split(",") if p.strip())

    def _progress(fpath: str, done: int, total: int) -> None:
        print(f"  {_DIM}[{done}/{total}]{_RESET} {Path(fpath).name}", flush=True)

    all_stats = index_all_saved_folders(progress_cb=_progress, ignore_folders=ignore_list)
    if not all_stats:
        print(f"{_YELLOW}[INFO]{_RESET} No saved folders found. Index a folder first.")
        return
    for s in all_stats:
        print(
            f"{_GREEN}[DONE]{_RESET} {s.folder}: indexed={s.indexed_files}, "
            f"unchanged={s.skipped_unchanged}, chunks={s.total_chunks}, time={s.duration_seconds:.2f}s"
        )


def _cmd_duplicates(args: argparse.Namespace) -> None:
    from core.config import load_config
    from core.store import IndexStore

    store = IndexStore(load_config())
    try:
        exact = store.find_exact_duplicates()
        near = store.find_near_duplicates(threshold=args.threshold)
        print(f"\n{_CYAN}Exact duplicate groups:{_RESET} {len(exact)}")
        for i, grp in enumerate(exact, start=1):
            print(f"  Group {i}: {[g['path'] for g in grp]}")
        print(f"\n{_CYAN}Near-duplicate pairs (>= {args.threshold:.0%}):{_RESET} {len(near)}")
        for pair in near:
            print(f"  {pair['similarity']:.1%}: {pair['file_a']} <-> {pair['file_b']}")
    finally:
        store.close()


def run_interactive() -> None:
    """Interactive menu loop styled like a security/utility CLI framework."""
    print_banner()
    while True:
        _print_menu()
        try:
            choice = input(f"\n{_BOLD}Choice:{_RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{_CYAN}Goodbye!{_RESET}")
            return

        if choice == "0":
            print(f"{_CYAN}Goodbye!{_RESET}")
            return

        try:
            if choice == "1":
                folder = input("Enter Folder Path [demo_files]: ").strip() or "demo_files"
                ignore_raw = input(
                    "Ignore Subfolders (comma-separated, optional) [node_modules,.venv]: "
                ).strip()
                ignore_list = [ignore_raw] if ignore_raw else ["node_modules,.venv"]
                allow_root = False
                if Path(folder).expanduser().resolve() == Path("/"):
                    ans = input("Allow root (/) scan? [y/N]: ").strip().lower()
                    allow_root = ans in {"y", "yes"}
                _cmd_index(
                    argparse.Namespace(
                        folder=folder, ignore=ignore_list, allow_root=allow_root
                    )
                )
            elif choice == "2":
                q = input("Enter Search Query: ").strip()
                if q:
                    ftype = input("Filter file type (optional, e.g. pdf/image): ").strip() or None
                    _cmd_search(
                        argparse.Namespace(query=q, k=10, type=ftype, mode="hybrid")
                    )
            elif choice == "3":
                _cmd_reindex_all(argparse.Namespace(ignore=["node_modules,.venv"]))
            elif choice == "4":
                _cmd_duplicates(argparse.Namespace(threshold=0.95))
            elif choice == "5":
                _cmd_stats(argparse.Namespace())
            elif choice == "6":
                from web import main as web_main

                print(f"{_CYAN}[INFO]{_RESET} Launching Web UI...")
                web_main()
            elif choice == "7":
                confirm = input("Delete ALL index data? [y/N]: ").strip().lower()
                if confirm in {"y", "yes"}:
                    _cmd_clear(argparse.Namespace())
            else:
                print(f"{_RED}[WARN]{_RESET} Invalid choice '{choice}'. Pick 0-7.")
        except Exception as exc:
            print(f"{_RED}[ERROR]{_RESET} {exc}")
        print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ssearch",
        description=f"ssearch v{APP_VERSION} — {APP_TAGLINE}",
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"ssearch v{APP_VERSION}"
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
    p_search.add_argument("--type", default=None, help="Filter by file type (pdf, docx, txt, md, image, etc.)")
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
    if len(sys.argv) == 1:
        run_interactive()
        return

    parser = build_parser()
    args = parser.parse_args()
    if not getattr(args, "command", None):
        run_interactive()
        return
    print_banner()
    args.func(args)


if __name__ == "__main__":
    main()
