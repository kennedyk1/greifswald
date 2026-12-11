"""Report station configuration, the ROS graph and optional recording readiness."""

from __future__ import annotations

import argparse
import json

from .config import (
    StationConfigError, check_host, enabled_components_for_host, host_id, load_station,
    ros_domains, single_component_for_host,
)
from .preflight import inspect_topics, recording_profile, timeout_seconds


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect the station and its live ROS publishers.")
    parser.add_argument("--json", action="store_true", help="Print one machine-readable report.")
    parser.add_argument("--profile", help="Verify actual message delivery for a recording profile.")
    parser.add_argument("--timeout", type=float, help="Override the discovery and sampling timeout in seconds.")
    args = parser.parse_args()
    report = {
        "schema_version": 1,
        "ok": False,
        "host": None,
        "domain": {"configured": None, "actual": None},
        "assignments": {},
        "topics": [],
        "profile": args.profile,
        "recording": None,
        "errors": [],
    }

    try:
        current_host = host_id()
        report["host"] = current_host
        station = load_station()
        configured, actual = ros_domains(station)
        report["domain"] = {"configured": configured, "actual": actual}
        check_host(station, current_host)
        if configured != actual:
            raise StationConfigError(f"ROS_DOMAIN_ID is {actual}; station.yaml requires {configured}.")
        report["assignments"] = {
            "cameras": [camera["id"] for camera in enabled_components_for_host(station, "cameras", current_host)],
            **{
                key: single_component_for_host(station, key, current_host) is not None
                for key in ("awinda", "manus", "recording")
            },
        }
        recording = station.get("recording") or {}
        profile = recording_profile(recording, args.profile) if args.profile else None
        default_timeout = recording.get("startup_timeout_seconds", 30) if profile is not None else 2
        timeout = timeout_seconds(default_timeout if args.timeout is None else args.timeout)
        report.update(inspect_topics(timeout, profile))
        report["ok"] = True
    except (StationConfigError, RuntimeError, ValueError) as exc:
        report["errors"].append(str(exc))

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Host {report['host']}, ROS domain {report['domain']['actual']} (configured {report['domain']['configured']}).")
        for error in report["errors"]:
            print(f"ERROR: {error}")
        if report["ok"]:
            print("Assignments: " + json.dumps(report["assignments"]))
            for topic in report["topics"]:
                print(f"  {topic['name']} ({topic['publishers']} publisher(s))")
            if report["recording"] is not None:
                print(json.dumps(report["recording"], indent=2))

    if not report["ok"]:
        raise SystemExit(2)
    if report["recording"] is not None and not report["recording"]["ready"]:
        raise SystemExit(4)


if __name__ == "__main__":
    main()
