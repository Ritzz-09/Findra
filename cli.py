"""Interactive & subcommand CLI for Local Multilingual Semantic File Search."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import sys
from pathlib import Path

APP_VERSION = "0.1.0"
APP_TAGLINE = "Search what you remember, not file names."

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
║   _____ ___ _   _ ____  ____      _                          ║
║  |  ___|_ _| \\ | |  _ \\|  _ \\    / \\                         ║
║  | |_   | ||  \\| | | | | |_) |  / _ \\                        ║
║  |  _|  | || |\\  | |_| |  _ <  / ___ \\                       ║
║  |_|   |___|_| \\_|____/|_| \\_\\/_/   \\_\\  v{APP_VERSION}              ║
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

    folder = getattr(args, "folder", None)
    if folder:
        folder = str(Path(folder).expanduser().resolve())
    filters = (
        SearchFilters(
            file_types=[args.type] if args.type else None,
            folder=folder,
        )
        if (args.type or folder)
        else None
    )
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


def _cmd_setup(_args: argparse.Namespace) -> None:
    """Mandatory one-time setup: verify OCR and download/cache the local embedding model."""
    from core.config import is_model_cached, load_config
    from core.embedder import Embedder
    from core.extractors.image_ocr import check_tesseract_available

    cfg = load_config()
    print(f"{_CYAN}[1/2]{_RESET} Checking Tesseract OCR (eng + tam)...")
    tess_ok, langs = check_tesseract_available()
    missing_langs = [lang for lang in ("eng", "tam") if lang not in langs]
    if not tess_ok or missing_langs:
        print(
            f"{_RED}[ERROR]{_RESET} Tesseract OCR with English ('eng') and Tamil ('tam') "
            "language data is required.\n"
            "  Arch:   sudo pacman -S tesseract tesseract-data-tam tesseract-data-eng\n"
            "  Ubuntu: sudo apt install -y tesseract-ocr tesseract-ocr-tam\n"
            "  macOS:  brew install tesseract tesseract-lang"
        )
        raise SystemExit(1)
    print(f"{_GREEN}[OK]{_RESET} Tesseract found (languages: {', '.join(langs)}).")

    print(f"\n{_CYAN}[2/2]{_RESET} Downloading & caching local AI model ({cfg.model_name})...")
    Embedder(cfg)
    if is_model_cached(cfg):
        print(f"{_GREEN}[DONE]{_RESET} Model cached in {cfg.model_cache_dir}. Findra is now ready to run 100% offline!")
    else:
        print(f"{_GREEN}[DONE]{_RESET} Model loaded and cached. Findra is ready to run offline!")


def _cmd_shortcut(_args: argparse.Namespace) -> None:
    """Create a clickable desktop / application-menu shortcut for Findra Web UI."""
    from core.shortcut import install_desktop_shortcut

    paths = install_desktop_shortcut()
    if paths:
        print(f"{_GREEN}[DONE]{_RESET} Created Findra launcher(s):")
        for p in paths:
            print(f"  • {p}")
    else:
        print(f"{_YELLOW}[INFO]{_RESET} No shortcut created for this OS; use 'findra-web' to launch.")


def _ask_startup_scope() -> str:
    """Ask at startup whether to use specific-folder indexed search or whole-system search."""
    print(f"{_CYAN}Select Search Scope:{_RESET}")
    print(f"  {_YELLOW}[1]{_RESET} Indexed Search (specific folders — fast & private)")
    print(f"  {_YELLOW}[2]{_RESET} Whole System Search (all folders & files under /)")
    try:
        ans = input(f"\n{_BOLD}Scope [1/2] (default 1):{_RESET} ").strip()
    except (EOFError, KeyboardInterrupt):
        return "exit"
    return "system" if ans == "2" else "indexed"


@contextmanager
def _path_tab_completion():
    """Enable readline directory tab-completion during folder path prompts."""
    try:
        import readline
    except ImportError:
        yield
        return

    old_completer = readline.get_completer()
    old_delims = readline.get_completer_delims()

    def _complete(text: str, state: int) -> str | None:
        if text == "~":
            matches = ["~/"]
            return matches[state] if state < len(matches) else None

        if text.startswith("~"):
            expanded = str(Path(text).expanduser())
            if text.endswith("/"):
                expanded += "/"
        else:
            expanded = text

        p = Path(expanded) if expanded else Path(".")
        if expanded.endswith("/") or not expanded:
            parent = p
            prefix = ""
        else:
            parent = p.parent
            prefix = p.name

        show_hidden = prefix.startswith(".")
        try:
            matches = []
            for entry in sorted(parent.iterdir(), key=lambda x: x.name.lower()):
                if not entry.is_dir():
                    continue
                if not show_hidden and entry.name.startswith("."):
                    continue
                if not entry.name.startswith(prefix):
                    continue
                if text.startswith("~"):
                    base = Path(text) if text.endswith("/") else Path(text).parent
                    matches.append(str(base / entry.name) + "/")
                else:
                    matches.append(str(entry) + "/")
        except OSError:
            matches = []
        return matches[state] if state < len(matches) else None

    try:
        readline.set_completer_delims(" \t\n;")
        readline.set_completer(_complete)
        readline.parse_and_bind("tab: complete")
        yield
    finally:
        readline.set_completer(old_completer)
        readline.set_completer_delims(old_delims)


def _prompt_index(scope: str) -> None:
    """Prompt the user for folder path and optional ignore list, then index."""
    default_path = "/" if scope == "system" else "demo_files"
    with _path_tab_completion():
        folder = input(f"Enter Folder Path [{default_path}]: ").strip() or default_path
    ignore_raw = input(
        "Ignore Subfolders (comma-separated, leave blank for none): "
    ).strip()
    ignore_list = [ignore_raw] if ignore_raw else []
    allow_root = scope == "system"
    if not allow_root and Path(folder).expanduser().resolve() == Path("/"):
        ans = input("Allow root (/) scan? [y/N]: ").strip().lower()
        allow_root = ans in {"y", "yes"}
    _cmd_index(
        argparse.Namespace(
            folder=folder, ignore=ignore_list, allow_root=allow_root
        )
    )


def _has_indexed_files() -> bool:
    """Return True if at least one file is currently in the local index."""
    from core.config import load_config
    from core.store import IndexStore

    store = IndexStore(load_config())
    try:
        return store.get_stats()["total_files"] > 0
    finally:
        store.close()


def run_interactive() -> None:
    """Interactive menu loop styled like a security/utility CLI framework."""
    print_banner()
    scope = _ask_startup_scope()
    if scope == "exit":
        print(f"\n{_CYAN}Goodbye!{_RESET}")
        return

    indexed_in_session = False
    if scope == "system":
        print(
            f"\n{_MAGENTA}[MODE]{_RESET} Whole System Search selected "
            f"(skips OS virtual dirs like /proc, /sys, /dev)."
        )
        try:
            idx_now = input("Index whole system (/) now before searching? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{_CYAN}Goodbye!{_RESET}")
            return
        if idx_now in {"y", "yes"}:
            try:
                _cmd_index(
                    argparse.Namespace(
                        folder="/",
                        ignore=["node_modules,.venv,venv,__pycache__,build,dist,target"],
                        allow_root=True,
                    )
                )
                indexed_in_session = True
            except Exception as exc:
                print(f"{_RED}[ERROR]{_RESET} {exc}")
    else:
        print(f"\n{_GREEN}[MODE]{_RESET} Indexed Folder Search selected.")

    print()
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
                _prompt_index(scope)
                indexed_in_session = True
            elif choice == "2":
                if not indexed_in_session:
                    if not _has_indexed_files():
                        ans = input("No indexed files yet. Index a folder now? [Y/n]: ").strip().lower()
                        if ans not in {"n", "no"}:
                            _prompt_index(scope)
                            indexed_in_session = True
                    else:
                        ans = input("Index a folder before searching? [y/N]: ").strip().lower()
                        if ans in {"y", "yes"}:
                            _prompt_index(scope)
                            indexed_in_session = True
                q = input("Enter Search Query: ").strip()
                if q:
                    ftype = input("Filter file type (optional, e.g. pdf/image): ").strip() or None
                    with _path_tab_completion():
                        folder_filter = (
                            input("Filter folder (optional, leave blank for all): ").strip()
                            or None
                        )
                    _cmd_search(
                        argparse.Namespace(
                            query=q, k=10, type=ftype, folder=folder_filter, mode="hybrid"
                        )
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
                    indexed_in_session = False
            else:
                print(f"{_RED}[WARN]{_RESET} Invalid choice '{choice}'. Pick 0-7.")
        except Exception as exc:
            print(f"{_RED}[ERROR]{_RESET} {exc}")
        print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="findra",
        description=f"Findra v{APP_VERSION} — {APP_TAGLINE}",
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"Findra v{APP_VERSION}"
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
    p_search.add_argument("--folder", default=None, help="Filter results to a specific indexed folder")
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

    p_setup = sub.add_parser("setup", help="Mandatory one-time setup: download local AI model & check OCR")
    p_setup.set_defaults(func=_cmd_setup)

    p_short = sub.add_parser("shortcut", help="Create a clickable Desktop / App-Menu icon for Findra")
    p_short.set_defaults(func=_cmd_shortcut)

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
