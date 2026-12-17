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
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

_DEFAULT_PORT = 8501


def _open_browser(url: str) -> None:
    """Open url in the user's default browser without blocking."""
    system = platform.system()
    if system == "Windows":
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "", url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return
        except OSError:
            pass
    elif system == "Linux":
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


def _is_streamlit_healthy(port: int = _DEFAULT_PORT) -> bool:
    """Return True only when Streamlit is up and returning HTTP 200 on /_stcore/health."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/_stcore/health", timeout=0.6
        ) as resp:
            return resp.status == 200
    except (OSError, urllib.error.URLError):
        return False


def _is_port_open(host: str = "127.0.0.1", port: int = _DEFAULT_PORT) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _pick_free_port(preferred: int = _DEFAULT_PORT) -> int:
    if not _is_port_open(port=preferred):
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _open_when_ready(url: str, proc: subprocess.Popen[bytes], port: int = _DEFAULT_PORT) -> None:
    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return
        if _is_streamlit_healthy(port=port):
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

    has_custom_port = any(arg.startswith("--server.port") for arg in sys.argv[1:])
    port = _DEFAULT_PORT
    if not has_custom_port:
        if _is_streamlit_healthy(_DEFAULT_PORT):
            _open_browser(f"http://localhost:{_DEFAULT_PORT}")
            return 0
        # If an older instance is shutting down on 8501, wait briefly before picking a port
        if _is_port_open(port=_DEFAULT_PORT):
            time.sleep(1.5)
        port = _pick_free_port(_DEFAULT_PORT)

    url = f"http://localhost:{port}"
    app_path = repo_dir / "app.py"
    extra_args = list(sys.argv[1:])
    if not has_custom_port:
        extra_args.append(f"--server.port={port}")
    if not any(arg.startswith("--server.headless") for arg in extra_args):
        extra_args.append("--server.headless=true")
    python_bin = sys.executable
    if platform.system() == "Windows" and Path(python_bin).name.lower() == "pythonw.exe":
        console_python = Path(python_bin).with_name("python.exe")
        if console_python.exists():
            python_bin = str(console_python)

    cmd = [python_bin, "-m", "streamlit", "run", str(app_path), *extra_args]

    has_tty = sys.stdout is not None and sys.stdout.isatty()
    log_handle = None
    if not has_tty:
        log_dir = repo_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_handle = open(log_dir / "web.log", "a", encoding="utf-8")

    popen_kwargs: dict[str, object] = {}
    if platform.system() == "Windows" and not has_tty:
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.Popen(
        cmd,
        cwd=str(repo_dir),
        env=env,
        stdin=subprocess.DEVNULL if not has_tty else None,
        stdout=log_handle if log_handle is not None else None,
        stderr=subprocess.STDOUT if log_handle is not None else None,
        **popen_kwargs,
    )
    if not has_custom_port:
        threading.Thread(
            target=_open_when_ready, args=(url, proc, port), daemon=True
        ).start()
    try:
        return proc.wait()
    except KeyboardInterrupt:
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
        if sys.stdout is not None:
            print("\nFindra web UI stopped.")
        return 0
    finally:
        if log_handle is not None:
            log_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
