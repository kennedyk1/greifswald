# Container components

This directory is source code and assets consumed by the Docker images. It is not a host-side installation method.

- `src/station_runtime/` contains the configuration-driven ROS 2 agents: RealSense launcher, the Awinda internal UDP-to-ROS bridge, recorder and diagnostic.
- `mtw_awinda/` contains the Python 3.10 Xsens SDK publisher and the canonical `devices.yaml` MTw selection.
- `xsens_metagloves/` contains the licensed MANUS SDK build helper used by `DOCKER/manus/Dockerfile`.
- `CONTROL_PANEL/` contains the configuration editor used by the `legacy` Compose profile.
- `src/start_sensors/`, `src/xsens_mtw_driver_ros2/`, `src/realsense-ros/`, and the older installation notes are historical references.

Use the [root README](../README.md) for all operation. The active configuration is `../config/station.yaml`, created from `../config/station.example.yaml` and mounted into containers at `/config/station.yaml`.
