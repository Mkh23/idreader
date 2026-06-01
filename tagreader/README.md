# tagreader

Runtime package for cattle ear-tag reading on a Raspberry Pi or another edge machine.

The pipeline is:

1. load a photo,
2. detect the ear tag with `models/ear_tag_detector.pt`,
3. crop and normalize the tag,
4. read digit-only text with PaddleOCR `PP-OCRv5_server_rec`,
5. write JSON plus debug crop/annotation files.

## Contents

- `src/tag_locator.py`: tag detection and crop logic.
- `src/digit_ocr.py`: digit-only OCR and preprocessing variants.
- `src/read_tag_image.py`: full image-to-digits pipeline.
- `models/ear_tag_detector.pt`: YOLO ear-tag detector.
- `models/PP-OCRv5_server_rec/`: bundled PaddleOCR recognition model.
- `run_read_tag.sh`: Linux/Raspberry Pi runner.
- `run_read_tag.ps1`: Windows runner.
- `test/`: sample image.

## Raspberry Pi Setup

Use a 64-bit Raspberry Pi OS image.

```bash
cd tagreader
chmod +x setup_pi.sh run_read_tag.sh
./setup_pi.sh
source .venv/bin/activate
```

If `paddlepaddle` fails to install on the Pi, install the PaddlePaddle wheel recommended for your Pi OS and Python version first, then rerun:

```bash
python -m pip install -r requirements.txt
```

## Run

```bash
./run_read_tag.sh test/capture_20260428_231339_332171.jpg outputs
```

Expected result for the included test image:

```text
digits: 2850
```

The live ESP reference capture is also included as a regression fixture:

```bash
./run_read_tag.sh test/capture_20260430_233242_988386_3338.jpg outputs/live_3338
```

Expected result:

```text
digits: 3338
```

Run both checks with:

```bash
./run_regression_tests.sh
```

The command writes:

- `outputs/<image>_result.json`
- `outputs/<image>_tag.png`
- `outputs/<image>_annotated.jpg`
- `outputs/<image>_ocr_candidates.json`
- OCR variant images under `outputs/<image>_ocr_variants/`

For faster live runs where only the JSON result is needed, pass
`--no_debug_images` through `src/read_tag_image.py`. The top-level
`read_tag_id()` pipeline uses this mode automatically.

## Direct Python Usage

```python
from pathlib import Path
from src.read_tag_image import read_tag_digits

result = read_tag_digits(
    image_path=Path("test/capture_20260428_231339_332171.jpg"),
    detector_weights="models/ear_tag_detector.pt",
    ocr_model_dir="models/PP-OCRv5_server_rec",
    expected_length=4,
)
print(result.digits)
```

## Notes

- The active OCR path is digit-only. It deliberately strips non-digit characters.
- `expected_length=4` is used by default because the current tags are four digits.
- OCR now tries a bounded, prioritized variant list and stops early after a strong exact-length read, keeping the top-level Pi pipeline under the 40 second process budget.
- The bundled server recognizer is more accurate on the current night image than the mobile recognizer, but it is heavier. If Pi speed is too slow, test `PP-OCRv5_mobile_rec` later.
- Training data, old experiments, large archives, and generated runs are not included in this deployment folder.
