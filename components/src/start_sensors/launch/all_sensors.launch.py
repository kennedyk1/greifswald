from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    # Launch das 3 câmeras (seu rs_cameras.py)
    rs_cameras_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [
                    FindPackageShare('start_sensors'),
                    'launch',
                    'rs_cameras.py',
                ]
            )
        )
    )

    # Launch do Awinda (xsens + auto_ready)
    xsens_awinda_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [
                    FindPackageShare('start_sensors'),
                    'launch',
                    'xsens_awinda.launch.py',
                ]
            )
        )
    )

    return LaunchDescription([
        rs_cameras_launch,
        xsens_awinda_launch,
    ])

