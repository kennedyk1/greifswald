#!/usr/bin/env python3
"""Run the MANUS ROS publisher only on its configured station host."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml


def main() -> None:
    host_id = os.environ.get("STATION_HOST_ID", "").strip()
    config_path = Path(os.environ.get("STATION_CONFIG", "/config/station.yaml"))
    if not host_id:
        print("STATION_HOST_ID is empty; MANUS agent exits.", file=sys.stderr)
        raise SystemExit(2)
    try:
        station = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        manus = station.get("manus", {})
    except (OSError, yaml.YAMLError) as exc:
        print(f"Cannot load {config_path}: {exc}", file=sys.stderr)
        raise SystemExit(2)
    if not isinstance(manus, dict) or not manus.get("enabled", True) or manus.get("host") != host_id:
        print(f"MANUS is not assigned to '{host_id}'; agent exits.", flush=True)
        return
    mode = manus.get("mode", "integrated")
    if mode != "integrated":
        print("The supplied MANUS Docker image currently supports only manus.mode: integrated.", file=sys.stderr)
        raise SystemExit(2)
    print(f"Starting MANUS publisher in {mode} mode on '{host_id}'.", flush=True)
    os.execvp("ros2", ["ros2", "run", "manus_ros2", "manus_data_publisher"])


if __name__ == "__main__":
    main()
