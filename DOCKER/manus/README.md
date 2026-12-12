# MANUS Xsens Metagloves — ROS 2 Jazzy image

`kennedyk1/uni-greifswald-manus:3.1.1-jazzy-v0.1.0` is a Linux `amd64`
Docker image for publishing data from MANUS Xsens Metagloves into ROS 2.
It packages ROS 2 Jazzy, the MANUS Core 3.1.1 SDK, and the SDK's
`manus_ros2` publisher in direct `integrated` mode.

## Mandatory MANUS license and USB license stick

**A genuine MANUS USB license stick (dongle) and a valid, original MANUS Core
SDK license with Integrated mode enabled for Linux are mandatory for using
this container.** Acquire the license directly from MANUS, the manufacturer,
and connect the genuine license stick to the host running the container.
Contact [MANUS for licensing and purchase](https://www.manus-meta.com/software)
to confirm the correct license and hardware for your gloves.

The container includes the proprietary MANUS SDK runtime. **It does not
provide a license, license key, or activation.** Use of this container is
permitted by this project only with a genuine license issued by MANUS and
used under the manufacturer's terms. The project does not authorize or
support alternative licensing methods, unofficial keys, emulated dongles,
or any bypass of MANUS license checks. Before pulling, using, or
redistributing the image, confirm that your agreement with MANUS permits
that use.

## Hardware and host requirements

- Linux `amd64` host with Docker.
- The mandatory genuine MANUS USB license stick and a valid Integrated
  entitlement, plus the MANUS glove hardware and at least one powered,
  paired glove.
- Direct USB access from the container. The examples use `--privileged`; run
  the image only on a trusted host.
- A LAN that permits DDS UDP traffic when ROS 2 data must be shared with other
  computers.

The image is intended for direct USB/bodypack operation. Remote MANUS Core
mode is not included.

## Pull

```bash
docker pull kennedyk1/uni-greifswald-manus:3.1.1-jazzy-v0.1.0
```

## Run the publisher directly

Choose one ROS domain for the whole capture system. Every sensor and recorder
that must exchange topics uses the same value; this example uses `42`.

```bash
docker run -d \
  --name manus-metagloves \
  --privileged \
  --network host \
  --ipc private \
  --restart unless-stopped \
  -e ROS_DOMAIN_ID=42 \
  -e ROS_LOCALHOST_ONLY=0 \
  -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
  kennedyk1/uni-greifswald-manus:3.1.1-jazzy-v0.1.0 \
  ros2 run manus_ros2 manus_data_publisher
```

`--network host` is deliberate: it gives ROS 2 DDS direct LAN access and lets
other computers with the same `ROS_DOMAIN_ID` discover the glove topics. Do
not use Docker port mappings or Docker Swarm for ROS 2 discovery in this
deployment.

## Manual hardware, entitlement, and glove probe

Run this finite command before starting the publisher. It queries the MANUS
SDK directly in Integrated mode and reads its `Landscape` callback. This is
important: a USB listing alone cannot prove that MANUS Core accepts the
entitlement or sees a paired glove.

```bash
docker run --rm \
  --privileged \
  --network host \
  --ipc private \
  kennedyk1/uni-greifswald-manus:3.1.1-jazzy-v0.1.0 \
  station-manus-probe --seconds 5 --json
```

The report contains these independent checks:

- `sdk.connected_to_core`: the Integrated SDK connected to MANUS Core.
- `dongles`: dongles visible to the SDK, including the SDK-reported license
  type and capacity.
- `license.integrated`: whether MANUS reports an entitlement valid for
  Integrated mode.
- `gloves`: every glove seen by the SDK, with side, paired state, battery,
  associated dongle, and haptics capability.
- `ok`: the SDK connected to MANUS Core and received a `Landscape` report.
- `ready`: the SDK returned hardware information, reported a valid Integrated
  entitlement, detected a dongle, and found at least one paired glove.

Before a capture, confirm that `ready` is `true` and check `gloves` for each
glove you intend to use.

Exit code `0` means the probe obtained the `Landscape` report. The report can
still show `ready: false` if a dongle, entitlement, or paired glove is missing.
Exit code `2` means the probe failed. Start the publisher container separately
once you have confirmed the desired hardware state.

## Verify the output

Inspect startup messages:

```bash
docker logs -f manus-metagloves
```

Inspect the visible ROS graph and one sample message:

```bash
docker exec manus-metagloves bash -lc \
  'source /opt/manus/ros2_ws/install/setup.bash && ros2 topic list'

docker exec manus-metagloves bash -lc \
  'source /opt/manus/ros2_ws/install/setup.bash && ros2 topic info -v /manus_glove_0'

docker exec manus-metagloves bash -lc \
  'source /opt/manus/ros2_ws/install/setup.bash && ros2 topic echo --once /manus_glove_0'
```

With a connected and paired glove, the SDK normally exposes
`/manus_glove_0`. The exact topic set and ROS message interface are determined
by the installed MANUS SDK and the active glove configuration, so always use
`ros2 topic list` and `ros2 topic info -v` to confirm the live interface.

The image was smoke-tested to start `manus_data_publisher`, connect MANUS Core,
and access a compatible entitlement dongle. No active paired glove was present
during that test, so no glove-data topic was observed. A real hardware test is
still required before a recording session.

## Use in a distributed ROS 2 station

For example, the gloves can run on Computer B while rosbag2 records on
Computer A. Both computers must use the same domain and permit DDS multicast
and UDP unicast traffic:

```text
Computer A — recorder       ROS_DOMAIN_ID=42
Computer B — MANUS gloves   ROS_DOMAIN_ID=42
```

Use distinct topic namespaces for other sensors where necessary. A different
`ROS_DOMAIN_ID` isolates independent experiments sharing the same LAN.

## Troubleshooting

- **MANUS Core starts but `/manus_glove_0` is absent:** turn on and pair the
  glove/bodypack. Check USB access to the original license stick and run the
  probe to verify the Integrated entitlement. If the entitlement is missing
  or invalid, contact MANUS for licensing support.
- **Other computers cannot see topics:** verify that all participants use the
  same `ROS_DOMAIN_ID`, have `ROS_LOCALHOST_ONLY=0`, use host networking, and
  are on a LAN/VLAN that permits DDS multicast and UDP traffic.
- **Permission or USB errors:** confirm the intended MANUS hardware is attached
  to the host running the container. This image uses privileged USB access;
  do not run it on an untrusted machine.

## Stop and remove

```bash
docker stop manus-metagloves
docker rm manus-metagloves
```
