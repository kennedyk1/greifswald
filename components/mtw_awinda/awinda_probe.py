#!/usr/bin/env python3
"""Finite, manual MTw Awinda readiness probe.

This program is deliberately separate from the capture reader.  It never
waits for every enabled sensor: it takes a short sample from whatever MTws are
currently paired and reports the configured-but-missing sensors as data.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import awinda_udp_publisher as reader


def _sensor_report(sensor, device_id, latest, packets_received, battery_percent):
    row = {
        "suffix": sensor.suffix,
        "tag": sensor.tag,
        "name": sensor.name,
        "enabled": sensor.enabled,
        "connected": device_id is not None,
        "packets_received": packets_received,
        "battery_percent": battery_percent,
    }
    if device_id is not None:
        row["id"] = reader.xs_text(device_id)
    if latest:
        for key in ("quaternion", "euler_deg", "host_time"):
            if key in latest:
                row[key] = latest[key]
    return row


def _discover_configured(control, master, id_prefix, sensors):
    """Accept and return known MTws already visible to the Awinda station."""
    connected = {}
    unconfigured = []
    for device_id in reader.xs_list(control.deviceIds()):
        if not device_id.isMtw():
            continue
        sensor = reader.match_sensor(device_id, id_prefix, sensors)
        if sensor is None:
            unconfigured.append(reader.xs_text(device_id))
            continue
        master.setDeviceAccepted(device_id)
        connected[sensor.suffix] = device_id
    return connected, sorted(set(unconfigured))


def run_probe(devices_yaml: Path, seconds: float, settle_seconds: float, radio_channel: int):
    reader.ENABLE_LOG = False
    report = {
        "schema_version": 1,
        "probe": "awinda",
        "ok": False,
        "ready": False,
        "devices_file": str(devices_yaml),
        "sample_seconds": seconds,
        "settle_seconds": settle_seconds,
        "station": {"detected": False, "measurement_started": False},
        "configured_enabled": 0,
        "configured_disabled": 0,
        "connected_enabled": 0,
        "connected_configured": 0,
        "missing_enabled": [],
        "enabled_without_orientation": [],
        "unconfigured_connected": [],
        "sensors": [],
        "errors": [],
    }
    control = None
    master = None
    callbacks = []
    sensors = []
    connected = {}
    latest = {}
    packets_received = {}
    unconfigured = []

    try:
        id_prefix, sensors = reader.load_configured_sensors(devices_yaml)
        report["id_prefix"] = id_prefix
        report["configured_enabled"] = sum(sensor.enabled for sensor in sensors)
        report["configured_disabled"] = sum(not sensor.enabled for sensor in sensors)

        control = reader.xda.XsControl_construct()
        if not control:
            raise RuntimeError("Could not create XsControl")
        port = reader.find_awinda_port()
        reader.open_port(control, port)
        report["station"] = {
            "detected": True,
            "port": reader.xs_text(port.portName()),
            "baudrate": int(port.baudrate()),
            "radio_channel": radio_channel,
            "measurement_started": False,
        }

        master = control.device(port.deviceId())
        if not master:
            raise RuntimeError("Could not open Awinda master")
        if not master.gotoConfig():
            raise RuntimeError("Could not put Awinda master in config mode")
        if master.isRadioEnabled():
            master.disableRadio()
        if not master.enableRadio(radio_channel):
            raise RuntimeError("Could not enable Awinda radio on channel %s" % radio_channel)

        settle_deadline = time.monotonic() + settle_seconds
        while time.monotonic() < settle_deadline:
            connected, unconfigured = _discover_configured(control, master, id_prefix, sensors)
            time.sleep(0.1)
        connected, unconfigured = _discover_configured(control, master, id_prefix, sensors)

        if connected and not master.setUpdateRate(reader.UPDATE_RATE_HZ):
            raise RuntimeError("Could not set the Awinda station update rate")
        by_suffix = {sensor.suffix: sensor for sensor in sensors}
        for suffix, device_id in connected.items():
            device = control.device(device_id)
            if not device:
                report["errors"].append("Could not open connected MTw %s" % suffix)
                continue
            try:
                reader.configure_device_output(device, by_suffix[suffix])
                callback = reader.Callback(device, by_suffix[suffix])
                device.addCallbackHandler(callback)
                callbacks.append(callback)
                packets_received[suffix] = 0
            except Exception as exc:
                report["errors"].append("%s output setup failed: %s" % (suffix, exc))

        if callbacks:
            if not master.gotoMeasurement():
                raise RuntimeError("Could not start Awinda measurement mode")
            report["station"]["measurement_started"] = True
            deadline = time.monotonic() + seconds
            next_battery_request = 0.0
            while time.monotonic() < deadline:
                now = time.monotonic()
                if now >= next_battery_request:
                    for callback in callbacks:
                        callback.device.requestBatteryLevel()
                    next_battery_request = now + 1.0
                for callback in callbacks:
                    suffix = callback.sensor.suffix
                    for packet, _arrival, host_time in callback.pop_packets():
                        row = dict(latest.get(suffix, reader.base_mtw(callback.device.deviceId(), callback.sensor)))
                        row.update(reader.packet_to_data(packet, host_time))
                        latest[suffix] = row
                        packets_received[suffix] += 1
                time.sleep(0.01)

        report["ok"] = True
    except Exception as exc:
        report["errors"].append(str(exc))
    finally:
        for callback in callbacks:
            try:
                callback.device.removeCallbackHandler(callback)
            except Exception:
                pass
        if master:
            try:
                master.gotoConfig()
                if master.isRadioEnabled():
                    master.disableRadio()
            except Exception:
                pass
        if control:
            control.close()

        # Keep the configured inventory useful even when no station is found.
        # Missing hardware is a readiness result, not an omitted data field.
        report["connected_configured"] = len(connected)
        report["connected_enabled"] = sum(
            sensor.enabled for sensor in sensors if sensor.suffix in connected
        )
        report["missing_enabled"] = [
            sensor.suffix for sensor in sensors if sensor.enabled and sensor.suffix not in connected
        ]
        report["unconfigured_connected"] = unconfigured
        report["sensors"] = [
            _sensor_report(
                sensor,
                connected.get(sensor.suffix),
                latest.get(sensor.suffix),
                packets_received.get(sensor.suffix, 0),
                next(
                    (callback.get_battery_percent() for callback in callbacks if callback.sensor.suffix == sensor.suffix),
                    None,
                ),
            )
            for sensor in sensors
        ]
        report["enabled_without_orientation"] = [
            row["suffix"] for row in report["sensors"]
            if row["enabled"] and row["connected"] and "quaternion" not in row and "euler_deg" not in row
        ]
        report["ready"] = (
            report["ok"] and bool(report["configured_enabled"])
            and not report["missing_enabled"] and not report["enabled_without_orientation"]
        )

    return report


def _human_summary(report):
    station = report["station"]
    print("Awinda probe: " + ("ready" if report["ready"] else "not ready"))
    print(
        "Configured: %s enabled, %s disabled; connected: %s configured, %s enabled"
        % (
            report["configured_enabled"],
            report["configured_disabled"],
            report["connected_configured"],
            report["connected_enabled"],
        )
    )
    if station.get("port"):
        print("Station port: %s" % station["port"])
    if report["missing_enabled"]:
        print("Missing enabled: " + ", ".join(report["missing_enabled"]))
    for sensor in report["sensors"]:
        if not sensor["connected"]:
            continue
        print(
            "%s (%s): %s packet(s), battery=%s, euler=%s"
            % (
                sensor["tag"],
                sensor["suffix"],
                sensor["packets_received"],
                sensor["battery_percent"],
                sensor.get("euler_deg"),
            )
        )
    for error in report["errors"]:
        print("ERROR: " + error, file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="Manually inspect connected Xsens MTw Awinda sensors.")
    parser.add_argument(
        "--devices",
        type=Path,
        default=reader.DEVICES_YAML,
        help="Path to devices.yaml (default: AWINDA_DEVICES_PATH or image default)",
    )
    parser.add_argument("--seconds", type=float, default=3.0, help="Measurement sampling period after discovery.")
    parser.add_argument("--settle-seconds", type=float, default=2.0, help="Radio discovery period before sampling.")
    parser.add_argument("--radio-channel", type=int, default=reader.RADIO_CHANNEL, help="Awinda radio channel.")
    parser.add_argument("--json", action="store_true", help="Print the machine-readable JSON report.")
    args = parser.parse_args()
    if not all(math.isfinite(value) and value >= 0 for value in (args.seconds, args.settle_seconds)):
        parser.error("--seconds and --settle-seconds must be finite and non-negative")

    report = run_probe(args.devices, args.seconds, args.settle_seconds, args.radio_channel)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        _human_summary(report)
    raise SystemExit(0 if report["ok"] else 2)


if __name__ == "__main__":
    main()
