#!/usr/bin/env python3
"""Only start the licensed Awinda reader on the computer selected in station.yaml."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml


def main() -> None:
    host_id = os.environ.get("STATION_HOST_ID", "").strip()
    config_path = Path(os.environ.get("STATION_CONFIG", "/config/station.yaml"))
    if not host_id:
        print("STATION_HOST_ID is empty; Awinda agent exits.", file=sys.stderr)
        raise SystemExit(2)
    try:
        station = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        awinda = station.get("awinda", {})
    except (OSError, yaml.YAMLError) as exc:
        print(f"Cannot load {config_path}: {exc}", file=sys.stderr)
        raise SystemExit(2)
    if not isinstance(awinda, dict) or not awinda.get("enabled", True) or awinda.get("host") != host_id:
        print(f"Awinda is not assigned to '{host_id}'; agent exits.", flush=True)
        return
    os.environ["AWINDA_DEVICES_PATH"] = str(awinda.get("devices_file", "/opt/awinda/devices.yaml"))
    os.environ["AWINDA_CAPTURE_POLICY"] = str(awinda.get("capture_policy", "all_enabled"))
    os.environ["AWINDA_DISCOVERY_SECONDS"] = str(awinda.get("discovery_timeout_seconds", 15))
    os.environ["AWINDA_UDP_HOST"] = str(awinda.get("udp_host", "127.0.0.1"))
    os.environ["AWINDA_UDP_PORT"] = str(awinda.get("udp_port", 5000))
    script = Path(__file__).with_name("awinda_udp_publisher.py")
    os.execv(sys.executable, [sys.executable, str(script)])


if __name__ == "__main__":
    main()
