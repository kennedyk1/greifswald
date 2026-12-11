# Greifswald Intel RealSense ROS 2 image

`kennedyk1/uni-greifswald-realsense:jazzy-v0.1.0` is a Linux `amd64` Docker
image that publishes Intel RealSense D-series data to ROS 2. It contains ROS 2
Jazzy, the packaged `realsense2_camera` driver, and the Greifswald station
camera agent.

The image uses the ROS 2 `realsense2_camera` package from the configured ROS
Jazzy APT repository. It does not compile or use the historical
`components/src/realsense-ros/` checkout in this repository.

## Pull

```bash
docker pull kennedyk1/uni-greifswald-realsense:jazzy-v0.1.0
```

## Requirements

- A Linux `amd64` computer with Docker.
- An Intel RealSense camera connected by USB to that computer.
- A `station.yaml` that assigns the camera to this computer.
- A local network that allows DDS UDP multicast and unicast if other ROS 2
  computers must discover the camera topics.

The examples use `--privileged` for simple direct access to USB and video
devices. Run the image only on a trusted computer. A restricted device mapping
can be introduced later after the exact `/dev` devices for each camera are
known.

## Run through the station configuration

The [Control Center](https://hub.docker.com/r/kennedyk1/uni-greifswald-control-center)
can configure the streams and features for each detected serial and deploy
this image on the sensor computer. Use **Configure RealSense** in the node's
report. Each selected camera runs in its own ROS 2 node in the same container.

Create `config/station.yaml` from `config/station.example.yaml`. On the
computer connected to the camera, set a unique host id and the shared ROS
domain. For example:

```bash
docker run -d \
  --name realsense-station \
  --privileged \
  --network host \
  --restart unless-stopped \
  -e ROS_DOMAIN_ID=42 \
  -e ROS_LOCALHOST_ONLY=0 \
  -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
  -e STATION_HOST_ID=vision \
  -e STATION_CONFIG=/config/station.yaml \
  -v "$PWD/config:/config:ro" \
  -v "$PWD/data:/data" \
  kennedyk1/uni-greifswald-realsense:jazzy-v0.1.0
```

The default command starts `station-camera-agent`. It reads every enabled
camera assigned to `STATION_HOST_ID`, writes one driver parameter file per
camera under `/data/runtime/cameras/`, and starts one `realsense2_camera_node`
for each of them.

The container uses host networking deliberately. Every participating ROS 2
computer must use the same `ROS_DOMAIN_ID`, set `ROS_LOCALHOST_ONLY=0`, and be
on a LAN/VLAN that permits DDS traffic. Do not use Docker port mappings or
Docker Swarm for ROS 2 discovery in this station.

## Camera options in `station.yaml`

Each physical camera has one entry. `serial` identifies the USB camera; `host`
selects the computer where its cable is connected.

```yaml
cameras:
  - id: front
    host: vision
    enabled: true
    serial: "238722074102"
    camera_name: front
    camera_namespace: cameras/front
    streams:
      color: true
      depth: true
      infra1: false
      infra2: false
      gyro: false
      accel: false
    features:
      sync: true
      align_depth: true
      pointcloud: true
      rgbd: false
      emitter_enabled: 1
    profiles:
      color: 640x480x30
      depth: 640x480x30
      infra: 640x480x30
```

| Field | Driver effect |
|---|---|
| `streams.color`, `depth`, `infra1`, `infra2` | Enable the indicated image streams. |
| `streams.gyro`, `accel` | Enable IMU streams on models that provide them. |
| `profiles.color`, `depth`, `infra` | Requested `widthxheightxfps` stream profile. |
| `features.sync` | Enable the driver's RealSense synchronization option. |
| `features.align_depth` | Align depth data to the colour stream. |
| `features.pointcloud` | Publish the driver's point-cloud output. |
| `features.rgbd` | Enable RGBD output. |
| `features.emitter_enabled` | Set the infrared emitter: `0` off or `1` on. |
| `camera_name`, `camera_namespace` | Set the ROS node name and topic namespace. |

Supported profiles and optional streams vary by camera model. Use a profile
supported by the attached device; an unsupported profile causes the driver to
report an error in the container log.

## How RealSense topic paths are formed

The driver uses this path for camera streams:

```text
/<camera_namespace>/<camera_name>/<stream>
```

- `camera_namespace` groups cameras in ROS 2. Use `cameras` for a single
  group containing cameras on several computers.
- `camera_name` identifies the camera's ROS 2 node. A name such as `front`
  or `side` can stay the same when the camera moves to another computer.
- `stream` is the part the driver adds. Examples include `color/image_raw`,
  `depth/image_rect_raw` and `color/camera_info`. Available streams depend
  on the camera and its enabled features.

The combination of namespace and camera name must be unique within the
shared ROS 2 domain. The `host` field assigns the driver to the computer
holding the USB connection, and `serial` selects the physical camera. Both
values can be managed separately from the ROS topic name.

For example, define two cameras in the shared `station.yaml`. The two host IDs
must match entries under `hosts` and the corresponding `STATION_HOST_ID`
values on the two computers.

```yaml
cameras:
  - id: front
    host: pc_a
    serial: "238722074102"
    camera_namespace: cameras
    camera_name: front
    streams: {color: true, depth: true}

  - id: side
    host: pc_b
    serial: "238722073941"
    camera_namespace: cameras
    camera_name: side
    streams: {color: true, depth: true}
```

| Camera | Color image | Depth image |
|---|---|---|
| Front on `pc_a` | `/cameras/front/color/image_raw` | `/cameras/front/depth/image_rect_raw` |
| Side on `pc_b` | `/cameras/side/color/image_raw` | `/cameras/side/depth/image_rect_raw` |

Use the same `ROS_DOMAIN_ID` on both computers and on the recorder. The
recorder can select the exact color topics, or use patterns such as
`/cameras/front/*` to select streams from one camera. If you change a camera's
namespace or name, update any recording profiles that refer to its old path.
For example, the earlier configuration in this guide combines
`camera_namespace: cameras/front` with `camera_name: front`, so its color
topic is `/cameras/front/front/color/image_raw`.

See the [RealSense ROS driver guide](https://github.com/realsenseai/realsense-ros/blob/4.59.1/README.md#camera-name-and-camera-namespace)
for the driver's naming behavior.

## Manual USB inventory

Run this finite command before deployment to list every RealSense camera that
the container can actually open. It uses `rs-enumerate-devices`, so its result
is stronger than checking for a generic USB device on the host.

```bash
docker run --rm \
  --privileged \
  --network host \
  -e STATION_HOST_ID=vision \
  -e STATION_CONFIG=/config/station.yaml \
  -v "$PWD/config:/config:ro" \
  kennedyk1/uni-greifswald-realsense:jazzy-v0.1.0 \
  station-realsense-probe --json
```

The JSON report lists each detected camera's model, serial number and firmware.
When `station.yaml` is mounted, it also reports enabled serials assigned to
`STATION_HOST_ID` that are currently missing. No connected camera is a valid
inventory result; a non-zero exit means the RealSense inventory tool itself
could not run.

The probe is read-only and can run while a normal RealSense publisher is
running, although running it before deployment gives the clearest result.

## Inspect ROS output

After connecting and powering the camera:

```bash
docker logs -f realsense-station

docker exec realsense-station /ros_entrypoint.sh ros2 node list
docker exec realsense-station /ros_entrypoint.sh ros2 topic list
```

Topic names depend on `camera_name`, `camera_namespace`, the connected model,
and enabled features. Confirm the live interface before selecting topics for a
rosbag:

```bash
docker exec realsense-station /ros_entrypoint.sh ros2 topic list \
  | grep -E 'image|depth|points|imu'
```

## Run the driver directly

To bypass `station.yaml` temporarily, override the image command. This is
useful for diagnosis, but the configuration-driven station command above is
the normal deployment mode.

```bash
docker run --rm -it \
  --privileged \
  --network host \
  -e ROS_DOMAIN_ID=42 \
  -e ROS_LOCALHOST_ONLY=0 \
  kennedyk1/uni-greifswald-realsense:jazzy-v0.1.0 \
  ros2 run realsense2_camera realsense2_camera_node --ros-args \
    -p serial_no:=_238722074102 \
    -p enable_color:=true \
    -p enable_depth:=true
```

## Troubleshooting

- **No camera topics:** make sure the camera is powered, connected to this
  host, and its configured serial is correct. Inspect `docker logs`.
- **Driver cannot open USB/video hardware:** use a trusted Linux host and the
  privileged command above; confirm the cable is USB 3 capable and that the
  device appears on the host.
- **Topics are not visible on another computer:** verify the same
  `ROS_DOMAIN_ID`, `ROS_LOCALHOST_ONLY=0`, host networking, and DDS-capable
  LAN/VLAN on every participant.
- **Requested profile fails:** choose a resolution and frame rate supported by
  the actual RealSense model and its USB connection.

## Stop and remove

```bash
docker stop realsense-station
docker rm realsense-station
```
