#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BOOTSTRAP="${HOME}/.local/share/idreader-uv-bootstrap"

if command -v uv >/dev/null 2>&1; then
  UV="$(command -v uv)"
elif [ -x "${BOOTSTRAP}/bin/uv" ]; then
  UV="${BOOTSTRAP}/bin/uv"
else
  python3 -m venv "${BOOTSTRAP}"
  "${BOOTSTRAP}/bin/python" -m pip install --upgrade pip uv
  UV="${BOOTSTRAP}/bin/uv"
fi

"${UV}" python install 3.11
"${UV}" venv --python 3.11 "${ROOT}/.venv311"
"${UV}" pip install --python "${ROOT}/.venv311/bin/python" -r "${ROOT}/requirements.txt"

echo "Setup complete. Tagreader venv: ${ROOT}/.venv311"
echo "Run full ID reader with system Python: sudo python3 /home/pi/idreader/idreader_main.py"
