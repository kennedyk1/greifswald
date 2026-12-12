# Greifswald Xsens MTw Awinda ROS 2 image

`kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0` is a Linux
`amd64` Docker image for an Xsens MTw Awinda receiver connected by USB. It is
the recommended Awinda image for the Greifswald station because it publishes
ROS 2 topics directly from one container.

It contains two internal processes:

1. The Xsens Device API 2022.2.0 reader, which requires CPython 3.10.
2. A ROS 2 Jazzy bridge, which receives the reader's loopback UDP frames and
   publishes them to the configured ROS 2 domain.

There is no second Docker container to deploy, and the loopback UDP transport
does not leave the computer. The one-container design is necessary because
ROS 2 Jazzy uses Python 3.12 while the supplied Xsens Python wheel is built
for Python 3.10.

## License notice

This image includes the proprietary Xsens Device API 2022.2.0 Python wheel.
It does not grant a license to that SDK. Use and redistribution require the
appropriate Xsens license and compatible Awinda hardware. Run the image only
on a trusted Linux computer with direct access to the Awinda USB hardware.

## Pull

```bash
docker pull kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0
```

## Build from source

Pulling the published image does not require Git LFS. To rebuild the image
from this repository, first retrieve the proprietary Xsens wheel tracked in
Git LFS, then build the all-in-one Dockerfile:

```bash
git lfs pull
docker build -f DOCKER/awinda/Dockerfile \
  -t kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0 .
```

The Dockerfile fails explicitly if the wheel is still a Git LFS pointer.

## Requirements

- Linux `amd64` computer with Docker.
- Connected Xsens Awinda Station or compatible USB dongle and paired MTw
  sensors.
- Xsens Device API rights appropriate for this image.
- A `config/station.yaml` that assigns Awinda to this computer.
- A `devices.yaml` listing each MTw that should be required for the capture.

The examples use `--privileged` for simple direct access to USB hardware. Use
this only on trusted computers. A narrower USB device mapping can be used once
the exact device nodes are known for the target hardware.

## Station configuration

The Awinda host must match `STATION_HOST_ID`. Keep the internal UDP settings
on the loopback address; they connect processes inside this same container.

```yaml
ros:
  domain_id: 42

awinda:
  enabled: true
  host: motion
  devices_file: /opt/awinda/devices.yaml
  udp_host: 127.0.0.1
  udp_port: 5000
  topic_prefix: /awinda
  capture_policy: all_enabled
  discovery_timeout_seconds: 15
```

Use the same `ROS_DOMAIN_ID` on every computer that must exchange ROS 2 data.
With host networking and `ROS_LOCALHOST_ONLY=0`, the topics published by this
container are discoverable on the LAN by other ROS 2 computers in that domain.
Docker Swarm is not required.

## Run one container

From a directory containing `config/station.yaml` and `devices.yaml`:

```bash
docker run -d \
  --name awinda-mtw-ros \
  --privileged \
  --network host \
  --ipc host \
  --restart unless-stopped \
  -e STATION_HOST_ID=motion \
  -e STATION_CONFIG=/config/station.yaml \
  -e ROS_DOMAIN_ID=42 \
  -e ROS_LOCALHOST_ONLY=0 \
  -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
  -v "$PWD/config:/config:ro" \
  -v "$PWD/devices.yaml:/opt/awinda/devices.yaml:ro" \
  -v /dev/bus/usb:/dev/bus/usb \
  kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0
```

For the full station, build and start the `station` profile:

```bash
cd DOCKER
docker compose --profile station up -d --build
```

The container safely exits without opening hardware when Awinda is disabled or
assigned to a different `STATION_HOST_ID` in `station.yaml`.

## `devices.yaml`

Each entry identifies one permitted physical MTw. The `tag` becomes the final
component of its ROS topic after normalization to lowercase. This is the
complete original MTw configuration:

```yaml
id_prefix: 00B4F4
devices:
  - suffix: B0
    tag: HEAD
    name: B0 - HEAD
    enabled: true
  - suffix: B8
    tag: STERNUM
    name: B8 - STERN
    enabled: true
  - suffix: A5
    tag: L_SHOU
    name: A5 - L SHOUDER
    enabled: true
  - suffix: A6
    tag: L_uARM
    name: A6 - L_UPPER_ARM
    enabled: true
  - suffix: AB
    tag: L_fARM
    name: AB - L_FORE_ARM
    enabled: true
  - suffix: A9
    tag: L_HAND
    name: A9 - L_HAND
    enabled: true
  - suffix: AD
    tag: R_SHOU
    name: AD - R_SHOULDER
    enabled: true
  - suffix: AF
    tag: R_uARM
    name: AF - R_UPPER_ARM
    enabled: true
  - suffix: B3
    tag: R_fARM
    name: B3 - R_FORE_ARM
    enabled: true
  - suffix: A4
    tag: R_HAND
    name: A4 - R_HAND
    enabled: true
  - suffix: AC
    tag: PELV
    name: AC - PELVIS
    enabled: true
  - suffix: A7
    tag: L_uLEG
    name: A7 - L_UPPER_LEG
    enabled: true
  - suffix: AA
    tag: L_lLEG
    name: AA - L_LOWER_LEG
    enabled: true
  - suffix: A3
    tag: L_FOOT
    name: A3 - L_FOOT
    enabled: true
  - suffix: AE
    tag: R_uLEG
    name: AE - R_UPPER_LEG
    enabled: true
  - suffix: A8
    tag: R_lLEG
    name: A8 - R_LOWER_LEG
    enabled: true
  - suffix: B5
    tag: R_FOOT
    name: B5 - R_FOOT
    enabled: true
  - suffix: B4
    tag: PROP_1
    name: B4 - PROP_1
    enabled: true
```

Set `enabled: false` for each MTw you want to exclude. The publisher uses
`awinda.discovery_timeout_seconds` in `station.yaml` as the maximum time to
discover enabled MTws after it opens the station. The default is 15 seconds.

- `capture_policy: all_enabled` requires every enabled MTw to connect within
  that time. The publisher stops if discovery times out and pauses frame
  output whenever an enabled MTw stops delivering fresh samples.
- `capture_policy: available` starts with the enabled MTws discovered within
  that time, provided at least one connects. Frames list absent or stale
  sensors in `missing_enabled`. Restart the publisher to include a sensor
  that was absent at startup.

## Manual readiness probe

Before a recording, run the finite probe explicitly. It opens the Awinda
Station, discovers the MTws that are present, samples each currently connected
configured MTw, then closes the station. It does **not** wait for every
`enabled: true` device.

Stop the normal Awinda capture container before running this command: the
probe and capture reader must not control the same station at the same time.

```bash
docker run --rm \
  --privileged \
  --network host \
  --ipc host \
  -v "$PWD/devices.yaml:/opt/awinda/devices.yaml:ro" \
  -v /dev/bus/usb:/dev/bus/usb \
  kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0 \
  station-awinda-probe --seconds 3 --json
```

The JSON report lists the station port, each configured MTw, and any connected
MTws absent from `devices.yaml`. It includes packet counts, the latest
quaternion or Euler orientation, and battery level when the station reports it.
Check `missing_enabled` for configured sensors that did not connect and
`enabled_without_orientation` for connected, enabled MTws that did not supply
orientation during sampling.

`ok` reports whether the station probe succeeded. `ready` is `true` when the
probe succeeds and at least one MTw is enabled, with all enabled MTws connected
and providing orientation. The exit code reports whether the probe succeeded.
Use the readiness fields to decide when to start capture manually.

Use a short non-JSON summary when working directly at the host:

```bash
docker run --rm --privileged --network host --ipc host \
  -v "$PWD/devices.yaml:/opt/awinda/devices.yaml:ro" \
  -v /dev/bus/usb:/dev/bus/usb \
  kennedyk1/uni-greifswald-awinda-ros:2022.2.0-jazzy-v0.1.0 \
  station-awinda-probe --seconds 3
```

## ROS 2 output

The reader configures a 60 Hz Awinda update rate and sends aggregate frames
with the latest received samples at up to 30 Hz. The internal bridge publishes
`std_msgs/msg/String` messages directly to ROS 2:

- `/awinda/frame`: complete original aggregate JSON. Record this topic to
  retain every field delivered by the reader.
- `/awinda/mtw/<tag>`: one compact JSON object for each enabled sensor, for
  example `/awinda/mtw/head` or `/awinda/mtw/l_hand`.

Each aggregate JSON frame includes its timestamp, frame counter, device prefix
and `MTw` array. Depending on what the MTw supplies, an element includes
identifiers plus quaternion, Euler angles, calibrated acceleration, gyroscope,
magnetic field, free acceleration, pressure, delta velocity, delta quaternion,
temperature, battery level, and sensor timing/counters.

Inspect the topics from another computer on the same ROS domain:

```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=42
export ROS_LOCALHOST_ONLY=0
ros2 topic list | grep '^/awinda'
ros2 topic info -v /awinda/frame
ros2 topic echo --once /awinda/frame
```

Use `/awinda/frame` for lossless rosbag capture of the reader output. The
per-sensor topics are convenient for inspection or selective recording.

## Inspect and troubleshoot

```bash
docker logs -f awinda-mtw-ros
```

Expected logs include the UDP listener, devices file, connected MTw
identifiers and the transition to measurement mode.

- **Awinda Station/Dongle not found:** confirm that the USB hardware is
  connected to this host and use the trusted privileged command above.
- **Waiting for enabled sensors:** power on and pair the missing MTw, or set
  its `enabled` field to `false` in `devices.yaml`.
- **Output configuration fails:** the connected MTw does not support one of
  the fields enabled in `COLLECT_DATA`; remove the unsupported field from the
  publisher source and rebuild a new image tag.
- **No local ROS topics:** confirm the container is still running and inspect
  both reader and bridge logs with `docker logs`.
- **Remote ROS computers cannot see the topics:** use the same
  `ROS_DOMAIN_ID`, set `ROS_LOCALHOST_ONLY=0`, use host networking, and allow
  DDS UDP multicast/unicast on the LAN/VLAN.

## Stop and remove

```bash
docker stop awinda-mtw-ros
docker rm awinda-mtw-ros
```
