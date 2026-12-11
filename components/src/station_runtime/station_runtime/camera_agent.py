"""Start exactly the RealSense cameras assigned to this computer."""

from __future__ import annotations

import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml

from .config import StationConfigError, bool_value, check_host, enabled_components_for_host, host_id, load_station


STOP_REQUESTED = False


def _stop(_signum: int, _frame: object) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True


def _camera_parameters(camera: dict) -> dict:
    streams = camera.get("streams", {})
    features = camera.get("features", {})
    profiles = camera.get("profiles", {})
    if not isinstance(streams, dict) or not isinstance(features, dict) or not isinstance(profiles, dict):
        raise StationConfigError(f"Camera {camera['id']} needs streams, features and profiles mappings.")

    serial = str(camera["serial"]).lstrip("_")
    if not serial:
        raise StationConfigError(f"Camera {camera['id']} has an empty serial.")
    return {
        "serial_no": f"_{serial}",
        "camera_name": str(camera.get("camera_name", camera["id"])),
        "enable_color": bool_value(streams, "color", True),
        "enable_depth": bool_value(streams, "depth", True),
        "enable_infra1": bool_value(streams, "infra1"),
        "enable_infra2": bool_value(streams, "infra2"),
        "enable_gyro": bool_value(streams, "gyro"),
        "enable_accel": bool_value(streams, "accel"),
        "enable_sync": bool_value(features, "sync", True),
        "enable_rgbd": bool_value(features, "rgbd"),
        "align_depth.enable": bool_value(features, "align_depth", True),
        "pointcloud.enable": bool_value(features, "pointcloud", True),
        "depth_module.emitter_enabled": int(features.get("emitter_enabled", 1)),
        "depth_module.depth_profile": str(profiles.get("depth", "640x480x30")),
        "depth_module.infra_profile": str(profiles.get("infra", "640x480x30")),
        "rgb_camera.color_profile": str(profiles.get("color", "640x480x30")),
    }


def _params_path(camera_id: str) -> Path:
    directory = Path("/data/runtime/cameras")
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{camera_id}.yaml"


def _launch_camera(camera: dict) -> subprocess.Popen:
    camera_id = str(camera["id"])
    node_name = str(camera.get("camera_name", camera_id))
    namespace = str(camera.get("camera_namespace", f"cameras/{camera_id}")).strip("/")
    if not namespace:
        raise StationConfigError(f"Camera {camera_id} has an empty camera_namespace.")
    params_file = _params_path(camera_id)
    params_file.write_text(
        yaml.safe_dump({f"/{namespace}/{node_name}": {"ros__parameters": _camera_parameters(camera)}}, sort_keys=False),
        encoding="utf-8",
    )
    command = [
        "ros2",
        "run",
        "realsense2_camera",
        "realsense2_camera_node",
        "--ros-args",
        "-r",
        f"__node:={node_name}",
        "-r",
        f"__ns:=/{namespace}",
        "--params-file",
        str(params_file),
    ]
    print(f"Starting camera '{camera_id}' in /{namespace} (serial {camera['serial']}).", flush=True)
    return subprocess.Popen(command)


def main() -> None:
    try:
        current_host = host_id()
        station = load_station()
        check_host(station, current_host)
        cameras = enabled_components_for_host(station, "cameras", current_host)
    except StationConfigError as exc:
        print(f"camera-agent configuration error: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(2)

    if not cameras:
        print(f"No enabled cameras are assigned to '{current_host}'; camera agent exits.", flush=True)
        return
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    processes = []
    try:
        for camera in cameras:
            if STOP_REQUESTED:
                break
            processes.append(_launch_camera(camera))
        while not STOP_REQUESTED:
            for camera, process in zip(cameras, processes):
                status = process.poll()
                if status is not None:
                    raise RuntimeError(f"RealSense camera '{camera['id']}' exited with status {status}.")
            time.sleep(0.5)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        deadline = time.monotonic() + 10
        for process in processes:
            if process.poll() is None:
                try:
                    process.wait(timeout=max(0.1, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    main()
