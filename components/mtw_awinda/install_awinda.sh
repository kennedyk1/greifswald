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
MINIFORGE_DIR="${AWINDA_MINIFORGE_DIR:-${AWINDA_INSTALL_ROOT}/.miniforge3}"
PY310_DIR="${AWINDA_PY310_DIR:-${AWINDA_INSTALL_ROOT}/.awinda_py310}"
VENV_DIR="${AWINDA_VENV_DIR:-${AWINDA_INSTALL_ROOT}/.venv_awinda}"
WHEEL_PATH="${AWINDA_DIR}/xsensdeviceapi_files/xsensdeviceapi-2022.2.0-cp310-none-linux_x86_64.whl"

export DEBIAN_FRONTEND="${DEBIAN_FRONTEND:-noninteractive}"
export NEEDRESTART_MODE="${NEEDRESTART_MODE:-a}"

SUDO=(sudo)
if [ "${EUID}" -eq 0 ]; then
    SUDO=()
fi

apt_get() {
    "${SUDO[@]}" env \
        DEBIAN_FRONTEND="${DEBIAN_FRONTEND}" \
        NEEDRESTART_MODE="${NEEDRESTART_MODE}" \
        apt-get \
        -o Dpkg::Options::=--force-confdef \
        -o Dpkg::Options::=--force-confold \
        "$@"
}

ensure_curl() {
    if command -v curl >/dev/null 2>&1; then
        return 0
    fi

    echo "curl not found. Installing curl..."
    apt_get update
    apt_get install -y ca-certificates curl
}

if [ ! -f "${WHEEL_PATH}" ]; then
    echo "Wheel not found: ${WHEEL_PATH}"
    exit 1
fi

echo "=========================================="
echo "           AWINDA INSTALL SETUP           "
echo "=========================================="
echo "Awinda install root: ${AWINDA_INSTALL_ROOT}"

if ! getent group dialout | grep -qw "${USER}"; then
    echo "Adding user '${USER}' to group 'dialout'..."
    "${SUDO[@]}" usermod -a -G dialout "${USER}"
else
    echo "User '${USER}' is already listed in group 'dialout'."
fi

if ! id -nG | grep -qw dialout; then
    echo "Current shell does not yet have the 'dialout' group."
    echo "Log out and log back in, or run the UDP publisher with: sg dialout -c '${AWINDA_DIR}/run_awinda_reader.sh'"
fi

ensure_curl

mkdir -p "${AWINDA_INSTALL_ROOT}"

if [ ! -x "${MINIFORGE_DIR}/bin/conda" ]; then
    echo "Installing local Miniforge at ${MINIFORGE_DIR}..."
    curl -fsSL -o /tmp/Miniforge3-Linux-x86_64.sh \
        https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
    bash /tmp/Miniforge3-Linux-x86_64.sh -b -p "${MINIFORGE_DIR}"
else
    echo "Miniforge already present at ${MINIFORGE_DIR}."
fi

if [ ! -x "${PY310_DIR}/bin/python" ]; then
    echo "Creating Python 3.10 environment at ${PY310_DIR}..."
    "${MINIFORGE_DIR}/bin/conda" create -y -p "${PY310_DIR}" python=3.10 pip pyyaml
else
    echo "Python 3.10 environment already present at ${PY310_DIR}."
fi

if [ -x "${VENV_DIR}/bin/python" ]; then
    if ! env -u PYTHONPATH "${VENV_DIR}/bin/python" -c \
        'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 10) else 1)' \
        >/dev/null 2>&1; then
        echo "Existing venv is not Python 3.10. Recreating ${VENV_DIR}..."
        rm -rf "${VENV_DIR}"
    fi
fi

if [ ! -x "${VENV_DIR}/bin/python" ]; then
    echo "Creating virtual environment at ${VENV_DIR}..."
    env -u PYTHONPATH "${PY310_DIR}/bin/python" -m venv "${VENV_DIR}"
else
    echo "Virtual environment already present at ${VENV_DIR}."
fi

export LD_LIBRARY_PATH="${PY310_DIR}/lib:${LD_LIBRARY_PATH:-}"

echo "Installing Python packages into ${VENV_DIR}..."
env -u PYTHONPATH "${VENV_DIR}/bin/python" -m pip install --upgrade pip setuptools wheel pyyaml "numpy<2"
env -u PYTHONPATH "${VENV_DIR}/bin/python" -m pip install --force-reinstall --no-deps "${WHEEL_PATH}"

echo "Validating awinda environment..."
env -u PYTHONPATH "${VENV_DIR}/bin/python" - <<'PY'
import sys
import numpy
import yaml
import xsensdeviceapi

print("python:", sys.version)
print("numpy:", numpy.__version__)
print("yaml:", yaml.__version__)
print("xsensdeviceapi:", xsensdeviceapi.__name__)
PY

echo "=========================================="
echo "             AWINDA READY                 "
echo "=========================================="
echo "Run the UDP publisher with:"
echo "  ${AWINDA_DIR}/run_awinda_reader.sh"
