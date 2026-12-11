import os

import uvicorn

if os.environ.get("ROS_LOCALHOST_ONLY") == "0":
    os.environ.pop("ROS_LOCALHOST_ONLY")

uvicorn.run(
    "control_center.app:app",
    host="127.0.0.1",
    port=int(os.environ.get("CONTROL_CENTER_PORT", "8501")),
    access_log=False,
    ws="websockets",
    ws_max_size=16_384,
    ws_max_queue=8,
)
