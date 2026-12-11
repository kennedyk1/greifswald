"""Discover ROS publishers and verify data for a recording profile."""

from __future__ import annotations

import fnmatch
import math
import re
import time
from typing import Any

import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.signals import SignalHandlerOptions
from rosidl_runtime_py.utilities import get_message

from .config import StationConfigError


SAMPLE_FRESHNESS_SECONDS = 2.0
DISCOVERY_SETTLE_SECONDS = 2.0


def recording_profile(recording: dict[str, Any], name: str) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise StationConfigError("Recording profile names must use letters, numbers, '_' or '-'.")
    profiles = recording.get("profiles", {})
    profile = profiles.get(name) if isinstance(profiles, dict) else None
    if not isinstance(profile, dict):
        raise StationConfigError(f"Unknown or invalid recording profile '{name}'.")
    for key in ("topics", "topic_patterns"):
        entries = profile.get(key, [])
        if not isinstance(entries, list) or not all(isinstance(item, str) and item.startswith("/") for item in entries):
            raise StationConfigError(f"Recording profile {key} must be a list of ROS names beginning with '/'.")
    if not profile.get("topics") and not profile.get("topic_patterns"):
        raise StationConfigError(f"Recording profile '{name}' is empty.")
    return profile


def timeout_seconds(value: Any) -> float:
    try:
        seconds = float(value)
    except (ValueError, TypeError) as exc:
        raise StationConfigError("The preflight timeout must be a finite non-negative number of seconds.") from exc
    if not math.isfinite(seconds) or seconds < 0:
        raise StationConfigError("The preflight timeout must be a finite non-negative number of seconds.")
    return seconds


def inspect_topics(timeout: float, profile: dict[str, Any] | None = None, cancelled=lambda: False) -> dict[str, Any]:
    """Return one graph snapshot and, for a profile, evidence of received samples."""
    exact = set(profile.get("topics", [])) if profile is not None else set()
    patterns = profile.get("topic_patterns", []) if profile is not None else []
    context = rclpy.Context()
    rclpy.init(args=[], context=context, signal_handler_options=SignalHandlerOptions.NO)
    node = None
    executor = SingleThreadedExecutor(context=context)
    try:
        node = rclpy.create_node("station_preflight", context=context, enable_rosout=False, start_parameter_services=False)
        deadline = time.monotonic() + timeout
        # Allow additional cameras to appear before freezing the reviewed topic list.
        settled_at = deadline
        previous_candidates = set()
        subscriptions = {}
        samples = {}
        transient_topics = set()
        sample_errors = {}
        while True:
            graph = {}
            for name, types in node.get_topic_names_and_types():
                endpoints = node.get_publishers_info_by_topic(name)
                if endpoints:
                    graph[name] = (types, endpoints)

            if profile is not None:
                matched = {
                    pattern: {
                        name for name in graph
                        if name not in {"/rosout", "/parameter_events"} and fnmatch.fnmatchcase(name, pattern)
                    }
                    for pattern in patterns
                }
                candidates = exact | set().union(*matched.values())
                if candidates != previous_candidates:
                    settled_at = min(deadline, time.monotonic() + DISCOVERY_SETTLE_SECONDS)
                    previous_candidates = candidates

                for name in subscriptions.keys() - (candidates & graph.keys()):
                    node.destroy_subscription(subscriptions.pop(name))
                    samples.pop(name, None)
                    transient_topics.discard(name)

                for name, (types, endpoints) in graph.items():
                    if name not in candidates or name in subscriptions:
                        continue
                    if len(types) != 1:
                        sample_errors[name] = "Multiple message types are advertised."
                        continue
                    try:
                        message_type = get_message(types[0])
                        durable = all(endpoint.qos_profile.durability == DurabilityPolicy.TRANSIENT_LOCAL for endpoint in endpoints)
                        qos = QoSProfile(
                            depth=1,
                            reliability=ReliabilityPolicy.BEST_EFFORT,
                            durability=DurabilityPolicy.TRANSIENT_LOCAL if durable else DurabilityPolicy.VOLATILE,
                        )
                        subscriptions[name] = node.create_subscription(
                            message_type, name,
                            lambda _message, topic=name: samples.__setitem__(topic, time.monotonic()),
                            qos,
                            raw=True,
                        )
                        if durable:
                            transient_topics.add(name)
                        sample_errors.pop(name, None)
                    except (AttributeError, ImportError, ValueError, RuntimeError) as exc:
                        sample_errors[name] = str(exc)

                cutoff = time.monotonic() - SAMPLE_FRESHNESS_SECONDS
                ready_topics = {
                    name for name in candidates & graph.keys() & samples.keys()
                    if len(graph[name][0]) == 1 and (name in transient_topics or samples[name] >= cutoff)
                }
                missing_patterns = [pattern for pattern, names in matched.items() if not names & ready_topics]
                ready = bool(ready_topics) and candidates == ready_topics and not missing_patterns
                selection = {
                    "ready": ready,
                    "ready_topics": sorted(ready_topics),
                    "missing_topics": sorted(exact - graph.keys()),
                    "topics_without_data": sorted((candidates & graph.keys()) - ready_topics),
                    "patterns_without_data": missing_patterns,
                    "subscription_errors": {name: sample_errors[name] for name in sorted(candidates & graph.keys() & sample_errors.keys())},
                }
            else:
                ready = False
                selection = None

            now = time.monotonic()
            if cancelled() or now >= deadline or (ready and now >= settled_at):
                return {
                    "topics": [
                        {"name": name, "types": types, "publishers": len(endpoints)}
                        for name, (types, endpoints) in sorted(graph.items())
                    ],
                    "recording": selection,
                }
            rclpy.spin_once(node, timeout_sec=min(0.1, deadline - now), executor=executor)
    finally:
        executor.shutdown()
        if node is not None:
            node.destroy_node()
        context.try_shutdown()
