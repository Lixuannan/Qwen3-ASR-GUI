#!/bin/bash
# Build a self-contained Qwen3-ASR.app (libraries only; weights download on first run).
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT_ROOT="$(pwd)"

PYTHON="${PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
  for candidate in \
    "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14" \
    "$(command -v python3.14 2>/dev/null || true)"; do
    if [[ -x "$candidate" ]] && "$candidate" -c "import PySide6, mlx, mlx_qwen3_asr" >/dev/null 2>&1; then
      PYTHON="$candidate"
      break
    fi
  done
fi
if [[ -z "$PYTHON" ]]; then
  echo "error: no python with PySide6 + mlx + mlx_qwen3_asr found (set PYTHON=...)" >&2
  exit 1
fi

"$PYTHON" tools/make_icon.py
"$PYTHON" -m PyInstaller --noconfirm --clean packaging/Qwen3ASR.spec

APP="$PROJECT_ROOT/dist/Qwen3-ASR.app"
echo
echo "built: $APP"
du -sh "$APP"
echo "model weights are NOT bundled; the app downloads them into ~/.cache/huggingface on first use"
