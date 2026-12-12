"""SSH identity, Docker bootstrap and bounded sensor checks."""

from __future__ import annotations

import json
import shlex
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import paramiko
from pydantic import BaseModel, Field, SecretStr, field_validator

from .realsense import IMAGE as REALSENSE_IMAGE, saved_camera_settings
from .realsense_inventory import probe_realsense


PROBES = {
    "awinda": (
        "kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0@sha256:4e6c1407a2e0da75f1893ec68ecd8be50ea4527f3145f7a4237a87b86d261668",
        ("station-awinda-probe", "--seconds", "3", "--json"),
    ),
    "manus": (
        "kennedyk1/uni-greifswald-manus:3.1.1-jazzy-v0.1.0@sha256:3d28c8612b75a69bbe1265206f3e8208ffc4aa1732f4bd3e26efffc8e0790307",
        ("station-manus-probe", "--seconds", "5", "--json"),
    ),
}

HOST_FACTS = """set -eu
. /etc/os-release
printf '%s\n' "${PRETTY_NAME:-Linux}" "$(uname -m)"
if command -v docker >/dev/null 2>&1; then printf 'installed\n'; else printf 'missing\n'; fi
"""

REGISTRY_CHECK = """if command -v curl >/dev/null 2>&1; then
    curl -sS -o /dev/null -w '%{http_code}' --max-time 7 https://registry-1.docker.io/v2/
elif command -v python3 >/dev/null 2>&1; then
    python3 -c 'from urllib.request import urlopen; from urllib.error import HTTPError
try:
    print(urlopen("https://registry-1.docker.io/v2/", timeout=7).status)
except HTTPError as error:
    print(error.code)'
else
    exit 3
fi"""


class Host(BaseModel):
    address: str = Field(min_length=1, max_length=253, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9.:_-]*$|^::[a-zA-Z0-9:.]*$")
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: SecretStr | None = None

    @field_validator("password")
    @classmethod
    def single_line(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            secret = value.get_secret_value()
            if len(secret) > 1024 or any(char in secret for char in "\x00\n\r"):
                raise ValueError("Invalid password format.")
        return value


@dataclass(frozen=True)
class Result:
    code: int
    stdout: str
    stderr: str

    def detail(self) -> str:
        return (self.stderr.strip() or self.stdout.strip() or f"Exit code {self.code}")[-1500:]


class HostIdentityChanged(paramiko.SSHException):
    pass


class HostKeyStore(paramiko.MissingHostKeyPolicy):
    """Remember the first authenticated host key and reject later changes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.pending: tuple[str, str, str] | None = None

    @staticmethod
    def _record(db: sqlite3.Connection, name: str) -> tuple[str, str] | None:
        db.execute("CREATE TABLE IF NOT EXISTS host_keys (host TEXT PRIMARY KEY, key_type TEXT, public_key TEXT)")
        return db.execute("SELECT key_type, public_key FROM host_keys WHERE host = ?", (name,)).fetchone()

    def missing_host_key(self, _client: paramiko.SSHClient, hostname: str, key: paramiko.PKey) -> None:
        with sqlite3.connect(self.path) as db:
            known = self._record(db, hostname)
        received = (key.get_name(), key.get_base64())
        if known is not None and known != received:
            raise HostIdentityChanged("The saved SSH host identity has changed.")
        self.pending = (hostname, *received)

    def remember(self) -> None:
        if self.pending is None:
            return
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            host, key_type, public_key = self.pending
            known = self._record(db, host)
            if known is not None and known != (key_type, public_key):
                raise HostIdentityChanged("The saved SSH host identity has changed.")
            db.execute("INSERT OR IGNORE INTO host_keys VALUES (?, ?, ?)", self.pending)


class SSH:
    def __init__(self, host: Host, state: Path) -> None:
        self.host = host
        self.client = paramiko.SSHClient()
        self.policy = HostKeyStore(state / "ssh-hosts.sqlite3")
        self.client.set_missing_host_key_policy(self.policy)

    def __enter__(self) -> SSH:
        if not self.host.password or not self.host.password.get_secret_value():
            raise ValueError("Provide the SSH password for this host.")
        try:
            self.client.connect(
                self.host.address, port=self.host.port, username=self.host.username,
                password=self.host.password.get_secret_value(), look_for_keys=False,
                allow_agent=False, timeout=8, banner_timeout=8, auth_timeout=8,
            )
            self.policy.remember()
        except Exception:
            self.client.close()
            raise
        return self

    def __exit__(self, *_exceptions: object) -> None:
        self.client.close()

    def run(self, command: str, *, input_text: str | None = None, limit: float = 15) -> Result:
        transport = self.client.get_transport()
        if transport is None or not transport.is_active():
            raise paramiko.SSHException("The SSH session is disconnected.")
        deadline = time.monotonic() + limit
        with transport.open_session(timeout=min(limit, 8)) as channel:
            channel.settimeout(min(limit, 8))
            channel.exec_command(command)
            if input_text:
                channel.sendall(input_text.encode())
            channel.shutdown_write()
            buffers = [bytearray(), bytearray()]
            while time.monotonic() < deadline:
                for buffer, ready, receive in zip(
                    buffers,
                    (channel.recv_ready, channel.recv_stderr_ready),
                    (channel.recv, channel.recv_stderr),
                ):
                    if ready():
                        buffer.extend(receive(16384))
                        if len(buffer) > 131072:
                            del buffer[:-131072]
                if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                    # EOF precedes the final SSH status. Wait briefly for the last data frame.
                    if channel.eof_received or channel.closed:
                        return Result(channel.recv_exit_status(), *(buffer.decode(errors="replace") for buffer in buffers))
                time.sleep(0.02)
        raise TimeoutError("The SSH command exceeded its time limit.")

    def sudo(self, command: str, *, limit: float = 15) -> Result:
        if self.host.username == "root":
            return self.run(command, limit=limit)
        password = self.host.password
        if password and password.get_secret_value():
            return self.run(
                f"sudo -k -S -p '' -- {command}",
                input_text=password.get_secret_value() + "\n",
                limit=limit,
            )
        return self.run(f"sudo -n -- {command}", limit=limit)


def _inventory(family: str, result: Result) -> dict:
    try:
        data = json.loads(result.stdout)
        if not isinstance(data, dict) or data.get("probe") != family:
            raise ValueError("Unexpected probe response.")
    except (ValueError, TypeError):
        return {"status": "unavailable", "count": None, "detail": result.detail()}

    if family == "awinda" and data.get("station", {}).get("detected") is False and "Awinda Station/Dongle not found" in data.get("errors", []):
        return {"status": "detected", "count": 0, "devices": [], "receiver": False}
    if not data.get("ok") or (family == "manus" and not data.get("landscape_received")):
        detail = "; ".join(data.get("errors", [])) or "The sensor SDK did not return hardware information."
        return {"status": "unavailable", "count": None, "detail": detail, "data": data}
    if family == "awinda":
        devices = [sensor for sensor in data.get("sensors", []) if sensor.get("connected")]
        devices += [{"id": serial, "configured": False} for serial in data.get("unconfigured_connected", [])]
    else:
        devices = data.get("gloves", [])
    return {"status": "detected", "count": len(devices), "devices": devices, "data": data}


def inspect_host(host: Host, state: Path, *, install: bool, scan: bool) -> dict:
    report: dict = {"address": host.address, "port": host.port, "checks": [], "inventory": {}}
    failure_area = "SSH"

    def check(name: str, status: str, detail: str) -> None:
        if host.password and (value := host.password.get_secret_value()):
            detail = detail.replace(value, "[redacted]")
        report["checks"].append({"name": name, "status": status, "detail": detail})

    try:
        with SSH(host, state) as ssh:
            check("SSH", "ok", "Connected.")
            failure_area = "Host"
            facts = ssh.run("sh -c " + shlex.quote(HOST_FACTS))
            fields = facts.stdout.splitlines()
            if facts.code or len(fields) != 3:
                check("Host", "error", "Could not read the remote Linux distribution.")
                return report
            platform, architecture, docker = fields
            check("Host", "ok", f"{platform} ({architecture})")

            failure_area = "Docker registry"
            network = ssh.run("sh -c " + shlex.quote(REGISTRY_CHECK), limit=12)
            if network.stdout.strip() in {"200", "401"}:
                check("Docker registry", "ok", "Reachable from the node.")
            else:
                check("Docker registry", "warning", "Could not verify access from the node.")

            failure_area = "Docker"
            if docker == "missing":
                if not install:
                    check("Docker", "warning", "Docker is missing. Enable installation and connect again to install it.")
                    return report
                script = Path(__file__).with_name("bootstrap.sh").read_text(encoding="utf-8")
                bootstrap = ssh.sudo("timeout --kill-after=20s 360s bash -c " + shlex.quote(script), limit=390)
                if bootstrap.code:
                    check("Docker installation", "error", bootstrap.detail())
                    return report
                check("Docker installation", "ok", "Docker Engine and Compose installed from Docker's APT repository.")

            docker_info = "docker info --format '{{.ServerVersion}}'"
            daemon = ssh.run(docker_info)
            run_docker = ssh.run
            if daemon.code:
                daemon = ssh.sudo(docker_info)
                run_docker = ssh.sudo
            if daemon.code:
                check("Docker Engine", "error", daemon.detail())
                return report
            check("Docker Engine", "ok", daemon.stdout.strip())
            compose = run_docker("docker compose version --short")
            check("Docker Compose", "ok" if not compose.code else "warning", compose.stdout.strip() if not compose.code else "The Compose plugin is unavailable.")
            if not scan:
                return report
            if architecture != "x86_64":
                check("Sensor inventory", "warning", "The published probe images require an amd64 node.")
                return report

            failure_area = "Sensor inventory"
            try:
                report["inventory"]["realsense"] = probe_realsense(run_docker, REALSENSE_IMAGE)
                report["realsense_settings"] = saved_camera_settings(ssh)
            except (TimeoutError, paramiko.SSHException) as exc:
                report["inventory"]["realsense"] = {"status": "unavailable", "count": None, "detail": str(exc)}

            services = run_docker("docker ps --format " + shlex.quote('{{.Image}}|{{.Names}}|{{.Label "com.docker.compose.service"}}'))
            for family, (image, arguments) in PROBES.items():
                active = any(
                    family in token.lower() for row in services.stdout.splitlines() for token in row.split("|")
                )
                if services.code or active:
                    report["inventory"][family] = {
                        "status": "deferred", "count": None,
                        "detail": "Stop the publisher before opening its sensor hardware." if active else "Could not verify whether the publisher is stopped.",
                    }
                    continue
                command = shlex.join([
                    "timeout", "--kill-after=5s", "150s", "docker", "run", "--rm", "--pull=missing",
                    "--network", "none", "--privileged", "-v", "/dev/bus/usb:/dev/bus/usb",
                    image, *arguments,
                ])
                try:
                    report["inventory"][family] = _inventory(family, run_docker(command, limit=160))
                except (TimeoutError, paramiko.SSHException) as exc:
                    report["inventory"][family] = {"status": "unavailable", "count": None, "detail": str(exc)}
    except paramiko.AuthenticationException:
        check("SSH", "error", "The SSH account or password was rejected.")
    except (OSError, paramiko.SSHException, ValueError, sqlite3.Error) as exc:
        check(failure_area, "error", str(exc))
    return report
