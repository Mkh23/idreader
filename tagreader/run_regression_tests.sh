#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-${ROOT}/.venv311/bin/python}"
OUT_ROOT="${OUT_ROOT:-${ROOT}/outputs/regression_tests}"

run_case() {
  local image_path="$1"
  local expected="$2"
  local out_dir="$3"

  local result_json="${out_dir}/$(basename "${image_path}" .jpg)_result.json"
  rm -rf "${out_dir}"
  "${ROOT}/run_read_tag.sh" "${image_path}" "${out_dir}" >/dev/null

  "${PYTHON}" - "${result_json}" "${expected}" <<'PY'
import json
import sys
from pathlib import Path

result_path = Path(sys.argv[1])
expected = sys.argv[2]
result = json.loads(result_path.read_text(encoding="utf-8"))
digits = result.get("digits", "")
if digits != expected:
    raise SystemExit(f"{result_path}: expected {expected}, got {digits!r}")
print(f"ok {result_path.name}: {digits}")
PY
}

run_case "${ROOT}/test/capture_20260428_231339_332171.jpg" "2850" "${OUT_ROOT}/sample_2850"
run_case "${ROOT}/test/capture_20260430_233242_988386_3338.jpg" "3338" "${OUT_ROOT}/live_3338"
