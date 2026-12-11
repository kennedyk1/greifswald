#!/usr/bin/env bash
set -eo pipefail

source "/opt/ros/${ROS_DISTRO}/setup.bash"

if [ -f /opt/greifswald/ros_ws/install/setup.bash ]; then
    source /opt/greifswald/ros_ws/install/setup.bash
fi

exec "$@"
