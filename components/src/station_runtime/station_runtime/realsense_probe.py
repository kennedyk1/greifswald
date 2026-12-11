"""Finite Intel RealSense USB inventory command for a station host."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import StationConfigError, check_host, load_station


SHORT_LISTING = re.compile(r"^(?P<name>.+?)\s{2,}(?P<serial>\d{6,})\s+(?P<firmware>\S+)$")


def _configured_cameras(config_path: Path | None, current_host: str | None) -> tuple[list[dict[str, Any]], str | None]:
    if config_path is None:
        return [], None
    try:
        data = load_station(config_path)
        if current_host:
            check_host(data, current_host)
    except StationConfigError as exc:
        return [], str(exc)
    return [
        {
            "id": str(camera.get("id", "")),
            "serial": str(camera["serial"]).lstrip("_"),
            "enabled": bool(camera.get("enabled", True)),
        }
        for camera in data.get("cameras", [])
        if not current_host or camera.get("host") == current_host
    ], None


def run_probe(config_path: Path | None, current_host: str | None) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": 1,
        "probe": "realsense",
        "ok": False,
        "ready": False,
        "rs_enumerate_devices": {"available": shutil.which("rs-enumerate-devices") is not None},
        "cameras": [],
        "configured_cameras": [],
        "missing_enabled_configured_serials": [],
        "errors": [],
    }
    configured, config_error = _configured_cameras(config_path, current_host)
    report["configured_cameras"] = configured
    if config_path is not None:
        report["station_config"] = str(config_path)
    if current_host:
        report["station_host_id"] = current_host
    if config_error:
        report["errors"].append(config_error)
        return report

    if not report["rs_enumerate_devices"]["available"]:
        report["errors"].append("rs-enumerate-devices is not installed in this image")
        return report

    try:
        result = subprocess.run(
            ["rs-enumerate-devices", "-s"], text=True, capture_output=True, check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        report["errors"].append(str(exc))
        return report
    report["rs_enumerate_devices"]["exit_code"] = result.returncode
    if result.stderr.strip():
        report["rs_enumerate_devices"]["stderr"] = result.stderr.strip()
    if result.returncode:
        # librealsense uses exit code 1, with this exact message, for the
        # ordinary inventory result where no camera is connected.
        combined_output = (result.stdout + "\n" + result.stderr).lower()
        if "no device detected" in combined_output:
            report["rs_enumerate_devices"]["no_camera_detected"] = True
        else:
            report["errors"].append("rs-enumerate-devices failed")
            return report

    cameras = []
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("Device Name"):
            continue
        match = SHORT_LISTING.match(line)
        if match:
            cameras.append(match.groupdict())
    report["cameras"] = cameras
    detected_serials = {camera["serial"] for camera in cameras}
    report["missing_enabled_configured_serials"] = [
        camera["serial"]
        for camera in configured
        if camera["enabled"] and camera["serial"] and camera["serial"] not in detected_serials
    ]
    report["ok"] = True
    report["ready"] = bool(cameras) and not report["missing_enabled_configured_serials"]
    return report


def _human_summary(report: dict[str, Any]) -> None:
    print("RealSense probe: " + ("ready" if report["ready"] else "not ready"))
    print("Detected cameras: %d" % len(report["cameras"]))
    for camera in report["cameras"]:
        print("  {name} | serial={serial} | firmware={firmware}".format(**camera))
    if report["missing_enabled_configured_serials"]:
        print("Missing enabled configured serials: " + ", ".join(report["missing_enabled_configured_serials"]))
    for error in report["errors"]:
        print("ERROR: " + error, file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="List Intel RealSense cameras visible inside this container.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ["STATION_CONFIG"]) if os.environ.get("STATION_CONFIG") else None,
        help="Optional station.yaml used to flag expected cameras missing from this host.",
    )
    parser.add_argument(
        "--host-id",
        default=os.environ.get("STATION_HOST_ID", "").strip() or None,
        help="Host ID used to select cameras from --config.",
    )
    parser.add_argument("--json", action="store_true", help="Print the machine-readable JSON report.")
    args = parser.parse_args()
    report = run_probe(args.config, args.host_id)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        _human_summary(report)
    raise SystemExit(0 if report["ok"] else 2)


if __name__ == "__main__":
    main()
