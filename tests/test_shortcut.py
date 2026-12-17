"""Unit tests for desktop shortcut creation."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import core.shortcut as shortcut


def test_windows_shortcut_uses_pythonw_and_real_desktop(tmp_path: Path, monkeypatch):
    fake_desktop = tmp_path / "OneDrive" / "Desktop"
    fake_venv = tmp_path / ".venv" / "Scripts"
    fake_venv.mkdir(parents=True)
    fake_python = fake_venv / "python.exe"
    fake_pythonw = fake_venv / "pythonw.exe"
    fake_python.write_text("", encoding="utf-8")
    fake_pythonw.write_text("", encoding="utf-8")

    fake_repo = tmp_path / "Findra"
    fake_repo.mkdir()
    (fake_repo / "web.py").write_text("", encoding="utf-8")

    captured_cmds: list[list[str]] = []

    def _fake_run(cmd, **_kwargs):
        captured_cmds.append(cmd)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(shortcut.platform, "system", lambda: "Windows")
    monkeypatch.setattr(shortcut.sys, "executable", str(fake_python))
    monkeypatch.setattr(shortcut, "_windows_desktop_dir", lambda: fake_desktop)
    monkeypatch.setattr(shortcut, "__file__", str(fake_repo / "core" / "shortcut.py"))
    monkeypatch.setattr(shortcut.subprocess, "run", _fake_run)

    created = shortcut.install_desktop_shortcut()
    assert created == [fake_desktop / "Findra.lnk"]
    assert not (fake_repo / "launch_findra.bat").exists()
    assert len(captured_cmds) == 1
    ps_cmd = captured_cmds[0][-1]
    assert str(fake_pythonw) in ps_cmd
    assert str(fake_repo / "web.py") in ps_cmd
    assert str(fake_desktop / "Findra.lnk") in ps_cmd


def test_web_main_handles_none_stdout(tmp_path: Path, monkeypatch):
    """Under pythonw.exe on Windows, sys.stdout is None and must not raise."""
    import web

    fake_log_dir = tmp_path / "logs"
    fake_repo = tmp_path
    (fake_repo / "app.py").write_text("", encoding="utf-8")

    spawned: list[dict] = []

    class _FakeProc:
        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    def _fake_popen(cmd, **kwargs):
        spawned.append({"cmd": cmd, "kwargs": kwargs})
        return _FakeProc()

    monkeypatch.setattr(web, "__file__", str(fake_repo / "web.py"))
    monkeypatch.setattr(web.sys, "stdout", None)
    monkeypatch.setattr(web.sys, "argv", ["web.py", "--server.port=8599"])
    monkeypatch.setattr(web.subprocess, "Popen", _fake_popen)

    rc = web.main()
    assert rc == 0
    assert len(spawned) == 1
    assert fake_log_dir.exists()
    assert (fake_log_dir / "web.log").exists()


def test_open_browser_windows_uses_cmd_start(monkeypatch):
    import web

    launched: list[list[str]] = []

    def _fake_popen(cmd, **_kwargs):
        launched.append(cmd)
        return SimpleNamespace()

    monkeypatch.setattr(web.platform, "system", lambda: "Windows")
    monkeypatch.setattr(web.subprocess, "Popen", _fake_popen)

    web._open_browser("http://localhost:8501")
    assert launched == [["cmd", "/c", "start", "", "http://localhost:8501"]]
