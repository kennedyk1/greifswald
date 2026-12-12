"""List video modes exposed by librealsense on the sensor computer."""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .remote import Result


STREAM_FORMATS = {
    "Color": ("color", "RGB8"),
    "Depth": ("depth", "Z16"),
    "Infrared 1": ("infra1", "Y8"),
    "Infrared 2": ("infra2", "Y8"),
}
DEVICE_INFO = re.compile(r"^\s*(Name|Serial Number|Firmware Version|Usb Type Descriptor)[ \t]*:[ \t]*(.+)$", re.M)
VIDEO_MODE = re.compile(
    r"(Color|Depth|Infrared [12])\s+([1-9]\d*x[1-9]\d*|\|)\s+(\w+)\s+@\s+(\d+(?:/\d+)*) Hz"
)


def parse_devices(output: str) -> list[dict]:
    devices = []
    for block in output.split("Device info:")[1:]:
        fields = {key: value.strip() for key, value in DEVICE_INFO.findall(block)}
        if not fields.get("Serial Number"):
            continue
        profiles: dict[str, set[tuple[int, int, int]]] = {}
        for section in block.split("Supported modes:")[1:]:
            resolutions: dict[str, tuple[int, int]] = {}
            for line in section.split("Supported debug modes:", 1)[0].splitlines():
                match = VIDEO_MODE.fullmatch(line.strip())
                if match is None:
                    continue
                label, resolution, pixel_format, rates = match.groups()
                if resolution != "|":
                    width, height = map(int, resolution.split("x"))
                    resolutions[label] = (width, height)
                stream, expected_format = STREAM_FORMATS[label]
                if pixel_format == expected_format and label in resolutions:
                    width, height = resolutions[label]
                    profiles.setdefault(stream, set()).update((width, height, int(fps)) for fps in rates.split("/"))
        devices.append({
            "name": fields.get("Name", "RealSense"),
            "serial": fields["Serial Number"],
            "firmware": fields.get("Firmware Version", ""),
            "usb": fields.get("Usb Type Descriptor", ""),
            "video_profiles": {
                stream: [f"{width}x{height}x{fps}" for width, height, fps in sorted(modes)]
                for stream, modes in profiles.items()
            },
        })
    return devices


def probe_realsense(run_docker: Callable[..., Result], image: str) -> dict:
    command = shlex.join([
        "timeout", "--kill-after=5s", "150s", "docker", "run", "--rm", "--pull=missing",
        "--network", "none", "--privileged", "-v", "/dev/bus/usb:/dev/bus/usb",
        image, "rs-enumerate-devices", "--no-eth",
    ])
    result = run_docker(command, limit=160)
    devices = parse_devices(result.stdout)
    if devices:
        return {"status": "detected", "count": len(devices), "devices": devices}
    if "no device detected" in (result.stdout + result.stderr).lower():
        return {"status": "detected", "count": 0, "devices": []}
    detail = result.detail() if result.code else "Could not read the RealSense device list."
    return {"status": "unavailable", "count": None, "detail": detail}
