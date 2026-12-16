"""Launcher for the Streamlit web UI (`findra-web` entry point)."""

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

_DEFAULT_PORT = 8501


def _open_browser(url: str) -> None:
    """Open url in the user's default browser without blocking."""
    if platform.system() == "Linux":
        xdg = shutil.which("xdg-open")
        if xdg:
            subprocess.Popen(
                [xdg, url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return
    webbrowser.open(url)


def _is_port_open(host: str = "127.0.0.1", port: int = _DEFAULT_PORT) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _open_when_ready(url: str, proc: subprocess.Popen[bytes], port: int = _DEFAULT_PORT) -> None:
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return
        if _is_port_open(port=port):
            _open_browser(url)
            return
        time.sleep(0.25)


def main() -> int:
    """Launch the Streamlit app from any working directory."""
    repo_dir = Path(__file__).resolve().parent
    venv_bin = str(Path(sys.executable).parent)
    env = os.environ.copy()
    path_parts = env.get("PATH", "").split(os.pathsep) if env.get("PATH") else []
    if venv_bin not in path_parts:
        env["PATH"] = os.pathsep.join([venv_bin, *path_parts])

    url = f"http://localhost:{_DEFAULT_PORT}"
    has_custom_port = any(arg.startswith("--server.port") for arg in sys.argv[1:])
    if not has_custom_port and _is_port_open():
        _open_browser(url)
        return 0

    app_path = repo_dir / "app.py"
    extra_args = list(sys.argv[1:])
    if not any(arg.startswith("--server.headless") for arg in extra_args):
        extra_args.append("--server.headless=true")
    cmd = [sys.executable, "-m", "streamlit", "run", str(app_path), *extra_args]

    log_handle = None
    if not sys.stdout.isatty():
        log_dir = repo_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_handle = open(log_dir / "web.log", "a", encoding="utf-8")

    proc = subprocess.Popen(
        cmd,
        cwd=str(repo_dir),
        env=env,
        stdout=log_handle if log_handle is not None else None,
        stderr=subprocess.STDOUT if log_handle is not None else None,
    )
    if not has_custom_port:
        threading.Thread(target=_open_when_ready, args=(url, proc), daemon=True).start()
    try:
        return proc.wait()
    except KeyboardInterrupt:
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
        print("\nFindra web UI stopped.")
        return 0
    finally:
        if log_handle is not None:
            log_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
