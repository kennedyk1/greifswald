"""Small browser UI for the shared Docker station configuration."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import streamlit as st
import yaml


CONFIG_PATH = Path(os.environ.get("STATION_CONFIG", "/config/station.yaml"))
EXAMPLE_PATH = CONFIG_PATH.with_name("station.example.yaml")
DEVICES_PATH = Path("/awinda-config/devices.yaml")


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a YAML mapping.")
    return data


def save_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def host_names(data: dict[str, Any]) -> list[str]:
    hosts = data.get("hosts", {})
    return list(hosts) if isinstance(hosts, dict) else []


def normalized_camera(row: dict[str, Any]) -> dict[str, Any]:
    camera_id = str(row.get("id", "")).strip()
    return {
        "id": camera_id,
        "host": str(row.get("host", "")).strip(),
        "enabled": bool(row.get("enabled", True)),
        "serial": str(row.get("serial", "")).strip(),
        "camera_name": str(row.get("camera_name", camera_id)).strip() or camera_id,
        "camera_namespace": str(row.get("camera_namespace", f"cameras/{camera_id}")).strip(),
        "streams": {
            "color": bool(row.get("color", True)),
            "depth": bool(row.get("depth", True)),
            "infra1": bool(row.get("infra1", False)),
            "infra2": bool(row.get("infra2", False)),
            "gyro": bool(row.get("gyro", False)),
            "accel": bool(row.get("accel", False)),
        },
        "features": {
            "sync": bool(row.get("sync", True)),
            "align_depth": bool(row.get("align_depth", True)),
            "pointcloud": bool(row.get("pointcloud", True)),
            "rgbd": bool(row.get("rgbd", False)),
            "emitter_enabled": int(row.get("emitter", 1)),
        },
        "profiles": {
            "color": str(row.get("color_profile", "640x480x30")),
            "depth": str(row.get("depth_profile", "640x480x30")),
            "infra": str(row.get("infra_profile", "640x480x30")),
        },
    }


def camera_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for camera in data.get("cameras", []):
        streams = camera.get("streams", {})
        features = camera.get("features", {})
        profiles = camera.get("profiles", {})
        rows.append(
            {
                "id": camera.get("id", ""),
                "host": camera.get("host", ""),
                "enabled": camera.get("enabled", True),
                "serial": str(camera.get("serial", "")),
                "camera_name": camera.get("camera_name", camera.get("id", "")),
                "camera_namespace": camera.get("camera_namespace", ""),
                "color": streams.get("color", True),
                "depth": streams.get("depth", True),
                "infra1": streams.get("infra1", False),
                "infra2": streams.get("infra2", False),
                "gyro": streams.get("gyro", False),
                "accel": streams.get("accel", False),
                "sync": features.get("sync", True),
                "align_depth": features.get("align_depth", True),
                "pointcloud": features.get("pointcloud", True),
                "rgbd": features.get("rgbd", False),
                "emitter": features.get("emitter_enabled", 1),
                "color_profile": profiles.get("color", "640x480x30"),
                "depth_profile": profiles.get("depth", "640x480x30"),
                "infra_profile": profiles.get("infra", "640x480x30"),
            }
        )
    return rows


def validate(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    hosts = host_names(data)
    if not hosts:
        errors.append("Configure at least one computer.")
    cameras = data.get("cameras", [])
    ids = [str(camera.get("id", "")) for camera in cameras]
    if any(not value for value in ids):
        errors.append("Every camera needs an id.")
    if len(ids) != len(set(ids)):
        errors.append("Camera ids must be unique.")
    enabled_serials = [str(camera.get("serial", "")) for camera in cameras if camera.get("enabled", True)]
    if any(not serial for serial in enabled_serials):
        errors.append("Every enabled camera needs its USB serial number.")
    if len(enabled_serials) != len(set(enabled_serials)):
        errors.append("The same enabled camera serial was entered more than once.")
    for camera in cameras:
        if camera.get("host") not in hosts:
            errors.append(f"Camera '{camera.get('id', '?')}' points to an unknown computer.")
    for key in ("awinda", "manus", "recording"):
        component = data.get(key, {})
        if component and component.get("host") not in hosts:
            errors.append(f"{key} points to an unknown computer.")
    return errors


def split_lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def main() -> None:
    st.set_page_config(page_title="Greifswald Sensor Station", layout="wide")
    st.title("Greifswald Sensor Station")
    st.caption("Configure once, then use the same station.yaml on every Docker computer.")

    try:
        data = load_yaml(CONFIG_PATH)
    except ValueError as exc:
        st.error(str(exc))
        return
    if not data:
        st.warning("station.yaml has not been created yet.")
        if st.button("Create from the example", type="primary"):
            try:
                save_yaml(CONFIG_PATH, load_yaml(EXAMPLE_PATH))
            except (OSError, ValueError) as exc:
                st.error(f"Could not create station.yaml: {exc}")
            else:
                st.rerun()
        return

    errors = validate(data)
    if errors:
        st.error("\n".join(f"• {error}" for error in errors))
    else:
        st.success("Configuration is structurally valid.")

    overview, cameras_tab, motion, recording, advanced = st.tabs(
        ["Overview", "Cameras", "Awinda and MANUS", "Recording", "Advanced"]
    )
    with overview:
        st.subheader("Where each service runs")
        rows = []
        for host in host_names(data):
            assigned = [f"Camera: {camera['id']}" for camera in data.get("cameras", []) if camera.get("host") == host and camera.get("enabled", True)]
            if data.get("awinda", {}).get("enabled", True) and data.get("awinda", {}).get("host") == host:
                assigned.append("Awinda + ROS bridge")
            if data.get("manus", {}).get("enabled", True) and data.get("manus", {}).get("host") == host:
                assigned.append("MANUS Metagloves")
            if data.get("recording", {}).get("host") == host:
                assigned.append("Recorder and control panel")
            rows.append({"Computer id": host, "Assigned services": ", ".join(assigned) or "None"})
        st.dataframe(rows, use_container_width=True, hide_index=True)
        st.info(
            "On each computer set its own STATION_HOST_ID in DOCKER/.env. Keep this station.yaml and ROS_DOMAIN_ID identical on all computers."
        )

    with cameras_tab:
        st.subheader("RealSense cameras")
        st.caption("One line corresponds to one physical camera. The assigned computer is the one where its USB cable is connected.")
        edited = st.data_editor(
            camera_rows(data),
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            column_config={
                "host": st.column_config.SelectboxColumn("host", options=host_names(data), required=True),
                "emitter": st.column_config.NumberColumn("IR emitter", min_value=0, max_value=1, step=1),
            },
            key="camera_editor",
        )
        if st.button("Save camera configuration", type="primary"):
            candidate = copy.deepcopy(data)
            candidate["cameras"] = [normalized_camera(row) for row in edited]
            candidate_errors = validate(candidate)
            if candidate_errors:
                st.error("\n".join(f"• {error}" for error in candidate_errors))
            else:
                save_yaml(CONFIG_PATH, candidate)
                st.success("Cameras saved. Restart the station services on the affected computers.")

    with motion:
        st.subheader("Motion capture")
        hosts = host_names(data)
        awinda = data.setdefault("awinda", {})
        manus = data.setdefault("manus", {})
        col1, col2 = st.columns(2)
        with col1:
            awinda_enabled = st.checkbox("Enable Xsens MTw Awinda", value=awinda.get("enabled", True))
            awinda_host = st.selectbox("Awinda computer", hosts, index=hosts.index(awinda.get("host")) if awinda.get("host") in hosts else 0)
            st.caption("Individual MTw sensors are enabled/disabled in the list below.")
        with col2:
            manus_enabled = st.checkbox("Enable MANUS Metagloves", value=manus.get("enabled", False))
            manus_host = st.selectbox("MANUS computer", hosts, index=hosts.index(manus.get("host")) if manus.get("host") in hosts else 0)
            manus_mode = st.selectbox("MANUS mode", ["integrated"])
        if st.button("Save motion assignment", type="primary"):
            candidate = copy.deepcopy(data)
            candidate["awinda"].update({"enabled": awinda_enabled, "host": awinda_host})
            candidate["manus"].update({"enabled": manus_enabled, "host": manus_host, "mode": manus_mode})
            candidate_errors = validate(candidate)
            if candidate_errors:
                st.error("\n".join(f"• {error}" for error in candidate_errors))
            else:
                save_yaml(CONFIG_PATH, candidate)
                st.success("Motion assignment saved.")

        with st.expander("MTw sensors in devices.yaml"):
            if not DEVICES_PATH.is_file():
                st.warning("The Awinda devices.yaml is not mounted in this control panel.")
            else:
                devices_text = st.text_area("devices.yaml", DEVICES_PATH.read_text(encoding="utf-8"), height=360)
                if st.button("Save MTw sensor list"):
                    try:
                        devices = yaml.safe_load(devices_text)
                        if not isinstance(devices, dict) or not isinstance(devices.get("devices"), list):
                            raise ValueError("devices.yaml needs a top-level devices list.")
                        DEVICES_PATH.write_text(devices_text, encoding="utf-8")
                    except (OSError, ValueError, yaml.YAMLError) as exc:
                        st.error(f"Could not save devices.yaml: {exc}")
                    else:
                        st.success("MTw sensor list saved. Restart Awinda on its assigned computer.")

    with recording:
        st.subheader("Recording profiles")
        record = data.setdefault("recording", {})
        hosts = host_names(data)
        recorder_host = st.selectbox("Recorder computer", hosts, index=hosts.index(record.get("host")) if record.get("host") in hosts else 0)
        profiles = record.setdefault("profiles", {})
        if not profiles:
            profiles["full_capture"] = {"topics": [], "topic_patterns": []}
        profile_name = st.selectbox("Profile", list(profiles))
        selected = profiles[profile_name]
        topics = st.text_area("Exact topics (one per line)", "\n".join(selected.get("topics", [])), key=f"topics-{profile_name}")
        patterns = st.text_area("Topic patterns (one per line)", "\n".join(selected.get("topic_patterns", [])), key=f"patterns-{profile_name}")
        new_profile = st.text_input("New profile name (optional)")
        if st.button("Save recording profile", type="primary"):
            candidate = copy.deepcopy(data)
            candidate["recording"]["host"] = recorder_host
            target = new_profile.strip() or profile_name
            if not target.replace("_", "").replace("-", "").isalnum():
                st.error("Profile name may use letters, numbers, '_' and '-'.")
            else:
                candidate["recording"].setdefault("profiles", {})[target] = {
                    "topics": split_lines(topics),
                    "topic_patterns": split_lines(patterns),
                }
                candidate_errors = validate(candidate)
                if candidate_errors:
                    st.error("\n".join(f"• {error}" for error in candidate_errors))
                else:
                    save_yaml(CONFIG_PATH, candidate)
                    st.success(f"Recording profile '{target}' saved.")
        st.code(
            f"docker compose run --rm recorder ros2 run station_runtime station-recorder --profile {profile_name}",
            language="bash",
        )
        st.caption("Run the displayed command from DOCKER/ on the recorder computer. Bags are saved in DOCKER/data/bags/.")

    with advanced:
        st.subheader("Shared configuration file")
        st.code(CONFIG_PATH.read_text(encoding="utf-8"), language="yaml")
        st.caption(
            "Use the normal screens above for changes. After saving, distribute the exact same config/station.yaml to all station computers; "
            "if you changed the MTw list, copy components/mtw_awinda/devices.yaml to the motion computer too."
        )


if __name__ == "__main__":
    main()
