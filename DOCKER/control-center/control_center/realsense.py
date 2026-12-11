"""Deploy the camera agent for the selected RealSense serials on an SSH host."""

from __future__ import annotations

import json
import shlex
from typing import TYPE_CHECKING

import yaml
from pydantic import BaseModel, Field, model_validator

if TYPE_CHECKING:
    from .remote import Result, SSH


IMAGE = (
    "kennedyk1/uni-greifswald-realsense:jazzy-v0.1.0"
    "@sha256:9e5c97c4a8195bef707e0d2dae6216f54fc7362e494abee770761e12d9d50dae"
)
PROJECT = "greifswald-realsense"
SERVICE = "camera-agent"
DIRECTORY = ".local/share/greifswald/realsense"


class Streams(BaseModel):
    color: bool = True
    depth: bool = True
    infra1: bool = False
    infra2: bool = False
    gyro: bool = False
    accel: bool = False


class Features(BaseModel):
    align_depth: bool = False
    pointcloud: bool = False
    sync: bool = True
    rgbd: bool = False
    emitter_enabled: int = Field(default=1, ge=0, le=1)


class Camera(BaseModel):
    serial: str = Field(pattern=r"^[A-Za-z0-9]+$", max_length=32)
    camera_name: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", max_length=64)
    enabled: bool = False
    streams: Streams
    features: Features

    @model_validator(mode="after")
    def stream_requirements(self) -> Camera:
        if self.enabled and not any(self.streams.model_dump().values()):
            raise ValueError(f"Enable at least one stream for camera {self.serial}.")
        if self.enabled and self.features.pointcloud and not self.streams.depth:
            raise ValueError(f"Enable depth for the point cloud on camera {self.serial}.")
        if self.enabled and (self.features.align_depth or self.features.rgbd):
            if not (self.streams.color and self.streams.depth):
                raise ValueError(f"Enable color and depth for alignment or RGBD on camera {self.serial}.")
        if self.enabled and self.features.rgbd and not (self.features.align_depth and self.features.sync):
            raise ValueError(f"Enable alignment and synchronization for RGBD on camera {self.serial}.")
        return self

    @property
    def name(self) -> str:
        return self.camera_name or f"camera_{self.serial}"


def compose_config(
    cameras: list[Camera], domain: int, rmw: str, recorder_address: str,
    profiles: dict[str, dict[str, str]],
) -> str:
    settings = [camera.model_dump() for camera in cameras]
    station = {
        "version": 1,
        "ros": {"domain_id": domain},
        "hosts": {"realsense": {"label": "RealSense sensor computer"}},
        "cameras": [
            {
                **camera.model_dump(),
                "id": f"camera_{camera.serial}",
                "camera_name": camera.name,
                "camera_namespace": "cameras",
                "host": "realsense",
                "profiles": profiles.get(camera.serial, {}),
            }
            for camera in cameras
        ],
    }
    return json.dumps({
        "name": PROJECT,
        "x-camera-settings": settings,
        "services": {
            SERVICE: {
                "image": IMAGE,
                "network_mode": "host",
                "ipc": "host",
                "privileged": True,
                "init": True,
                "restart": "unless-stopped",
                "stop_grace_period": "20s",
                "environment": {
                    "ROS_DOMAIN_ID": str(domain),
                    "ROS_AUTOMATIC_DISCOVERY_RANGE": "SUBNET",
                    "ROS_STATIC_PEERS": recorder_address,
                    "RMW_IMPLEMENTATION": rmw,
                    "STATION_HOST_ID": "realsense",
                    "STATION_CONFIG": "/config/station.yaml",
                },
                "volumes": [
                    "./data:/data",
                    "/dev/bus/usb:/dev/bus/usb",
                ],
                "configs": [{"source": "station", "target": "/config/station.yaml"}],
            },
        },
        "configs": {"station": {"content": yaml.safe_dump(station, sort_keys=False)}},
    }, indent=2) + "\n"


def read_camera_compose(ssh: SSH) -> dict:
    result = ssh.run(f'path="$HOME/{DIRECTORY}/compose.yaml"; if [ -f "$path" ]; then cat "$path"; fi')
    if result.code or not result.stdout:
        return {}
    try:
        config = json.loads(result.stdout)
        return config if isinstance(config, dict) else {}
    except ValueError:
        return {}


def saved_camera_settings(ssh: SSH) -> list[dict]:
    try:
        settings = read_camera_compose(ssh).get("x-camera-settings", [])
        return [Camera.model_validate(item).model_dump() for item in settings]
    except (ValueError, TypeError):
        return []


def saved_stream_profiles(ssh: SSH) -> dict[str, dict[str, str]]:
    compose = read_camera_compose(ssh)
    if not compose:
        return {}
    try:
        station = yaml.safe_load(compose["configs"]["station"]["content"])
        return {
            camera["serial"]: {
                stream: profile for stream, profile in camera.get("profiles", {}).items()
                if stream in {"color", "depth", "infra"} and isinstance(profile, str)
            }
            for camera in station["cameras"]
        }
    except (KeyError, TypeError, AttributeError, yaml.YAMLError):
        return {}


def require_ok(result: Result, action: str) -> None:
    if result.code:
        raise RuntimeError(f"{action} failed. {result.detail()}")


def apply_cameras(ssh: SSH, cameras: list[Camera], domain: int, rmw: str) -> dict:
    transport = ssh.client.get_transport()
    if transport is None:
        raise RuntimeError("The SSH session is disconnected.")
    recorder_address = transport.sock.getsockname()[0]
    source = ssh.run('connection=${SSH_CONNECTION:-}; printf "%s" "${connection%% *}"').stdout.strip()
    enabled = [camera for camera in cameras if camera.enabled]
    run_docker = ssh.run
    docker_info = "docker info --format '{{.ServerVersion}}'"
    if ssh.run(docker_info).code:
        run_docker = ssh.sudo
        require_ok(run_docker(docker_info), "Docker access")

    if enabled:
        listing = run_docker("docker ps --format " + shlex.quote(
            '{{.Names}}|{{.Image}}|{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.service"}}'
        ))
        require_ok(listing, "Checking running containers")
        for line in listing.stdout.splitlines():
            name, image, project, service = line.split("|")
            if project != PROJECT and ("realsense" in image.lower() or service == SERVICE):
                raise RuntimeError(f"Stop the existing RealSense container {name} before applying these settings.")
        if run_docker(shlex.join(["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE])).code:
            pull = shlex.join(["timeout", "--kill-after=5s", "180s", "docker", "pull", IMAGE])
            require_ok(run_docker(pull, limit=190), "Downloading the RealSense image")

    install = f"""set -eu
umask 077
directory="$HOME/{DIRECTORY}"
mkdir -p "$directory"
candidate=$(mktemp "$directory/compose.XXXXXX")
trap 'rm -f -- "$candidate"' EXIT
cat > "$candidate"
mv -f -- "$candidate" "$directory/compose.yaml"
printf '%s\n' "$directory/compose.yaml"
"""
    payload = compose_config(cameras, domain, rmw, recorder_address, saved_stream_profiles(ssh))
    written = ssh.run("sh -c " + shlex.quote(install), input_text=payload)
    require_ok(written, "Saving the camera configuration")
    compose = ["docker", "compose", "--project-name", PROJECT, "--file", written.stdout.strip()]
    if enabled:
        command = [*compose, "up", "-d", "--force-recreate", "--wait", "--wait-timeout", "25", SERVICE]
    else:
        command = [*compose, "stop", SERVICE]
    require_ok(run_docker(shlex.join(["timeout", "--kill-after=5s", "60s", *command]), limit=70),
               "Starting the RealSense publisher" if enabled else "Stopping the RealSense publisher")
    return {
        "running": bool(enabled),
        "topic_prefixes": [f"/cameras/{camera.name}/" for camera in enabled],
        "ssh_source_translated": bool(source and source != recorder_address),
    }
