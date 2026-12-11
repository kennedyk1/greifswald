#!/usr/bin/env bash
# Run the Xsens CPython 3.10 reader and the ROS 2 Jazzy bridge together.
# Both processes are required: the reader writes frames to loopback UDP and
# the bridge publishes them to the configured ROS 2 domain.
# ROS setup scripts intentionally read optional unset variables, so do not use
# `set -u` before sourcing them.
set -eo pipefail

source "/opt/ros/${ROS_DISTRO}/setup.bash"
source /opt/greifswald/ros_ws/install/setup.bash

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

/usr/local/bin/python3.10 /opt/awinda/awinda_agent.py &
reader_pid=$!

ros2 run station_runtime station-awinda-bridge &
bridge_pid=$!

shutdown() {
    trap - INT TERM
    kill -TERM "${reader_pid}" "${bridge_pid}" 2>/dev/null || true
    wait "${reader_pid}" 2>/dev/null || true
    wait "${bridge_pid}" 2>/dev/null || true
}

trap 'shutdown; exit 0' INT TERM

set +e
wait -n "${reader_pid}" "${bridge_pid}"
status=$?
set -e

shutdown
exit "${status}"
