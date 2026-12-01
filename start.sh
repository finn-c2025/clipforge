#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${CLIPFORGE_VENV:-$HOME/.cache/clipforge-venv}"

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating Python 3.12 venv at $VENV_DIR (outside iCloud Drive)..."
  /opt/homebrew/bin/python3.12 -m venv "$VENV_DIR"
  "$VENV_DIR/bin/pip" install --upgrade pip
  "$VENV_DIR/bin/pip" install -r "$ROOT_DIR/backend/requirements.txt"
fi

NODE_CACHE_DIR="${CLIPFORGE_NODE_CACHE:-$HOME/.cache/clipforge-frontend}"
if [[ ! -d "$NODE_CACHE_DIR/node_modules/vite" ]]; then
  echo "Installing frontend dependencies outside iCloud Drive..."
  mkdir -p "$NODE_CACHE_DIR"
  cp "$ROOT_DIR/frontend/package.json" "$NODE_CACHE_DIR/package.json"
  npm --prefix "$NODE_CACHE_DIR" install
fi
if [[ ! -L "$ROOT_DIR/frontend/node_modules" ]]; then
  rm -rf "$ROOT_DIR/frontend/node_modules"
  ln -s "$NODE_CACHE_DIR/node_modules" "$ROOT_DIR/frontend/node_modules"
fi

cleanup() {
  echo ""
  echo "Stopping ClipForge..."
  kill "${BACK_PID:-}" "${FRONT_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting ClipForge Backend on http://127.0.0.1:8000 ..."
(cd "$ROOT_DIR/backend" && "$VENV_DIR/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8000) &
BACK_PID=$!

echo "Starting ClipForge Frontend on http://localhost:5173 ..."
(cd "$ROOT_DIR/frontend" && npm run dev -- --host 127.0.0.1 --port 5173) &
FRONT_PID=$!

echo "ClipForge is running! Open http://localhost:5173"
wait
