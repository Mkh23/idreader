from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np

DIGIT_RE = re.compile(r"\d+")
ALNUM_RE = re.compile(r"[^0-9A-Za-z]+")
VARIANT_ANGLE_RE = re.compile(r"(?:^|[+:])a(-?\d+)_")
VARIANT_Y_RE = re.compile(r"_y(\d+\.\d+)_")
DEFAULT_EARLY_STOP_CONFIDENCE = 0.80
DEFAULT_MAX_OCR_VARIANTS = 36


@dataclass(frozen=True)
class OCRVariant:
    name: str
    image: np.ndarray


@dataclass(frozen=True)
class OCRCandidate:
    text: str
    raw_text: str
    confidence: float
    score: float
    variant_name: str
    image_path: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def keep_digits(text: str) -> str:
    return "".join(DIGIT_RE.findall(text or ""))


def digit_text_candidates(raw_text: str, expected_length: Optional[int]) -> List[Tuple[str, float, str]]:
    """Return digit candidates plus narrow live-camera OCR confusable fixes."""
    digits = keep_digits(raw_text)
    candidates: List[Tuple[str, float, str]] = []
    if digits:
        candidates.append((digits, 0.0, ""))

    compact = ALNUM_RE.sub("", raw_text or "").upper()
    if expected_length == 4 and re.fullmatch(r"Q\d{3}", compact):
        corrected = "2" + compact[1:]
        if corrected and corrected != digits:
            candidates.append((corrected, 0.05, "q_as_2"))

    return candidates


def rotate_in_place(image: np.ndarray, angle_degrees: float) -> np.ndarray:
    height, width = image.shape[:2]
    center = (width / 2.0, height / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_degrees, 1.0)
    return cv2.warpAffine(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def normalize_for_recognition(image: np.ndarray, target_height: int = 96) -> np.ndarray:
    height, width = image.shape[:2]
    if height <= 0 or width <= 0:
        raise ValueError("Cannot normalize an empty OCR image.")
    scale = target_height / float(height)
    resized = cv2.resize(
        image,
        (max(int(round(width * scale)), 1), target_height),
        interpolation=cv2.INTER_CUBIC,
    )
    return cv2.copyMakeBorder(resized, 10, 10, 10, 10, cv2.BORDER_REPLICATE)


def enhance_green_channel(image: np.ndarray) -> np.ndarray:
    blue, green, red = cv2.split(image)
    green_score = cv2.subtract(green, cv2.max(red, blue))
    green_score = cv2.normalize(green_score, None, 0, 255, cv2.NORM_MINMAX).astype("uint8")
    return cv2.cvtColor(green_score, cv2.COLOR_GRAY2BGR)


def enhance_gray_contrast(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4)).apply(gray)
    return cv2.cvtColor(clahe, cv2.COLOR_GRAY2BGR)


def sharpen_color(image: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(image, (0, 0), 1.0)
    return cv2.addWeighted(image, 1.8, blurred, -0.8, 0)


def sharpen_gray_contrast(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (0, 0), 1.0)
    sharpened = cv2.addWeighted(gray, 1.8, blurred, -0.8, 0)
    clahe = cv2.createCLAHE(clipLimit=5.0, tileGridSize=(4, 4)).apply(sharpened)
    return cv2.cvtColor(clahe, cv2.COLOR_GRAY2BGR)


def _iter_ocr_variants(
    tag_crop: np.ndarray,
    angles: Sequence[int] = (10, -10, 15, 20, 0, 30),
    vertical_crops: Sequence[Tuple[float, float]] = (
        (0.15, 0.95),
        (0.20, 1.0),
        (0.25, 1.0),
        (0.0, 1.0),
        (0.10, 1.0),
    ),
) -> Iterable[OCRVariant]:
    for angle in angles:
        rotated = rotate_in_place(tag_crop, angle)
        height = rotated.shape[0]
        for y0_frac, y1_frac in vertical_crops:
            y0 = max(min(int(round(height * y0_frac)), height - 1), 0)
            y1 = max(min(int(round(height * y1_frac)), height), y0 + 1)
            crop = rotated[y0:y1, :]
            if crop.size == 0:
                continue
            base_name = f"a{angle}_y{y0_frac:.2f}_{y1_frac:.2f}"
            yield OCRVariant(f"{base_name}_color", normalize_for_recognition(crop))
            yield OCRVariant(f"{base_name}_gray", normalize_for_recognition(enhance_gray_contrast(crop)))
            yield OCRVariant(f"{base_name}_green", normalize_for_recognition(enhance_green_channel(crop)))
            if angle in (10, 15, 20):
                yield OCRVariant(
                    f"{base_name}_sharp",
                    normalize_for_recognition(sharpen_color(crop), target_height=128),
                )
                yield OCRVariant(
                    f"{base_name}_sharp_gray",
                    normalize_for_recognition(sharpen_gray_contrast(crop), target_height=128),
                )


def make_ocr_variants(
    tag_crop: np.ndarray,
    angles: Sequence[int] = (10, -10, 15, 20, 0, 30),
    vertical_crops: Sequence[Tuple[float, float]] = (
        (0.15, 0.95),
        (0.20, 1.0),
        (0.25, 1.0),
        (0.0, 1.0),
        (0.10, 1.0),
    ),
) -> List[OCRVariant]:
    return list(_iter_ocr_variants(tag_crop, angles=angles, vertical_crops=vertical_crops))


def score_candidate(text: str, confidence: float, expected_length: Optional[int]) -> float:
    if not text:
        return -1.0
    length = len(text)
    score = confidence + min(length, 6) * 0.04
    if expected_length:
        score += 0.35 if length == expected_length else -0.12 * abs(length - expected_length)
    return score


def variant_angle_bonus(variant_name: str) -> float:
    angles = [int(match) for match in VARIANT_ANGLE_RE.findall(variant_name or "")]
    if not angles:
        return 0.0

    bonuses: List[float] = []
    for angle in angles:
        if angle < 0:
            bonuses.append(-0.18)
        elif angle in (10, 20, 30):
            bonuses.append(0.06)
        elif angle in (5, 15, 25):
            bonuses.append(0.04)
        else:
            bonuses.append(0.0)
    return sum(bonuses) / float(len(bonuses))


def candidate_selection_score(candidate: OCRCandidate) -> float:
    return candidate.score + variant_angle_bonus(candidate.variant_name) + variant_crop_bonus(candidate.variant_name)


def variant_crop_bonus(variant_name: str) -> float:
    y_values = [float(match) for match in VARIANT_Y_RE.findall(variant_name or "")]
    if not y_values:
        return 0.0

    bonuses: List[float] = []
    for y0 in y_values:
        if 0.14 <= y0 <= 0.16:
            bonuses.append(0.12)
        elif 0.19 <= y0 <= 0.21:
            bonuses.append(0.05)
        elif y0 >= 0.24:
            bonuses.append(-0.20)
        elif y0 < 0.10:
            bonuses.append(-0.05)
        else:
            bonuses.append(0.0)
    return sum(bonuses) / float(len(bonuses))


def select_best_candidate(
    candidates: Sequence[OCRCandidate],
    expected_length: Optional[int],
) -> Optional[OCRCandidate]:
    if not candidates:
        return None

    pool = list(candidates)
    if expected_length:
        exact_length = [candidate for candidate in pool if len(candidate.text) == expected_length]
        if exact_length:
            pool = exact_length
            pool.extend(reconstruct_near_length_candidates(candidates, exact_length, expected_length))
            pool.extend(reconstruct_overlapping_candidates(candidates, expected_length))

    grouped: Dict[str, List[OCRCandidate]] = {}
    for candidate in pool:
        grouped.setdefault(candidate.text, []).append(candidate)

    def candidate_rank(candidate: OCRCandidate) -> Tuple[float, float, int]:
        return candidate_selection_score(candidate), candidate.confidence, len(candidate.text)

    def group_rank(item: Tuple[str, List[OCRCandidate]]) -> Tuple[float, int, float, float, int]:
        text, group = item
        best_in_group = max(group, key=candidate_rank)
        support_bonus = min(max(len(group) - 1, 0), 4) * 0.03
        return (
            candidate_selection_score(best_in_group) + support_bonus,
            len(group),
            candidate_selection_score(best_in_group),
            best_in_group.confidence,
            len(text),
        )

    _, best_group = max(grouped.items(), key=group_rank)
    return max(best_group, key=candidate_rank)


def select_supported_exact_candidate(
    candidates: Sequence[OCRCandidate],
    full_candidates: Sequence[OCRCandidate],
    expected_length: int,
) -> Optional[OCRCandidate]:
    near_length = max(expected_length - 1, 1)
    prefix_candidates = [
        candidate
        for candidate in candidates
        if len(candidate.text) == near_length and candidate.confidence >= 0.55
    ]
    if not prefix_candidates:
        return None

    best: Optional[Tuple[float, OCRCandidate]] = None
    for full_candidate in full_candidates:
        if full_candidate.confidence < 0.50:
            continue
        prefix = full_candidate.text[:near_length]
        support = [candidate for candidate in prefix_candidates if candidate.text == prefix]
        if not support:
            continue
        best_support = max(support, key=lambda item: item.confidence + variant_angle_bonus(item.variant_name))
        score = (
            candidate_selection_score(full_candidate)
            + min(len(support), 3) * 0.08
            + best_support.confidence * 0.10
            + variant_angle_bonus(best_support.variant_name)
        )
        if best is None or score > best[0]:
            best = (score, full_candidate)

    return best[1] if best is not None else None


def reconstruct_near_length_candidates(
    candidates: Sequence[OCRCandidate],
    full_candidates: Sequence[OCRCandidate],
    expected_length: int,
) -> List[OCRCandidate]:
    reconstructed_by_source: Dict[Tuple[str, str], OCRCandidate] = {}
    near_length = max(expected_length - 1, 1)
    short_candidates = [
        candidate
        for candidate in candidates
        if len(candidate.text) == near_length and candidate.confidence >= 0.35
    ]

    for full_candidate in full_candidates:
        if full_candidate.confidence < 0.45:
            continue
        full_text = full_candidate.text
        for short_candidate in short_candidates:
            short_text = short_candidate.text
            for offset in range(0, expected_length - len(short_text) + 1):
                # The low-resolution ESP crops most often lose shape on the
                # leftmost digit. Avoid rewriting interior digits from partial
                # reads, which produced confident but wrong alternatives.
                if offset != 0:
                    continue
                matches = sum(
                    1
                    for index, digit in enumerate(short_text)
                    if full_text[offset + index] == digit
                )
                if matches < len(short_text) - 1:
                    continue

                text = (
                    full_text[:offset]
                    + short_text
                    + full_text[offset + len(short_text) :]
                )
                if text == full_text or len(text) != expected_length:
                    continue

                confidence = min(
                    0.99,
                    ((full_candidate.confidence + short_candidate.confidence) / 2.0)
                    + 0.15 * (matches / float(len(short_text))),
                )
                reconstructed = OCRCandidate(
                    text=text,
                    raw_text=f"{short_candidate.raw_text}+{full_candidate.raw_text}",
                    confidence=confidence,
                    score=score_candidate(text, confidence, expected_length),
                    variant_name=(
                        f"reconstructed:{short_candidate.variant_name}"
                        f"+{full_candidate.variant_name}"
                    ),
                    image_path=short_candidate.image_path,
                )
                key = (text, short_candidate.variant_name)
                previous = reconstructed_by_source.get(key)
                if previous is None or reconstructed.score > previous.score:
                    reconstructed_by_source[key] = reconstructed

    return list(reconstructed_by_source.values())


def reconstruct_overlapping_candidates(
    candidates: Sequence[OCRCandidate],
    expected_length: int,
) -> List[OCRCandidate]:
    if expected_length < 3:
        return []

    part_length = expected_length - 1
    parts = [
        candidate
        for candidate in candidates
        if len(candidate.text) == part_length and candidate.confidence >= 0.40
    ]
    reconstructed_by_text: Dict[str, OCRCandidate] = {}

    for left in parts:
        for right in parts:
            if left is right:
                continue
            for overlap in range(part_length - 1, 0, -1):
                if left.text[-overlap:] != right.text[:overlap]:
                    continue
                text = left.text + right.text[overlap:]
                if len(text) != expected_length:
                    continue

                confidence = min(
                    0.99,
                    ((left.confidence + right.confidence) / 2.0)
                    + 0.22 * (overlap / float(part_length - 1)),
                )
                reconstructed = OCRCandidate(
                    text=text,
                    raw_text=f"{left.raw_text}+{right.raw_text}",
                    confidence=confidence,
                    score=score_candidate(text, confidence, expected_length),
                    variant_name=(
                        f"reconstructed_overlap:{left.variant_name}"
                        f"+{right.variant_name}"
                    ),
                    image_path=left.image_path,
                )
                previous = reconstructed_by_text.get(text)
                if previous is None or candidate_selection_score(reconstructed) > candidate_selection_score(previous):
                    reconstructed_by_text[text] = reconstructed
                break

    return list(reconstructed_by_text.values())


class PaddleDigitRecognizer:
    def __init__(
        self,
        model_name: str = "PP-OCRv5_server_rec",
        model_dir: Optional[str] = None,
        device: str = "cpu",
        expected_length: Optional[int] = None,
        early_stop_confidence: float = DEFAULT_EARLY_STOP_CONFIDENCE,
        max_variants: Optional[int] = DEFAULT_MAX_OCR_VARIANTS,
    ) -> None:
        self.model_name = model_name
        self.model_dir = model_dir
        self.device = device
        self.expected_length = expected_length
        self.early_stop_confidence = early_stop_confidence
        self.max_variants = max_variants
        self._recognizer = None

    def _load(self):
        if self._recognizer is None:
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            from paddleocr import TextRecognition

            if self.model_dir:
                self._recognizer = TextRecognition(
                    model_dir=self.model_dir,
                    device=self.device,
                    enable_mkldnn=False,
                    cpu_threads=1,
                )
            else:
                self._recognizer = TextRecognition(
                    model_name=self.model_name,
                    device=self.device,
                    enable_mkldnn=False,
                    cpu_threads=1,
                )
        return self._recognizer

    def recognize(
        self,
        tag_crop: np.ndarray,
        debug_dir: Optional[Path] = None,
    ) -> Tuple[Optional[OCRCandidate], List[OCRCandidate]]:
        recognizer = self._load()
        candidates: List[OCRCandidate] = []

        if debug_dir is not None:
            debug_dir.mkdir(parents=True, exist_ok=True)

        for index, variant in enumerate(_iter_ocr_variants(tag_crop), start=1):
            if self.max_variants is not None and index > self.max_variants:
                break

            image_path: Optional[Path] = None
            if debug_dir is not None:
                image_path = debug_dir / f"{variant.name}.png"
                cv2.imwrite(str(image_path), variant.image)

            result = recognizer.predict(variant.image)
            if not result:
                continue
            raw_text = str(result[0].get("rec_text", ""))
            confidence = float(result[0].get("rec_score", 0.0))
            text_candidates = digit_text_candidates(raw_text, self.expected_length)
            if not text_candidates:
                continue
            for digits, confidence_penalty, suffix in text_candidates:
                candidate_confidence = max(0.0, confidence - confidence_penalty)
                candidate = OCRCandidate(
                    text=digits,
                    raw_text=raw_text,
                    confidence=candidate_confidence,
                    score=score_candidate(digits, candidate_confidence, self.expected_length),
                    variant_name=f"{variant.name}:{suffix}" if suffix else variant.name,
                    image_path=str(image_path) if image_path is not None else None,
                )
                candidates.append(candidate)
                if (
                    self.expected_length
                    and len(candidate.text) == self.expected_length
                    and candidate.confidence >= self.early_stop_confidence
                ):
                    break
            else:
                continue
            break

        candidates.sort(key=lambda item: (item.score, item.confidence, len(item.text)), reverse=True)
        return select_best_candidate(candidates, self.expected_length), candidates


def write_ocr_debug(best: Optional[OCRCandidate], candidates: Iterable[OCRCandidate], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            {
                "best": best.to_dict() if best else None,
                "candidates": [candidate.to_dict() for candidate in candidates],
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Read digit-only text from a cropped ear tag.")
    parser.add_argument("--image", required=True)
    parser.add_argument("--expected_length", type=int, default=None)
    parser.add_argument("--model_name", default="PP-OCRv5_server_rec")
    parser.add_argument("--model_dir", default=None)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--debug_dir", default="outputs/digit_ocr")
    args = parser.parse_args()

    image_path = Path(args.image)
    tag_crop = cv2.imread(str(image_path))
    if tag_crop is None:
        raise FileNotFoundError(f"Failed to read image: {image_path}")

    recognizer = PaddleDigitRecognizer(
        model_name=args.model_name,
        model_dir=args.model_dir,
        device=args.device,
        expected_length=args.expected_length,
    )
    debug_dir = Path(args.debug_dir)
    best, candidates = recognizer.recognize(tag_crop, debug_dir=debug_dir / "variants")
    write_ocr_debug(best, candidates, debug_dir / "ocr_candidates.json")

    if best is None:
        print(json.dumps({"text": "", "confidence": 0.0, "candidates": []}, indent=2))
        raise SystemExit(1)

    print(
        json.dumps(
            {
                "text": best.text,
                "confidence": best.confidence,
                "score": best.score,
                "variant_name": best.variant_name,
                "raw_text": best.raw_text,
                "debug_json": str(debug_dir / "ocr_candidates.json"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
