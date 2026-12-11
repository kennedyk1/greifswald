# ROS 2 domain across multiple computers

`ROS_DOMAIN_ID` is the shared ROS 2 communication group. All computers and
containers that must exchange sensor topics must use the **same** value. It is
not a Docker network name and it does not start containers on remote machines.

For this station, use one value per capture session or installation. The
examples below use `42`.

```text
Computer A: Awinda MTw + recorder       ROS_DOMAIN_ID=42
Computer B: MANUS gloves + RealSense A  ROS_DOMAIN_ID=42
Computer C: RealSense B + RealSense C   ROS_DOMAIN_ID=42
```

With that configuration, the recorder on Computer A can discover and record
topics published by the sensors attached to Computers B and C.

## Configure each computer

On every computer, create or edit `DOCKER/.env`:

```dotenv
ROS_DOMAIN_ID=42
RMW_IMPLEMENTATION=rmw_fastrtps_cpp
ROS_LOCALHOST_ONLY=0
STATION_HOST_ID=vision
CONTROL_CENTER_PORT=8501
```

Only `STATION_HOST_ID` changes from one computer to another. It identifies the
computer in `config/station.yaml`; for example, use the host IDs `motion`,
`vision`, and `recorder` if those are the names in the shared configuration.

`ROS_DOMAIN_ID` must stay equal to `ros.domain_id` in
`config/station.yaml`. Keep this configuration file identical on every
participating computer.

Start the services on each assigned computer:

```bash
cd DOCKER
docker compose --profile station up -d --build
```

Start the recorder on the computer assigned to it:

```bash
cd DOCKER
docker compose run --rm --build recorder \
  python3 -m station_runtime.recorder --profile full_capture
```

## Why host networking is used

ROS 2 communicates through DDS. Discovery normally uses UDP multicast, and
the sensor containers must also publish and receive UDP traffic on the LAN.
Each service therefore uses:

```yaml
network_mode: host
```

Do not add Docker port mappings for ROS 2 and do not use Docker Swarm for this
station. Host networking and Docker Compose are simpler and allow ROS 2
discovery to work directly over the physical LAN.

This requires Linux hosts. All participating computers must be on a reachable
LAN/VLAN that allows UDP multicast and unicast traffic. Guest Wi-Fi, isolated
VLANs, or firewalls can prevent discovery even if containers are running.

## Check that computers see each other

After starting the station, on any computer run:

```bash
cd DOCKER
docker compose run --rm doctor
```

It prints the visible ROS topic graph. For a direct check from the locally
built MANUS service:

```bash
cd DOCKER
docker compose run --rm manus ros2 topic list
```

Seeing topics confirms ROS 2 network discovery; it does not by itself prove
that a sensor is producing valid measurements.

## Separate installations

Use a different domain ID when two independent experiments share the same LAN.
For example, one installation may use `42` and another `43`. Nodes in different
domains do not discover each other.

Use `ROS_NAMESPACE` only to organize topic names (for example,
`/computer_b/manus/...`). It does not isolate ROS 2 communication; use a
different `ROS_DOMAIN_ID` for isolation.
