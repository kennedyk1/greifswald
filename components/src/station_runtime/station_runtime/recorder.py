"""Verify a recording profile, start rosbag2 and check the resulting MCAP."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

from .config import StationConfigError, check_host, host_id, load_station, ros_domains, single_component_for_host
from .preflight import inspect_topics, recording_profile, timeout_seconds


STOP_REQUESTED = False


def _stop(_signum: int, _frame: object) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True


def _record(output: Path, topics: list[str]) -> int:
    command = [
        "ros2", "bag", "record", "--storage", "mcap", "--output", str(output),
        "--disable-keyboard-controls", "--topics", *topics,
    ]
    child = subprocess.Popen(command, start_new_session=True)
    while child.poll() is None and not STOP_REQUESTED:
        time.sleep(0.1)
    if child.poll() is None:
        child.send_signal(signal.SIGINT)
        try:
            return child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            print("rosbag2 timed out while closing the bag.", file=sys.stderr)
            return 5
    return child.wait()


def _message_counts(output: Path) -> dict[str, int]:
    metadata = yaml.safe_load((output / "metadata.yaml").read_text(encoding="utf-8"))
    return {
        row["topic_metadata"]["name"]: row["message_count"]
        for row in metadata["rosbag2_bagfile_information"]["topics_with_message_count"]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify and record a configured ROS 2 bag profile.")
    parser.add_argument("--profile", default=os.environ.get("RECORDING_PROFILE", "full_capture"))
    parser.add_argument("--dry-run", action="store_true", help="Verify topic data without creating a bag.")
    parser.add_argument("--allow-partial", action="store_true", help="Allow recording only topics that delivered data.")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    try:
        current_host = host_id()
        station = load_station()
        check_host(station, current_host)
        configured_domain, actual_domain = ros_domains(station)
        if configured_domain != actual_domain:
            raise StationConfigError(
                f"ROS_DOMAIN_ID is {actual_domain}; station.yaml requires {configured_domain}."
            )
        recording = single_component_for_host(station, "recording", current_host)
        if recording is None:
            raise StationConfigError(f"Recording is not assigned to '{current_host}'.")
        profile = recording_profile(recording, args.profile)
        timeout = timeout_seconds(recording.get("startup_timeout_seconds", 30))
    except StationConfigError as exc:
        print(f"Recorder configuration error: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(2)

    print(f"Checking selected topics for up to {timeout:g} seconds.", flush=True)
    try:
        selection = inspect_topics(timeout, profile, cancelled=lambda: STOP_REQUESTED)["recording"]
    except (RuntimeError, ValueError) as exc:
        print(f"Recorder could not inspect ROS topics: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(3)
    if STOP_REQUESTED:
        print("Recording cancelled before a bag was created.", flush=True)
        raise SystemExit(130)
    topics = selection["ready_topics"]
    print(json.dumps(selection, indent=2), flush=True)
    if not topics or (not selection["ready"] and not args.allow_partial):
        print("Recording preflight failed. No bag was created.", file=sys.stderr, flush=True)
        raise SystemExit(4)
    if args.dry_run:
        return

    output_root = Path(str(recording.get("output_dir", "/data/bags")))
    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f")
    output = output_root / f"{timestamp}_{args.profile}"
    try:
        output_root.mkdir(parents=True, exist_ok=True)
        print(f"Starting rosbag at {output}. Press Ctrl+C to finish.", flush=True)
        status = _record(output, topics)
        counts = _message_counts(output)
        empty_topics = [topic for topic in topics if not counts.get(topic)]
        report = {
            "schema_version": 1,
            "profile": args.profile,
            "host": current_host,
            "ros_domain_id": actual_domain,
            "partial": not selection["ready"],
            "preflight": selection,
            "message_counts": counts,
            "empty_topics": empty_topics,
            "rosbag_exit_code": status,
        }
        (output / "station_capture.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, KeyError, TypeError, yaml.YAMLError) as exc:
        print(f"Recorder could not verify the bag at {output}: {exc}", file=sys.stderr)
        raise SystemExit(5)
    if status or empty_topics:
        print(f"Recording incomplete. Inspect {output}/station_capture.json.", file=sys.stderr)
        raise SystemExit(5)
    print("Recording verified. Message counts: " + json.dumps(counts), flush=True)


if __name__ == "__main__":
    main()
