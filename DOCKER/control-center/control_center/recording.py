"""Own one rosbag session independently of browser requests."""

import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from station_runtime.config import StationConfigError, check_host, host_id, load_station, ros_domains, single_component_for_host


DATA_ROOT = Path("/data").resolve()


def directory_paths(directory: Path) -> dict[str, str]:
    paths = {"container": str(directory)}
    host_root = os.environ.get("CONTROL_CENTER_DATA_DIR", "")
    if Path(host_root).is_absolute():
        paths["host"] = str(Path(host_root) / directory.relative_to(DATA_ROOT))
    return paths


def recording_config() -> tuple[dict, dict, Path]:
    station = load_station()
    local = host_id()
    check_host(station, local)
    configured, actual = ros_domains(station)
    if configured != actual:
        raise StationConfigError(f"The active ROS domain is {actual}. The station requires {configured}.")
    recording = single_component_for_host(station, "recording", local)
    if recording is None:
        raise StationConfigError(f"The recorder is assigned to another host. This host is '{local}'.")
    configured_dir = recording.get("output_dir", "/data/bags")
    if not isinstance(configured_dir, str) or not configured_dir:
        raise StationConfigError("Set recording.output_dir to a directory inside the mounted /data directory.")
    output = Path(configured_dir).resolve()
    if output == DATA_ROOT or not output.is_relative_to(DATA_ROOT):
        raise StationConfigError("The recording destination must be inside the mounted /data directory.")
    return station, recording, output


class Capture(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=250)
    destination: str = Field(default="", max_length=160)
    allow_partial: bool = False

    @field_validator("topics")
    @classmethod
    def exact_topics(cls, names: list[str]) -> list[str]:
        if any(len(name) > 256 or not re.fullmatch(r"(?:/[A-Za-z_][A-Za-z0-9_]*)+", name) for name in names):
            raise ValueError("Select exact ROS topic names.")
        return sorted(set(names))

    @field_validator("destination")
    @classmethod
    def relative_destination(cls, value: str) -> str:
        if value and not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", value):
            raise ValueError("Choose a relative folder using letters, numbers, underscores and hyphens.")
        return value


class Recorder:
    def __init__(self, state: Path) -> None:
        self.state = state
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._started: float | None = None
        self._log: Path | None = None
        self._stopping = False
        self._stop_requested = False
        self._output: Path | None = None

    def start(self, request: Capture) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                raise ValueError("A recording session is already running.")
            if self._stopping:
                raise ValueError("The recorder is shutting down.")
            station, recording, output_root = recording_config()
            output = (output_root / request.destination).resolve()
            if not output.is_relative_to(output_root):
                raise ValueError("The recording destination must be inside the mounted /data directory.")
            recording["output_dir"] = str(output)
            recording["profiles"] = {"control-center": {"topics": request.topics}}
            run = Path(tempfile.mkdtemp(prefix="capture-", dir=self.state))
            config = run / "station.yaml"
            config.write_text(yaml.safe_dump(station), encoding="utf-8")
            log_path = run / "recording.log"
            command = [sys.executable, "-u", "-m", "station_runtime.recorder", "--profile", "control-center"]
            if request.allow_partial:
                command.append("--allow-partial")
            with log_path.open("w", encoding="utf-8") as log:
                self._process = subprocess.Popen(
                    command, stdout=log, stderr=subprocess.STDOUT,
                    env={**os.environ, "STATION_CONFIG": str(config)},
                )
            self._log = log_path
            self._output = output
            self._started = time.monotonic()
            self._stop_requested = False

    def stop(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None and not self._stop_requested:
                self._stop_requested = True
                self._process.send_signal(signal.SIGTERM)

    def close(self) -> None:
        with self._lock:
            self._stopping = True
            process = self._process
        self.stop()
        if process is not None and process.poll() is None:
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def status(self) -> dict:
        try:
            _, _, configured_dir = recording_config()
            directories = {"configured_directory": directory_paths(configured_dir)}
        except (OSError, RuntimeError, ValueError, yaml.YAMLError) as exc:
            directories = {"configuration_error": f"Recorder configuration error: {exc}"}
        with self._lock:
            if self._process is None:
                return {"state": "idle", "log": "", "elapsed": None, **directories}
            status = self._process.poll()
            with self._log.open("rb") as log:
                log.seek(max(0, self._log.stat().st_size - 10000))
                content = log.read().decode(errors="replace")
            failure = ""
            if status is None:
                state = "recording" if "Recording..." in content else "preflight"
                if self._stop_requested:
                    state = "stopping"
            elif self._stop_requested and (status == 130 or status == -signal.SIGTERM):
                state = "cancelled"
            elif status == 0:
                state = "complete"
            else:
                state = "failed"
                failure = (f"Recorder terminated by {signal.strsignal(-status)}."
                           if status < 0 else f"Recorder exited with code {status}.")
            return {
                **directories,
                "state": state,
                "log": content,
                "failure": failure,
                "exit_code": status,
                "elapsed": int(time.monotonic() - self._started) if status is None else None,
                "session_directory": directory_paths(self._output),
            }
