"""Create a clickable desktop / application-menu shortcut for Findra Web UI."""

from __future__ import annotations

import os
import platform
import shutil
import stat
import subprocess
import sys
from pathlib import Path


def _find_web_executable() -> list[str]:
    """Return the command needed to launch findra-web."""
    venv_bin = Path(sys.executable).parent / (
        "findra-web.exe" if platform.system() == "Windows" else "findra-web"
    )
    if venv_bin.exists():
        return [str(venv_bin)]
    which_cmd = shutil.which("findra-web")
    if which_cmd:
        return [which_cmd]
    web_py = Path(__file__).resolve().parent.parent / "web.py"
    return [sys.executable, str(web_py)]


def install_desktop_shortcut() -> list[Path]:
    """Install a clickable Findra launcher for the current OS and return created paths."""
    system = platform.system()
    repo_dir = Path(__file__).resolve().parent.parent
    logo_path = repo_dir / "logo.png"
    cmd = _find_web_executable()
    created: list[Path] = []

    if system == "Linux":
        exec_str = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        desktop_content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Findra\n"
            "Comment=Search what you remember, not file names.\n"
            f"Exec={exec_str}\n"
            f"Path={repo_dir}\n"
            + (f"Icon={logo_path}\n" if logo_path.exists() else "")
            + "Terminal=false\n"
            "Categories=Utility;Search;\n"
        )
        apps_dir = Path.home() / ".local" / "share" / "applications"
        apps_dir.mkdir(parents=True, exist_ok=True)
        app_entry = apps_dir / "findra.desktop"
        app_entry.write_text(desktop_content, encoding="utf-8")
        app_entry.chmod(app_entry.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
        created.append(app_entry)

        desktop_dir = Path.home() / "Desktop"
        if desktop_dir.is_dir():
            desk_entry = desktop_dir / "Findra.desktop"
            desk_entry.write_text(desktop_content, encoding="utf-8")
            desk_entry.chmod(desk_entry.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
            created.append(desk_entry)

    elif system == "Darwin":
        desktop_dir = Path.home() / "Desktop"
        desktop_dir.mkdir(parents=True, exist_ok=True)
        launcher = desktop_dir / "Findra.command"
        exec_str = " ".join(f'"{c}"' for c in cmd)
        launcher.write_text(
            f"#!/bin/bash\ncd \"{repo_dir}\"\n{exec_str}\n",
            encoding="utf-8",
        )
        launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
        created.append(launcher)

    elif system == "Windows":
        desktop_dir = Path.home() / "Desktop"
        desktop_dir.mkdir(parents=True, exist_ok=True)
        bat_path = repo_dir / "launch_findra.bat"
        exec_str = " ".join(f'"{c}"' for c in cmd)
        bat_path.write_text(
            f"@echo off\ncd /d \"{repo_dir}\"\nstart \"\" /b {exec_str}\n",
            encoding="utf-8",
        )
        lnk_path = desktop_dir / "Findra.lnk"
        ps_script = (
            f'$ws = New-Object -ComObject WScript.Shell; '
            f'$s = $ws.CreateShortcut("{lnk_path}"); '
            f'$s.TargetPath = "{bat_path}"; '
            f'$s.WorkingDirectory = "{repo_dir}"; '
            f'$s.Description = "Findra - Search what you remember, not file names."; '
            f'$s.Save()'
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                check=True,
                capture_output=True,
            )
            created.append(lnk_path)
        except Exception:
            created.append(bat_path)

    return created
