# Awinda Documentation

The maintained Awinda source documentation lives in [./mtw_awinda/README.md](./mtw_awinda/README.md).

The recommended runtime is the all-in-one ROS 2 image
`kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0`. It runs the
Xsens reader and the ROS bridge in one container, publishing `/awinda/frame`
and `/awinda/mtw/<tag>` directly to the configured ROS domain. Its complete
See the [Awinda deployment guide](../DOCKER/awinda/README.md) in English.
