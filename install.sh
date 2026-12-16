#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

source .venv/bin/activate
pip install -e .
findra setup
findra shortcut

echo ""
echo "Findra is ready! You can now click the Findra icon in your app menu/Desktop, or run 'findra-web' / 'findra'."
