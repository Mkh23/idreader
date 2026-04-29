# ID Reader Bluetooth Camera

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
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size XGA --quality 4 --timeout 180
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
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size XGA --quality 4 --timeout 180
```

### 10. If The ESP MAC Changes

If you flash a different ESP board later, open its serial monitor and update the MAC in the capture command.

You can also try name-based discovery:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --size XGA --quality 4 --timeout 180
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
- Highest stable tested capture: `XGA` (`1024x768`)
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
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size XGA --quality 4 --timeout 180
```

This is the recommended command for your current hardware because it is the highest stable quality that was verified.

If you want a smaller and faster image:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size VGA --quality 4 --timeout 120
```

If you want to try automatic discovery by name instead of passing the MAC:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --size XGA --quality 4 --timeout 180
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
- `SIZE XGA`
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
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size XGA --quality 4 --timeout 180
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
- On this hardware, the highest stable tested setting is `--size XGA --quality 4`.
- `QSXGA`, `QXGA`, `UXGA`, and `SXGA` were tested, but capture failed with `ERR CAPTURE`.
- `VGA` is faster, but `XGA` is better when you need downstream feature extraction.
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

1. `VGA` capture succeeded
2. `XGA --quality 4` capture succeeded
3. saved JPEGs were verified on disk

Current recommended command:

```bash
cd /home/pi/idreader
sudo ./capture_esp_bt.py --mac F4:2D:C9:D1:2E:52 --size XGA --quality 4 --timeout 180
```
