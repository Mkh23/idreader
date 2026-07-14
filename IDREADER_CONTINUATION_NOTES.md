# IDReader Continuation Notes

Last updated: 2026-07-14 from CTI `/home/pi/idreader`.

## Scope

- Work only on the IDReader path unless explicitly asked otherwise.
- Local CTI project folder: `/home/pi/idreader`
- Remote reader Pi project folder: `/home/pi/idreader_pi`
- Do not change unrelated CTI pipeline files while debugging IDReader.

## Wi-Fi Rule

When working on the IDReader project, CTI Wi-Fi (`wlan0`) should be connected
only to:

```text
SSID: idreader_hotspot
Reader IP: 10.42.0.1
CTI hotspot IP when connected: 10.42.0.123
```

Do not run IDReader Wi-Fi/SSH/camera tests while CTI `wlan0` is on
`airuc-guest` or another Wi-Fi network. Cellular/Tailscale can remain active for
general access, but the IDReader control path is the hotspot.

Useful checks:

```bash
nmcli -t -f NAME,TYPE,DEVICE connection show --active
nmcli -f IN-USE,BSSID,SSID,CHAN,SIGNAL,SECURITY dev wifi list ifname wlan0 --rescan yes
```

Connect to the reader hotspot:

```bash
sudo nmcli connection up idreader_hotspot ifname wlan0
ip -brief addr show wlan0
ping -c 2 -W 1 10.42.0.1
nc -vz -w 2 10.42.0.1 22 8080 8081
```

Expected when healthy:

```text
idreader_hotspot:802-11-wireless:wlan0
wlan0 UP 10.42.0.123/24
10.42.0.1 reachable
ports 22, 8080, 8081 open
```

Current state at this handoff:

```text
wlan0 is on airuc-guest
idreader_hotspot is not visible in scans
10.42.0.1 is not reachable
```

## SSH

SSH target when the hotspot is connected:

```bash
ssh pi@10.42.0.1
```

The password was provided in the chat. It is intentionally not stored in this
repo because the project notes say not to store the reader password here.

## Reader Hotspot Change Already Made

The 10-minute idle hotspot shutdown was disabled on the reader Pi.

Changed files on the reader Pi:

```text
/home/pi/idreader_pi/scripts/manage_startup_hotspot.sh
/home/pi/idreader_pi/systemd/idreader-startup-hotspot.service
/etc/systemd/system/idreader-startup-hotspot.service
```

The old idle-shutdown block in `manage_startup_hotspot.sh` was commented out.
That block used to:

- track `empty_since`
- count connected hotspot clients
- wait for `HOTSPOT_IDLE_SECONDS`
- run `nmcli connection down "${CONNECTION}"`
- reconnect to another known Wi-Fi

The active behavior now logs:

```text
Hotspot idle shutdown is disabled; hotspot will stay up while the device is on.
```

The installed service was also changed to:

```text
Description=idreader_pi persistent startup Wi-Fi hotspot
Environment=IDREADER_HOTSPOT_CHECK_SECONDS=30
Restart=always
RestartSec=5
```

Backups created on the reader Pi:

```text
/home/pi/idreader_pi/scripts/manage_startup_hotspot.sh.bak_20260706_052014
/home/pi/idreader_pi/systemd/idreader-startup-hotspot.service.bak_20260706_052014
/etc/systemd/system/idreader-startup-hotspot.service.bak_20260706_052014

/home/pi/idreader_pi/scripts/manage_startup_hotspot.sh.bak_20260706_052203
/home/pi/idreader_pi/systemd/idreader-startup-hotspot.service.bak_20260706_052203
/etc/systemd/system/idreader-startup-hotspot.service.bak_20260706_052203
```

After the change, the service was verified active and the hotspot was still up.

## Important Current Problem

After the hotspot persistence change, a fresh capture was attempted with:

```bash
curl -m 180 -X POST http://10.42.0.1:8080/api/capture
```

That request timed out after 180 seconds with no response. Afterward CTI was no
longer connected to `idreader_hotspot`; `wlan0` had fallen back to `airuc-guest`,
and `idreader_hotspot` was no longer visible in scans.

Next session should first restore/confirm the hotspot connection before any
camera or Bluetooth testing:

```bash
nmcli -f IN-USE,BSSID,SSID,CHAN,SIGNAL,SECURITY dev wifi list ifname wlan0 --rescan yes
sudo nmcli connection up idreader_hotspot ifname wlan0
ping -c 2 -W 1 10.42.0.1
ssh pi@10.42.0.1
```

Once SSH works, check these on the reader Pi:

```bash
hostname
nmcli -t -f NAME,TYPE,DEVICE connection show --active
ip -brief addr show wlan0
systemctl status -l --no-pager idreader-startup-hotspot.service
systemctl status -l --no-pager idreader-hotspot-preview.service
systemctl status -l --no-pager idreader-bluetooth-request.service
journalctl -u idreader-startup-hotspot.service --since '30 minutes ago' --no-pager
journalctl -u idreader-hotspot-preview.service --since '30 minutes ago' --no-pager
```

If the reader hotspot is still not visible, the reader Pi may need a physical
power cycle or local access.

## 2026-07-14 SSH Attempt And Partial Reader-Side Fix

CTI successfully joined `idreader_hotspot` on `wlan0`:

```text
CTI IP: 10.42.0.123/24
Reader IP: 10.42.0.1
Ports reached before the test: 22, 8080, 8081
SSH user: pi
```

Initial reader checks over SSH showed:

```text
hostname: idreader
project: /home/pi/idreader_pi
active Wi-Fi: idreader_hotspot on wlan0, 10.42.0.1/24
idreader-startup-hotspot.service: active
idreader-hotspot-preview.service: active
idreader-bluetooth-request.service: active
```

The persistent hotspot service was still installed and logging:

```text
Hotspot client count: ...; idle shutdown disabled.
```

A preview-service mismatch was found and fixed on the reader:

- `/home/pi/idreader_pi/systemd/idreader-hotspot-preview.service` already
  targeted port `8081`, rotation `180`, expected length `5`, and capture
  timeout `3000`.
- `/etc/systemd/system/idreader-hotspot-preview.service` was stale and still
  launching the preview app with no environment, so it listened on default port
  `8080`.
- A user crontab `@reboot /home/pi/idreader_pi/scripts/start_preview_8081_user.sh`
  was separately launching a second preview app on `8081`.

Backups created on the reader before editing:

```text
/home/pi/idreader_pi/scripts/hotspot_preview_app.py.bak_20260706_114120
/home/pi/idreader_pi/systemd/idreader-hotspot-preview.service.bak_20260706_114120
/home/pi/idreader_pi/README.md.bak_20260706_114120
/home/pi/idreader_pi/CUSTOMER_HANDOFF.md.bak_20260706_114120
/home/pi/idreader_pi/WEB_APP_PROGRESS.md.bak_20260706_114120
/etc/systemd/system/idreader-hotspot-preview.service.bak_20260706_114120
/home/pi/idreader_pi/outputs/web_preview/pi_crontab.bak_20260706_114120
```

Changes made on the reader:

- Added preview app timeout environment to
  `/home/pi/idreader_pi/systemd/idreader-hotspot-preview.service`:

```text
IDREADER_CAPTURE_COMMAND_TIMEOUT_SECONDS=15
IDREADER_ANALYSIS_TIMEOUT_SECONDS=75
IDREADER_DIRECT_OCR_TIMEOUT_SECONDS=75
```

- Added matching timeout handling in
  `/home/pi/idreader_pi/scripts/hotspot_preview_app.py` for:
  - `rpicam-still`
  - detector/OCR subprocess
  - direct OCR subprocess
- Copied the corrected service unit into
  `/etc/systemd/system/idreader-hotspot-preview.service`.
- Ran `systemctl daemon-reload`.
- Killed the temporary crontab-launched `8081` preview process.
- Restarted only `idreader-hotspot-preview.service`.
- Removed the old `@reboot` crontab entry, leaving systemd as the single
  preview app owner.

Validation before access was lost:

```text
idreader-hotspot-preview.service active, MainPID 2584
preview app listening only on 0.0.0.0:8081
port 8080 refused from CTI
port 8081 returned /api/crop from CTI
service env included the new timeout variables
python3 -m py_compile scripts/hotspot_preview_app.py passed
```

Then this capture test was run from CTI:

```bash
curl -m 180 -X POST http://10.42.0.1:8081/api/capture
```

The request still timed out at 180 seconds with no response, and CTI lost the
hotspot connection during or immediately after the request. Afterward:

```text
wlan0 was DOWN on CTI
idreader_hotspot was not visible in repeated scans
sudo nmcli connection up idreader_hotspot ifname wlan0 failed:
  The Wi-Fi network could not be found
10.42.0.1 was unreachable
idreader.local did not resolve
Tailscale node imager11 / 100.96.18.61 was offline
```

Next time the reader is reachable:

1. First confirm whether the reader rebooted or the hotspot service stopped.
2. Check recent logs:

```bash
journalctl -u idreader-startup-hotspot.service --since '30 minutes ago' --no-pager
journalctl -u idreader-hotspot-preview.service --since '30 minutes ago' --no-pager
systemctl status -l --no-pager idreader-startup-hotspot.service idreader-hotspot-preview.service
```

3. Inspect any newest web capture metadata under
   `/home/pi/idreader_pi/outputs/web_captures/`.
4. Tighten the preview endpoint further if needed. The 75+75 second analysis
   caps were not enough to preserve the CTI hotspot session during the live
   `/api/capture` test.
5. Update the reader-side `README.md`, `CUSTOMER_HANDOFF.md`, and
   `WEB_APP_PROGRESS.md`; backups were made, but docs were not updated before
   SSH access was lost.

## 2026-07-14 Pipeline3 IDReader Alignment

Work was limited to the IDReader-related path in `/home/pi/Desktop/pipeline3`.

Files backed up before editing:

```text
/home/pi/Desktop/pipeline3/config.py.bak_20260714_083211
/home/pi/Desktop/pipeline3/idreader_bt.py.bak_20260714_083039
/home/pi/Desktop/pipeline3/main.py.bak_20260714_083039
/home/pi/Desktop/pipeline3/start.sh.bak_20260714_083039
```

Changes made:

- `idreader_bt.py`
  - Resolves the IDReader Bluetooth adapter by stable controller BD address
    `IDREADER_BT_BD=B8:FB:B3:76:9E:B5`, even if `IDREADER_BT_HCI` is stale.
  - Binds the RFCOMM socket source to the resolved IDReader adapter BD before
    connecting to reader MAC `88:A2:9E:0D:E8:B6`.
  - Treats any non-exact four-digit value, including `nan`, as `0000`.
  - Fixed the transport retry loop to actually run tries 1, 2, and 3.
- `config.py`
  - Resolves `IDREADER_BT_HCI` from `IDREADER_BT_BD` at import time when no env
    override is supplied. It decodes `hciconfig -a` with replacement because one
    local adapter name can contain invalid UTF-8 bytes.
- `main.py`
  - Added `normalize_animal_tag()`.
  - Initial `meta.json` now uses safe fallback `animal_tag="0000"` and
    `cattle_ID=null` while the async IDReader is pending/unavailable.
  - Async completion, metadata patching, and manual tag override now normalize
    invalid values to `0000`.
- `start.sh`
  - Dry-resolves the IDReader HCI from `IDREADER_BT_BD` before launching
    `main.py`.
  - Passes `IDREADER_BT_BD` through the final sudo environment.

Validation:

```text
/home/pi/Desktop/pipeline3/venv/bin/python3 -m py_compile config.py idreader_bt.py main.py
bash -n start.sh
```

Current CTI adapter map during validation:

```text
hci1  B8:FB:B3:76:9E:B5  IDReader adapter
hci2  88:A2:9E:0C:BB:27
hci3  20:E1:5D:68:30:4E
```

Both `config.py` and `IDReaderManager()` resolved the IDReader adapter to
`hci1`. A deliberate bad env test with `IDREADER_BT_HCI=hci2` also resolved
back to `hci1`.

Fallback tests passed:

```text
_tag_or_default("nan", 4) -> 0000
_tag_or_default("1234", 4) -> 1234
IDReaderManager.read_tag() with invalid confirmed "nan" -> 0000
IDReaderManager.read_tag() with valid confirmed "1234" -> 1234
IDReaderManager.read_tag() with unavailable reader -> 0000
```

Two async `FLICSystem._start_id_reader_async()` tests against a temp
`meta.json` were run while the reader was offline. Both completed without
blocking the main pipeline path and patched metadata to:

```json
{
  "animal_tag": "0000",
  "cattle_ID": null
}
```

Reader access was still blocked during this pipeline3 alignment:

```text
idreader_hotspot not visible in Wi-Fi scans
sudo nmcli connection up idreader_hotspot ifname wlan0 -> network not found
Tailscale imager11 / 100.96.18.61 offline
Bluetooth ping to 88:A2:9E:0D:E8:B6 on resolved hci1 -> [Errno 112] Host is down
Dedicated hci1 scan did not see 88:A2:9E:0D:E8:B6
```

The running `flic-pipeline.service` had not been restarted after these edits,
because the reader was offline and non-IDReader HCI numbering had shifted. The
running service was already reporting:

```text
idreader=OFFLINE ocr=unreachable
```

Next time the reader is powered/reachable:

1. Confirm CTI still resolves `IDREADER_BT_BD=B8:FB:B3:76:9E:B5` to the current
   hci name.
2. Restart `flic-pipeline.service` only when it is safe for FLIC/HR0 operation,
   so the edited pipeline3 code is loaded.
3. Run at least three IDReaderManager read tests through the pipeline client:

```bash
cd /home/pi/Desktop/pipeline3
/home/pi/Desktop/pipeline3/venv/bin/python3 - <<'PY'
from idreader_bt import IDReaderManager
mgr = IDReaderManager()
print("hci", mgr.hci)
print("ping", mgr.ping(timeout_s=15), mgr.last_error)
for i in range(3):
    tag = mgr.read_tag(max_attempts=1, required_matches=1, interval_seconds=0, timeout=120)
    print(i + 1, tag, mgr.status, mgr.last_response)
PY
```

4. If those pass, run full pipeline scans and verify `meta.json` gets either a
   valid four-digit tag or `0000`, never `nan`/wrong-shaped text.

## 2026-07-14 Live Pipeline3 Reader Test

The reader was powered back on and CTI rejoined:

```text
SSID: idreader_hotspot
CTI IP: 10.42.0.123/24
Reader IP: 10.42.0.1
Reader SSH: reachable
Reader preview: http://10.42.0.1:8081 reachable
```

Reader-side checks over SSH:

```text
hostname: idreader
idreader-startup-hotspot.service: active
idreader-hotspot-preview.service: active
idreader-bluetooth-request.service: active
Bluetooth request service: adapter 88:A2:9E:0D:E8:B6, channel 1
```

CTI adapter map during the test:

```text
IDReader adapter: hci1 / B8:FB:B3:76:9E:B5
Reader MAC:       88:A2:9E:0D:E8:B6
```

Pairing had to be repaired. The reader was paired/bonded/trusted with CTI
adapter `B8:FB:B3:76:9E:B5`; CTI then showed the reader as:

```text
Paired: yes
Bonded: yes
Trusted: yes
```

The reader Bluetooth request service was restarted after pairing. Then the
pipeline3 `IDReaderManager` ping succeeded:

```json
{
  "resolved_hci": "hci1",
  "ping": true,
  "status": "READY",
  "last_error": null
}
```

A full pipeline3-style read was sent with pipeline defaults:

```text
max_photos = 10
required_support = 3
interval_seconds = 0.2
timeout = 240
```

The read did not return a tag. Transport result:

```json
{
  "tag": "0000",
  "elapsed_seconds": 79.92,
  "status": "ERROR",
  "last_error": "IDReader request error: [Errno 112] Host is down",
  "last_response": null
}
```

Sequence observed:

```text
Initial ping: success
read try 1: [Errno 110] Connection timed out
read try 2: [Errno 112] Host is down
read try 3: [Errno 112] Host is down
```

Immediately after the read attempt, CTI lost the hotspot path:

```text
wlan0 DOWN
10.42.0.1 not reachable
idreader_hotspot not visible in repeated Wi-Fi scans
Bluetooth ping: [Errno 112] Host is down
```

Local stranded SSH was cleaned up. No `ssh pi@10.42.0.1` process remained.

Current conclusion:

- The pipeline3 fallback behaved correctly and returned `0000`.
- The pipeline3 Bluetooth ping path can reach the reader after pairing.
- The full read request still causes or coincides with the reader disappearing
  from both Wi-Fi hotspot and Bluetooth.
- The next debugging step is reader-side service/log inspection immediately
  after a failed read, likely from local console or after the reader reappears,
  because SSH is lost when the failure occurs.

Follow-up while paper target was in front of the camera:

- `idreader_hotspot` was not visible in CTI Wi-Fi scans.
- `sudo nmcli connection up idreader_hotspot ifname wlan0` failed because the
  Wi-Fi network could not be found.
- Tailscale `imager11 / 100.96.18.61` was still offline.
- CTI still had a paired/bonded/trusted record for reader MAC
  `88:A2:9E:0D:E8:B6` on the correct IDReader adapter `hci1 /
  B8:FB:B3:76:9E:B5`.
- Pipeline Bluetooth ping failed with `[Errno 112] Host is down`.
- A held `bluetoothctl connect 88:A2:9E:0D:E8:B6` on `hci1` failed with:

```text
org.bluez.Error.Failed br-connection-page-timeout
```

No current camera photo could be copied or displayed from CTI because both
reader access paths were down.

## Recent Image Review

Recent actual photos were copied locally for review:

```text
/home/pi/idreader/test_captures/from_reader/
/home/pi/idreader/test_captures/review_heads/
/home/pi/idreader/test_captures/review_heads_all_actual/
```

I reviewed 109 actual capture/web JPEGs from reader outputs, excluding OCR
variant/debug images. I did not see a clear animal head. Most images showed:

- room/wall/cables/red-object frames
- overexposed web captures
- phone/screen test images
- monitor/screen images showing tag-like content
- a small pale animal-like object in a few frames, but not a clear animal head

The review contact sheets are here:

```text
/home/pi/idreader/test_captures/review_heads_all_actual/actual_contact_sheet_01.jpg
/home/pi/idreader/test_captures/review_heads_all_actual/actual_contact_sheet_02.jpg
/home/pi/idreader/test_captures/review_heads_all_actual/actual_contact_sheet_03.jpg
/home/pi/idreader/test_captures/review_heads_all_actual/actual_contact_sheet_04.jpg
/home/pi/idreader/test_captures/review_heads_all_actual/actual_contact_sheet_05.jpg
```

## Bluetooth Notes

Reader Bluetooth identity:

```text
Reader BT MAC: 88:A2:9E:0D:E8:B6
Reader RFCOMM channel: 1
```

Reader hotspot BSSID observed when working:

```text
88:A2:9E:0D:E8:B5
```

The CTI adapter mapping may shift across boots. At one point `hciconfig -a`
showed:

```text
hci1: B8:FB:B3:76:9E:B5  CTI2 #2 / intended IDReader adapter
hci2: 88:A2:9E:0C:BB:27  CTI2
hci0: 20:E1:5D:68:30:4E  TP-Link UB500 Adapter
```

This conflicts with older config/comments that expected `IDREADER_BT_HCI=hci2`.
Before Bluetooth testing, verify actual HCI mapping:

```bash
hciconfig -a
bluetoothctl list
bluetoothctl devices | grep -Ei '88:A2:9E:0D:E8:B6|idreader'
```

Do not disturb the Flic/other Bluetooth adapters while focusing on IDReader.

## Commands That Worked Earlier

When the hotspot was up:

```bash
ssh pi@10.42.0.1 'hostname; whoami; ls -la /home/pi/idreader_pi | sed -n "1,40p"'
```

returned:

```text
hostname: idreader
user: pi
project: /home/pi/idreader_pi exists
```

Port checks also worked:

```text
10.42.0.1:22 open
10.42.0.1:8080 open
10.42.0.1:8081 open
```

## Local Repo Note

The local `/home/pi/idreader` git tree was already dirty before this handoff.
Do not revert unrelated existing changes.

## 2026-07-14 Test Completion and Deployed Fix

The earlier conclusion that the reader disappeared during OCR was superseded by
direct inspection over the restored `idreader_hotspot` connection. Reader boot
and service logs showed that the Pi remained running; the CTI had lost its
Wi-Fi/Bluetooth path. The correct reader is reachable as:

```text
SSH: pi@10.42.0.1
Hostname: idreader
Project: /home/pi/idreader_pi
Reader Bluetooth: 88:A2:9E:0D:E8:B6, RFCOMM channel 1
CTI dedicated adapter: hci1 / B8:FB:B3:76:9E:B5
```

The interrupted frame contained the handwritten target `2546`. The original
pipeline's weak detector crop contained only the final `6`. The deployed code
now:

- preserves direct exact OCR candidates instead of reconstructing a fabricated
  value from a partial candidate;
- keeps letter-like OCR and partial digits in raw diagnostics without confirming
  them as an animal ID;
- widens the row around a weak detector fragment and requires the fragment to
  agree with an exact-length fallback read at confidence `0.90` or higher;
- makes one detector rescue pass at `0.10` only after the normal `0.15` pass
  returns no tag;
- rejects nearly solid color fallback regions so floor/wall regions do not use
  both bounded OCR slots;
- bounds Bluetooth request parameters and child runtime below the service
  timeout;
- exposes rejected partial reads as `raw_digits`/`raw_text_candidates` while the
  public value stays `0000` unless confirmed;
- caps safe request IDs at 32 characters with a stable hash suffix and verifies
  that the exact requested camera JPEG exists before OCR.

No model weights were replaced. Local and reader weight hashes matched before
the pipeline deployment.

Validation results:

```text
Unit/regression tests: 14 passed
Saved interrupted frame: 2546, confidence 0.972578
Fresh one-photo Bluetooth request: 2546, confidence 0.993868, confirmed
Fresh forced three-photo request: 2546 / 2546 / 2546
Three-photo confidences: 0.988628, 0.991543, 0.991987
Three-photo support: 3
Three-photo duration: 70.5 seconds
Output: /home/pi/idreader_pi/outputs/bluetooth_requests/validation_rescue_conse_398763f9/
```

The long three-photo validation request first exposed an unrelated camera path
limit: `rpicam-still` silently truncated 129-character `.jpg` paths to `.j`.
The request-ID cap and exact-file check were added, deployed, and the identical
three-photo test then passed.

Post-test reader health:

```text
idreader-bluetooth-request.service: active
idreader-hotspot-preview.service: active
idreader-startup-hotspot.service: active
Temperature after OCR: 53.2 C (peak observed 59.3 C)
Throttling: 0x0
Memory available: about 7.3 GiB
Root filesystem: 62% used, about 22 GiB available
```

The reader system clock was still about eight days behind during this work, so
new reader filenames show `20260706` although the validation occurred on
2026-07-14.

Relevant active-file backups on the reader include:

```text
src/idreader_pi/read_tag_image.py.bak_20260714_rescue
scripts/bluetooth_request_service.py.bak_20260714_pathfix
src/idreader_pi/camera.py.bak_20260714_pathfix
tests/test_idreader_fallback.py.bak_20260714_pathfix
```

### CTI production-client integration

The CTI production client was also corrected. Its RFCOMM `_request()` already
binds every socket to the dedicated adapter address before connecting, so the
extra `bluetoothctl connect`/profile pre-connect had no decision value and could
start unrelated AVRCP/audio profiles. The following local files were updated:

```text
/home/pi/Desktop/pipeline3/idreader_bt.py
/home/pi/Desktop/pipeline3/bt_adapters.py
/home/pi/Desktop/pipeline3/main.py
/home/pi/Desktop/pipeline3/scripts/test_idreader_transport.py
```

Changes:

- `IDReaderManager.connect()` and `read_tag()` now use only fresh source-bound
  RFCOMM requests; pairing and trust checks remain.
- Pipeline startup checks and trusts the IDReader bond but does not issue a
  generic Bluetooth profile connect.
- Heartbeat code now treats the successful `_service_ready` ping as IDReader
  readiness instead of relying only on a legacy flag.
- Four transport regression tests cover adapter binding, public connect/read,
  and startup without a profile pre-connect.

The public production API was tested after the patch:

```text
IDReaderManager.connect(): true
Adapter: hci1 / B8:FB:B3:76:9E:B5
IDReaderManager.read_tag(max_attempts=1, required_matches=1): 2546
OCR confidence: 0.976166
Client status: TAG_READ
```

No new A2DP, AVRCP, AVDTP, or profile-connect errors appeared in the Bluetooth
journal during that test.

`flic-pipeline.service` was restarted once at 13:04:56 MDT so the running
process loaded the transport patch. Startup's unrelated DRAMINSKI Wi-Fi search
temporarily disconnected `idreader_hotspot`; after startup finished, the CTI
route was restored with:

```bash
sudo nmcli connection up idreader_hotspot ifname wlan0
```

The restored path was verified at `10.42.0.123/24` with successful ping and SSH
to `10.42.0.1`. Pipeline startup logged `IDReader camera Pi connected`. The
heartbeat-status correction in `main.py` was added after that restart and will
take effect on the next normal service restart; another restart was avoided to
prevent a second Wi-Fi interruption.

Unrelated hardware warnings exposed by the restart remain out of IDReader
scope: the configured FLIC adapter `hci0` is currently absent, HR0 is not bonded
on `hci1`, and no supported wired RFID USB-serial adapter was found. The
IDReader's dedicated `hci1` adapter and RFCOMM path are working.

Local backups:

```text
/home/pi/Desktop/pipeline3/idreader_bt.py.bak_20260714_rfcomm
/home/pi/Desktop/pipeline3/bt_adapters.py.bak_20260714_rfcomm
/home/pi/Desktop/pipeline3/main.py.bak_20260714_idreader_status
```
