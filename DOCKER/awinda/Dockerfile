ARG ROS_DISTRO=jazzy
ARG AWINDA_RUNTIME_STAGE=awinda-runtime
ARG AWINDA_SDK_IMAGE=kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0@sha256:704fe87ebfad7239a98d0cc7f458b5ca5410c211fd89e801bfef818da204ab68

FROM ${AWINDA_SDK_IMAGE} AS published-sdk

# The Xsens Device API is distributed here as a CPython 3.10 wheel. ROS 2
# Jazzy on Ubuntu 24.04 uses Python 3.12, so the reader and ROS bridge must
# use their respective Python runtimes in one final container.
FROM python:3.10-slim AS awinda-runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        libstdc++6 \
        libusb-1.0-0 \
        patchelf \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/awinda
COPY components/mtw_awinda /opt/awinda

RUN wheel=/opt/awinda/xsensdeviceapi_files/xsensdeviceapi-2022.2.0-cp310-none-linux_x86_64.whl \
    && test -s "${wheel}" \
    && if head -n 1 "${wheel}" | grep -q '^version https://git-lfs.github.com/spec/'; then \
        echo 'The Awinda wheel is a Git LFS pointer. Run git lfs pull before building.' >&2; \
        exit 1; \
    fi

RUN python -m pip install --no-cache-dir --upgrade pip setuptools wheel \
    && python -m pip install --no-cache-dir pyyaml "numpy<2" \
    && python -m pip install --no-cache-dir --force-reinstall --no-deps \
        /opt/awinda/xsensdeviceapi_files/xsensdeviceapi-2022.2.0-cp310-none-linux_x86_64.whl \
    # The Xsens wheels mark their native libraries as requiring an executable
    # stack. Docker blocks that request; these libraries work without it.
    && find /usr/local/lib/python3.10/site-packages/xsensdeviceapi -maxdepth 1 -type f -name '*.so*' -exec patchelf --clear-execstack {} +

FROM ${AWINDA_RUNTIME_STAGE} AS selected-sdk

FROM ros:${ROS_DISTRO}-ros-base

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

LABEL org.opencontainers.image.title="Greifswald Xsens MTw Awinda ROS 2 publisher" \
      org.opencontainers.image.description="Single-container Xsens MTw Awinda USB reader and ROS 2 Jazzy publisher" \
      org.opencontainers.image.source="https://github.com/kennedyk1/greifswald"

ENV DEBIAN_FRONTEND=noninteractive \
    ROS_DISTRO=${ROS_DISTRO} \
    ROS_WS=/opt/greifswald/ros_ws \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The first stage provides the proven CPython 3.10 + Xsens runtime.  The final
# stage adds ROS 2 Jazzy and only the shared libraries it needs at runtime.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libstdc++6 \
        libusb-1.0-0 \
        python3-colcon-common-extensions \
        python3-yaml \
    && rm -rf /var/lib/apt/lists/*

COPY --from=selected-sdk /usr/local /usr/local
COPY --from=selected-sdk /opt/awinda /opt/awinda
COPY components/mtw_awinda/*.py components/mtw_awinda/devices.yaml /opt/awinda/

WORKDIR ${ROS_WS}
COPY components/src/station_runtime src/station_runtime

RUN source /opt/ros/${ROS_DISTRO}/setup.bash \
    && colcon build --symlink-install

COPY DOCKER/awinda/entrypoint.sh /usr/local/bin/awinda_ros_entrypoint.sh
COPY DOCKER/awinda/station-awinda-probe /usr/local/bin/station-awinda-probe
RUN chmod 0755 /usr/local/bin/awinda_ros_entrypoint.sh /usr/local/bin/station-awinda-probe

WORKDIR /opt/greifswald
ENTRYPOINT ["bash", "/usr/local/bin/awinda_ros_entrypoint.sh"]
