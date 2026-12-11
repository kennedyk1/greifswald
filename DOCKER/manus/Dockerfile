ARG ROS_DISTRO=jazzy
ARG MANUS_RUNTIME_STAGE=source-sdk
ARG MANUS_SDK_IMAGE=kennedyk1/uni-greifswald-manus:3.1.1-jazzy-v0.1.0@sha256:f3669b45405abf37feb512700b9a5b350a364137d3d6801e0a754324b9ee5e9e

FROM ${MANUS_SDK_IMAGE} AS published-sdk

FROM ros:${ROS_DISTRO}-ros-base AS source-sdk

SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV DEBIAN_FRONTEND=noninteractive \
    ROS_DISTRO=${ROS_DISTRO} \
    ROS_SENSORS_ROOT=/opt/manus \
    MANUS_ROS2_WS=/opt/manus/ros2_ws \
    MANUS_SDK_EXTRACT_DIR=/opt/manus/.manus_sdk

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        cmake \
        git \
        libncurses-dev \
        libudev-dev \
        libusb-1.0-0-dev \
        pkg-config \
        python3-colcon-common-extensions \
        python3-rosdep \
        python3-venv \
        python3-yaml \
        unzip \
        zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

COPY components/xsens_metagloves /opt/manus-source

# Do not silently build a broken image from a Git LFS pointer.
RUN sdk=/opt/manus-source/MANUS_Core_3.1.1_SDK.zip \
    && test -s "${sdk}" \
    && ! head -n 1 "${sdk}" | grep -q '^version https://git-lfs.github.com/spec/' \
    || (echo 'The MANUS SDK is a Git LFS pointer. Run git lfs pull before building.' >&2; exit 1)

RUN source /opt/ros/${ROS_DISTRO}/setup.bash \
    && /opt/manus-source/install_metagloves.sh \
        --mode integrated \
        --ros-distro ${ROS_DISTRO} \
        --sdk-zip /opt/manus-source/MANUS_Core_3.1.1_SDK.zip \
        --skip-system-deps \
        --skip-udev \
        --skip-rosdep

FROM ${MANUS_RUNTIME_STAGE}
COPY components/xsens_metagloves/manus_probe.cpp components/xsens_metagloves/manus_agent.py /opt/manus-source/

# The diagnostic queries the MANUS SDK Landscape directly, so it can report
# dongles, entitlement flags and gloves in one finite command before capture.
RUN g++ -std=c++17 -O2 -Wall -Wextra \
        -I/opt/manus/ros2_ws/src/ManusSDK/include \
        /opt/manus-source/manus_probe.cpp \
        -L/opt/manus/ros2_ws/src/ManusSDK/lib \
        -Wl,-rpath,/opt/manus/ros2_ws/src/ManusSDK/lib \
        -lManusSDK_Integrated \
        -o /usr/local/bin/station-manus-probe

COPY DOCKER/manus/entrypoint.sh /manus_entrypoint.sh
RUN chmod 0755 /manus_entrypoint.sh

ENTRYPOINT ["/manus_entrypoint.sh"]
CMD ["python3", "/opt/manus-source/manus_agent.py"]
