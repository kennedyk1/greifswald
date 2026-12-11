# Historical native installation

These notes describe the former direct-host setup. Use the
[Docker guide](../DOCKER/README.md) for the current deployment.

## 1. Base ROS environment

Install ROS 2 Jazzy, `rosdep`, `colcon`, the RealSense dependencies and the
device udev rules appropriate for the host. The retained
[installROS2.txt](installROS2.txt) is a reference checklist, not an unattended
installer. Review every command before running it.

Build the local ROS packages:

```bash
cd /path/to/uni-greifswald-ros/components
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
source install/setup.bash
```

## 2. Quick checks

ROS 2:

```bash
ros2 --help
```

RealSense:

```bash
rs-enumerate-devices -s
```

Metagloves:

```bash
source "/path/to/manus/ros2_ws/setup_manus_ros2.bash"
ros2 topic list | rg manus
```

Awinda:

```bash
./mtw_awinda/run_awinda_reader.sh
```

## 3. Run the local components

ROS camera and legacy ROS MTw launch:

```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch start_sensors all_sensors.launch.py
```

Metagloves:

```bash
source "/path/to/manus/ros2_ws/setup_manus_ros2.bash"
ros2 run manus_ros2 manus_data_publisher
```

Standalone Awinda UDP publisher:

```bash
./mtw_awinda/run_awinda_reader.sh
```

## More details

- [Component source overview](README.md)
- [Awinda](mtw_awinda/README.md)
- [MANUS Metagloves](xsens_metagloves/README.md)
- [Historical installation notes](LEGACY_INSTALLATION.md)
