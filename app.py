"""Streamlit UI for local multilingual semantic & hybrid file search."""

from __future__ import annotations

import html
import os
import platform
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

from core.config import configure_offline_env, is_model_cached, load_config
from core.embedder import Embedder
from core.extractors.image_ocr import (
    check_easyocr_available,
    check_tesseract_available,
)
from core.indexer import index_all_saved_folders_async, index_folder_async
from core.models import SearchFilters
from core.search import search
from core.store import IndexStore
from core.watcher import FolderWatcher, check_watchdog_available

_LOGO_PATH = Path(__file__).resolve().parent / "logo.png"

st.set_page_config(
    page_title="Findra — Search what you remember, not file names.",
    page_icon=str(_LOGO_PATH) if _LOGO_PATH.exists() else "🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource(show_spinner="Loading local multilingual embedding model...")
def get_embedder() -> Embedder:
    """Load the embedding model once per Streamlit session."""
    return Embedder(load_config())


@st.cache_resource
def start_auto_shutdown_monitor() -> bool:
    """Stop Streamlit automatically a few seconds after the last browser tab closes."""

    def _watch() -> None:
        from streamlit.runtime import Runtime

        saw_client = False
        idle_seconds = 0
        while True:
            time.sleep(1.0)
            if not Runtime.exists():
                return
            rt = Runtime.instance()
            try:
                active = rt._session_mgr.num_active_sessions()
            except Exception:
                return
            if active > 0:
                saw_client = True
                idle_seconds = 0
            elif saw_client:
                idle_seconds += 1
                if idle_seconds >= 8:
                    rt.stop()
                    return

    t = threading.Thread(target=_watch, name="findra-auto-shutdown", daemon=True)
    t.start()
    return True


def open_path_in_os(target: str, reveal_folder: bool = False) -> None:
    """Open a file or its parent folder using the OS default handler."""
    p = Path(target)
    dest = str(p.parent if reveal_folder else p)
    system = platform.system()
    if system == "Windows":
        os.startfile(dest)  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", dest])
    else:
        subprocess.Popen(["xdg-open", dest])


def render_highlighted_snippet(snippet: str, spans: list[tuple[int, int]]) -> str:
    """Render snippet with <mark> tags for highlight_spans, escaping HTML safely."""
    if not spans:
        return html.escape(snippet)

    sorted_spans = sorted(spans, key=lambda s: s[0])
    merged: list[tuple[int, int]] = []
    for start, end in sorted_spans:
        if start < 0 or end <= start or start >= len(snippet):
            continue
        end = min(end, len(snippet))
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    parts: list[str] = []
    cursor = 0
    for start, end in merged:
        if cursor < start:
            parts.append(html.escape(snippet[cursor:start]))
        parts.append(
            f"<mark style='background-color:#fde68a;padding:0 2px;border-radius:3px;'>"
            f"{html.escape(snippet[start:end])}</mark>"
        )
        cursor = end
    if cursor < len(snippet):
        parts.append(html.escape(snippet[cursor:]))
    return "".join(parts)


def format_bytes(num_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{num_bytes} B"
        num_bytes /= 1024  # type: ignore[assignment]
    return f"{num_bytes:.1f} TB"


def main() -> None:
    from streamlit.runtime import Runtime

    if Runtime.exists():
        start_auto_shutdown_monitor()

    cfg = load_config()
    offline_active = configure_offline_env(cfg) or is_model_cached(cfg)
    store = IndexStore(cfg)

    try:
        if "indexing_state" not in st.session_state:
            st.session_state.indexing_state = {
                "running": False,
                "current_file": "",
                "done": 0,
                "total": 0,
                "stats": None,
                "error": None,
                "cancel_event": None,
                "stopping": False,
            }

        tess_ok, tess_langs = check_tesseract_available()
        stats = store.get_stats()

        # --- Sidebar ---
        with st.sidebar:
            st.header("Folders")
            default_folder = str(Path.cwd() / "demo_files")
            if "folder_input_val" not in st.session_state:
                st.session_state.folder_input_val = default_folder

            q1, q2 = st.columns(2)
            with q1:
                if st.button("Demo", width="stretch"):
                    st.session_state.folder_input_val = default_folder
            with q2:
                if st.button("Home", width="stretch"):
                    st.session_state.folder_input_val = str(Path.home())

            q3, q4 = st.columns(2)
            with q3:
                docs_dir = Path.home() / "Documents"
                if st.button("Docs", width="stretch"):
                    st.session_state.folder_input_val = str(
                        docs_dir if docs_dir.exists() else Path.home()
                    )
            with q4:
                dl_dir = Path.home() / "Downloads"
                if st.button("Downloads", width="stretch"):
                    st.session_state.folder_input_val = str(
                        dl_dir if dl_dir.exists() else Path.home()
                    )

            scan_entire_system = st.session_state.get("scan_entire_system_val", False)
            folder_input = st.text_input(
                "Folder to index",
                value="/" if scan_entire_system else st.session_state.folder_input_val,
                disabled=scan_entire_system,
                help="Pick a specific folder, or enable root scan under Indexing options.",
            )
            if not scan_entire_system:
                st.session_state.folder_input_val = folder_input
                with st.expander("Browse subfolders", expanded=False):
                    try:
                        cur_dir = Path(folder_input).expanduser()
                        if not cur_dir.is_dir():
                            cur_dir = Path.home()
                        subdirs = [
                            d.name
                            for d in sorted(cur_dir.iterdir(), key=lambda p: p.name.lower())
                            if d.is_dir() and not d.name.startswith(".")
                        ]
                    except OSError:
                        cur_dir = Path.home()
                        subdirs = []
                    nav_options = [".. (parent)", *subdirs]
                    picked_sub = st.selectbox(
                        f"Inside `{cur_dir}`",
                        options=nav_options,
                        key="browse_subfolder_select",
                    )
                    if st.button("Open folder", key="browse_open_btn", width="stretch"):
                        next_dir = (
                            cur_dir.parent
                            if picked_sub == ".. (parent)"
                            else cur_dir / picked_sub
                        )
                        st.session_state.folder_input_val = str(next_dir)
                        st.rerun()

            idx_state = st.session_state.indexing_state
            b_idx, b_stop = st.columns([3, 1])
            with b_idx:
                start_idx = st.button(
                    "Index / Re-index",
                    type="primary",
                    disabled=idx_state["running"],
                    width="stretch",
                )
            with b_stop:
                stop_idx = st.button(
                    "Stop",
                    disabled=not idx_state["running"] or idx_state.get("stopping", False),
                    width="stretch",
                )

            if stop_idx and idx_state["running"]:
                ev = idx_state.get("cancel_event")
                if ev is not None:
                    ev.set()
                idx_state["stopping"] = True
                st.rerun()

            if idx_state["running"]:
                total = max(idx_state["total"], 1)
                frac = min(1.0, idx_state["done"] / total)
                label = (
                    "Stopping after current file..."
                    if idx_state.get("stopping")
                    else f"Indexing ({idx_state['done']}/{idx_state['total']}): {idx_state['current_file']}"
                )
                st.progress(frac, text=label)
                time.sleep(0.2)
                st.rerun()

            if idx_state["error"]:
                st.error(f"Indexing error: {idx_state['error']}")
            elif idx_state["stats"] is not None:
                s = idx_state["stats"]
                if isinstance(s, list):
                    tot_idx = sum(x.indexed_files for x in s)
                    tot_chk = sum(x.total_chunks for x in s)
                    st.success(f"Re-indexed {len(s)} folder(s): {tot_idx} updated files ({tot_chk} chunks).")
                elif getattr(s, "cancelled", False):
                    st.warning(
                        f"Indexing stopped after {s.indexed_files} files ({s.total_chunks} chunks) in {s.duration_seconds:.1f}s."
                    )
                else:
                    st.success(
                        f"Indexed {s.indexed_files} files ({s.total_chunks} chunks), "
                        f"skipped {s.skipped_unchanged} unchanged, "
                        f"{s.skipped_protected} protected in {s.duration_seconds:.1f}s."
                    )

            if stats["folders"]:
                st.caption("Saved folders")
                for f_idx, f_item in enumerate(stats["folders"]):
                    fc1, fc2 = st.columns([5, 1], vertical_alignment="center")
                    with fc1:
                        st.caption(f"📁 `{f_item['folder']}`")
                    with fc2:
                        if st.button("✕", key=f"rm_folder_{f_idx}", help="Remove folder from index"):
                            store.remove_folder(f_item["folder"])
                            st.rerun()
                if len(stats["folders"]) > 1:
                    reindex_all_clicked = st.button(
                        "Re-index All",
                        disabled=idx_state["running"],
                        width="stretch",
                    )
                else:
                    reindex_all_clicked = False
            else:
                reindex_all_clicked = False

            st.divider()

            has_active_filters = bool(
                st.session_state.get("filter_types_val")
                or st.session_state.get("filter_folder_val", "All") != "All"
                or st.session_state.get("filter_date_val", "Any time") != "Any time"
            )
            filter_label = "Search filters (active)" if has_active_filters else "Search filters"
            with st.expander(filter_label, expanded=False):
                selected_types = st.multiselect(
                    "File types",
                    options=["pdf", "docx", "pptx", "xlsx", "csv", "html", "eml", "txt", "md", "image"],
                    default=[],
                    key="filter_types_val",
                )
                indexed_folder_opts = ["All"] + [f["folder"] for f in stats["folders"]]
                selected_folder = st.selectbox(
                    "Folder",
                    options=indexed_folder_opts,
                    key="filter_folder_val",
                )
                date_window = st.selectbox(
                    "Modified",
                    options=["Any time", "Last 7 days", "Last 30 days", "Last 365 days"],
                    key="filter_date_val",
                )

            with st.expander("Indexing & OCR options", expanded=False):
                ignore_input = st.text_input(
                    "Ignore subfolders (comma-separated)",
                    value="node_modules, .venv, venv, __pycache__, build, dist, target",
                    help="Subfolder names or relative paths to skip. Also reads .searchignore inside the folder.",
                )
                scan_entire_system = st.checkbox(
                    "Include all system folders & files (root scan)",
                    value=False,
                    key="scan_entire_system_val",
                    help="Scans the entire filesystem (e.g., /) while skipping OS virtual dirs like /proc, /sys, /dev.",
                )
                watch_avail = check_watchdog_available()
                if "folder_watcher" not in st.session_state:
                    st.session_state.folder_watcher = None
                watch_on = st.toggle(
                    "Auto-watch folders",
                    value=st.session_state.folder_watcher is not None,
                    disabled=not watch_avail or not stats["folders"],
                    help="Automatically re-index when files change."
                    if watch_avail
                    else "Install watchdog (`pip install watchdog`) to enable auto-watching.",
                )
                if watch_on and st.session_state.folder_watcher is None and stats["folders"]:
                    ignore_list = [part.strip() for part in ignore_input.split(",") if part.strip()]
                    w = FolderWatcher(
                        [f["folder"] for f in stats["folders"]],
                        ignore_folders=ignore_list,
                        cfg=cfg,
                    )
                    w.start()
                    st.session_state.folder_watcher = w
                elif not watch_on and st.session_state.folder_watcher is not None:
                    st.session_state.folder_watcher.stop()
                    st.session_state.folder_watcher = None

                ocr_choice = st.selectbox(
                    "OCR Engine",
                    options=["tesseract", "auto", "easyocr"],
                    format_func=lambda x: {
                        "tesseract": "Tesseract (default)",
                        "auto": "Auto (Tesseract + EasyOCR fallback)",
                        "easyocr": "EasyOCR",
                    }[x],
                    help="EasyOCR fallback requires `pip install easyocr`.",
                )
                os.environ["SEMANTIC_SEARCH_OCR_ENGINE"] = ocr_choice
                if ocr_choice in {"auto", "easyocr"} and not check_easyocr_available():
                    st.caption("`easyocr` not installed — using Tesseract.")

            summary_label = (
                f"Index & privacy ({stats['total_files']} files)"
                if stats["total_files"]
                else "Index & privacy"
            )
            with st.expander(summary_label, expanded=False):
                if stats["total_files"] == 0 and not stats["skipped"]:
                    st.caption("No files indexed yet.")
                else:
                    st.write(
                        f"**{stats['total_files']}** files · **{stats['total_chunks']}** chunks"
                    )
                    if stats["by_type"]:
                        type_line = ", ".join(
                            f"`{ftype}` ({cnt})" for ftype, cnt in sorted(stats["by_type"].items())
                        )
                        st.caption(type_line)
                    if stats["skipped"]:
                        st.caption(f"Skipped ({len(stats['skipped'])}):")
                        for spath, reason in stats["skipped"][:30]:
                            st.caption(f"• {Path(spath).name} — {reason}")

                st.divider()
                st.caption(
                    f"**Network:** {'offline (model cached)' if offline_active else 'model caches on first use'}"
                )
                st.caption("**Telemetry:** off")
                st.caption(f"**Index size:** {format_bytes(stats['index_size_bytes'])}")
                st.caption(f"**DB:** `{stats['db_path']}`")
                if st.button(
                    "Delete index",
                    key="privacy_delete",
                    disabled=idx_state["running"],
                    width="stretch",
                ):
                    store.clear_index()
                    st.success("Index deleted.")
                    st.rerun()

            if start_idx:
                if not folder_input.strip():
                    st.error("Enter a folder path.")
                else:
                    cancel_ev = threading.Event()
                    idx_state["running"] = True
                    idx_state["stopping"] = False
                    idx_state["cancel_event"] = cancel_ev
                    idx_state["current_file"] = ""
                    idx_state["done"] = 0
                    idx_state["total"] = 0
                    idx_state["stats"] = None
                    idx_state["error"] = None

                    def _progress(fpath: str, done: int, total: int) -> None:
                        idx_state["current_file"] = Path(fpath).name
                        idx_state["done"] = done
                        idx_state["total"] = total

                    def _done(res, err) -> None:
                        idx_state["stats"] = res
                        idx_state["error"] = str(err) if err else None
                        idx_state["running"] = False
                        idx_state["stopping"] = False

                    ignore_list = [
                        part.strip()
                        for part in ignore_input.split(",")
                        if part.strip()
                    ]
                    target_path = "/" if scan_entire_system else folder_input.strip()
                    index_folder_async(
                        target_path,
                        progress_cb=_progress,
                        done_cb=_done,
                        cfg=cfg,
                        ignore_folders=ignore_list,
                        allow_root=scan_entire_system,
                        cancel_event=cancel_ev,
                    )
                    st.rerun()

            if reindex_all_clicked:
                cancel_ev_all = threading.Event()
                idx_state["running"] = True
                idx_state["stopping"] = False
                idx_state["cancel_event"] = cancel_ev_all
                idx_state["current_file"] = "Starting..."
                idx_state["done"] = 0
                idx_state["total"] = 0
                idx_state["stats"] = None
                idx_state["error"] = None

                def _progress_all(fpath: str, done: int, total: int) -> None:
                    idx_state["current_file"] = Path(fpath).name
                    idx_state["done"] = done
                    idx_state["total"] = total

                def _done_all(res, err) -> None:
                    idx_state["stats"] = res
                    idx_state["error"] = str(err) if err else None
                    idx_state["running"] = False
                    idx_state["stopping"] = False

                ignore_list = [
                    part.strip() for part in ignore_input.split(",") if part.strip()
                ]
                index_all_saved_folders_async(
                    progress_cb=_progress_all,
                    done_cb=_done_all,
                    cfg=cfg,
                    ignore_folders=ignore_list,
                    cancel_event=cancel_ev_all,
                )
                st.rerun()

        # --- Main Area ---
        if _LOGO_PATH.exists():
            h_logo, h_title = st.columns([1, 12], vertical_alignment="center")
            with h_logo:
                st.image(str(_LOGO_PATH), width=56)
            with h_title:
                st.title("Findra")
                st.caption(
                    "Search what you remember, not file names. · English & Tamil · 100% Local"
                )
        else:
            st.title("Findra")
            st.caption(
                "Search what you remember, not file names. · English & Tamil · 100% Local"
            )

        if not is_model_cached(cfg):
            st.warning(
                f"Local AI model (`{cfg.model_name}`, ~470 MB) is not downloaded yet. "
                "This one-time setup is required before indexing or searching offline."
            )
            if st.button("Download Local AI Model Now", type="primary"):
                with st.spinner(f"Downloading & caching {cfg.model_name}..."):
                    get_embedder()
                st.success("Model cached! Findra is now ready to run offline.")
                st.rerun()

        if not tess_ok:
            st.warning(
                "Tesseract OCR is not installed. Image & scanned-PDF OCR is disabled.\n\n"
                "- **Ubuntu/Debian:** `sudo apt install tesseract-ocr tesseract-ocr-tam`\n"
                "- **macOS:** `brew install tesseract tesseract-lang`\n"
                "- **Windows:** Install Tesseract-OCR and add `tam.traineddata` to `tessdata`."
            )
        elif "tam" not in tess_langs:
            st.info(
                "Tesseract is installed, but Tamil (`tam`) traineddata was not found. "
                "Install `tesseract-ocr-tam` (or add `tam.traineddata`) for Tamil OCR."
            )

        tab_search, tab_dups = st.tabs(["Search", "Duplicates"])

        with tab_search:
            query = st.text_input(
                "Search your files",
                placeholder='e.g. "receipt for my laptop repair", notes about OS deadlock, Tanglish ("min thadai"), or தமிழ்...',
            )

            if stats["total_files"] == 0:
                st.info("No index yet. Select a folder in the sidebar and click **Index / Re-index**.")
            elif not query.strip():
                st.caption("Enter a query above to search your indexed files.")
            else:
                mod_after = None
                if date_window == "Last 7 days":
                    mod_after = (datetime.now() - timedelta(days=7)).timestamp()
                elif date_window == "Last 30 days":
                    mod_after = (datetime.now() - timedelta(days=30)).timestamp()
                elif date_window == "Last 365 days":
                    mod_after = (datetime.now() - timedelta(days=365)).timestamp()

                active_filters = None
                if selected_types or selected_folder != "All" or mod_after is not None:
                    active_filters = SearchFilters(
                        file_types=selected_types or None,
                        folder=None if selected_folder == "All" else selected_folder,
                        modified_after=mod_after,
                    )

                embedder = get_embedder()
                results = search(
                    query=query,
                    k=10,
                    filters=active_filters,
                    store=store,
                    embedder=embedder,
                    cfg=cfg,
                )

                if not results:
                    st.warning("No matching files found. Try different keywords or relax your filters.")
                else:
                    st.subheader(f"Top {len(results)} matching files")
                    for idx, res in enumerate(results):
                        fname = Path(res.file_path).name
                        with st.container(border=True):
                            cols = st.columns([5, 1] if res.thumbnail_path else [1])
                            with cols[0]:
                                badge_color = {
                                    "Exact text match": "#16a34a",
                                    "Meaning match": "#2563eb",
                                    "Both": "#7c3aed",
                                }.get(res.match_reason, "#475569")

                                st.markdown(
                                    f"**{html.escape(fname)}**, p. {res.page} "
                                    f"<span style='background:{badge_color};color:white;padding:2px 8px;"
                                    f"border-radius:12px;font-size:0.78em;margin-left:8px;'>"
                                    f"{html.escape(res.match_reason)}</span>",
                                    unsafe_allow_html=True,
                                )
                                st.caption(f"`{res.file_path}` · score: {res.score:.4f}")
                                st.markdown(
                                    render_highlighted_snippet(res.snippet, res.highlight_spans),
                                    unsafe_allow_html=True,
                                )
                                b1, b2, _ = st.columns([1, 1, 4])
                                with b1:
                                    if st.button("Open file", key=f"open_f_{idx}"):
                                        open_path_in_os(res.file_path, reveal_folder=False)
                                with b2:
                                    if st.button("Open folder", key=f"open_d_{idx}"):
                                        open_path_in_os(res.file_path, reveal_folder=True)

                                with st.expander("Preview extracted content"):
                                    if res.file_type == "image" and Path(res.file_path).exists():
                                        st.image(res.file_path, width="stretch")
                                    file_chunks = store.get_file_chunks(res.file_path)
                                    if not file_chunks:
                                        st.caption("No extracted text available.")
                                    else:
                                        for fc in file_chunks[:20]:
                                            st.caption(f"Page {fc['page']} · Chunk {fc['chunk_idx'] + 1}")
                                            st.text(fc["text"])

                            if res.thumbnail_path and Path(res.thumbnail_path).exists():
                                with cols[1]:
                                    st.image(res.thumbnail_path, width="stretch")

        with tab_dups:
            st.subheader("Duplicate & Near-Duplicate Files")
            if stats["total_files"] < 2:
                st.info("Index at least 2 files to check for duplicates.")
            else:
                exact_dups = store.find_exact_duplicates()
                near_dups = store.find_near_duplicates(threshold=0.95)

                st.markdown(f"### Exact Duplicates ({len(exact_dups)} group(s))")
                if not exact_dups:
                    st.caption("No exact duplicate files found.")
                else:
                    for g_idx, group in enumerate(exact_dups, start=1):
                        with st.container(border=True):
                            st.write(f"**Group {g_idx}** (`sha256: {group[0]['sha256'][:12]}...`)")
                            for f_item in group:
                                st.caption(f"• `{f_item['path']}`")

                st.markdown(f"### Near-Duplicates by Meaning ({len(near_dups)} pair(s))")
                if not near_dups:
                    st.caption("No near-duplicate files (>= 95% similarity) found.")
                else:
                    for pair in near_dups[:25]:
                        with st.container(border=True):
                            st.write(f"**Similarity: {pair['similarity']:.1%}**")
                            st.caption(f"A: `{pair['file_a']}`")
                            st.caption(f"B: `{pair['file_b']}`")
    finally:
        store.close()


if __name__ == "__main__":
    main()
