# New IDReader Bluetooth Notes

Last updated: 2026-07-08

This file tracks the newer ID reader, which is a separate Raspberry Pi running
`idreader_pi`. It is different from the older ESP32 OV5640 reader documented in
`README.md`.

## Active CTI2 Pipeline

The live scanner app is running from:

```text
/home/pi/Desktop/pipeline3
```

The CTI2-side Bluetooth client is:

```text
/home/pi/Desktop/pipeline3/idreader_bt.py
```

The configured reader address is:

```text
IDREADER_BT_MAC = 88:A2:9E:0D:E8:B6
IDREADER_BT_CHANNEL = 1
```

The expected protocol is one JSON line over Bluetooth RFCOMM channel 1:

```json
{"command":"ping"}
```

or:

```json
{"command":"read_id","expected_length":4,"max_photos":10,"required_support":3}
```

## Bluetooth Devices

Known reader devices on CTI2:

```text
Old ESP32 reader:
  Name: ESP32_OV5640_CAM
  MAC:  F4:2D:C9:D1:2E:52
  Role: old camera capture path in /home/pi/idreader

New Raspberry Pi reader:
  Name: idreader
  MAC:  88:A2:9E:0D:E8:B6
  Role: new remote idreader_pi service
```

## CTI2 Bluetooth Interfaces

CTI2 has multiple Bluetooth interfaces:

```text
2C:CF:67:F0:8F:FF  CTI2 #1  default BlueZ controller
20:E1:5D:68:30:4E  CTI2 #2  visible in bluetoothctl
B8:FB:B3:76:9E:B5  hci2 / TP-Link UB500 Adapter
```

Current important state from the 2026-07-08 read-only CTI2 check:

```text
hci0 / 2C:CF:67:F0:8F:FF -> CTI2 #1, default controller
hci1 / 20:E1:5D:68:30:4E -> CTI2 #2, HR0/handheld side
hci2 / B8:FB:B3:76:9E:B5 -> CTI2 #3, configured IDReader adapter

88:A2:9E:0D:E8:B6 / idreader:
  Active BlueZ info record is on hci2 as a known/trusted device
  Paired: no
  Bonded: no
  Trusted: yes
  Connected: no
  No [LinkKey] section currently stored
```

Evidence on CTI2:

```text
/var/lib/bluetooth/B8:FB:B3:76:9E:B5/88:A2:9E:0D:E8:B6/info
```

currently contains only the `[General]` trusted record for the new reader. The
older successful state had a `[LinkKey]` here, but that key is not present as of
the 2026-07-08 check.

The default controller record:

```text
/var/lib/bluetooth/2C:CF:67:F0:8F:FF/88:A2:9E:0D:E8:B6/info
```

does not contain an active paired device record for the new reader. BlueZ
reports this on the configured hci2 reader adapter:

```text
Paired: no
Bonded: no
Trusted: yes
```

## Target Adapter Layout

The intended reader adapter is the TP-Link adapter:

```text
B8:FB:B3:76:9E:B5 / hci2 -> idreader camera Pi 88:A2:9E:0D:E8:B6
```

`flicd` must not own the IDReader adapter. The current live CTI2 pipeline
configuration in `/home/pi/Desktop/pipeline3/start.sh` uses:

```bash
export IDREADER_BT_HCI=hci2
export IDREADER_BT_MAC=88:A2:9E:0D:E8:B6
export FLIC_HCI_DEV=hci0
```

and passes those environment variables through the final `sudo` launch of
`main.py`. In the older 2026-07-07 successful test, reader replies showed the
peer as:

```text
('B8:FB:B3:76:9E:B5', 1)
```

If IDReader Bluetooth starts timing out again, first check:

```bash
pgrep -a flicd
journalctl -u flic-pipeline.service --since '10 minutes ago' --no-pager | grep -Ei 'IDReader|FLIC|heartbeat'
```

The expected healthy runtime state is that the reader is paired/bonded on hci2
and the pipeline heartbeat reports `idreader=ready`.

The 2026-07-08 check found `flic-pipeline.service` inactive and no active HCI
connections. The last pipeline heartbeat before shutdown reported:

```text
idreader=OFFLINE ocr=unreachable
```

## Pairing Notes

Pairing from CTI2 default adapter `2C:CF:67:F0:8F:FF` reached the reader but
failed with:

```text
Failed to pair: org.bluez.Error.AuthenticationFailed
```

That was acceptable for the 2026-07-07 working setup because the reader was
paired/bonded on the TP-Link adapter `B8:FB:B3:76:9E:B5`. As of the 2026-07-08
check, that bond is not currently present on CTI2.

CTI2 has an auto-accept pairing agent:

```text
flic-idreader-bt-agent.service
ExecStart=/usr/bin/bt-agent -c NoInputNoOutput
```

Check it with:

```bash
systemctl status flic-idreader-bt-agent.service
```

The intended pairing flow is:

```text
1. On CTI2: keep flic-idreader-bt-agent.service running.
2. On CTI2: get the camera adapter address with:
   bash /home/pi/Desktop/pipeline3/scripts/show_cti2_bt_address.sh hci2
3. On the idreader Pi: pair and trust that CTI2 hci2 address:
   bluetoothctl pair B8:FB:B3:76:9E:B5
   bluetoothctl trust B8:FB:B3:76:9E:B5
4. Back on CTI2: verify the idreader record shows Paired: yes or Bonded: yes.
5. Test the JSON RFCOMM ping from CTI2.
```

Normal pipeline startup should not try to pair the IDReader automatically. In
`/home/pi/Desktop/pipeline3/idreader_bt.py`, CTI2 checks the existing bond and
uses RFCOMM if available.

## Useful Commands

Check default-controller reader state:

```bash
bluetoothctl info 88:A2:9E:0D:E8:B6
```

Check all stored BlueZ records for the new reader:

```bash
sudo find /var/lib/bluetooth -maxdepth 3 -type f \
  -path '*/88:A2:9E:0D:E8:B6/info' \
  -print -exec sh -c 'echo --- "$1"; sed -n "1,160p" "$1"' _ {} \;
```

Test CTI2 app-level ping:

```bash
cd /home/pi/Desktop/pipeline3
python3 scripts/test_idreader_ping.py 88:A2:9E:0D:E8:B6
```

Expected success response:

```json
{"ok": true, "protocol_version": 1, "command": "ping"}
```

## Reader-Side Project

The new reader Pi should have its project at:

```text
/home/pi/idreader_pi
```

The reader-side Bluetooth service should be:

```text
idreader-bluetooth-request.service
```

Useful checks on the reader Pi:

```bash
hostname
bluetoothctl show
bluetoothctl info 2C:CF:67:F0:8F:FF
systemctl status idreader-bluetooth-request.service
ls -la /home/pi/idreader_pi
```

## SSH Access Status

Known SSH target attempts from CTI2 before joining the reader hotspot:

```text
idreader                       -> does not resolve
idreader.local                 -> no successful SSH connection
imager11 / 100.96.18.61        -> Tailscale node offline / SSH timed out
imager11.tail0a36f8.ts.net     -> SSH timed out
```

The reader hotspot was visible from CTI2:

```text
SSID: idreader_hotspot
BSSID: 88:a2:9e:0d:e8:b5
Reader hotspot IP: 10.42.0.1
CTI2 hotspot IP:   10.42.0.123
```

CTI2 joined the hotspot with a no-default-route NetworkManager profile so the
cellular default route stayed active:

```bash
sudo rfkill unblock wifi
sudo nmcli radio wifi on
sudo nmcli connection add type wifi con-name idreader_hotspot ifname wlan0 \
  ssid idreader_hotspot ipv4.method auto ipv4.never-default yes \
  ipv6.method ignore wifi-sec.key-mgmt wpa-psk
sudo nmcli connection up idreader_hotspot ifname wlan0
```

After joining the hotspot, SSH was reachable:

```bash
ssh pi@10.42.0.1
```

Reader checks confirmed:

```text
hostname: idreader
project:  /home/pi/idreader_pi
ports:    22, 8080, and 8081 reachable from CTI2 over the hotspot
```

Reader services confirmed active over SSH:

```text
idreader-bluetooth-request.service
  Active: active
  Command: /usr/bin/python3 /home/pi/idreader_pi/scripts/bluetooth_request_service.py \
    --project_root /home/pi/idreader_pi --adapter 88:A2:9E:0D:E8:B6 --channel 1

idreader-hotspot-preview.service
  Active: active
  URL: http://10.42.0.1:8080 from CTI2 on the hotspot

idreader-startup-hotspot.service
  Active: active
  SSID: idreader_hotspot
```

## 2026-07-07 Focus Delay Change

The Bluetooth/live ID pipeline did not originally use the same autofocus wait
as the web preview capture path. The live path is:

```text
scripts/bluetooth_request_service.py
  -> python -m idreader_pi.live_reader
  -> src/idreader_pi/live_reader.py
  -> src/idreader_pi/camera.py capture_still()
```

Updated on the reader Pi:

```text
/home/pi/idreader_pi/src/idreader_pi/camera.py
/home/pi/idreader_pi/src/idreader_pi/live_reader.py
/home/pi/idreader_pi/scripts/bluetooth_request_service.py
```

Remote backups were created before editing:

```text
camera.py.bak_20260707_132455
live_reader.py.bak_20260707_132455
bluetooth_request_service.py.bak_20260707_132455
```

The live capture now defaults to:

```text
focus_settle_ms = 2000
autofocus = true
rpicam-still args include:
  --autofocus-mode auto
  --autofocus-range full
  --autofocus-on-capture
```

`capture_timeout_ms` is still accepted, but the effective `rpicam-still -t`
value is at least `focus_settle_ms`. This gives the camera about two seconds to
focus before the still is saved and analyzed.

New optional controls:

```text
python -m idreader_pi.live_reader --focus_settle_ms 2000
python -m idreader_pi.live_reader --no_autofocus

Bluetooth JSON may include:
  "focus_settle_ms": 2000
  "autofocus": false
```

Validation:

```text
python3 -m py_compile src/idreader_pi/camera.py \
  src/idreader_pi/live_reader.py \
  scripts/bluetooth_request_service.py

sudo systemctl restart idreader-bluetooth-request.service
systemctl status idreader-bluetooth-request.service
```

One-photo live pipeline test:

```text
Output dir:
  /home/pi/idreader_pi/outputs/manual_focus_test_20260707_132536

Captured image on reader:
  /home/pi/idreader_pi/outputs/manual_focus_test_20260707_132536/captures/capture_20260703_171843_841627.jpg

Copied to CTI2:
  /home/pi/idreader/test_captures/latest_reader_focus_test.jpg

Result:
  status = no_readable_id
  reason = no_digits
```

The test captured successfully; no digits were expected because no ear tag was
in the camera view.

After the test, CTI2 Wi-Fi was restored to its original state:

```text
idreader_hotspot connection profile deleted
NetworkManager Wi-Fi radio disabled
phy0 Wireless LAN soft blocked
wlan0 down/unavailable
default route still via wwan0 cellular
```

## 2026-07-07 Pipeline3 Request Check

CTI2-side Bluetooth transport is now working from `/home/pi/Desktop/pipeline3`
to the new reader at `88:A2:9E:0D:E8:B6`.

CTI2 changes made:

```text
/home/pi/Desktop/pipeline3/start.sh
  - defaults Flic to FLIC_HCI_DEV=hci1
  - passes FLIC_HCI_DEV through the final sudo python launch

/home/pi/Desktop/pipeline3/main.py
  - Step 3.5 background IDReader ping now updates init_id_reader_ok
  - retry ping path stores its result in init_id_reader_ok
  - heartbeat reports idreader=ready when the client is connected or service-ready
```

Runtime validation:

```text
flic-pipeline.service active
flicd running as: ... -h hci1
heartbeat: screen=ready flic=ready cell=ready idreader=ready ocr=ready
```

CTI2 app-level ping:

```bash
python3 scripts/test_idreader_ping.py 88:A2:9E:0D:E8:B6
```

Observed:

```json
{
  "ok": true,
  "protocol_version": 1,
  "command": "ping",
  "message": "idreader bluetooth service is ready",
  "peer": "('B8:FB:B3:76:9E:B5', 1)"
}
```

Direct `IDReaderManager.read_tag()` request over Bluetooth:

```text
max_attempts = 1
required_matches = 1
timeout = 120

tag = 0000
status = NO_TAG
last_error = None
last_response.value = 0000
last_response.digits = 0000
last_response.captured = True
out_dir = /home/pi/idreader_pi/outputs/bluetooth_requests/p1783453882
peer = ('B8:FB:B3:76:9E:B5', 1)
```

This confirms CTI2 can send the Bluetooth request, the reader captures an image,
runs the established reader pipeline, and returns `0000` when no readable ID is
in front of the camera.

One test that did a preliminary ping immediately before `read_tag()` saw one
`[Errno 104] Connection reset by peer`, then the built-in retry succeeded and
also returned `0000` with `captured=True`. A direct read without the preliminary
ping succeeded on the first try.

Reader-side request handling was also tested directly through the same
`bluetooth_request_service.run_analysis()` code path that handles incoming RFCOMM
JSON requests:

```text
request_id = cti_idreader_check_20260707_133111
max_photos = 1
required_support = 1
focus_settle_ms = 2000

response:
  ok = true
  confirmed = false
  status = no_readable_id
  value = 0000
  digits = 0000
  raw_digits =
  captured = true
```

The image captured successfully and no digits were expected because no ear tag was
in view. Captured test images copied to CTI2:

```text
/home/pi/idreader/test_captures/latest_reader_focus_test.jpg
/home/pi/idreader/test_captures/latest_pipeline3_idreader_request.jpg
```

The reader service response formatter was updated so a completed capture with no
confirmed ID returns final `value` and `digits` as `"0000"`, while preserving
`raw_digits` for any unconfirmed OCR candidate.

Autofocus is active in the Bluetooth/live path:

```text
focus_settle_ms = 2000
rpicam-still includes:
  --autofocus-mode auto
  --autofocus-range full
  --autofocus-on-capture
```

After the hotspot/SSH checks, CTI2 Wi-Fi was restored again:

```text
idreader_hotspot connection profile deleted
NetworkManager Wi-Fi radio disabled
phy0 Wireless LAN soft blocked
wlan0 down/unavailable
active routes/connections still use cellular and Tailscale, not Wi-Fi
```

## 2026-07-08 CTI2 Read-Only Check

Scope: read-only inspection only. No `pipeline3` files were changed, no pairing
commands were run, and no services were restarted.

Current configured CTI2 request path:

```text
/home/pi/Desktop/pipeline3/config.py
  IDREADER_BT_MAC = 88:A2:9E:0D:E8:B6
  IDREADER_BT_CHANNEL = 1
  IDREADER_BT_BD = B8:FB:B3:76:9E:B5
  IDREADER_BT_HCI = hci2

/home/pi/Desktop/pipeline3/idreader_bt.py
  sends one newline-terminated JSON message over Bluetooth RFCOMM channel 1
  expects one newline-terminated JSON response
```

The request format is correct:

```json
{"command":"ping"}
```

and:

```json
{"command":"read_id","expected_length":4,"max_photos":10,"required_support":3}
```

The live 2026-07-08 Bluetooth state is not ready:

```text
88:A2:9E:0D:E8:B6 / idreader on hci2:
  Paired: no
  Bonded: no
  Trusted: yes
  Connected: no
  Stored BlueZ info has no [LinkKey]

python3 scripts/test_idreader_ping.py 88:A2:9E:0D:E8:B6
  -> [Errno 112] Host is down
```

Pipeline safety check:

```text
If the IDReader is unavailable, IDReaderManager.read_tag() returns "0000".
The async pipeline continues running the scan and later patches meta.json with
animal_tag=0000 instead of failing the whole scan.
```

Evidence from `/home/pi/Desktop/pipeline3/logs/latest.log` showed a scan
completed, results were saved, heartbeat reported `idreader=OFFLINE
ocr=unreachable`, and `meta.json` was updated with `animal_tag=0000`.

Important behavior: normal pipeline use does not auto-pair the IDReader.
`idreader_bt.py` calls the adapter helper with `try_pair=False`, so CTI2 expects
the bond to already exist and only checks/uses the RFCOMM link.

## Reader Pi README Status

The reader Pi also has README/protocol notes under:

```text
/home/pi/idreader_pi
```

During the 2026-07-07 CTI2-side Bluetooth validation, the reader was reachable
over Bluetooth but not over SSH:

```text
idreader_hotspot was not visible in the CTI2 Wi-Fi scan
imager11 / 100.96.18.61 did not answer ping
```

When SSH to the reader Pi is available again, mirror the current CTI2-side
adapter layout and request-test results from this file into the reader Pi
README.

Do not store the reader password in this repo. The known SSH user is:

```text
pi
```

Once the reader is reachable, connect with:

```bash
ssh pi@<reader-host-or-ip>
```
