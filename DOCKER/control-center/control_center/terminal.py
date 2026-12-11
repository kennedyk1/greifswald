"""Relay an authenticated SSH pseudo-terminal over a local WebSocket."""

import asyncio
from pathlib import Path
from threading import Event

import paramiko
from fastapi import WebSocket
from pydantic import BaseModel, Field

from .remote import Host, SSH


class TerminalSize(BaseModel):
    cols: int = Field(ge=2, le=500)
    rows: int = Field(ge=2, le=300)


def open_shell(ssh: SSH, size: TerminalSize, closed: Event) -> paramiko.Channel:
    try:
        ssh.__enter__()
        transport = ssh.client.get_transport()
        if closed.is_set() or transport is None or not transport.is_active():
            raise paramiko.SSHException("The SSH session is disconnected.")
        channel = transport.open_session(timeout=8)
        channel.settimeout(4)
        channel.set_combine_stderr(True)
        channel.get_pty(term="xterm-256color", width=size.cols, height=size.rows)
        channel.invoke_shell()
        return channel
    finally:
        # A timed-out browser session may close before the worker finishes connecting.
        if closed.is_set():
            ssh.client.close()


async def forward_input(socket: WebSocket, channel: paramiko.Channel) -> None:
    while True:
        message = await socket.receive()
        if message["type"] == "websocket.disconnect":
            return
        if (data := message.get("bytes")) is not None:
            await asyncio.to_thread(channel.sendall, data)
        elif (text := message.get("text")) is not None:
            size = TerminalSize.model_validate_json(text)
            await asyncio.to_thread(channel.resize_pty, width=size.cols, height=size.rows)


async def forward_output(socket: WebSocket, channel: paramiko.Channel) -> None:
    while True:
        if channel.recv_ready():
            data = channel.recv(32_768)
            if not data:
                return
            await socket.send_bytes(data)
            await asyncio.sleep(0)
        elif channel.closed or channel.eof_received:
            return
        else:
            await asyncio.sleep(0.02)


async def relay_terminal(socket: WebSocket, host: Host, state: Path, size: TerminalSize) -> None:
    ssh = SSH(host, state)
    closed = Event()
    tasks: set[asyncio.Task] = set()
    try:
        channel = await asyncio.wait_for(asyncio.to_thread(open_shell, ssh, size, closed), timeout=30)
        await socket.send_json({"state": "connected"})
        tasks = {
            asyncio.create_task(forward_input(socket, channel)),
            asyncio.create_task(forward_output(socket, channel)),
        }
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        closed.set()
        ssh.client.close()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
