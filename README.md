# Greifswald Sensor Station

Docker-only ROS 2 station for distributed sensor capture. It is designed so an operator can configure the sensor assignment once, then start the same container stack on one or several Linux computers.

```text
vision computer                 motion computer                 recorder computer
RealSense USB                   Xsens MTw Awinda                browser control panel
  camera-agent                  single Awinda ROS container       rosbag2 recorder
                                     MANUS Metagloves
          └──────────── same LAN, same ROS_DOMAIN_ID ────────────┘
```

There is no direct host installation path. The host needs only Docker, Docker Compose, the USB hardware, and network access to the other station computers.

## What is configured

The shared `config/station.yaml` controls:

- how many RealSense cameras start, their serials, streams, profiles, point clouds, alignment, synchronization and IR emitter;
- which computer owns each camera, the Awinda receiver, MANUS and the recorder;
- which MTw sensors Awinda waits for, through `components/mtw_awinda/devices.yaml`;
- named recording profiles with exact ROS topics and topic patterns.

The all-in-one Awinda container publishes an aggregate JSON frame on `/awinda/frame` and a JSON topic per reporting MTw at `/awinda/mtw/<tag>`. Frames include the missing sensor IDs and the spread of host arrival times.

## First use

1. Clone this repository on every station computer. Compose reuses the Awinda and MANUS SDKs from pinned base images.

2. Create the shared station configuration once:

   ```bash
   cp config/station.example.yaml config/station.yaml
   ```

   Edit the shared plan and copy it to every station computer. The legacy
   Streamlit editor can also edit the plan and the Awinda device list. See the
   [Control Center guide](DOCKER/control-center/README.md).

3. On every computer, create `DOCKER/.env` and set just its own identifier. All computers use the same domain:

   ```bash
   cd DOCKER
   cp .env.example .env
   ```

   For example, set `STATION_HOST_ID=vision` on the camera computer, `motion` on the Awinda/MANUS computer, and `recorder` on the recording computer. Those values must exist under `hosts:` in `station.yaml`. Keep `ROS_DOMAIN_ID` equal to `ros.domain_id`.

4. On each computer, start the station services:

   ```bash
   docker compose --profile station up -d --build
   ```

   Containers whose sensor is assigned to a different computer exit normally without touching hardware.

5. On the recorder computer, start the Control Center:

   ```bash
   docker compose up -d --build control-center
   ```

   Open `http://127.0.0.1:8501` on the recorder computer. Use **Computers**
   to check Docker, install it on a supported node and inventory its sensors
   over SSH. Use **Topics & recording** to choose topics and start or stop an MCAP.

6. To start a named recording profile on the recorder computer:

   ```bash
   docker compose run --rm --build doctor ros2 run station_runtime station-doctor --profile full_capture --json
   docker compose run --rm --build recorder
   ```

   The recorder waits for the selected streams to deliver messages. Stop it with `Ctrl+C`. Each bag under `DOCKER/data/bags/` includes a `station_capture.json` report with the checked topics and recorded message counts.

## Network requirement

All station computers must use a reachable LAN that permits DDS multicast and unicast traffic; Docker uses host networking to avoid NAT between ROS 2 participants. They must use the same `ROS_DOMAIN_ID` and `ROS_LOCALHOST_ONLY=0`. A guest Wi-Fi, separate VLAN, or a firewall blocking discovery can prevent nodes from seeing one another.

Run this diagnostic from any computer after starting the station:

```bash
cd DOCKER
docker compose run --rm --build doctor
```

It checks the local assignment and ROS domain and lists the visible publishers. Use `--profile` to check message delivery for a recording profile.

## Sensor notes

- **RealSense:** only the computer physically connected to a camera needs USB access. The configuration replaces the old fixed three-camera launch file.
- **Xsens MTw Awinda** uses the enabled MTw IDs from `components/mtw_awinda/devices.yaml`. The default capture policy requires all enabled sensors. Choose `awinda.capture_policy: available` to capture a subset explicitly.
- **MANUS Xsens Metagloves** uses a valid MANUS SDK entitlement and direct USB access in `integrated` mode. Add the expected glove topics to the recording profile after enabling MANUS.

The Docker recipes and image guides are organized under
[`DOCKER/realsense`](DOCKER/realsense),
[`DOCKER/manus`](DOCKER/manus),
[`DOCKER/awinda`](DOCKER/awinda) and
[`DOCKER/control-center`](DOCKER/control-center). Shared sensor adapters
and vendor SDK sources are under [`components/`](components/README.md).
See [Docker operation](DOCKER/README.md) for the operator workflow.
For the complete multi-computer ROS 2 setup, see [ROS domain operation](DOCKER/ROS_DOMAIN.md).
