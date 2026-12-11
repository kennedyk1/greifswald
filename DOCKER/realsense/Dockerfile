ARG ROS_DISTRO=jazzy
FROM ros:${ROS_DISTRO}-ros-base

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

LABEL org.opencontainers.image.title="Greifswald RealSense ROS 2 station" \
      org.opencontainers.image.description="Configuration-driven Intel RealSense ROS 2 Jazzy publisher" \
      org.opencontainers.image.source="https://github.com/kennedyk1/greifswald" \
      org.opencontainers.image.licenses="MIT"

ENV DEBIAN_FRONTEND=noninteractive \
    ROS_DISTRO=${ROS_DISTRO} \
    ROS_WS=/opt/greifswald/ros_ws

# realsense2_camera is the official ROS 2 driver packaged for this ROS distro.
# station_runtime reads station.yaml and starts only cameras assigned to this host.
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3-colcon-common-extensions \
        python3-yaml \
        ros-${ROS_DISTRO}-realsense2-camera \
    && rm -rf /var/lib/apt/lists/*

WORKDIR ${ROS_WS}
COPY components/src/station_runtime src/station_runtime

RUN source /opt/ros/${ROS_DISTRO}/setup.bash \
    && colcon build --symlink-install

RUN ln -s ${ROS_WS}/install/station_runtime/lib/station_runtime/station-realsense-probe \
        /usr/local/bin/station-realsense-probe

COPY DOCKER/ros_entrypoint.sh /ros_entrypoint.sh
RUN chmod 0755 /ros_entrypoint.sh

WORKDIR /opt/greifswald
ENTRYPOINT ["/ros_entrypoint.sh"]
CMD ["ros2", "run", "station_runtime", "station-camera-agent"]
