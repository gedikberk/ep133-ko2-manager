#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$ROOT_DIR/.venv"
SYSEX_DIR="$ROOT_DIR/scripts/ep-series-sysex"

if [ ! -d "$VENV_DIR" ]; then
  echo "Creating Python virtual environment..."
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.12 "$VENV_DIR"
  else
    python3 -m venv "$VENV_DIR"
  fi
fi

if [ ! -d "$SYSEX_DIR" ]; then
  echo "Downloading ep-series-sysex helper..."
  mkdir -p "$SYSEX_DIR"
  curl -LsSf https://github.com/kmorrill/ep-series-sysex/archive/refs/heads/main.tar.gz | tar -xz --strip-components=1 -C "$SYSEX_DIR"
fi

if [ ! -x "$VENV_DIR/bin/krate" ]; then
  echo "Installing dependencies..."
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$VENV_DIR/bin/python" -r "$ROOT_DIR/requirements.txt"
    uv pip install --python "$VENV_DIR/bin/python" -e "$SYSEX_DIR"
  else
    "$VENV_DIR/bin/pip" install -r "$ROOT_DIR/requirements.txt"
    "$VENV_DIR/bin/pip" install -e "$SYSEX_DIR"
  fi
fi

echo "Starting EP-133 K.O. II Local Manager at http://127.0.0.1:8133"
exec "$VENV_DIR/bin/python" "$ROOT_DIR/scripts/panel_server.py"
