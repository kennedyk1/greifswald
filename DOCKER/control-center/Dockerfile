ARG ROS_DISTRO=jazzy
ARG MANUS_SDK_IMAGE=kennedyk1/uni-greifswald-manus:3.1.1-jazzy-v0.1.0@sha256:f3669b45405abf37feb512700b9a5b350a364137d3d6801e0a754324b9ee5e9e
FROM ${MANUS_SDK_IMAGE} AS manus-interfaces

FROM ros:${ROS_DISTRO}-ros-base AS runtime

SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV DEBIAN_FRONTEND=noninteractive \
    ROS_DISTRO=${ROS_DISTRO} \
    ROS_WS=/opt/greifswald/ros_ws

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3-colcon-common-extensions \
        python3-yaml \
        ros-${ROS_DISTRO}-realsense2-camera-msgs \
        ros-${ROS_DISTRO}-rosbag2 \
        ros-${ROS_DISTRO}-rosidl-default-generators \
    && rm -rf /var/lib/apt/lists/*

WORKDIR ${ROS_WS}
COPY components/src/station_runtime src/station_runtime
COPY --from=manus-interfaces /opt/manus/ros2_ws/src/manus_ros2_msgs src/manus_ros2_msgs

RUN source /opt/ros/${ROS_DISTRO}/setup.bash \
    && colcon build --symlink-install --cmake-args -DBUILD_TESTING=OFF

COPY DOCKER/ros_entrypoint.sh /ros_entrypoint.sh
RUN chmod 0755 /ros_entrypoint.sh

WORKDIR /opt/greifswald
ENTRYPOINT ["/ros_entrypoint.sh"]
CMD ["bash"]

FROM runtime AS legacy-editor
ENV WEBAPP_VENV=/opt/greifswald/control-panel-venv

RUN apt-get update && apt-get install -y --no-install-recommends python3-venv \
    && rm -rf /var/lib/apt/lists/*

COPY components/CONTROL_PANEL /opt/greifswald/control-panel
RUN python3 -m venv ${WEBAPP_VENV} \
    && ${WEBAPP_VENV}/bin/pip install --no-cache-dir -r /opt/greifswald/control-panel/requirements.txt

FROM runtime AS terminal-assets

ADD --checksum=sha256:908e66e04af6c8dc6b00dd3b54de088e2e81e5ed866284fd6c2fb3c2d1c7a3f6 https://registry.npmjs.org/@xterm/xterm/-/xterm-6.0.0.tgz /tmp/xterm.tgz
ADD --checksum=sha256:26003b4517a132b64e4ff228fd88a5fda3fff5e606c76093f6dcff772e9ecec0 https://registry.npmjs.org/@xterm/addon-fit/-/addon-fit-0.11.0.tgz /tmp/xterm-fit.tgz
RUN mkdir /terminal-assets \
    && tar -xzOf /tmp/xterm.tgz package/lib/xterm.js > /terminal-assets/xterm.js \
    && tar -xzOf /tmp/xterm.tgz package/css/xterm.css > /terminal-assets/xterm.css \
    && tar -xzOf /tmp/xterm.tgz package/LICENSE > /terminal-assets/xterm.LICENSE \
    && tar -xzOf /tmp/xterm-fit.tgz package/lib/addon-fit.js > /terminal-assets/addon-fit.js \
    && tar -xzOf /tmp/xterm-fit.tgz package/LICENSE > /terminal-assets/addon-fit.LICENSE

FROM runtime AS control-center
LABEL org.opencontainers.image.title="Uni-Greifswald-Control-Center"

RUN apt-get update && apt-get install -y --no-install-recommends python3-venv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/greifswald/control-center
COPY DOCKER/control-center/requirements.txt .
RUN python3 -m venv --system-site-packages /opt/control-venv \
    && /opt/control-venv/bin/pip install --no-cache-dir -r requirements.txt
COPY DOCKER/control-center/control_center ./control_center
COPY --from=terminal-assets /terminal-assets ./control_center/static/vendor

CMD ["/opt/control-venv/bin/python", "-m", "control_center"]
