#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

if command -v pacman >/dev/null 2>&1; then
  if ! pacman -Q tesseract tesseract-data-eng tesseract-data-tam >/dev/null 2>&1; then
    echo "Installing mandatory Tesseract OCR + English & Tamil language data..."
    sudo pacman -S --needed tesseract tesseract-data-tam tesseract-data-eng
  fi
fi

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

source .venv/bin/activate
pip install -e .
findra setup
findra shortcut

echo ""
echo "Findra is ready! You can now click the Findra icon in your app menu/Desktop, or run 'findra-web' / 'findra'."
