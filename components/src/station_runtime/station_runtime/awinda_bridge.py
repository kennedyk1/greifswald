"""Expose the complete Awinda UDP JSON packets as ROS 2 topics."""

from __future__ import annotations

import json
import re
import socket
import sys
from typing import Any

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from .config import StationConfigError, host_id, load_station, single_component_for_host


def _topic_part(value: Any) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_]", "_", str(value)).strip("_").lower()
    return normalized or "unknown"


class AwindaBridge(Node):
    def __init__(self, component: dict[str, Any]):
        super().__init__("awinda_udp_bridge")
        self._prefix = str(component.get("topic_prefix", "/awinda")).rstrip("/") or "/awinda"
        host = str(component.get("udp_host", "127.0.0.1"))
        port = int(component.get("udp_port", 5000))
        self._frame_publisher = self.create_publisher(String, f"{self._prefix}/frame", 10)
        self._sensor_publishers: dict[str, Any] = {}
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind((host, port))
        self._socket.setblocking(False)
        self._timer = self.create_timer(0.002, self._read_packets)
        self.get_logger().info(f"Listening for Awinda UDP frames at udp://{host}:{port}.")

    def _read_packets(self) -> None:
        while True:
            try:
                payload, _sender = self._socket.recvfrom(1024 * 1024)
            except BlockingIOError:
                return
            except OSError as exc:
                self.get_logger().error(f"Awinda UDP socket failed: {exc}")
                return
            try:
                text = payload.decode("utf-8")
                frame = json.loads(text)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self.get_logger().warning(f"Ignoring invalid Awinda UDP packet: {exc}")
                continue

            # The aggregate packet is retained verbatim, so no Awinda field is lost.
            self._frame_publisher.publish(String(data=text))
            mtws = frame.get("MTw", []) if isinstance(frame, dict) else []
            if not isinstance(mtws, list):
                continue
            for sensor in mtws:
                if not isinstance(sensor, dict):
                    continue
                suffix = _topic_part(sensor.get("tag") or sensor.get("suffix"))
                topic = f"{self._prefix}/mtw/{suffix}"
                publisher = self._sensor_publishers.get(topic)
                if publisher is None:
                    publisher = self.create_publisher(String, topic, 10)
                    self._sensor_publishers[topic] = publisher
                    self.get_logger().info(f"Publishing per-sensor Awinda data on {topic}.")
                publisher.publish(String(data=json.dumps(sensor, separators=(",", ":"))))

    def destroy_node(self) -> bool:
        self._socket.close()
        return super().destroy_node()


def main() -> None:
    try:
        current_host = host_id()
        component = single_component_for_host(load_station(), "awinda", current_host)
    except StationConfigError as exc:
        print(f"awinda-bridge configuration error: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(2)
    if component is None:
        print(f"Awinda is not assigned to '{current_host}'; bridge exits.", flush=True)
        return

    rclpy.init()
    node = AwindaBridge(component)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
