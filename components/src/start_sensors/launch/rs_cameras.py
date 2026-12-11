from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    # Path to default launch realsense2_camera
    rs_launch = PathJoinSubstitution(
        [FindPackageShare('realsense2_camera'), 'launch', 'rs_launch.py']
    )

    # === CAM 1 === MAIN CAMERA WITH IR SENSE TO GET DEPTH INFORMATION
    cam1 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(rs_launch),
        launch_arguments={
            'camera_name': 'cam1',
            'camera_namespace': 'cam1',
            'serial_no': '"238722074102"', # PUT SERIAL HERE
            'enable_color': 'true',
            'enable_depth': 'true',
            'enable_infra1': 'false', # STILL WORKING BUT WONT PUBLISHED
            'enable_infra2': 'false', # STILL WORKING BUT WONT PUBLISHED
            'pointcloud.enable': 'true', # DEFAULT TRUE
            'emitter_enabled': '1',  # DEFAULT 1
            'depth_module.profile': '640x480x30',
            'rgb_camera.profile': '640x480x30',
        }.items()
    )


    # === CAM 2 === CAMERA WITHOUT IR SENSE TO AVOID INTERFERENCE
    cam2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(rs_launch),
        launch_arguments={
            'camera_name': 'cam2',
            'camera_namespace': 'cam2',
            'serial_no': '"238722073941"',  # PUT SERIAL HERE
            'enable_color': 'true',
            'enable_depth': 'false', # DEPTH DISABLED
            'enable_infra1': 'false', # STILL WORKING BUT WONT PUBLISHED
            'enable_infra2': 'false', # STILL WORKING BUT WONT PUBLISHED
            'pointcloud.enable': 'false',  # DEFAULT TRUE
            'emitter_enabled': '0',  # DEFAULT 1
            'depth_module.profile': '640x480x30',
            'rgb_camera.profile': '640x480x30',
        }.items()
    )

    # === CAM 3 === CAMERA WITHOUT IR SENSE TO AVOID INTERFERENCE
    cam3 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(rs_launch),
        launch_arguments={
            'camera_name': 'cam3',
            'camera_namespace': 'cam3',
            'serial_no': '"239122072203"',  # PUT SERIAL HERE
            'enable_color': 'true',
            'enable_depth': 'false', # DEPTH DISABLED
            'enable_infra1': 'false', # STILL WORKING BUT WONT PUBLISHED
            'enable_infra2': 'false', # STILL WORKING BUT WONT PUBLISHED
            'pointcloud.enable': 'false',  # DEFAULT TRUE
            'emitter_enabled': '0',  # DEFAULT 1
            'depth_module.profile': '640x480x30',
            'rgb_camera.profile': '640x480x30',
        }.items()
    )

    return LaunchDescription([cam1, cam2, cam3])
