"""Background folder watcher using watchdog to keep the index updated automatically."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Iterable

from core.config import Config, get_logger, load_config
from core.indexer import index_folder


def check_watchdog_available() -> bool:
    """Return True if watchdog is installed."""
    try:
        import watchdog  # noqa: F401

        return True
    except ImportError:
        return False


class FolderWatcher:
    """Debounced background watcher that incrementally re-indexes modified folders."""

    def __init__(
        self,
        folders: Iterable[str | Path],
        ignore_folders: list[str] | None = None,
        cfg: Config | None = None,
        debounce_seconds: float = 1.5,
    ) -> None:
        self.cfg = cfg or load_config()
        self.logger = get_logger("watcher", self.cfg)
        self.folders = [str(Path(f).expanduser().resolve()) for f in folders if Path(f).exists()]
        self.ignore_folders = ignore_folders or []
        self.debounce_seconds = debounce_seconds
        self._observer = None
        self._timer: threading.Timer | None = None
        self._pending_folders: set[str] = set()
        self._lock = threading.Lock()
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def _schedule_reindex(self, folder: str) -> None:
        with self._lock:
            self._pending_folders.add(folder)
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self.debounce_seconds, self._flush)
            self._timer.daemon = True
            self._timer.start()

    def _flush(self) -> None:
        with self._lock:
            targets = list(self._pending_folders)
            self._pending_folders.clear()
        for folder in targets:
            try:
                index_folder(
                    folder,
                    cfg=self.cfg,
                    ignore_folders=self.ignore_folders,
                    allow_root=(Path(folder) == Path(folder).parent),
                )
            except Exception as exc:
                self.logger.warning("Watcher re-index failed for %s: %s", folder, exc)

    def start(self) -> None:
        """Start watching configured folders in the background."""
        if self._running or not self.folders:
            return
        if not check_watchdog_available():
            raise RuntimeError("watchdog is not installed. Run: pip install watchdog")

        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer

        watcher = self

        class _Handler(FileSystemEventHandler):
            def __init__(self, root_folder: str) -> None:
                self.root_folder = root_folder

            def on_any_event(self, event) -> None:
                if getattr(event, "is_directory", False):
                    return
                src = getattr(event, "src_path", "")
                if Path(src).name.startswith("."):
                    return
                watcher._schedule_reindex(self.root_folder)

        observer = Observer()
        for folder in self.folders:
            observer.schedule(_Handler(folder), folder, recursive=True)
        observer.daemon = True
        observer.start()
        self._observer = observer
        self._running = True
        self.logger.info("Started folder watcher on %d folder(s)", len(self.folders))

    def stop(self) -> None:
        """Stop watching folders."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._pending_folders.clear()
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=2.0)
            self._observer = None
        self._running = False
