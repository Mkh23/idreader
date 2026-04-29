#!/usr/bin/env python3
import argparse
import datetime as dt
import socket
import struct
import subprocess
import sys
from pathlib import Path


MAGIC = b"IMG1"
HEADER_STRUCT = struct.Struct("<4sIHHB3s")
DEFAULT_DEVICE_NAME = "ESP32_OV5640_CAM"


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


def read_exact(sock: socket.socket, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError(f"Socket closed while reading {size} bytes")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_line(sock: socket.socket, initial: bytes = b"") -> str:
    data = bytearray(initial)
    while True:
        chunk = sock.recv(1)
        if not chunk:
            if data:
                break
            raise ConnectionError("Socket closed while waiting for text reply")
        data.extend(chunk)
        if chunk == b"\n":
            break
    return data.decode("utf-8", errors="replace").strip()


def send_command(sock: socket.socket, command: str) -> None:
    sock.sendall(command.encode("ascii") + b"\n")


def receive_image(sock: socket.socket) -> tuple[bytes, int, int, str | None]:
    prefix = read_exact(sock, 4)
    if prefix != MAGIC:
        message = read_line(sock, prefix)
        raise RuntimeError(f"ESP returned text instead of image: {message}")

    header = prefix + read_exact(sock, HEADER_STRUCT.size - len(prefix))
    _, jpg_len, width, height, image_format, _ = HEADER_STRUCT.unpack(header)
    if image_format != 1:
        raise RuntimeError(f"Unsupported image format: {image_format}")

    image_data = read_exact(sock, jpg_len)
    trailing_reply = read_line(sock)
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

    sock = socket.socket(
        socket.AF_BLUETOOTH,
        socket.SOCK_STREAM,
        socket.BTPROTO_RFCOMM,
    )
    sock.settimeout(timeout)

    try:
        sock.connect((mac, channel))
        send_command(sock, "PING")
        reply = read_line(sock)
        if reply != "PONG":
            raise RuntimeError(f"Unexpected PING reply: {reply}")

        if size:
            send_command(sock, f"SIZE {size}")
            size_reply = read_line(sock)
            if size_reply != f"OK SIZE {size}":
                raise RuntimeError(f"Unexpected SIZE reply: {size_reply}")

        if quality is not None:
            send_command(sock, f"QUALITY {quality}")
            quality_reply = read_line(sock)
            if quality_reply != f"OK QUALITY {quality}":
                raise RuntimeError(f"Unexpected QUALITY reply: {quality_reply}")

        send_command(sock, "SNAP")
        image_data, _width, _height, trailing_reply = receive_image(sock)
        if trailing_reply and trailing_reply != "OK SNAP_DONE":
            raise RuntimeError(f"Unexpected SNAP reply: {trailing_reply}")

        output_path = build_output_path(output_dir)
        output_path.write_bytes(image_data)
        return output_path
    finally:
        sock.close()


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
