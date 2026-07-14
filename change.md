# IDReader Change Log

## 2026-06-01

- Reduced IDReader capture attempts from 2 to 1. The single live ESP32 capture
  is still saved under `idreader/watch/` with a timestamped filename.
- Kept the IDReader process budget below the pipeline's 40-second parallel
  window by counting Bluetooth readiness inside the capture timeout and passing
  the remaining OCR timeout through the `pipeline3` IDReader service path.
- Added a first-use Bluetooth readiness check in `capture_esp_bt.py` for the
  known ESP32 camera MAC (`F4:2D:C9:D1:2E:52`). The check powers BlueZ on,
  trusts/connects the exact ESP32 device when possible, and caches the result
  so retries do not spend extra time on Bluetooth setup.
- Kept the capture socket targeted to the ESP32 MAC, which avoids accidentally
  sending camera commands to other Bluetooth devices paired with the Pi.
- Updated `Desktop/pipeline3/main.py` only in the IDReader integration path:
  the async IDReader call now uses 1 maximum attempt, 1 required match, a
  1-second retry interval, and a 40-second progress estimate.
- Verified the current idreader default still applies the received-image
  orientation correction before OCR: `flip_h_rot270_cw`.
- Confirmed `pipeline3` already runs IDReader in a background thread and later
  patches `meta.json`, `animal_tag`, `cattle_ID`, and the result screen when
  the tag value returns.
- Live `pipeline3` async IDReader test: dispatch returned in `0.005s`, final
  tag `2843` returned in `32.279s`, and the ESP32 image was saved as
  `idreader/watch/capture_20260601_061639_840721.jpg`.
- Final cleanup removed generated cache/output files, old live capture images
  from `watch/`, and the top-level evaluation dataset folder `test/`. Runtime
  files, models, firmware, scripts, and the `.venv311` environment were kept so
  the live pipeline still works on this Pi.
