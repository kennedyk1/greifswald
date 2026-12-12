"""Local web controls for node discovery, SSH and ROS recordings."""

import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
import os
import re
import secrets
import sqlite3
import threading
from pathlib import Path

import paramiko
import yaml
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, SecretStr, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.websockets import WebSocketState

from station_runtime.preflight import inspect_topics
from station_runtime.config import domain_id

from .recording import Capture, Recorder
from .realsense import Camera, InvalidVideoProfile, apply_cameras
from .remote import Host, HostIdentityChanged, SSH, inspect_host
from .terminal import TerminalSize, relay_terminal


PACKAGE = Path(__file__).parent
STATIC = PACKAGE / "static"
STATE = Path(os.environ.get("CONTROL_CENTER_STATE", "/data/control-center"))
HOSTS_FILE = Path(os.environ.get("CONTROL_CENTER_HOSTS", "/config/hosts.yaml"))
STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
recorder = Recorder(STATE)
busy_hosts: set[tuple[str, int]] = set()
host_lock = threading.Lock()
terminal_slots = asyncio.Semaphore(4)
SESSION_COOKIE = "greifswald_session"
PUBLIC_HOST_FIELDS = {"address", "port", "username"}
session_hosts: OrderedDict[str, OrderedDict[tuple[str, int, str], Host]] = OrderedDict()
session_lock = threading.Lock()


def static_revision() -> str:
    digest = sha256()
    for path in sorted(STATIC.rglob("*")):
        if path.suffix in {".js", ".css"} and path.is_file():
            digest.update(path.relative_to(STATIC).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:16]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    recorder.close()


app = FastAPI(title="Uni-Greifswald-Control-Center", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")
templates = Jinja2Templates(directory=PACKAGE / "templates")
templates.env.globals["asset_revision"] = static_revision()


class HostConnection(BaseModel):
    saved_host: str = Field(default="", max_length=80)
    address: str = ""
    port: int = 22
    username: str = ""
    password: SecretStr | None = None


class HostCheck(HostConnection):
    install: bool = False
    scan: bool = True


class TerminalStart(HostConnection, TerminalSize):
    pass


class RealSenseApply(HostConnection):
    cameras: list[Camera] = Field(min_length=1, max_length=24)


def saved_hosts() -> dict[str, Host]:
    if not HOSTS_FILE.is_file():
        return {}
    if HOSTS_FILE.stat().st_size > 65536 or HOSTS_FILE.stat().st_mode & 0o077:
        raise ValueError("Set hosts.yaml permissions to 0600 and keep it below 64 KB.")
    content = yaml.safe_load(HOSTS_FILE.read_text(encoding="utf-8"))
    if not isinstance(content, dict) or not isinstance(content.get("hosts"), dict):
        raise ValueError("hosts.yaml needs a top-level hosts mapping.")
    try:
        return {str(name): Host.model_validate(value) for name, value in content["hosts"].items()}
    except ValidationError as exc:
        raise ValueError("A hosts.yaml entry is invalid. Check the example file.") from exc


def session_id(connection: Request | WebSocket) -> str:
    value = connection.cookies.get(SESSION_COOKIE, "")
    return value if re.fullmatch(r"[A-Za-z0-9_-]{43}", value) else ""


def host_identity(host: Host) -> tuple[str, int, str]:
    return host.address.lower(), host.port, host.username


def remember_host(session: str, host: Host) -> None:
    if not session:
        return
    with session_lock:
        computers = session_hosts.setdefault(session, OrderedDict())
        key = host_identity(host)
        computers[key] = host
        computers.move_to_end(key)
        session_hosts.move_to_end(session)
        if len(computers) > 24:
            computers.popitem(last=False)
        if len(session_hosts) > 128:
            session_hosts.popitem(last=False)


def resolve_host(connection: HostConnection, session: str) -> Host:
    base = saved_hosts()[connection.saved_host] if connection.saved_host else None
    host = Host(
        address=base.address if base else connection.address.strip(),
        port=base.port if base else connection.port,
        username=base.username if base else connection.username.strip(),
        password=connection.password,
    )
    if not host.password:
        with session_lock:
            previous = session_hosts.get(session, {}).get(host_identity(host))
        host.password = previous.password if previous is not None else (base.password if base else None)
    return host


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, _error: RequestValidationError) -> JSONResponse:
    if request.url.path == "/api/realsense/apply":
        return JSONResponse({"detail": "Check the camera serials, stream selections and video profiles."}, status_code=422)
    return JSONResponse({"detail": "Check the form fields and submit again."}, status_code=422)


def require_local_post(request: Request) -> None:
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json":
        raise HTTPException(415, "Submit this action using the Control Center.")
    origin = request.headers.get("origin")
    if origin and origin != "http://" + request.headers["host"]:
        raise HTTPException(403, "The request origin does not match the Control Center.")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    error = ""
    try:
        hosts = saved_hosts()
    except (OSError, ValueError, yaml.YAMLError):
        hosts = {}
        error = "Could not load hosts.yaml. Check its format and permissions (0600)."
    session = session_id(request)
    with session_lock:
        recent = [host.model_dump(include=PUBLIC_HOST_FIELDS)
                  for host in reversed(session_hosts.get(session, {}).values())]
    response = templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "hosts": {name: host.model_dump(include=PUBLIC_HOST_FIELDS) for name, host in hosts.items()},
            "recent": recent,
            "config_error": error,
            "domain": os.environ.get("ROS_DOMAIN_ID", "0"),
        },
    )
    response.headers["Cache-Control"] = "no-store"
    if not session:
        response.set_cookie(SESSION_COOKIE, secrets.token_urlsafe(32), httponly=True, samesite="strict")
    return response


@app.post("/api/hosts/check")
def check_host(request: Request, body: HostCheck):
    require_local_post(request)
    session = session_id(request)
    try:
        host = resolve_host(body, session)
    except (ValidationError, KeyError, ValueError, OSError, yaml.YAMLError) as exc:
        raise HTTPException(422, "Check the host address, account and saved configuration.") from exc
    key = (host.address.lower(), host.port)
    with host_lock:
        if key in busy_hosts:
            raise HTTPException(409, "A connection check is already running for this host.")
        busy_hosts.add(key)
    try:
        report = inspect_host(host, STATE, install=body.install, scan=body.scan)
        if any(check["name"] == "SSH" and check["status"] == "ok" for check in report["checks"]):
            remember_host(session, host)
        return {**report, "username": host.username}
    finally:
        with host_lock:
            busy_hosts.discard(key)


@app.post("/api/realsense/apply")
def configure_realsense(request: Request, body: RealSenseApply):
    require_local_post(request)
    if recorder.status()["state"] in {"preflight", "recording", "stopping"}:
        raise HTTPException(409, "Stop the recording before applying camera settings.")
    if len({camera.serial for camera in body.cameras}) != len(body.cameras):
        raise HTTPException(422, "Each camera serial must be unique.")
    names = [camera.name for camera in body.cameras if camera.enabled]
    if len(set(names)) != len(names):
        raise HTTPException(422, "Give each enabled camera a different camera name.")
    try:
        host = resolve_host(body, session_id(request))
        domain = domain_id(os.environ.get("ROS_DOMAIN_ID", "0"), "ROS_DOMAIN_ID")
    except (ValueError, KeyError, OSError, yaml.YAMLError) as exc:
        raise HTTPException(422, "Check the host and recorder configuration.") from exc

    if (host.address, host.port) != (body.address, body.port):
        raise HTTPException(409, "The saved computer address has changed. Check the computer again.")
    if not host.password:
        raise HTTPException(409, "Connect to this computer again in Computers to renew its SSH session.")
    key = (host.address.lower(), host.port)
    with host_lock:
        if key in busy_hosts:
            raise HTTPException(409, "A connection check or camera update is already running on this host.")
        busy_hosts.add(key)
    try:
        with SSH(host, STATE) as ssh:
            return apply_cameras(ssh, body.cameras, domain, os.environ.get("RMW_IMPLEMENTATION", "rmw_fastrtps_cpp"))
    except paramiko.AuthenticationException as exc:
        raise HTTPException(502, "SSH authentication failed. Reconnect in Computers with the current password.") from exc
    except InvalidVideoProfile as exc:
        raise HTTPException(422, str(exc)) from exc
    except (ValueError, RuntimeError, OSError, paramiko.SSHException, sqlite3.Error) as exc:
        detail = str(exc)
        if host.password and (secret := host.password.get_secret_value()):
            detail = detail.replace(secret, "[redacted]")
        raise HTTPException(502, detail or "Could not apply the camera settings.") from exc
    finally:
        with host_lock:
            busy_hosts.discard(key)


@app.websocket("/api/terminal")
async def ssh_terminal(socket: WebSocket) -> None:
    if socket.headers.get("origin") != f"http://{socket.headers.get('host')}":
        await socket.close(code=1008)
        return
    await socket.accept()
    if terminal_slots.locked():
        await socket.send_json({"state": "error", "message": "Close an SSH terminal before opening another."})
        await socket.close(code=1013)
        return

    async with terminal_slots:
        error = ""
        try:
            data = await asyncio.wait_for(socket.receive_json(), timeout=10)
            settings = TerminalStart.model_validate(data)
            host = await asyncio.to_thread(resolve_host, settings, session_id(socket))
            if not host.password or not host.password.get_secret_value():
                error = "Enter the SSH password or select a computer with a saved password."
            else:
                await relay_terminal(socket, host, STATE, settings)
        except WebSocketDisconnect:
            return
        except HostIdentityChanged as exc:
            error = str(exc)
        except paramiko.AuthenticationException:
            error = "SSH authentication failed. Check the username and password."
        except TimeoutError:
            error = "The SSH terminal timed out."
        except (ValueError, KeyError, yaml.YAMLError):
            error = "Check the SSH settings and saved computer configuration."
        except (paramiko.SSHException, OSError, EOFError, sqlite3.Error):
            error = "Could not open or maintain the SSH shell. Check the SSH service and network."

        if socket.client_state == WebSocketState.CONNECTED:
            with suppress(WebSocketDisconnect):
                if error:
                    await socket.send_json({"state": "error", "message": error})
                await socket.close()


@app.get("/api/topics")
def topics():
    try:
        return inspect_topics(1.0)["topics"]
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(503, f"Could not inspect ROS 2: {exc}") from exc


@app.get("/api/recording")
def recording():
    return recorder.status()


@app.post("/api/recording/start", status_code=202)
def start_recording(request: Request, capture: Capture):
    require_local_post(request)
    try:
        recorder.start(capture)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "Could not start the recorder. Check the data volume.") from exc
    return recorder.status()


@app.post("/api/recording/stop", status_code=202)
def stop_recording(request: Request):
    require_local_post(request)
    recorder.stop()
    return recorder.status()
