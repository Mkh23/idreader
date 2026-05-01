#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$#" -lt 1 ]; then
  echo "Usage: ./run_read_tag.sh path/to/image.jpg [output_dir]"
  exit 1
fi

IMAGE_PATH="$1"
OUT_DIR="${2:-${ROOT}/outputs}"
EXPECTED_LENGTH="${EXPECTED_LENGTH:-4}"
MIN_DET_CONF="${MIN_DET_CONF:-0.15}"
DEVICE="${DEVICE:-cpu}"
IMAGE_TRANSFORM="${IMAGE_TRANSFORM:-none}"
if [ -z "${PYTHON:-}" ]; then
  if [ -x "${ROOT}/.venv311/bin/python" ]; then
    PYTHON="${ROOT}/.venv311/bin/python"
  else
    PYTHON="${ROOT}/.venv/bin/python"
  fi
fi

"${PYTHON}" "${ROOT}/src/read_tag_image.py" \
  --image "${IMAGE_PATH}" \
  --weights "${ROOT}/models/ear_tag_detector.pt" \
  --ocr_model_dir "${ROOT}/models/PP-OCRv5_server_rec" \
  --out_dir "${OUT_DIR}" \
  --expected_length "${EXPECTED_LENGTH}" \
  --min_det_conf "${MIN_DET_CONF}" \
  --device "${DEVICE}" \
  --image_transform "${IMAGE_TRANSFORM}"
