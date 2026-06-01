#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Callable, Optional

try:
    from .capture_esp_bt import capture_image
except ImportError:
    from capture_esp_bt import capture_image


PROJECT_ROOT = Path(__file__).resolve().parent
TAGREADER_ROOT = PROJECT_ROOT / "tagreader"
WATCH_DIR = PROJECT_ROOT / "watch"
TAGREADER_OUTPUT_DIR = TAGREADER_ROOT / "outputs" / "idreader_pipeline"
TAGREADER_PYTHON_CANDIDATES = (
    TAGREADER_ROOT / ".venv311" / "bin" / "python",
    TAGREADER_ROOT / ".venv" / "bin" / "python",
)

DEFAULT_MAC = "F4:2D:C9:D1:2E:52"
DEFAULT_SIZE = "SVGA"
DEFAULT_QUALITY = 4
DEFAULT_TIMEOUT = 180.0
DEFAULT_INTERVAL_SECONDS = 1.0
DEFAULT_MAX_ATTEMPTS = 1
DEFAULT_REQUIRED_MATCHES = 1
DEFAULT_FALLBACK_TAG_ID = "0000"
DEFAULT_IMAGE_TRANSFORM = "flip_h_rot270_cw"
DEFAULT_PROCESS_TIMEOUT_SECONDS = 38.0
DEFAULT_TAGREADER_TIMEOUT_SECONDS = 30.0
MAX_ALLOWED_ATTEMPTS = 1


AttemptCallback = Callable[[int, Path | None, str | None, Exception | None], None]


def _normalize_tag_id(raw_digits: str, expected_length: Optional[int]) -> str:
    digits = "".join(ch for ch in str(raw_digits or "") if ch.isdigit())
    if expected_length is not None and len(digits) != expected_length:
        return ""
    return digits


def analyze_tag_image(
    image_path: Path | str,
    expected_length: Optional[int] = 4,
    output_dir: Path | str | None = None,
    min_det_conf: float = 0.15,
    device: str = "cpu",
    image_transform: str = "none",
    tagreader_timeout: float | None = DEFAULT_TAGREADER_TIMEOUT_SECONDS,
    save_debug_images: bool = True,
) -> str:
    """Read a tag number from one already-captured image."""
    image_path = Path(image_path).expanduser().resolve()
    if output_dir is None:
        timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_dir = TAGREADER_OUTPUT_DIR / f"{image_path.stem}_{timestamp}"
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    python = next(
        (candidate for candidate in TAGREADER_PYTHON_CANDIDATES if candidate.exists()),
        Path(sys.executable),
    )
    command = [
        str(python),
        str(TAGREADER_ROOT / "src" / "read_tag_image.py"),
        "--image",
        str(image_path),
        "--weights",
        str(TAGREADER_ROOT / "models" / "ear_tag_detector.pt"),
        "--ocr_model_dir",
        str(TAGREADER_ROOT / "models" / "PP-OCRv5_server_rec"),
        "--out_dir",
        str(output_dir),
        "--min_det_conf",
        str(min_det_conf),
        "--device",
        device,
        "--image_transform",
        image_transform,
    ]
    if expected_length is not None:
        command.extend(["--expected_length", str(expected_length)])
    if not save_debug_images:
        command.append("--no_debug_images")

    try:
        completed = subprocess.run(
            command,
            cwd=TAGREADER_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=tagreader_timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"tagreader timed out after {tagreader_timeout:.1f}s: {image_path}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise RuntimeError(f"tagreader failed with code {completed.returncode}: {detail}")

    result_path = output_dir / f"{image_path.stem}_result.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    return _normalize_tag_id(str(result.get("digits", "")), expected_length)


def read_tag_id(
    mac: str | None = DEFAULT_MAC,
    size: str = DEFAULT_SIZE,
    quality: int = DEFAULT_QUALITY,
    timeout: float = DEFAULT_TIMEOUT,
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    required_matches: int = DEFAULT_REQUIRED_MATCHES,
    expected_length: Optional[int] = 4,
    fallback_tag_id: str = DEFAULT_FALLBACK_TAG_ID,
    watch_dir: Path | str = WATCH_DIR,
    tagreader_output_dir: Path | str = TAGREADER_OUTPUT_DIR,
    min_det_conf: float = 0.15,
    device: str = "cpu",
    image_transform: str = DEFAULT_IMAGE_TRANSFORM,
    on_attempt: AttemptCallback | None = None,
) -> str:
    """
    Capture images from the ESP32, read the tag number, and return a confirmed ID.

    A tag ID is confirmed when the same non-empty number is read required_matches
    times within max_attempts captures. If no number can be confirmed, fallback_tag_id
    is returned.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    if required_matches < 1:
        raise ValueError("required_matches must be at least 1")

    max_attempts = min(max_attempts, MAX_ALLOWED_ATTEMPTS)
    required_matches = min(required_matches, max_attempts)
    counts: Counter[str] = Counter()
    watch_dir = Path(watch_dir)
    tagreader_output_dir = Path(tagreader_output_dir)
    deadline = time.monotonic() + DEFAULT_PROCESS_TIMEOUT_SECONDS

    for attempt in range(1, max_attempts + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 1.0:
            break

        image_path: Path | None = None
        tag_id: str | None = None
        error: Exception | None = None

        try:
            capture_timeout = max(1.0, min(timeout, remaining - 1.0))
            image_path = capture_image(
                mac=mac,
                size=size,
                quality=quality,
                output_dir=watch_dir,
                timeout=capture_timeout,
            )
            remaining = deadline - time.monotonic()
            if remaining <= 1.0:
                raise TimeoutError("idreader time budget expired before OCR")
            tag_id = analyze_tag_image(
                image_path=image_path,
                expected_length=expected_length,
                output_dir=tagreader_output_dir / image_path.stem,
                min_det_conf=min_det_conf,
                device=device,
                image_transform=image_transform,
                tagreader_timeout=max(1.0, min(DEFAULT_TAGREADER_TIMEOUT_SECONDS, remaining)),
                save_debug_images=False,
            )
            if tag_id:
                counts[tag_id] += 1
                if counts[tag_id] >= required_matches:
                    if on_attempt is not None:
                        on_attempt(attempt, image_path, tag_id, None)
                    return tag_id
        except Exception as exc:
            error = exc

        if on_attempt is not None:
            on_attempt(attempt, image_path, tag_id, error)

        remaining = deadline - time.monotonic()
        if attempt < max_attempts and remaining > 1.0:
            time.sleep(min(interval_seconds, max(0.0, remaining - 1.0)))

    return fallback_tag_id


def _print_attempt(attempt: int, image_path: Path | None, tag_id: str | None, error: Exception | None) -> None:
    if error is not None:
        print(f"attempt {attempt}: failed: {error}", file=sys.stderr)
        return
    if tag_id:
        print(f"attempt {attempt}: {tag_id} from {image_path}")
    else:
        print(f"attempt {attempt}: no tag number found from {image_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture ESP32 images and return a confirmed tag ID.")
    parser.add_argument("--mac", default=DEFAULT_MAC)
    parser.add_argument("--size", default=DEFAULT_SIZE)
    parser.add_argument("--quality", type=int, default=DEFAULT_QUALITY)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_SECONDS)
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    parser.add_argument("--required-matches", type=int, default=DEFAULT_REQUIRED_MATCHES)
    parser.add_argument("--expected-length", type=int, default=4)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--image-transform", default=DEFAULT_IMAGE_TRANSFORM)
    args = parser.parse_args()

    tag_id = read_tag_id(
        mac=args.mac,
        size=args.size,
        quality=args.quality,
        timeout=args.timeout,
        interval_seconds=args.interval,
        max_attempts=args.max_attempts,
        required_matches=args.required_matches,
        expected_length=args.expected_length,
        device=args.device,
        image_transform=args.image_transform,
        on_attempt=_print_attempt,
    )
    print(tag_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
