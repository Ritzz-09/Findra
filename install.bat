@echo off
cd /d "%~dp0"

if not exist ".venv" (
    python -m venv .venv
)

call .venv\Scripts\activate.bat
pip install -e .
findra setup
findra shortcut

echo.
echo Findra is ready! Double-click Findra on your Desktop, or run 'findra-web' / 'findra'.
pause
