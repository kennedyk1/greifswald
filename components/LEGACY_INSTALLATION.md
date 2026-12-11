# Historical installation notes

> This document is retained only as historical context. It references an
> `installROS.sh` payload installer that is not part of this repository. Use
> [INSTALLATION.md](INSTALLATION.md) for the historical direct-host notes or
> [the Docker guide](../DOCKER/README.md) for the current deployment.

This workflow installs the host stack and copies the files needed by the setup
into the installation destination.

## Scope Of This Path

This path installs locally:

- ROS 2 Jazzy
- Intel RealSense
- MANUS Xsens Metagloves
- Xsens MTw Awinda with a Python 3.10 environment

It also copies `WORKSTATION/` and `DOCKER/` into the install destination.

## Recommended Workflow

### 1. Run The All-In-One Installer

```bash
PROJECT_ROOT=/path/to/project
cd "$PROJECT_ROOT"
./installROS.sh
```

The main installer covers:

- copying `WORKSTATION/` and `DOCKER/` to `INSTALL_ROOT`
- ROS 2 Jazzy and development tools
- RealSense packages on the host
- `rosdep`
- `openssh-server`
- the `dialout` group
- local Metagloves installation via `WORKSTATION/xsens_metagloves/install_metagloves.sh`
- local Awinda installation via `WORKSTATION/mtw_awinda/install_awinda.sh`

The `DOCKER/` directory is copied into the installation destination, but Docker
Engine, Docker images, and containers are not installed by `./installROS.sh`.

Copied payload files are installed directly under `INSTALL_ROOT`. By default
`INSTALL_ROOT` is `$HOME`, so the copied folders go here:

```bash
$HOME/WORKSTATION
$HOME/DOCKER
```

Generated workspaces and virtual environments go under
`INSTALL_ROOT/WORKSTATION/ROS_SENSORS`.

For example, this copies the payload to `$HOME/WORKSTATION` and `$HOME/DOCKER`,
and writes generated data under `$HOME/WORKSTATION/ROS_SENSORS`:

```bash
./installROS.sh
```

This copies the payload to `/data/WORKSTATION` and `/data/DOCKER`, and writes
generated data under `/data/WORKSTATION/ROS_SENSORS`:

```bash
INSTALL_ROOT=/data ./installROS.sh
```

By default the installer does not run a full `apt upgrade`, which keeps remote
installations from restarting network/session packages mid-run. If you
explicitly want a full OS package upgrade as part of setup, run:

```bash
SKIP_SYSTEM_UPGRADE=0 ./installROS.sh
```

### 2. Quick Checks

ROS 2:

```bash
ros2 --help
```

`installROS.sh` adds the ROS 2 setup file to `~/.bashrc`, so open a new
terminal after installation instead of sourcing `/opt/ros/jazzy/setup.bash`
manually every time.

RealSense:

```bash
rs-enumerate-devices -s
```

Metagloves:

```bash
source "$HOME/WORKSTATION/ROS_SENSORS/xsens_metagloves/ros2_ws/setup_manus_ros2.bash"
ros2 topic list | rg manus
```

Awinda:

```bash
$HOME/WORKSTATION/mtw_awinda/run_awinda_reader.sh
```

### 3. Run The Local Components

Metagloves:

```bash
source "$HOME/WORKSTATION/ROS_SENSORS/xsens_metagloves/ros2_ws/setup_manus_ros2.bash"
ros2 run manus_ros2 manus_data_publisher
```

Awinda:

```bash
$HOME/WORKSTATION/mtw_awinda/run_awinda_reader.sh
```

## Where To Look For More Details

- [README.md](README.md)
- [mtw_awinda/README.md](mtw_awinda/README.md)
- [xsens_metagloves/README.md](xsens_metagloves/README.md)

## When This Path Makes More Sense

- when you want to validate hardware directly on the host
- when you want to debug SDKs and permissions without a container layer
