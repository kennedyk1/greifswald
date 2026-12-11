#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AWINDA_DIR="${SCRIPT_DIR}"
WORKSTATION_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
INSTALL_ROOT_BASE="${INSTALL_ROOT:-${HOME}}"
INSTALL_ROOT_BASE="${INSTALL_ROOT_BASE%/}"
if [ -z "${INSTALL_ROOT_BASE}" ]; then
    INSTALL_ROOT_BASE="/"
fi
DEFAULT_INSTALL_ROOT="${ROS_SENSORS_ROOT:-${WORKSTATION_ROOT}/ROS_SENSORS}"
AWINDA_INSTALL_ROOT="${AWINDA_INSTALL_ROOT:-${DEFAULT_INSTALL_ROOT}/mtw_awinda}"
PY310_DIR="${AWINDA_PY310_DIR:-${AWINDA_INSTALL_ROOT}/.awinda_py310}"
VENV_DIR="${AWINDA_VENV_DIR:-${AWINDA_INSTALL_ROOT}/.venv_awinda}"
PUBLISHER="${AWINDA_DIR}/awinda_udp_publisher.py"

if [ ! -x "${VENV_DIR}/bin/python" ]; then
    echo "Awinda environment not found at ${VENV_DIR}."
    echo "Run ${AWINDA_DIR}/install_awinda.sh first."
    exit 1
fi

if [ ! -f "${PUBLISHER}" ]; then
    echo "Awinda UDP publisher not found at ${PUBLISHER}."
    exit 1
fi

run_publisher() {
    cd "${AWINDA_DIR}"
    unset PYTHONPATH
    export LD_LIBRARY_PATH="${PY310_DIR}/lib:${LD_LIBRARY_PATH:-}"
    exec "${VENV_DIR}/bin/python" "${PUBLISHER}"
}

if id -nG | grep -qw dialout; then
    run_publisher
fi

if getent group dialout | grep -qw "${USER}"; then
    echo "Current shell is not running with 'dialout'; switching with sg dialout..."
    export AWINDA_DIR AWINDA_INSTALL_ROOT PY310_DIR VENV_DIR PUBLISHER
    exec sg dialout -c '
        cd "$AWINDA_DIR"
        unset PYTHONPATH
        export LD_LIBRARY_PATH="$PY310_DIR/lib:${LD_LIBRARY_PATH:-}"
        exec "$VENV_DIR/bin/python" "$PUBLISHER"
    '
fi

echo "User '${USER}' is not configured in group 'dialout'."
echo "Run ${AWINDA_DIR}/install_awinda.sh and then log out/log back in."
exit 1
