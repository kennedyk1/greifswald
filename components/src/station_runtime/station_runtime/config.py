"""Shared, deliberately small schema helpers for station.yaml."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml


class StationConfigError(ValueError):
    """The station configuration cannot safely be used."""


def configured_path() -> Path:
    return Path(os.environ.get("STATION_CONFIG", "/config/station.yaml"))


def host_id() -> str:
    value = os.environ.get("STATION_HOST_ID", "").strip()
    if not value:
        raise StationConfigError("STATION_HOST_ID is empty. Set it in DOCKER/.env.")
    return value


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise StationConfigError(f"{label} must be a YAML mapping.")
    return value


def _list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise StationConfigError(f"{label} must be a YAML list.")
    return value


def load_station(path: Path | None = None) -> dict[str, Any]:
    path = path or configured_path()
    if not path.is_file():
        raise StationConfigError(f"Station configuration was not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise StationConfigError(f"Cannot read station configuration {path}: {exc}") from exc

    data = _mapping(data, "station.yaml")
    if data.get("version") != 1:
        raise StationConfigError("station.yaml must declare version: 1.")
    hosts = _mapping(data.get("hosts"), "hosts")
    if not hosts:
        raise StationConfigError("hosts cannot be empty.")
    for name in hosts:
        if not isinstance(name, str) or not name:
            raise StationConfigError("Every host id must be a non-empty string.")

    for camera in _list(data.get("cameras", []), "cameras"):
        camera = _mapping(camera, "camera")
        _check_component_host(camera, hosts, "camera")
        if not camera.get("id") or not camera.get("serial"):
            raise StationConfigError("Every camera needs both id and serial.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", str(camera["id"])):
            raise StationConfigError("Camera ids must use only letters, numbers, '_' or '-'.")

    for key in ("awinda", "manus", "recording"):
        value = data.get(key)
        if value is not None:
            _check_component_host(_mapping(value, key), hosts, key)

    ids = [str(camera["id"]) for camera in data.get("cameras", [])]
    if len(ids) != len(set(ids)):
        raise StationConfigError("Camera ids must be unique.")
    enabled_serials = [
        str(camera["serial"]).lstrip("_")
        for camera in data.get("cameras", []) if camera.get("enabled", True)
    ]
    if len(enabled_serials) != len(set(enabled_serials)):
        raise StationConfigError("An enabled RealSense serial may only appear once.")
    return data


def check_host(data: dict[str, Any], current_host: str) -> None:
    if current_host not in data["hosts"]:
        raise StationConfigError(f"STATION_HOST_ID '{current_host}' is absent from station.yaml.")


def domain_id(value: Any, label: str) -> int:
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]+", str(value)):
        raise StationConfigError(f"{label} must be an integer from 0 to 232.")
    result = int(value)
    if result > 232:
        raise StationConfigError(f"{label} must be an integer from 0 to 232.")
    return result


def ros_domains(station: dict[str, Any]) -> tuple[int, int]:
    ros = _mapping(station.get("ros", {}), "ros")
    configured = domain_id(ros.get("domain_id", 0), "ros.domain_id")
    actual = domain_id(os.environ.get("ROS_DOMAIN_ID", "0"), "ROS_DOMAIN_ID")
    return configured, actual


def _check_component_host(component: dict[str, Any], hosts: dict[str, Any], label: str) -> None:
    assigned = component.get("host")
    if not isinstance(assigned, str) or assigned not in hosts:
        raise StationConfigError(f"{label}.host must name one of: {', '.join(hosts)}")


def enabled_components_for_host(data: dict[str, Any], key: str, current_host: str) -> list[dict[str, Any]]:
    components = data.get(key, [])
    if not isinstance(components, list):
        raise StationConfigError(f"{key} must be a list.")
    return [
        component
        for component in components
        if component.get("host") == current_host and component.get("enabled", True)
    ]


def single_component_for_host(data: dict[str, Any], key: str, current_host: str) -> dict[str, Any] | None:
    component = data.get(key)
    if not isinstance(component, dict):
        return None
    if component.get("host") != current_host or not component.get("enabled", True):
        return None
    return component


def bool_value(mapping: dict[str, Any], key: str, default: bool = False) -> bool:
    value = mapping.get(key, default)
    if not isinstance(value, bool):
        raise StationConfigError(f"{key} must be true or false.")
    return value
