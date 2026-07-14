# ID Reader

Note: this README documents the older ESP32 OV5640 reader. For the newer
Raspberry Pi Bluetooth reader, see `NEW_IDREADER_README.md`.

This project captures an image from an ESP32 OV5640 camera over Classic Bluetooth,
reads the cattle ear-tag number in the image with the bundled `tagreader`, and
returns a confirmed four-digit tag ID.

The main callable function is:

```python
from idreader import read_tag_id

tag_id = read_tag_id()
print(tag_id)
```

By default it captures 1 timestamped image in `idreader/watch/` and returns the
first valid four-digit tag read. The live pipeline is capped to a roughly 38
second runtime budget on this Pi so the process stays under 40 seconds. If no
tag number can be read inside that budget, it returns:

```text
0000
```

## Full Pipeline

1. The Pi connects to the ESP over Classic Bluetooth RFCOMM.
2. The Pi sends `PING`, `SIZE SVGA`, `QUALITY 4`, and `SNAP`.
3. The ESP captures a JPEG and streams it back over Bluetooth.
4. The Pi stores the image in `idreader/watch/`.
5. The pipeline applies the configured orientation correction.
6. `tagreader` detects the ear tag, crops it, and runs digit-only OCR.
7. `idreader_main.read_tag_id()` returns after that single capture is processed.

## Main Files

- `idreader_main.py`: final capture + OCR confirmation pipeline.
- `capture_esp_bt.py`: Pi-side ESP32 Bluetooth capture helper.
- `ESP_IDreader_cam_bt.ino`: ESP firmware for the OV5640 camera module.
- `tagreader/`: bundled tag detection and OCR package.
- `watch/`: captured JPEG files.

## Install Requirements

The camera capture code uses Python standard libraries plus Raspberry Pi
Bluetooth tools. The tag reader has its own Python requirements.

```bash
cd /home/pi/idreader/tagreader
chmod +x setup_pi.sh run_read_tag.sh
./setup_pi.sh
```

The setup script installs a managed Python 3.11 runtime through `uv` and creates:

```text
/home/pi/idreader/tagreader/.venv311
```

This matters on the current Pi because system Python 3.13 can open Bluetooth
RFCOMM sockets, but PaddleOCR is stable in the Python 3.11 tagreader venv.

## Test The Tag Reader Only

The included sample image should read tag `2850`:

```bash
cd /home/pi/idreader/tagreader
./run_read_tag.sh test/capture_20260428_231339_332171.jpg outputs/test_run
```

Expected output includes:

```text
"digits": "2850"
```

## Run The Full ID Reader

Because Bluetooth RFCOMM sockets often require elevated permissions on the Pi,
run the full pipeline with `sudo` unless your user has been granted Bluetooth
socket permissions:

```bash
cd /home/pi/idreader
sudo python3 idreader_main.py
```

For the current hardware, the defaults are:

- Bluetooth MAC: `F4:2D:C9:D1:2E:52`
- Capture size: `SVGA`
- JPEG quality: `4`
- Capture timeout: `180`
- Attempts: `1` maximum
- Match requirement: `1` valid read
- Interval between attempts: `1` second
- Total process budget: about `38` seconds
- Image transform: `flip_h_rot270_cw`

Override them from the command line if needed:

```bash
sudo python3 idreader_main.py \
  --mac F4:2D:C9:D1:2E:52 \
  --size SVGA \
  --quality 4 \
  --timeout 180 \
  --interval 1 \
  --max-attempts 1 \
  --required-matches 1 \
  --image-transform flip_h_rot270_cw
```

## Use From Another Python File

Run the calling program with system Python so Bluetooth capture has RFCOMM socket
support. `idreader_main.py` automatically calls tagreader through
`tagreader/.venv311/bin/python`.

```python
from idreader import read_tag_id

tag_id = read_tag_id()

if tag_id == "0000":
    print("No confirmed tag found")
else:
    print(f"Confirmed tag: {tag_id}")
```

You can also pass explicit settings:

```python
tag_id = read_tag_id(
    mac="F4:2D:C9:D1:2E:52",
    size="SVGA",
    quality=4,
    timeout=180,
    interval_seconds=1,
    max_attempts=2,
    required_matches=1,
    image_transform="flip_h_rot270_cw",
)
```

The package is registered on this Pi as `idreader`, so the import works from
outside `/home/pi/idreader` too. For example:

```bash
cd /tmp
sudo python3 -c "from idreader import read_tag_id; print(read_tag_id())"
```

Debug files from OCR are written under:

```text
/home/pi/idreader/tagreader/outputs/idreader_pipeline/
```

The live `read_tag_id()` path skips bulky OCR variant image dumps by default to
keep runtime and disk use down. Direct tagreader debugging still writes those
images unless `--no_debug_images` is passed.

Captured source images are written under:

```text
/home/pi/idreader/watch/
```

## Image Orientation

The current live ESP32 image appears mirrored and rotated before OCR. The full
pipeline defaults to:

```text
flip_h_rot270_cw
```

That means the image is flipped horizontally, then rotated 270 degrees clockwise.
This was the best transform in the latest live orientation sweep.

Available transform names are:

```text
none
flip_h
flip_v
flip_both
rot90_cw
rot180
rot270_cw
flip_h_rot90_cw
flip_h_rot180
flip_h_rot270_cw
```

To read an already-captured image without changing it:

```python
from idreader import analyze_tag_image

tag_id = analyze_tag_image("/home/pi/idreader/tagreader/test/capture_20260428_231339_332171.jpg")
```

To read an already-captured live ESP32 image with the orientation correction:

```python
from idreader import analyze_tag_image

tag_id = analyze_tag_image(
    "/home/pi/idreader/watch/capture_20260428_231339_332171.jpg",
    image_transform="flip_h_rot270_cw",
)
```

For tagreader-only shell tests:

```bash
cd /home/pi/idreader/tagreader
IMAGE_TRANSFORM=flip_h_rot270_cw ./run_read_tag.sh /home/pi/idreader/watch/capture_20260428_231339_332171.jpg outputs/oriented_test
```

## Current Test Status

The current environment is aligned:

- `tagreader/.venv311` uses Python `3.11.15`
- tagreader requirements pass `uv pip check`
- the bundled sample image returns `2850` with `image_transform="none"` in about 9 seconds
- the bundled live reference image returns `3338` in about 5 seconds
- the two-image tagreader regression suite completes in about 14 seconds
- the default live reader accepts one valid OCR result, tries at most 2 captures, and budgets about 38 seconds
- the added cow detection test images are already covered by the current detector: 75/75 labeled tags matched at IoU >= 0.50
- the corrected XGA image reads `2850` with `image_transform="flip_h_rot270_cw"`
- live SVGA capture works on the currently running ESP firmware
- the full live two-capture confirmation returned `2850`
- XGA still returns `ERR CAPTURE` until the updated ESP firmware is uploaded

Important runtime split:

- Use system `python3` for `idreader_main.py` because it supports Bluetooth RFCOMM sockets.
- Use `tagreader/.venv311` for OCR; this is selected automatically by the pipeline.

## Bluetooth Camera Details

This project runs on the Raspberry Pi 5 and an ESP camera module with an OV5640 sensor.

Flow:

1. The Pi connects to the ESP over Classic Bluetooth RFCOMM.
2. The Pi sends a command such as `PING`, `SIZE VGA`, or `SNAP`.
3. The ESP captures a JPEG and streams it back over Bluetooth.
4. The Pi stores the image in `idreader/watch/`.

## Repo Layout

- `ESP_IDreader_cam_bt.ino`: ESP firmware for the OV5640 camera module.
- `capture_esp_bt.py`: Pi-side capture script.
- `watch/`: saved JPEG files.

## Set Up On A New Raspberry Pi

Use these steps when moving this project to a different Raspberry Pi.

### 1. Copy The Project

Copy the `idreader` folder onto the new Pi so you have:

```text
/home/pi/idreader
```

### 2. Check Required Tools

On the new Pi, make sure these commands exist:

```bash
python3 --version
bluetoothctl --version
rfcomm -h
```

If needed, install Bluetooth tools:

```bash
sudo apt update
sudo apt install -y bluez python3
```

### 3. Make Sure Bluetooth Is Enabled

Check the Bluetooth service:

```bash
sudo systemctl status bluetooth
```

If it is not running, start and enable it:

```bash
sudo systemctl enable bluetooth
sudo systemctl start bluetooth
```

Check that the Pi Bluetooth adapter is available:

```bash
bluetoothctl show
```

### 4. Make The Capture Script Executable

Run:

```bash
cd /home/pi/idreader
chmod +x capture_esp_bt.py
mkdir -p watch
```

### 5. Upload The ESP Firmware

Flash the ESP with:

```text
ESP_IDreader_cam_bt.ino
```

After boot, open the serial monitor at `115200` and confirm output like:

```text
Booting ESP32 OV5640 Bluetooth camera...
Bluetooth started.
Device name: ESP32_OV5640_CAM
Bluetooth MAC: F4:2D:C9:D1:2E:52
PIN code: 1234
```

### 6. Pair The New Pi With The ESP

On the new Pi:

```bash
bluetoothctl
```

Then run:

```text
scan on
pair F4:2D:C9:D1:2E:52
trust F4:2D:C9:D1:2E:52
connect F4:2D:C9:D1:2E:52
scan off
exit
```

If a PIN is requested, use:

```text
1234
```

### 7. Run A First Test Capture

Run the verified working command:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size SVGA --quality 4 --timeout 180
```

### 8. Confirm The Image Was Saved

Check:

```bash
ls -lh /home/pi/idreader/watch
file /home/pi/idreader/watch/*.jpg
```

### 9. Normal Usage After Setup

After the new Pi has been set up once, capture images with:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size SVGA --quality 4 --timeout 180
```

### 10. If The ESP MAC Changes

If you flash a different ESP board later, open its serial monitor and update the MAC in the capture command.

You can also try name-based discovery:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --size SVGA --quality 4 --timeout 180
```

## Current Status

The full Bluetooth capture flow is working on this hardware:

1. Pi sends Bluetooth commands to the ESP32 camera
2. ESP32 captures a JPEG
3. ESP32 sends the JPEG back to the Pi
4. Pi saves the file into `idreader/watch/`

Verified stable capture on this setup:

- Bluetooth MAC: `F4:2D:C9:D1:2E:52`
- Sensor: `OV5640`
- Current live capture size: `SVGA` (`800x600`)
- Best working JPEG quality: `4`

Tested but not stable on this setup:

- `SXGA`
- `UXGA`
- `QXGA`
- `QSXGA`

Those larger sizes were accepted by the ESP command parser, but live capture returned `ERR CAPTURE`.

## ESP Firmware

The sketch expects:

- Bluetooth name: `ESP32_OV5640_CAM`
- Bluetooth PIN: `1234`
- Commands: `PING`, `INFO`, `SIZE QVGA|VGA|SVGA|XGA|SXGA|UXGA|QXGA|QSXGA`, `QUALITY 4..63`, `SNAP`

Important:

- Upload the current version of `ESP_IDreader_cam_bt.ino` before testing from the Pi.
- The updated sketch now prints the ESP Bluetooth MAC address to the serial monitor on boot.
- The updated sketch also forces Bluetooth into connectable and discoverable mode.

## Pi Requirements

The Raspberry Pi needs:

- `python3`
- `bluetoothctl`
- `hcitool`
- Bluetooth enabled on the Pi

## Pairing The ESP

After uploading the ESP sketch and rebooting the module:

1. Open the ESP serial monitor and note the printed `Bluetooth MAC`.
2. On the Pi, start Bluetooth control:

```bash
bluetoothctl
```

3. In `bluetoothctl`, run:

```text
scan on
pair AA:BB:CC:DD:EE:FF
trust AA:BB:CC:DD:EE:FF
connect AA:BB:CC:DD:EE:FF
scan off
exit
```

Use the PIN `1234` if prompted.

## Capture A Photo From The Pi Shell

Yes, image capture is done from a shell command on the Raspberry Pi.

Open a terminal on the Pi and run:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size SVGA --quality 4 --timeout 180
```

This is the recommended command for your current hardware because SVGA is the
highest live capture size currently returning images from the ESP.

If you need a smaller image for Bluetooth debugging:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size VGA --quality 4 --timeout 180
```

If you want to try automatic discovery by name instead of passing the MAC:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --size SVGA --quality 4 --timeout 180
```

## What The Command Does

The Pi script does this automatically:

1. Connects to the ESP over Bluetooth RFCOMM
2. Sends `PING`
3. Sends `SIZE ...`
4. Sends `QUALITY ...`
5. Sends `SNAP`
6. Receives the JPEG
7. Saves it into `watch/`

## Output Folder

Captured images are stored here:

```text
/home/pi/idreader/watch/
```

Example saved file:

```text
/home/pi/idreader/watch/capture_20260316_152752.jpg
```

## Capture A Photo Manually

If you want to send commands manually for debugging, the command flow is:

- `PING`
- `SIZE SVGA`
- `QUALITY 4`
- `SNAP`

The normal and easiest method is still the shell command with `capture_esp_bt.py`.

## Command Reference

Pi-side options:

- `--mac <MAC>`: use a specific Bluetooth MAC
- `--size <SIZE>`: one of `QVGA`, `VGA`, `SVGA`, `XGA`, `SXGA`, `UXGA`, `QXGA`, `QSXGA`
- `--quality <4-63>`: lower means better JPEG quality
- `--timeout <seconds>`: increase this for slower captures

Working example:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size SVGA --quality 4 --timeout 180
```

## Older Generic Examples

Run:

```bash
cd /home/pi/idreader
./capture_esp_bt.py --mac AA:BB:CC:DD:EE:FF --size XGA --quality 6
```

If the Pi reports `Permission denied` when opening the Bluetooth RFCOMM socket, run the capture command with `sudo`:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac AA:BB:CC:DD:EE:FF --size XGA --quality 6
```

If the ESP is discoverable by name, you can also try:

```bash
cd /home/pi/idreader
./capture_esp_bt.py --size VGA
```

Saved images will appear in:

```text
/home/pi/idreader/watch/
```

## Notes

- `QUALITY` uses the ESP camera scale where lower numbers mean better JPEG quality.
- On this hardware, live SVGA capture reads `2850` after the orientation and OCR-candidate correction.
- If XGA returns `ERR CAPTURE`, upload the current ESP firmware; the older running firmware initialized the camera at VGA and did not allocate enough buffer space for XGA.
- `QSXGA`, `QXGA`, `UXGA`, and `SXGA` were tested, but capture failed with `ERR CAPTURE`.
- `VGA` is too blurry for this tag. `SVGA` is the current working default.
- The updated ESP tuning enables automatic white balance, exposure control, gamma correction, and lens correction to reduce green tint and make colors look more natural.
- The Pi script validates the `PING` reply before requesting an image.
- The ESP sends a binary header with the JPEG size and dimensions before the image bytes.

## Current Test Status

Local Pi-side validation completed:

- `capture_esp_bt.py` compiles successfully with `python3 -m py_compile`
- the script help output works
- the `watch/` directory has been created

Live hardware capture has been confirmed from this Pi session.

Verified captures:

1. XGA test image with `flip_h_rot270_cw` reads `2850`
2. tagreader sample image still reads `2850`
3. live SVGA single-capture pipeline returned `2850`
4. final default live run returned `2850` after two matching `2850` reads within 5 attempts
5. live XGA currently returns `ERR CAPTURE` until the updated ESP firmware is uploaded

Current recommended command:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size SVGA --quality 4 --timeout 180
```
