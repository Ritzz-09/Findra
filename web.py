"""Launcher for the Streamlit web UI (`findra-web` entry point)."""

from __future__ import annotations

import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

_DEFAULT_PORT = 8501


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
            webbrowser.open(url)
            return
        time.sleep(0.25)


def main() -> int:
    """Launch the Streamlit app from any working directory."""
    url = f"http://localhost:{_DEFAULT_PORT}"
    has_custom_port = any(arg.startswith("--server.port") for arg in sys.argv[1:])
    if not has_custom_port and _is_port_open():
        webbrowser.open(url)
        return 0

    app_path = Path(__file__).resolve().parent / "app.py"
    extra_args = list(sys.argv[1:])
    if not any(arg.startswith("--server.headless") for arg in extra_args):
        extra_args.append("--server.headless=true")
    cmd = [sys.executable, "-m", "streamlit", "run", str(app_path), *extra_args]
    proc = subprocess.Popen(cmd)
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


if __name__ == "__main__":
    raise SystemExit(main())
