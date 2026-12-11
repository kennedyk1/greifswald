# Xsens MTw Awinda container adapter

The recommended Docker deployment is built by `DOCKER/awinda/Dockerfile`.
`DOCKER/awinda/Dockerfile.legacy-udp` is available for local UDP-only
compatibility builds.

`devices.yaml` controls which MTw devices are enabled. The publisher discovers
them within the configured timeout and aggregates the latest samples. See the
[Docker operation guide](../../DOCKER/README.md#awinda-data-path) for capture policies.

In the recommended all-in-one Docker image, `awinda_agent.py` reads `config/station.yaml` and only launches the hardware publisher on the assigned `awinda.host`. The internal `station-awinda-bridge` consumes its local UDP packets and publishes:

- `/awinda/frame`: full original packet JSON, appropriate for complete rosbag retention;
- `/awinda/mtw/<tag>`: one JSON topic per enabled MTw.

The source build uses a Python 3.10 Xsens wheel tracked by Git LFS. The
Compose build uses the SDK from a pinned image.
