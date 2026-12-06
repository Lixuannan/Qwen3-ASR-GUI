#!/bin/bash
# Launch the Qwen3-ASR GUI with the interpreter that has mlx_qwen3_asr + PySide6.
set -euo pipefail
cd "$(dirname "$0")"

PY="${QWEN3_ASR_PYTHON:-}"
if [ -z "$PY" ]; then
  for candidate in \
    /Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14 \
    "$(command -v python3.14 || true)" \
    "$(command -v python3 || true)"; do
    [ -n "$candidate" ] || continue
    if [ -x "$candidate" ] && "$candidate" -c 'import mlx_qwen3_asr, PySide6' >/dev/null 2>&1; then
      PY="$candidate"
      break
    fi
  done
fi

if [ -z "$PY" ]; then
  echo "未找到安装了 mlx_qwen3_asr 与 PySide6 的 Python。" >&2
  echo "请先运行：python3.14 -m pip install -U mlx-qwen3-asr PySide6" >&2
  exit 1
fi

# Bracketed IPv6 entries in these vars make huggingface_hub's httpx client fail.
unset NO_PROXY no_proxy || true

exec "$PY" app.py "$@"
