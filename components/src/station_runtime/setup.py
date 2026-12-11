from setuptools import find_packages, setup

package_name = "station_runtime"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools", "PyYAML"],
    zip_safe=True,
    maintainer="kennedyk1",
    maintainer_email="69402765+kennedyk1@users.noreply.github.com",
    description="Configuration-driven multi-host runtime for the Greifswald sensor station.",
    license="MIT",
    entry_points={
        "console_scripts": [
            "station-camera-agent = station_runtime.camera_agent:main",
            "station-realsense-probe = station_runtime.realsense_probe:main",
            "station-awinda-bridge = station_runtime.awinda_bridge:main",
            "station-recorder = station_runtime.recorder:main",
            "station-doctor = station_runtime.doctor:main",
        ],
    },
)
