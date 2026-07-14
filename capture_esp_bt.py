#!/usr/bin/env python3
import argparse
import datetime as dt
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path


MAGIC = b"IMG1"
HEADER_STRUCT = struct.Struct("<4sIHHB3s")
DEFAULT_DEVICE_NAME = "ESP32_OV5640_CAM"
READY_CACHE_SECONDS = 15.0
RECOVERY_WAIT_SECONDS = 1.5
_READY_CHECKED_DEVICES: dict[str, float] = {}


def discover_mac(name: str) -> str | None:
    commands = [
        ["bluetoothctl", "devices"],
        ["hcitool", "scan"],
    ]
    for command in commands:
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue

        for line in result.stdout.splitlines():
            if name in line:
                parts = line.strip().split()
                for part in parts:
                    if part.count(":") == 5:
                        return part
    return None


def _bluetoothctl_info(mac: str, timeout: float = 8.0) -> tuple[bool, bool, bool]:
    try:
        result = subprocess.run(
            ["bluetoothctl", "info", mac],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False, False, False

    output = result.stdout or ""
    paired = "Paired: yes" in output
    trusted = "Trusted: yes" in output
    connected = "Connected: yes" in output
    return paired, trusted, connected


def ensure_device_ready(
    mac: str,
    name: str = DEFAULT_DEVICE_NAME,
    timeout: float = 18.0,
    force: bool = False,
    preconnect: bool = False,
) -> bool:
    """Best-effort first-use BlueZ readiness check for the ESP32 camera.

    Capture still opens a fresh RFCOMM socket, so this only makes sure BlueZ
    is powered on and trusts the known ESP32 MAC. The check is cached briefly
    per process to avoid duplicate bluetoothctl calls inside one capture, but
    it is refreshed between scans.
    """
    if not mac:
        return True
    last_ready = _READY_CHECKED_DEVICES.get(mac)
    if (
        not force
        and last_ready is not None
        and time.monotonic() - last_ready < READY_CACHE_SECONDS
    ):
        return True

    deadline = time.monotonic() + max(1.0, timeout)

    def remaining(default: float) -> float:
        return max(1.0, min(default, deadline - time.monotonic()))

    ok = False
    try:
        subprocess.run(
            ["bluetoothctl", "power", "on"],
            check=False,
            capture_output=True,
            text=True,
            timeout=remaining(5.0),
        )

        paired, trusted, connected = _bluetoothctl_info(mac, timeout=remaining(6.0))
        if paired and not trusted:
            subprocess.run(
                ["bluetoothctl", "trust", mac],
                check=False,
                capture_output=True,
                text=True,
                timeout=remaining(5.0),
            )
            paired, trusted, connected = _bluetoothctl_info(mac, timeout=remaining(5.0))

        if preconnect and paired and not connected and time.monotonic() < deadline:
            cmds = f"power on\ntrust {mac}\nconnect {mac}\nexit\n"
            subprocess.run(
                ["bluetoothctl"],
                input=cmds,
                check=False,
                capture_output=True,
                text=True,
                timeout=remaining(10.0),
            )
            paired, trusted, connected = _bluetoothctl_info(mac, timeout=remaining(5.0))

        ok = paired and (trusted or connected)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        ok = False
    finally:
        if ok:
            _READY_CHECKED_DEVICES[mac] = time.monotonic()
        else:
            _READY_CHECKED_DEVICES.pop(mac, None)

    return ok


def _bluetoothctl_disconnect(mac: str, timeout: float = 8.0) -> None:
    if not mac:
        return
    try:
        subprocess.run(
            ["bluetoothctl", "disconnect", mac],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass


def _is_recoverable_capture_error(exc: BaseException) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError, OSError, socket.timeout)):
        return True
    message = str(exc).lower()
    recoverable_fragments = (
        "socket closed",
        "timed out",
        "protocol error",
        "connection",
        "host is down",
        "network is down",
        "rfcomm",
        "bluetooth",
        "device or resource busy",
    )
    return any(fragment in message for fragment in recoverable_fragments)


def _set_timeout_for_deadline(sock: socket.socket, deadline: float | None) -> None:
    if deadline is None:
        return
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Capture timed out")
    sock.settimeout(remaining)


def read_exact(sock: socket.socket, size: int, deadline: float | None = None) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        _set_timeout_for_deadline(sock, deadline)
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError(f"Socket closed while reading {size} bytes")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_line(sock: socket.socket, initial: bytes = b"", deadline: float | None = None) -> str:
    data = bytearray(initial)
    while True:
        _set_timeout_for_deadline(sock, deadline)
        chunk = sock.recv(1)
        if not chunk:
            if data:
                break
            raise ConnectionError("Socket closed while waiting for text reply")
        data.extend(chunk)
        if chunk == b"\n":
            break
    return data.decode("utf-8", errors="replace").strip()


def send_command(sock: socket.socket, command: str, deadline: float | None = None) -> None:
    _set_timeout_for_deadline(sock, deadline)
    sock.sendall(command.encode("ascii") + b"\n")


def receive_image(sock: socket.socket, deadline: float | None = None) -> tuple[bytes, int, int, str | None]:
    prefix = read_exact(sock, 4, deadline=deadline)
    if prefix != MAGIC:
        message = read_line(sock, prefix, deadline=deadline)
        raise RuntimeError(f"ESP returned text instead of image: {message}")

    header = prefix + read_exact(sock, HEADER_STRUCT.size - len(prefix), deadline=deadline)
    _, jpg_len, width, height, image_format, _ = HEADER_STRUCT.unpack(header)
    if image_format != 1:
        raise RuntimeError(f"Unsupported image format: {image_format}")

    image_data = read_exact(sock, jpg_len, deadline=deadline)
    trailing_reply = read_line(sock, deadline=deadline)
    return image_data, width, height, trailing_reply


def build_output_path(output_dir: Path) -> Path:
    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return output_dir / f"capture_{timestamp}.jpg"


def capture_image(
    mac: str | None = None,
    name: str = DEFAULT_DEVICE_NAME,
    channel: int = 1,
    size: str | None = None,
    quality: int | None = None,
    output_dir: Path | str | None = None,
    timeout: float = 60.0,
    connect_retries: int = 4,
) -> Path:
    """Trigger the ESP32 camera and save one JPEG into the watch folder."""
    if output_dir is None:
        output_dir = Path(__file__).resolve().parent / "watch"
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    mac = mac or discover_mac(name)
    if not mac:
        raise RuntimeError(
            f"Could not find Bluetooth device named {name!r}. "
            "Provide mac after pairing or once the ESP is discoverable."
        )

    deadline = time.monotonic() + timeout if timeout is not None else None
    attempts = max(1, int(connect_retries))
    last_error: BaseException | None = None

    for attempt in range(1, attempts + 1):
        if deadline is not None and deadline - time.monotonic() <= 1.0:
            if last_error is not None:
                raise TimeoutError(f"Capture timed out after retry: {last_error}") from last_error
            raise TimeoutError("Capture timed out before Bluetooth connect")

        if deadline is None:
            readiness_timeout = 18.0
        else:
            readiness_timeout = max(1.0, min(18.0, deadline - time.monotonic()))
        ensure_device_ready(
            mac,
            name=name,
            timeout=readiness_timeout,
            force=attempt > 1,
        )

        sock = socket.socket(
            socket.AF_BLUETOOTH,
            socket.SOCK_STREAM,
            socket.BTPROTO_RFCOMM,
        )
        sock.settimeout(timeout)

        try:
            _set_timeout_for_deadline(sock, deadline)
            sock.connect((mac, channel))
            send_command(sock, "PING", deadline=deadline)
            reply = read_line(sock, deadline=deadline)
            if reply != "PONG":
                raise RuntimeError(f"Unexpected PING reply: {reply}")

            if size:
                send_command(sock, f"SIZE {size}", deadline=deadline)
                size_reply = read_line(sock, deadline=deadline)
                if size_reply != f"OK SIZE {size}":
                    raise RuntimeError(f"Unexpected SIZE reply: {size_reply}")

            if quality is not None:
                send_command(sock, f"QUALITY {quality}", deadline=deadline)
                quality_reply = read_line(sock, deadline=deadline)
                if quality_reply != f"OK QUALITY {quality}":
                    raise RuntimeError(f"Unexpected QUALITY reply: {quality_reply}")

            send_command(sock, "SNAP", deadline=deadline)
            image_data, _width, _height, trailing_reply = receive_image(sock, deadline=deadline)
            if trailing_reply and trailing_reply != "OK SNAP_DONE":
                raise RuntimeError(f"Unexpected SNAP reply: {trailing_reply}")

            output_path = build_output_path(output_dir)
            output_path.write_bytes(image_data)
            return output_path
        except Exception as exc:
            last_error = exc
            _READY_CHECKED_DEVICES.pop(mac, None)
            recoverable = _is_recoverable_capture_error(exc)
            if recoverable:
                try:
                    sock.close()
                except OSError:
                    pass
                _bluetoothctl_disconnect(mac, timeout=4.0)
            if attempt >= attempts or not recoverable:
                raise
            if deadline is not None and deadline - time.monotonic() <= RECOVERY_WAIT_SECONDS + 1.0:
                raise
            time.sleep(RECOVERY_WAIT_SECONDS)
        finally:
            sock.close()

    raise RuntimeError("Bluetooth capture failed without a specific error")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Capture a JPEG from the ESP32 OV5640 camera over Bluetooth RFCOMM."
    )
    parser.add_argument(
        "--mac",
        help="Bluetooth MAC address of the ESP32 camera.",
    )
    parser.add_argument(
        "--name",
        default=DEFAULT_DEVICE_NAME,
        help=f"Bluetooth device name to try during auto-discovery (default: {DEFAULT_DEVICE_NAME}).",
    )
    parser.add_argument(
        "--channel",
        type=int,
        default=1,
        help="RFCOMM channel to use (default: 1).",
    )
    parser.add_argument(
        "--size",
        choices=["QVGA", "VGA", "SVGA", "XGA", "SXGA", "UXGA", "QXGA", "QSXGA"],
        help="Optional frame size command to send before capture.",
    )
    parser.add_argument(
        "--quality",
        type=int,
        choices=range(4, 64),
        metavar="4-63",
        help="Optional JPEG quality to send before capture. Lower is better quality.",
    )
    parser.add_argument(
        "--output-dir",
        default=Path(__file__).resolve().parent / "watch",
        type=Path,
        help="Directory where captured JPEG files are stored.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Socket timeout in seconds.",
    )
    parser.add_argument(
        "--connect-retries",
        type=int,
        default=4,
        help="Bluetooth RFCOMM attempts before failing (default: 4).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir = args.output_dir.resolve()

    try:
        mac = args.mac or discover_mac(args.name)
        if not mac:
            print(
                f"Could not find Bluetooth device named {args.name!r}. "
                "Provide --mac after pairing or once the ESP is discoverable.",
                file=sys.stderr,
            )
            return 2

        print(f"Connecting to {mac} on RFCOMM channel {args.channel}...")
        output_path = capture_image(
            mac=mac,
            name=args.name,
            channel=args.channel,
            size=args.size,
            quality=args.quality,
            output_dir=output_dir,
            timeout=args.timeout,
            connect_retries=args.connect_retries,
        )
        print(f"Saved image to {output_path}")
        return 0
    except OSError as exc:
        print(f"Bluetooth connection failed: {exc}", file=sys.stderr)
        return 1
    except (ConnectionError, RuntimeError) as exc:
        print(f"Capture failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
