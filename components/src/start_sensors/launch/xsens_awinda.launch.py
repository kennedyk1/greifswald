from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare
from launch_ros.actions import Node


def generate_launch_description():
    # Launch do Xsens MTw Manager (Read config/params.yaml from xsens_mtw_driver package)
    xsens_manager_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [
                    FindPackageShare('xsens_mtw_driver'),
                    'launch',
                    'xsens_mtw_manager.launch.py',
                ]
            )
        )
    )
    
    auto_ready = Node(
    package='start_sensors',
    executable='xsens_auto_ready.py',
    name='xsens_auto_ready',
    output='screen',
    )
    
    return LaunchDescription([xsens_manager_launch,auto_ready])
