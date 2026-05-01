from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

import cv2
import numpy as np
from ultralytics import YOLO

RotationName = str
BBox = Tuple[int, int, int, int]

ROTATION_SEQUENCE: Tuple[RotationName, ...] = ("orig", "rot90", "rot180", "rot270")


@dataclass(frozen=True)
class TagDetection:
    rotation: RotationName
    confidence: float
    selection_score: float
    bbox_original_xyxy: BBox
    bbox_oriented_xyxy: BBox
    source_size: Tuple[int, int]
    oriented_size: Tuple[int, int]

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def load_detector(weights: str) -> YOLO:
    return YOLO(weights)


def read_image(image_path: Path) -> np.ndarray:
    image = cv2.imread(str(image_path))
    if image is None:
        raise FileNotFoundError(f"Failed to read image: {image_path}")
    return image


def rotate_image(image: np.ndarray, rotation: RotationName) -> np.ndarray:
    if rotation in ("orig", "green_panel"):
        return image
    if rotation == "rot90":
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    if rotation == "rot180":
        return cv2.rotate(image, cv2.ROTATE_180)
    if rotation == "rot270":
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    raise ValueError(f"Unsupported rotation: {rotation}")


def clip_bbox(x1: float, y1: float, x2: float, y2: float, width: int, height: int) -> Optional[BBox]:
    x1_i = max(int(round(x1)), 0)
    y1_i = max(int(round(y1)), 0)
    x2_i = min(int(round(x2)), width - 1)
    y2_i = min(int(round(y2)), height - 1)
    if x2_i <= x1_i or y2_i <= y1_i:
        return None
    return (x1_i, y1_i, x2_i, y2_i)


def inverse_rotate_point(
    x: float,
    y: float,
    rotation: RotationName,
    original_width: int,
    original_height: int,
) -> Tuple[float, float]:
    if rotation == "orig":
        return x, y
    if rotation == "rot90":
        return y, (original_height - 1) - x
    if rotation == "rot180":
        return (original_width - 1) - x, (original_height - 1) - y
    if rotation == "rot270":
        return (original_width - 1) - y, x
    raise ValueError(f"Unsupported rotation: {rotation}")


def map_bbox_to_original(
    bbox: BBox,
    rotation: RotationName,
    original_width: int,
    original_height: int,
) -> BBox:
    x1, y1, x2, y2 = bbox
    corners = (
        (x1, y1),
        (x2, y1),
        (x2, y2),
        (x1, y2),
    )
    mapped = [
        inverse_rotate_point(
            float(px),
            float(py),
            rotation=rotation,
            original_width=original_width,
            original_height=original_height,
        )
        for px, py in corners
    ]
    xs = [pt[0] for pt in mapped]
    ys = [pt[1] for pt in mapped]
    mapped_bbox = clip_bbox(
        min(xs),
        min(ys),
        max(xs),
        max(ys),
        width=original_width,
        height=original_height,
    )
    if mapped_bbox is None:
        raise ValueError("Mapped bbox is invalid after inverse rotation.")
    return mapped_bbox


def detection_selection_score(
    bbox: BBox,
    confidence: float,
    image_width: int,
    image_height: int,
) -> float:
    x1, y1, x2, y2 = bbox
    area_ratio = ((x2 - x1) * (y2 - y1)) / float(max(image_width * image_height, 1))
    edge_margin = max(4, int(min(image_width, image_height) * 0.015))
    touches_edge = (
        x1 <= edge_margin
        or y1 <= edge_margin
        or x2 >= (image_width - 1 - edge_margin)
        or y2 >= (image_height - 1 - edge_margin)
    )
    return confidence + min(area_ratio, 0.05) - (0.10 if touches_edge else 0.0)


def locate_best_tag(
    image: np.ndarray,
    model: YOLO,
    min_conf: float = 0.25,
    rotations: Iterable[RotationName] = ROTATION_SEQUENCE,
) -> Optional[TagDetection]:
    original_height, original_width = image.shape[:2]
    best_detection: Optional[TagDetection] = None

    for rotation in rotations:
        oriented = rotate_image(image, rotation)
        oriented_height, oriented_width = oriented.shape[:2]
        result = model.predict(source=oriented, conf=min_conf, save=False, verbose=False)[0]
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            continue

        for raw_xyxy, raw_conf in zip(
            boxes.xyxy.cpu().numpy().tolist(),
            boxes.conf.cpu().numpy().tolist(),
        ):
            oriented_bbox = clip_bbox(
                raw_xyxy[0],
                raw_xyxy[1],
                raw_xyxy[2],
                raw_xyxy[3],
                width=oriented_width,
                height=oriented_height,
            )
            if oriented_bbox is None:
                continue

            original_bbox = map_bbox_to_original(
                oriented_bbox,
                rotation=rotation,
                original_width=original_width,
                original_height=original_height,
            )
            score = detection_selection_score(
                oriented_bbox,
                confidence=float(raw_conf),
                image_width=oriented_width,
                image_height=oriented_height,
            )
            candidate = TagDetection(
                rotation=rotation,
                confidence=float(raw_conf),
                selection_score=score,
                bbox_original_xyxy=original_bbox,
                bbox_oriented_xyxy=oriented_bbox,
                source_size=(original_width, original_height),
                oriented_size=(oriented_width, oriented_height),
            )
            if best_detection is None:
                best_detection = candidate
                continue
            if (candidate.selection_score, candidate.confidence) > (
                best_detection.selection_score,
                best_detection.confidence,
            ):
                best_detection = candidate

    return best_detection


def extract_best_tag_crop(
    image: np.ndarray,
    model: YOLO,
    min_conf: float = 0.25,
    rotations: Iterable[RotationName] = ROTATION_SEQUENCE,
) -> Tuple[Optional[TagDetection], Optional[np.ndarray]]:
    detection = locate_best_tag(
        image=image,
        model=model,
        min_conf=min_conf,
        rotations=rotations,
    )
    if detection is None:
        return None, None
    oriented = rotate_image(image, detection.rotation)
    crop = crop_bbox(oriented, detection.bbox_oriented_xyxy)
    return detection, crop


def extract_green_panel_tag_crop(
    image: np.ndarray,
    min_green_area: float = 150.0,
) -> Tuple[Optional[TagDetection], Optional[np.ndarray]]:
    """Locate the ESP test label by its green panels when YOLO misses the tag.

    The live SVGA image can be too blurred for the ear-tag detector, but the
    test label still has two adjacent green panels. This fallback finds those
    panels, expands left to include the white number area, and returns a crop
    for OCR/debug output.
    """
    height, width = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(
        hsv,
        np.array([35, 25, 30], dtype=np.uint8),
        np.array([95, 190, 190], dtype=np.uint8),
    )
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    boxes = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < min_green_area:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if w < 8 or h < 12:
            continue
        boxes.append((x, y, x + w, y + h, area))

    best: Optional[Tuple[float, BBox]] = None
    for index, left in enumerate(boxes):
        lx1, ly1, lx2, ly2, larea = left
        for right in boxes[index + 1 :]:
            rx1, ry1, rx2, ry2, rarea = right
            same_row = abs(((ly1 + ly2) / 2.0) - ((ry1 + ry2) / 2.0)) < max(
                ly2 - ly1,
                ry2 - ry1,
            )
            close = abs(rx1 - lx2) < max(width * 0.10, 80) or abs(lx1 - rx2) < max(width * 0.10, 80)
            if not same_row or not close:
                continue
            x1 = min(lx1, rx1)
            y1 = min(ly1, ry1)
            x2 = max(lx2, rx2)
            y2 = max(ly2, ry2)
            panel_width = x2 - x1
            panel_height = y2 - y1
            expanded = clip_bbox(
                x1 - panel_width * 1.35,
                y1 - panel_height * 0.75,
                x2 + panel_width * 0.40,
                y2 + panel_height * 0.75,
                width=width,
                height=height,
            )
            if expanded is None:
                continue
            score = larea + rarea + panel_width * panel_height * 0.02
            if best is None or score > best[0]:
                best = (score, expanded)

    if best is None:
        return None, None

    _, bbox = best
    crop = crop_bbox(image, bbox)
    detection = TagDetection(
        rotation="green_panel",
        confidence=0.50,
        selection_score=0.50,
        bbox_original_xyxy=bbox,
        bbox_oriented_xyxy=bbox,
        source_size=(width, height),
        oriented_size=(width, height),
    )
    return detection, crop


def crop_bbox(image: np.ndarray, bbox: BBox) -> np.ndarray:
    x1, y1, x2, y2 = bbox
    return image[y1:y2, x1:x2].copy()


def draw_bbox(image: np.ndarray, bbox: BBox, label: str) -> np.ndarray:
    canvas = image.copy()
    x1, y1, x2, y2 = bbox
    cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 255, 0), 2)
    cv2.putText(
        canvas,
        label,
        (x1, max(20, y1 - 8)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (0, 255, 0),
        2,
        cv2.LINE_AA,
    )
    return canvas


def save_detection_outputs(
    image_path: Path,
    image: np.ndarray,
    detection: TagDetection,
    output_dir: Path,
) -> Dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    oriented = rotate_image(image, detection.rotation)
    crop = crop_bbox(oriented, detection.bbox_oriented_xyxy)

    crop_path = output_dir / f"{image_path.stem}_tag.png"
    metadata_path = output_dir / f"{image_path.stem}_tag.json"
    original_annotated_path = output_dir / f"{image_path.stem}_annotated_original.jpg"
    oriented_annotated_path = output_dir / f"{image_path.stem}_annotated_oriented.jpg"

    cv2.imwrite(str(crop_path), crop)
    cv2.imwrite(
        str(original_annotated_path),
        draw_bbox(
            image,
            detection.bbox_original_xyxy,
            label=f"tag {detection.confidence:.2f} ({detection.rotation})",
        ),
    )
    cv2.imwrite(
        str(oriented_annotated_path),
        draw_bbox(
            oriented,
            detection.bbox_oriented_xyxy,
            label=f"tag {detection.confidence:.2f}",
        ),
    )
    metadata_path.write_text(
        json.dumps(
            {
                "image_path": str(image_path),
                "crop_path": str(crop_path),
                "annotated_original_path": str(original_annotated_path),
                "annotated_oriented_path": str(oriented_annotated_path),
                **detection.to_dict(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "crop_path": str(crop_path),
        "metadata_path": str(metadata_path),
        "annotated_original_path": str(original_annotated_path),
        "annotated_oriented_path": str(oriented_annotated_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Locate and crop the best cattle ear tag in an image.")
    parser.add_argument("--weights", default="models/ear_tag_detector.pt")
    parser.add_argument("--image", required=True)
    parser.add_argument("--out_dir", default="outputs/tag_locator")
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument(
        "--no_rotation_search",
        action="store_true",
        help="Only run detection on the original orientation.",
    )
    args = parser.parse_args()

    image_path = Path(args.image)
    image = read_image(image_path)
    model = load_detector(args.weights)
    rotations = ("orig",) if args.no_rotation_search else ROTATION_SEQUENCE
    detection = locate_best_tag(image=image, model=model, min_conf=args.conf, rotations=rotations)

    if detection is None:
        print("No tag found.")
        raise SystemExit(1)

    outputs = save_detection_outputs(
        image_path=image_path,
        image=image,
        detection=detection,
        output_dir=Path(args.out_dir),
    )
    print(json.dumps({"detection": detection.to_dict(), "outputs": outputs}, indent=2))


if __name__ == "__main__":
    main()
