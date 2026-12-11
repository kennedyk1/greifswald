#!/usr/bin/env bash
set -eo pipefail

source "/opt/ros/${ROS_DISTRO}/setup.bash"
source /opt/manus/ros2_ws/install/setup.bash

exec "$@"
