# Docker operation

This is the only supported way to run the station. Every computer starts the same Compose file; `STATION_HOST_ID` and the shared `config/station.yaml` decide what actually runs on that computer.

## Compose profiles

| Profile | Starts | When to use it |
| --- | --- | --- |
| `station` | Config-gated camera agent, all-in-one Awinda ROS publisher and MANUS | Start on every sensor/recorder computer. Non-assigned agents exit safely. |
| `control` | [Uni-Greifswald Control Center](control-center/README.md) | Check computers over SSH, install Docker when needed, inventory sensors and record from the browser. |
| `legacy` | Streamlit configuration editor | Edit the shared station configuration and MTw device list. |
| `recorder` | The default rosbag profile | For a non-interactive recording using `RECORDING_PROFILE`. |
| `tools` | One-shot configuration and ROS diagnostics | Use `docker compose run --rm --build doctor`. |

The hardware containers are privileged and use host networking. Start them only on trusted computers with the intended USB hardware connected.

## Shared configuration

`../config/station.yaml` is the authoritative station plan. Copy it to every participating computer and start the assigned services there. When changing the Awinda MTw list, copy `../components/mtw_awinda/devices.yaml` to the motion computer too.

Each computer has its own ignored `DOCKER/.env`:

```dotenv
ROS_DOMAIN_ID=42
RMW_IMPLEMENTATION=rmw_fastrtps_cpp
STATION_HOST_ID=vision
CONTROL_CENTER_PORT=8501
```

Only `STATION_HOST_ID` normally changes between computers. Its value must be one of the `hosts:` keys in `station.yaml`. `ROS_DOMAIN_ID` must be the same value configured as `ros.domain_id`.

## Daily operator flow

Start the configured station on every computer:

```bash
cd DOCKER
docker compose --profile station up -d --build
```

Open the panel on the configured recorder computer:

```bash
docker compose up -d --build control-center
```

Run a recording profile from that computer:

```bash
docker compose run --rm --build recorder python3 -m station_runtime.recorder --profile cameras_only
```

The recorder waits up to `recording.startup_timeout_seconds` for messages from every exact topic and each pattern. It expands the patterns as publishers appear and freezes the checked selection when the recording starts. List at least one exact stream for each camera required by the session, since a pattern can match several cameras. Add `--dry-run` to check the selection without creating a bag. Add `--allow-partial` to explicitly record the streams that delivered data.

Stop with `Ctrl+C`. The recorder checks the MCAP metadata and writes `station_capture.json` under the bag directory with the preflight result and actual message counts. A selected topic with zero recorded messages makes the recorder exit with an error.

To inspect an assignment and the ROS graph without changing anything:

```bash
docker compose run --rm --build doctor
docker compose run --rm --build doctor ros2 run station_runtime station-doctor --profile full_capture --json
```

## Awinda data path

The recommended Awinda image is one container. It keeps the bundled Xsens SDK in its required Python 3.10 runtime and runs a ROS 2 Jazzy bridge beside it inside the same container. Its host assignment and UDP settings come from `station.yaml`; sensor membership remains in `components/mtw_awinda/devices.yaml`.

On the selected motion computer the data path is:

```text
MTw sensors -> Awinda Python SDK -> internal UDP 127.0.0.1:5000 -> internal ROS bridge
                                                                  -> /awinda/frame
                                                                  -> /awinda/mtw/<tag>
```

`/awinda/frame` contains the complete JSON packet. With `awinda.capture_policy: all_enabled`, every enabled MTw must be present at startup and continue delivering samples. With `available`, the publisher starts with the enabled sensors discovered during the configured startup window and lists absent or stale MTws in each frame's `missing_enabled`. A sensor absent during startup can join on the next publisher start.

`host_arrival_spread_ms` quantifies when the selected packets arrived at the Awinda host. Synchronization across MTws or computers needs a separate measurement using sensor timestamps and a common time reference.

## SDK and message dependencies

Compose builds the current repository code on top of pinned SDK images for MANUS and Awinda. The recorder builds the MANUS ROS interface package from the same MANUS base image, so it can subscribe to glove messages. Building the proprietary SDK stages directly through their Dockerfiles requires the licensed Git LFS assets.

## Manual hardware probes

Run the appropriate probe on the computer where the hardware is attached
before deploying the long-running publisher. These commands use the same
probe entry points as the Control Center's remote checks:

```bash
# RealSense model, serial, firmware and missing configured serials
docker compose run --rm --build camera-agent station-realsense-probe --json

# Awinda manual three-second MTw, battery and orientation sample
# Stop the normal Awinda capture container before this probe.
docker compose run --rm --build awinda station-awinda-probe --seconds 3 --json

# MANUS Core, dongles, Integrated entitlement and paired gloves
# Stop the normal MANUS container before this probe.
docker compose run --rm --build manus station-manus-probe --seconds 5 --json
```

The probes return JSON to standard output. `ok` indicates that the diagnostic obtained its report. `ready` indicates that the expected hardware checks passed. The ROS recording preflight measures message delivery separately.

## Hardware inventory by SSH host

The Control Center connects to a selected Linux host over SSH,
check Docker access, and run the [hardware probes](#manual-hardware-probes)
on that host. Each report is associated with its SSH address and port.
The sensor images must be available on the target and the probes must have
access to its hardware.

| Equipment | What the panel can count and identify |
|---|---|
| Intel RealSense | Cameras detected by the driver, with model, serial number and firmware. Compare the detected serials with those assigned to the host. |
| Xsens MTw Awinda | The receiver and the MTws seen over its radio link. Show each configured sensor's ID and tag, whether it is enabled or connected, and any reported battery and orientation. Report unconfigured and missing MTws separately. |
| MANUS Metagloves | SDK-visible gloves by ID, side and pairing state. Show the USB license dongle and the Integrated entitlement as separate checks. |

Count cameras, MTws and gloves as sensors. Show receivers and the MANUS
license dongle separately. Display zero when a probe succeeds and detects no
devices. If SSH, Docker, the SDK or the probe itself fails, mark that check as
unavailable so the operator can tell whether the host was checked.

The Awinda and MANUS probes open their hardware. When the Control Center
detects a running publisher for either family, it defers that probe. Retry
inventory after stopping the publisher. On the recorder, use the ROS preflight
to verify that the selected topics deliver messages.

## LAN troubleshooting

For a complete explanation of `ROS_DOMAIN_ID`, the required Docker network
mode, the three-computer example, and validation commands, see
[ROS domain across multiple computers](ROS_DOMAIN.md).

If the recorder does not see remote topics, verify in this order:

1. `config/station.yaml` is identical on both computers.
2. `ROS_DOMAIN_ID` is identical and `ROS_LOCALHOST_ONLY=0` is present in Compose.
3. Both computers are on a LAN/VLAN that allows multicast and UDP traffic; avoid guest networks.
4. Run `docker compose run --rm doctor` on each computer and compare the ROS topic list.

Discovery working only proves network visibility. Check the `camera-agent`, `awinda`, or `manus` logs for hardware and license errors:

```bash
docker compose logs --tail=100 camera-agent awinda manus
```

# Published sensor images

- [Intel RealSense image and operation guide](realsense/README.md)
- [Xsens MTw Awinda all-in-one ROS image and operation guide](awinda/README.md)
- [MANUS Metagloves image and operation guide](manus/README.md)
- [Uni-Greifswald Control Center build and operation guide](control-center/README.md)
