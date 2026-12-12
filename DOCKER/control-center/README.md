# Uni-Greifswald-Control-Center

`kennedyk1/uni-greifswald-control-center:jazzy-v0.1.0` is a Linux amd64 image
for the recorder computer in a distributed Greifswald sensor station.
It includes ROS 2 Jazzy, the station preflight, rosbag2 with MCAP, and the web
interface. The interface opens interactive SSH terminals on Linux sensor
computers, checks Docker, optionally installs it, and inventories RealSense cameras,
Xsens MTw Awinda receivers and sensors, and MANUS hardware.

The sensor containers run on the computers with the USB hardware. The
recorder receives their ROS 2 topics over the LAN and writes the bags to
its own disk.

## Quick start with the launcher

Download and run the launcher on the Linux x86-64 recorder computer. If
Docker is missing, the launcher uses root or `sudo` to install Docker Engine
and Compose on Ubuntu 22.04, 24.04 or 26.04, or Debian 12 or 13 with systemd.
This also works inside Ubuntu on WSL 2 with systemd enabled. If `curl` is
missing, install it before downloading the launcher.

```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl
```

```bash
curl -fsSL https://kennedyk1.github.io/greifswald/start-control-center.sh -o start-control-center.sh \
  && bash start-control-center.sh
```

On first use, the launcher creates a minimal `greifswald-center/config/station.yaml`,
creates the Compose file, and starts the published Control Center image.
Open `http://127.0.0.1:8501` on the recorder. The default ROS domain is
`42`, the recorder ID is `recorder`, and bags go under `greifswald-center/data/bags/`.
[Launcher source](https://github.com/kennedyk1/greifswald/blob/main/docs/start-control-center.sh) · [Connect from the dashboard](#4-open-the-dashboard-and-check-sensor-computers) · [Stop and start the Control Center](#stop-and-start-the-control-center)

For an existing station, put its shared `station.yaml` in the deployment's
`config/` directory before running the launcher. Set `ROS_DOMAIN_ID` and
`STATION_HOST_ID` to match `ros.domain_id` and `recording.host`. You can
also set `GREIFSWALD_DIR` to choose the deployment directory and
`CONTROL_CENTER_PORT` to choose the dashboard port on first use.

To update a deployment created by the launcher, run these commands from its
directory between recordings.

```bash
sudo docker compose -f compose.control-center.yaml pull control-center
sudo docker compose -f compose.control-center.yaml up -d --force-recreate control-center
```

## 1. Install Docker for a manual deployment

Use an x86-64 Linux host with enough space for camera recordings. For manual
installation, use Docker's APT repository to install Docker Engine and the
Compose plugin. [Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/#install-using-the-apt-repository) · [Debian instructions](https://docs.docker.com/engine/install/debian/#install-using-the-apt-repository)

Verify the engine and Compose plugin:

```bash
sudo docker version
sudo docker compose version
sudo docker run --rm hello-world
```

The deployment examples use `sudo docker`. If your account already has
Docker access, run them with `docker`.

## 2. Prepare the configuration and recording storage

Create a deployment folder on the recorder computer:

```bash
mkdir -p greifswald-center/config greifswald-center/data
cd greifswald-center
nano config/station.yaml
```

Use the existing shared `station.yaml` if you already have a Greifswald
station. For a first recorder test, this minimal configuration is sufficient
to select and capture topics from ROS publishers already running on the LAN.

```yaml
version: 1
ros:
  domain_id: 42
hosts:
  recorder:
    label: Recorder computer
recording:
  host: recorder
  output_dir: /data/bags
  startup_timeout_seconds: 30
```

Set `recording.host` to the actual recorder's ID. Use the same ID in
`STATION_HOST_ID` at deployment time. Keep `output_dir` under `/data`.
The default mount maps `/data/bags` to the deployment folder's `data/bags`
on the host. To use a dedicated disk, mount its recording directory at
`/data` instead.

## 3. Pull and deploy the image

Run this from the deployment folder created above:

```bash
sudo docker pull kennedyk1/uni-greifswald-control-center:jazzy-v0.1.0
sudo docker run -d \
  --name greifswald-control-center \
  --network host \
  --ipc host \
  --init \
  --stop-timeout 30 \
  --restart unless-stopped \
  -e ROS_DOMAIN_ID=42 \
  -e ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET \
  -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
  -e STATION_HOST_ID=recorder \
  -e STATION_CONFIG=/config/station.yaml \
  -e CONTROL_CENTER_PORT=8501 \
  -e CONTROL_CENTER_DATA_DIR="$PWD/data" \
  --mount "type=bind,source=$PWD/config,target=/config,readonly" \
  --mount "type=bind,source=$PWD/data,target=/data" \
  kennedyk1/uni-greifswald-control-center:jazzy-v0.1.0
```

| Parameter | What to set |
|---|---|
| `ROS_DOMAIN_ID` | Same as `ros.domain_id` and the domain used by the sensor publishers. |
| `ROS_AUTOMATIC_DISCOVERY_RANGE` | Use `SUBNET` for automatic discovery on the local network. |
| `RMW_IMPLEMENTATION` | Use `rmw_fastrtps_cpp` with the supplied Greifswald station images. |
| `STATION_HOST_ID` | A key under `hosts` that matches `recording.host`. |
| `STATION_CONFIG` | The path to the configuration inside the container. |
| `CONTROL_CENTER_PORT` | The local web port on the recorder computer. Default `8501`. |
| `CONTROL_CENTER_DATA_DIR` | Optional absolute host path mounted at `/data`. The dashboard uses it to display the host-side recording destination. |
| `/config` mount | Host configuration directory, mounted read-only. |
| `/data` mount | Writable directory for MCAP files and Control Center state. |

`--network host` puts ROS 2 on the recorder's network so DDS can discover
the other publishers. Use a LAN where the recorder and sensors can exchange
DDS traffic. The app binds to the host's loopback interface and uses
`CONTROL_CENTER_PORT` directly. See the [Docker host networking guide](https://docs.docker.com/engine/network/drivers/host/).

### Deploy with Docker Compose

For a Compose deployment from the same directory, save the following as
`compose.yaml` and use it in place of the `docker run` deployment:

```yaml
services:
  control-center:
    image: kennedyk1/uni-greifswald-control-center:jazzy-v0.1.0
    network_mode: host
    ipc: host
    init: true
    restart: unless-stopped
    stop_grace_period: 30s
    environment:
      ROS_DOMAIN_ID: "42"
      ROS_AUTOMATIC_DISCOVERY_RANGE: SUBNET
      RMW_IMPLEMENTATION: rmw_fastrtps_cpp
      STATION_HOST_ID: recorder
      STATION_CONFIG: /config/station.yaml
      CONTROL_CENTER_PORT: "8501"
      # Set to the absolute host path of the data mount to display it in the dashboard.
      CONTROL_CENTER_DATA_DIR: ${CONTROL_CENTER_DATA_DIR:-}
    volumes:
      - ./config:/config:ro
      - ./data:/data
```

```bash
sudo docker compose up -d
sudo docker compose logs -f control-center
```

For a source build in the Greifswald repository checkout, the equivalent
command is `docker compose up -d --build control-center` from its `DOCKER/`
directory, with the station's `.env` and `config/station.yaml` configured.

## 4. Open the dashboard and check sensor computers

### Install OpenSSH on the sensor computers

On each Ubuntu or Debian sensor computer, open a local terminal and run
these commands with an account that has `sudo` access. OpenSSH Server must
be running before the Control Center can connect and install Docker.
[Ubuntu OpenSSH guide](https://ubuntu.com/server/docs/how-to/security/openssh-server/) · [Debian OpenSSH Server package](https://packages.debian.org/stable/openssh-server)

```bash
sudo apt update
sudo apt install openssh-server
sudo ss -ltn 'sport = :22'
hostname -I
```

Look for a `LISTEN` entry on TCP port `22`. If there is no listener on a
fresh default installation, run `sudo systemctl enable --now ssh.service`
and check again. Note the sensor computer's IP address on the station LAN.
If you use the SSH tunnel below to open the dashboard from another
workstation, install OpenSSH Server on the recorder as well.

If UFW is active on a sensor computer, allow SSH from the recorder's LAN IP.
Replace `192.168.10.20` with that IP. [Ubuntu firewall guide](https://ubuntu.com/server/docs/how-to/security/firewalls/#allow-access-from-specific-hosts)

```bash
sudo ufw allow proto tcp from 192.168.10.20 to any port 22
```

From a terminal on the **recorder computer**, test password login. Replace
`operator` and `192.168.10.24` with the Linux username and LAN IP of the
sensor computer. If the recorder has no `ssh` command, run
`sudo apt install openssh-client` there first.

```bash
ssh -p 22 -o PreferredAuthentications=password operator@192.168.10.24
```

Enter the sensor account's password. If Docker installation is needed, run
`sudo -v` in the SSH session to check that the account has sudo access.
Type `exit` to return to the recorder.

If password login is disabled on the sensor computer, add the following
block at the end of `/etc/ssh/sshd_config` on that computer using
`sudoedit /etc/ssh/sshd_config`. It enables password login for the specified
account when it connects from the recorder's IP. Use your actual values.
[OpenSSH Match configuration](https://man.openbsd.org/sshd_config#Match)

```sshconfig
Match User operator Address 192.168.10.20
    PasswordAuthentication yes
```

Validate the configuration before restarting SSH, then repeat the login
test from the recorder.

```bash
sudo sshd -t && sudo systemctl restart ssh.service
```

### Connect from the dashboard

On the recorder computer, open `http://127.0.0.1:8501`.
From a different workstation, forward the port with SSH and open the
same address in your local browser:

```bash
ssh -N -L 8501:127.0.0.1:8501 operator@recorder-host
```

In **Computers**, enter the remote address, SSH port, account and password.
Leave **Install Docker if missing** enabled and select **Connect and check**.
After a successful check, the computer appears under **Saved computer →
This session**. It remains available after refreshing the page. Select it
to reuse the address and username, and leave the password field blank.
The Control Center keeps the password in memory for the browser session.
Use `hosts.yaml` for entries you want to keep across Control Center restarts.

If Docker is missing, the Control Center installs the official Docker
packages on the selected computer, then verifies Docker Engine and Compose.
The installer supports x86-64 systemd nodes running
Ubuntu 22.04, 24.04 or 26.04, or Debian 12 or 13. It needs a root SSH
account or an account with `sudo` access. The Control Center uses the
SSH account password if `sudo` prompts for one.

Leave **List connected sensors** enabled to get the counts and details for
RealSense, Awinda, and MANUS. The first scan may download the probe images.
A running Awinda or MANUS publisher defers the hardware probe for that
family. The SDK reports MANUS gloves and the license dongle separately.
Glove capture requires the original license and hardware from MANUS.

The first successful connection remembers the SSH host key, and later
connections reject a changed key. Check that the first connection is to
the intended computer.

### Configure and publish RealSense cameras

1. In **Computers**, check the computer with the USB cameras and select
   **Configure RealSense** in its report.
2. Newly detected cameras have **Use this camera** checked. By default,
   they publish **Color**, **Depth**, and **Point cloud** with
   **Frame sync**, **Align depth to color**, and **IR emitter** enabled.
   The infrared, gyro, accelerometer, and RGBD streams default to off.
   Existing cameras keep their saved selections. Choose
   streams such as color and depth, and features such as alignment or point
   cloud, separately for each camera. Set **Camera name** to a unique name
   within the ROS domain, such as `front` or `side`. Spaces and hyphens
   are invalid. An empty field uses the serial-based default.
   For each enabled video stream, select its resolution and frame rate
   under **Color profile**, **Depth profile**, or **Infrared profile**.
   The choices come from `rs-enumerate-devices` on that computer and
   reflect the current USB connection. Color uses RGB8, depth uses Z16,
   and infrared uses Y8. When both infrared streams are enabled, only
   modes common to both are offered. Check the computer again after
   moving a camera to a different USB port.
3. Select **Apply camera settings**. The Control Center reuses the SSH
   login from the computer check. It saves the selected profiles in the
   camera station configuration and preserves existing profiles you leave
   alone.
   The Control Center deploys one camera-agent container on that computer.
   Its ROS domain matches the recorder. The publisher uses the recorder IP
   from the SSH connection for direct DDS discovery. Applying another
   configuration restarts the publisher. Clearing every camera selection
   stops it. [ROS 2 discovery settings](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Tutorials/Advanced/Improved-Dynamic-Discovery.rst)
4. Open **View recording topics** and select the streams you want to
   record. For example, the color stream for a camera named `front`
   appears as `/cameras/front/color/image_raw`.

The inventory can detect a camera before its ROS publisher runs. The
dashboard checks for camera topics after deployment. If the topics have
not appeared, check the publisher's logs on the sensor computer.

```bash
docker compose -f ~/.local/share/greifswald/realsense/compose.yaml logs --tail=80 camera-agent
```

Use `sudo docker` if the account requires it. Check the node's USB
connections if the publisher is running without the expected topics.
The advertised modes apply to individual streams. If several streams or
cameras share a USB controller, their combined bandwidth can require
lower resolutions or frame rates.
For a routed LAN or VPN, also check that DDS UDP traffic can travel in
both directions between the sensor node and the recorder. If the VPN
translates addresses and DDS traffic cannot return to the recorder,
run the recorder on the sensor LAN and open its dashboard over the
SSH tunnel described above.

### Open an SSH terminal

Select **Open SSH terminal** in the report for a checked computer, or
open the **SSH Terminal** tab and enter its address, port, and Linux
username. You can also select a computer from **This session** or
`hosts.yaml`. Leave the password field blank to reuse the saved password.

Select **Connect** and type commands in the terminal. The shell runs on
the selected computer with the permissions of your SSH account. Type
`exit` or select **Disconnect** when finished. Closing the browser tab
also closes the SSH session.

### Optional saved SSH hosts

Create `config/hosts.yaml` in your deployment folder and replace the
example address, username, and SSH password:

```yaml
hosts:
  pc_a:
    address: "192.168.10.24"
    port: 22
    username: "operator"
    password: "REPLACE_WITH_SSH_PASSWORD"
```

Run `chmod 600 config/hosts.yaml` because the file stores passwords in
plain text.

In the dashboard, select `pc_a` under **Saved computer** and leave
**SSH password** blank to use the password from the file. To enter the
password in the browser at the start of each session, omit `password`
from the saved entry.

## 5. Record and inspect an MCAP

1. Start the RealSense, Awinda or MANUS publishers on the assigned sensor
   computers using the shared ROS domain.
2. In **Topics & recording**, refresh the graph and expand groups such
   as `/cameras/front/`. Select the topics inside each group. Optionally
   choose a destination subfolder. The form shows the resulting directory
   based on `recording.output_dir` in `station.yaml`.
3. Select **Start recording**. The preflight checks that the selected topics
   deliver messages. Enable partial recording only when you want to proceed
   with the available subset. The session shows the active destination
   and reports topics that could not deliver messages. Stopping during
   preflight cancels the recording before a bag is created.
4. Select **Stop recording** and wait for the output log to show the final
   message counts. The bag directory contains the MCAP, rosbag metadata and
   `station_capture.json`.

Closing the browser leaves the recording running.

## Stop and start the Control Center

If a recording is active, select **Stop recording** under **Topics & recording**
and wait for **Recording saved**. Then run the commands for your deployment
on the recorder computer.

### Started with the launcher

Run this from the directory where you originally ran the launcher. If you
set `GREIFSWALD_DIR`, use that directory in place of `greifswald-center`.

```bash
cd greifswald-center
sudo docker compose -f compose.control-center.yaml stop control-center
```

To start the stopped container again, run this from the deployment directory.

```bash
sudo docker compose -f compose.control-center.yaml start control-center
```

### Started with `docker run`

Stop the container from a terminal on the recorder.

```bash
sudo docker stop greifswald-control-center
```

Start it again when needed.

```bash
sudo docker start greifswald-control-center
```

### Started with a Compose file

Stop the container from the directory with your `compose.yaml`.
For a source deployment, that directory is `DOCKER/`.

```bash
sudo docker compose stop control-center
```

Start it again from the same directory.

```bash
sudo docker compose start control-center
```

After starting the container, open the dashboard at its configured address.
The default is `http://127.0.0.1:8501`. The default recording directory is
`greifswald-center/data/bags/`.
[Docker Compose stop reference](https://docs.docker.com/reference/cli/docker/compose/stop/)

## Troubleshooting

| Symptom | Check |
|---|---|
| Dashboard is unavailable | Run `sudo docker logs greifswald-control-center` or `sudo docker compose logs control-center`. Confirm the configured port and local SSH forward. |
| SSH connection is refused or times out | Check that the sensor computer is listening on TCP port 22 and that its LAN address and firewall allow connections from the recorder. |
| SSH password is rejected | Test the Linux account with the SSH command in the setup above. Check the username, password and whether the sensor allows password login from the recorder. |
| No remote ROS topics | Verify that publishers are running, the domain IDs match, and DDS can reach the recorder across the LAN. |
| Recording is assigned to another computer | Match `STATION_HOST_ID` with `recording.host` and with a key under `hosts`. |
| Disk or permission problem | Check capacity and write access on the directory mounted at `/data`. Use a path inside `/data` for `recording.output_dir`. |
| Docker install or inventory fails on a node | Check SSH, sudo access, the node's platform, and access to `get.docker.com`, `download.docker.com`, and the Docker Hub registry. Review any conflicting runtime packages reported by the check. |
