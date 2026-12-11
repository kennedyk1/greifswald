#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WORKSTATION_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_USER_HOME="${HOME}"
INSTALL_ROOT_BASE="${INSTALL_ROOT:-${DEFAULT_USER_HOME}}"
INSTALL_ROOT_BASE="${INSTALL_ROOT_BASE%/}"
if [[ -z "${INSTALL_ROOT_BASE}" ]]; then
  INSTALL_ROOT_BASE="/"
fi
DEFAULT_INSTALL_ROOT="${ROS_SENSORS_ROOT:-${WORKSTATION_ROOT}/ROS_SENSORS}"

MODE="integrated"
ROS_DISTRO_NAME="${ROS_DISTRO:-}"
WORKSPACE="${MANUS_ROS2_WS:-${DEFAULT_INSTALL_ROOT}/xsens_metagloves/ros2_ws}"
SDK_EXTRACT_DIR="${MANUS_SDK_EXTRACT_DIR:-${DEFAULT_INSTALL_ROOT}/xsens_metagloves/.manus_sdk}"
LOCAL_DEPS_DIR="${MANUS_LOCAL_DEPS_DIR:-${DEFAULT_INSTALL_ROOT}/xsens_metagloves/.local_deps}"
SDK_ZIP=""
INSTALL_VIZ=0
APPEND_BASHRC=0
RUN_GRPC_TESTS=0
SKIP_SYSTEM_DEPS=0
SKIP_UDEV=0
SKIP_ROSDEP=0
ALLOW_UNSUPPORTED_UBUNTU=0

SUDO=(sudo)
if [[ "${EUID}" -eq 0 ]]; then
  SUDO=()
fi

log() {
  printf '\n\033[1;32m[metagloves]\033[0m %s\n' "$*"
}

warn() {
  printf '\033[1;33m[warning]\033[0m %s\n' "$*" >&2
}

die() {
  printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2
  exit 1
}

usage() {
  cat <<EOF
Install MANUS Xsens Metagloves ROS2 support from a local MANUS SDK archive.

This script follows the MANUS Linux SDK and ROS2 setup flow:
  https://docs.manus-meta.com/3.1.0/Plugins/SDK/Linux/
  https://docs.manus-meta.com/3.1.0/Plugins/SDK/ROS2/getting%20started/

Options:
  --mode integrated|remote   SDK mode to use. Default: integrated
  --ros-distro NAME          ROS 2 distro installed under /opt/ros. Auto-detected by default
  --sdk-zip PATH             Path to the MANUS SDK zip archive
  --workspace PATH           Target colcon workspace. Default: WORKSTATION/ROS_SENSORS/xsens_metagloves/ros2_ws
  --sdk-extract-dir PATH     Where to unpack the MANUS SDK. Default: WORKSTATION/ROS_SENSORS/xsens_metagloves/.manus_sdk
  --install-viz              Create a Python venv and install open3d + loop_rate_limiters
  --append-bashrc            Append the generated setup helper to ~/.bashrc
  --run-grpc-tests           In remote mode, run protobuf "make check"
  --skip-system-deps         Do not install apt dependencies
  --skip-udev                Do not install MANUS udev rules
  --skip-rosdep              Do not run rosdep install
  --allow-unsupported-ubuntu Allow execution outside Ubuntu 20.04/22.04/24.04
  -h, --help                 Show this help message

Examples:
  ./install_metagloves.sh
  ./install_metagloves.sh --workspace \$HOME/manus_ros2_ws
  ./install_metagloves.sh --mode remote --run-grpc-tests
  ./install_metagloves.sh --skip-system-deps --skip-udev --skip-rosdep
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      MODE="${2:-}"
      shift 2
      ;;
    --ros-distro)
      ROS_DISTRO_NAME="${2:-}"
      shift 2
      ;;
    --sdk-zip)
      SDK_ZIP="${2:-}"
      shift 2
      ;;
    --workspace)
      WORKSPACE="${2:-}"
      shift 2
      ;;
    --sdk-extract-dir)
      SDK_EXTRACT_DIR="${2:-}"
      shift 2
      ;;
    --install-viz)
      INSTALL_VIZ=1
      shift
      ;;
    --append-bashrc)
      APPEND_BASHRC=1
      shift
      ;;
    --run-grpc-tests)
      RUN_GRPC_TESTS=1
      shift
      ;;
    --skip-system-deps)
      SKIP_SYSTEM_DEPS=1
      shift
      ;;
    --skip-udev)
      SKIP_UDEV=1
      shift
      ;;
    --skip-rosdep)
      SKIP_ROSDEP=1
      shift
      ;;
    --allow-unsupported-ubuntu)
      ALLOW_UNSUPPORTED_UBUNTU=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "Unknown option: $1"
      ;;
  esac
done

[[ "${MODE}" == "integrated" || "${MODE}" == "remote" ]] || die "--mode must be 'integrated' or 'remote'"

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

source_file_relaxed() {
  local file_path="$1"
  set +u
  # shellcheck disable=SC1090
  source "${file_path}"
  set -u
}

prepare_local_ncurses_bundle() {
  [[ -f /usr/include/ncursesw/ncurses.h || -f /usr/include/ncurses.h ]] && return 0

  require_command apt
  require_command dpkg-deb

  local ncurses_root="${LOCAL_DEPS_DIR}/ncurses"
  local deb_name="libncurses-dev_6.4+20240113-1ubuntu2_amd64.deb"

  if [[ ! -f "${ncurses_root}/usr/include/ncursesw/ncurses.h" ]]; then
    log "Staging a local libncurses-dev bundle under ${LOCAL_DEPS_DIR}"
    mkdir -p "${LOCAL_DEPS_DIR}"
    if [[ ! -f "${LOCAL_DEPS_DIR}/${deb_name}" ]]; then
      (
        cd "${LOCAL_DEPS_DIR}"
        apt download libncurses-dev
      )
    fi

    rm -rf "${ncurses_root}"
    mkdir -p "${ncurses_root}"
    dpkg-deb -x "${LOCAL_DEPS_DIR}"/libncurses-dev_*.deb "${ncurses_root}"
  fi

  [[ -f "${ncurses_root}/usr/include/ncursesw/ncurses.h" ]] || die "Failed to prepare a local ncurses development bundle."
  export MANUS_LOCAL_NCURSES_ROOT="${ncurses_root}"
}

validate_existing_system_dependencies() {
  [[ "${SKIP_SYSTEM_DEPS}" -eq 1 ]] || return 0

  local missing=()

  command -v g++ >/dev/null 2>&1 || missing+=("g++")
  command -v make >/dev/null 2>&1 || missing+=("make")
  command -v cmake >/dev/null 2>&1 || missing+=("cmake")
  [[ -f /usr/include/libusb-1.0/libusb.h ]] || missing+=("libusb-1.0-0-dev")
  [[ -f /usr/include/libudev.h ]] || missing+=("libudev-dev")
  [[ -f /usr/include/zlib.h ]] || missing+=("zlib1g-dev")
  if [[ ! -f /usr/include/ncursesw/ncurses.h && ! -f /usr/include/ncurses.h ]]; then
    prepare_local_ncurses_bundle
  fi

  if [[ "${MODE}" == "remote" ]]; then
    command -v autoconf >/dev/null 2>&1 || missing+=("autoconf")
    command -v automake >/dev/null 2>&1 || missing+=("automake")
    command -v libtool >/dev/null 2>&1 || missing+=("libtool")
    command -v gcc-11 >/dev/null 2>&1 || missing+=("gcc-11")
    command -v g++-11 >/dev/null 2>&1 || missing+=("g++-11")
    [[ -f /usr/include/zmq.h ]] || missing+=("libzmq3-dev")
  fi

  if [[ "${#missing[@]}" -gt 0 ]]; then
    die "System dependencies are missing while --skip-system-deps is active: ${missing[*]}. Install them first or rerun without --skip-system-deps."
  fi
}

pick_default_sdk_zip() {
  local first_match
  first_match="$(find "${SCRIPT_DIR}" -maxdepth 1 -type f -name 'MANUS*_SDK.zip' | sort | head -n 1)"
  if [[ -n "${first_match}" ]]; then
    printf '%s\n' "${first_match}"
    return
  fi

  first_match="$(find "${SCRIPT_DIR}" -maxdepth 1 -type f -name '*Manus*SDK*.zip' | sort | head -n 1)"
  if [[ -n "${first_match}" ]]; then
    printf '%s\n' "${first_match}"
    return
  fi

  return 1
}

detect_ros_distro() {
  if [[ -n "${ROS_DISTRO_NAME}" && -f "/opt/ros/${ROS_DISTRO_NAME}/setup.bash" ]]; then
    return
  fi

  local candidate
  for candidate in jazzy humble iron rolling; do
    if [[ -f "/opt/ros/${candidate}/setup.bash" ]]; then
      ROS_DISTRO_NAME="${candidate}"
      return
    fi
  done

  candidate="$(find /opt/ros -mindepth 1 -maxdepth 1 -type d -printf '%f\n' 2>/dev/null | sort | head -n 1 || true)"
  if [[ -n "${candidate}" && -f "/opt/ros/${candidate}/setup.bash" ]]; then
    ROS_DISTRO_NAME="${candidate}"
    return
  fi

  die "No ROS 2 installation found under /opt/ros. Install ROS 2 first, then rerun this script."
}

check_ubuntu() {
  [[ -r /etc/os-release ]] || die "Unable to read /etc/os-release"
  # shellcheck disable=SC1091
  . /etc/os-release

  local supported=0
  if [[ "${ID:-}" == "ubuntu" ]]; then
    case "${VERSION_ID:-}" in
      20.04|22.04|24.04)
        supported=1
        ;;
    esac
  fi

  if [[ "${supported}" -eq 0 ]]; then
    if [[ "${ALLOW_UNSUPPORTED_UBUNTU}" -eq 0 ]]; then
      die "Supported Ubuntu versions are 20.04, 22.04 and 24.04. Detected: ${PRETTY_NAME:-unknown}. Use --allow-unsupported-ubuntu to continue anyway."
    fi
    warn "Continuing on an unverified platform: ${PRETTY_NAME:-unknown}"
  fi
}

prepare_sudo() {
  if [[ "${#SUDO[@]}" -eq 0 ]]; then
    return
  fi

  if [[ "${SKIP_SYSTEM_DEPS}" -eq 1 && "${SKIP_UDEV}" -eq 1 ]]; then
    return
  fi

  "${SUDO[@]}" -v
}

apt_install() {
  DEBIAN_FRONTEND=noninteractive "${SUDO[@]}" apt-get install -y "$@"
}

install_system_dependencies() {
  [[ "${SKIP_SYSTEM_DEPS}" -eq 0 ]] || return 0

  log "Installing MANUS SDK system dependencies"
  "${SUDO[@]}" apt-get update

  local pkgs=(
    build-essential
    cmake
    gdb
    git
    libncurses-dev
    libudev-dev
    libusb-1.0-0-dev
    pkg-config
    python3-venv
    unzip
    zlib1g-dev
  )

  if [[ "${MODE}" == "remote" ]]; then
    pkgs+=(
      autoconf
      automake
      gcc-11
      g++-11
      libtool
      libzmq3-dev
    )
  fi

  apt_install "${pkgs[@]}"
}

install_udev_rules() {
  [[ "${SKIP_UDEV}" -eq 0 ]] || return 0

  log "Installing MANUS udev rules"
  "${SUDO[@]}" tee /etc/udev/rules.d/70-manus-hid.rules >/dev/null <<'EOF'
# HIDAPI/libusb
SUBSYSTEMS=="usb", ATTRS{idVendor}=="3325", MODE:="0666"
SUBSYSTEMS=="usb", ATTRS{idVendor}=="1915", ATTRS{idProduct}=="83fd", MODE:="0666"

# HIDAPI/hidraw
KERNEL=="hidraw*", ATTRS{idVendor}=="3325", MODE:="0666"
EOF

  "${SUDO[@]}" udevadm control --reload-rules
  "${SUDO[@]}" udevadm trigger || true
}

build_grpc_for_remote() {
  [[ "${MODE}" == "remote" ]] || return 0

  log "Building protobuf and gRPC 1.28.1 for MANUS remote mode"
  export CC=/usr/bin/gcc-11
  export CXX=/usr/bin/g++-11

  local grpc_dir="${DEFAULT_USER_HOME}/.cache/manus/grpc-v1.28.1"
  mkdir -p "$(dirname "${grpc_dir}")"

  if [[ ! -d "${grpc_dir}/.git" ]]; then
    git clone -b v1.28.1 https://github.com/grpc/grpc "${grpc_dir}"
  fi

  (
    cd "${grpc_dir}"
    git checkout v1.28.1
    git submodule update --init --recursive
  )

  (
    cd "${grpc_dir}/third_party/protobuf"
    ./autogen.sh
    ./configure --enable-shared
    make -j"$(nproc)"
    if [[ "${RUN_GRPC_TESTS}" -eq 1 ]]; then
      make -j"$(nproc)" check
    fi
    "${SUDO[@]}" make install
    make clean
    "${SUDO[@]}" ldconfig
  )

  (
    cd "${grpc_dir}"
    make -j"$(nproc)"
    "${SUDO[@]}" make install
    make clean
    "${SUDO[@]}" ldconfig
  )
}

find_sdk_top_dir() {
  unzip -Z1 "${SDK_ZIP}" | awk -F/ 'NF && $1 ~ /^ManusSDK_v/ {print $1; exit}'
}

extract_ros2_sdk() {
  log "Extracting MANUS ROS2 content from ${SDK_ZIP}"
  local sdk_top
  sdk_top="$(find_sdk_top_dir)"
  [[ -n "${sdk_top}" ]] || die "Could not find a ManusSDK_v* root directory inside ${SDK_ZIP}"

  mkdir -p "${SDK_EXTRACT_DIR}"
  rm -rf "${SDK_EXTRACT_DIR:?}/${sdk_top}/ROS2"
  unzip -q -o "${SDK_ZIP}" "${sdk_top}/ROS2/*" "${sdk_top}/license/*" -d "${SDK_EXTRACT_DIR}"

  SDK_ROOT="${SDK_EXTRACT_DIR}/${sdk_top}"
  SDK_ROS2_DIR="${SDK_ROOT}/ROS2"
  [[ -d "${SDK_ROS2_DIR}/ManusSDK" ]] || die "Missing ${SDK_ROS2_DIR}/ManusSDK after extraction"
  [[ -d "${SDK_ROS2_DIR}/manus_ros2" ]] || die "Missing ${SDK_ROS2_DIR}/manus_ros2 after extraction"
  [[ -d "${SDK_ROS2_DIR}/manus_ros2_msgs" ]] || die "Missing ${SDK_ROS2_DIR}/manus_ros2_msgs after extraction"
}

copy_ros2_packages() {
  log "Copying MANUS ROS2 packages into ${WORKSPACE}/src"
  mkdir -p "${WORKSPACE}/src"

  local item
  for item in ManusSDK manus_ros2 manus_ros2_msgs; do
    rm -rf "${WORKSPACE}/src/${item}"
    cp -a "${SDK_ROS2_DIR}/${item}" "${WORKSPACE}/src/"
  done

  if [[ -f "${SDK_ROS2_DIR}/manus-ros2.code-workspace" ]]; then
    cp -a "${SDK_ROS2_DIR}/manus-ros2.code-workspace" "${WORKSPACE}/"
  fi

  chmod -R u+rwX,go+rX "${WORKSPACE}/src/ManusSDK" "${WORKSPACE}/src/manus_ros2" "${WORKSPACE}/src/manus_ros2_msgs"
}

patch_manus_ros2_cmake() {
  log "Patching manus_ros2 CMakeLists.txt for ${MODE} mode"
  local cmake_file="${WORKSPACE}/src/manus_ros2/CMakeLists.txt"
  [[ -f "${cmake_file}" ]] || die "Could not find ${cmake_file}"

  python3 - "${cmake_file}" "${MODE}" <<'PY'
from pathlib import Path
import sys

cmake_path = Path(sys.argv[1])
mode = sys.argv[2]
text = cmake_path.read_text()

anchor = "target_link_directories(manus_data_publisher PRIVATE ./../ManusSDK/lib/)\n"
find_library_block = (
    "target_link_directories(manus_data_publisher PRIVATE ./../ManusSDK/lib/)\n\n"
    "if(DEFINED ENV{MANUS_LOCAL_NCURSES_ROOT})\n"
    "  target_include_directories(manus_data_publisher PRIVATE $ENV{MANUS_LOCAL_NCURSES_ROOT}/usr/include)\n"
    "  link_directories($ENV{MANUS_LOCAL_NCURSES_ROOT}/usr/lib/x86_64-linux-gnu)\n"
    "endif()\n\n"
    "find_library(MANUS_NCURSES_LIB NAMES ncurses ncursesw ncurses.so.6 ncursesw.so.6 libncurses.so.6 libncursesw.so.6\n"
    "  HINTS $ENV{MANUS_LOCAL_NCURSES_ROOT}/usr/lib/x86_64-linux-gnu /lib/x86_64-linux-gnu /usr/lib/x86_64-linux-gnu /lib /usr/lib\n"
    "  REQUIRED)\n"
)
if "find_library(MANUS_NCURSES_LIB" not in text:
    if anchor not in text:
        raise SystemExit(f"Expected anchor not found in {cmake_path}")
    text = text.replace(anchor, find_library_block, 1)

sdk_target = "ManusSDK_Integrated" if mode == "integrated" else "ManusSDK"
library_file = "libManusSDK_Integrated.so" if mode == "integrated" else "libManusSDK.so"

text = text.replace(
    "target_link_libraries(manus_data_publisher ManusSDK ncurses)",
    f"target_link_libraries(manus_data_publisher {sdk_target} ${{MANUS_NCURSES_LIB}})",
)
text = text.replace(
    "#target_link_libraries(manus_data_publisher ManusSDK_Integrated ncurses)",
    f"#target_link_libraries(manus_data_publisher ManusSDK_Integrated ncurses)"
    if mode != "integrated"
    else "# target switched by install_metagloves.sh",
)
text = text.replace(
    "set(LIBRARY_FILE ${LIBRARY_DIR}/libManusSDK.so)",
    f"set(LIBRARY_FILE ${{LIBRARY_DIR}}/{library_file})",
)

cmake_path.write_text(text)
PY
}

build_workspace() {
  log "Building the colcon workspace"
  source_file_relaxed "/opt/ros/${ROS_DISTRO_NAME}/setup.bash"

  if [[ "${SKIP_ROSDEP}" -eq 0 ]]; then
    (
      cd "${WORKSPACE}"
      rosdep install --from-paths src --ignore-src -r -y --rosdistro "${ROS_DISTRO_NAME}"
    )
  else
    warn "Skipping rosdep install as requested"
  fi

  (
    cd "${WORKSPACE}"
    colcon build --symlink-install --cmake-args -DCMAKE_BUILD_TYPE=Release
  )
}

write_helper_setup() {
  log "Writing environment helper"
  cat > "${WORKSPACE}/setup_manus_ros2.bash" <<EOF
#!/usr/bin/env bash
set +u
source "/opt/ros/${ROS_DISTRO_NAME}/setup.bash"
source "${WORKSPACE}/install/setup.bash"
set -u
EOF
  chmod +x "${WORKSPACE}/setup_manus_ros2.bash"

  if [[ "${APPEND_BASHRC}" -eq 1 ]]; then
    local line="source \"${WORKSPACE}/setup_manus_ros2.bash\""
    if ! grep -Fq "${line}" "${DEFAULT_USER_HOME}/.bashrc" 2>/dev/null; then
      printf '\n# MANUS Xsens Metagloves ROS2\n%s\n' "${line}" >> "${DEFAULT_USER_HOME}/.bashrc"
    fi
  fi
}

install_visualization_env() {
  [[ "${INSTALL_VIZ}" -eq 1 ]] || return 0

  log "Creating the Open3D visualization virtual environment"
  python3 -m venv "${WORKSPACE}/manus_viz_env"
  source_file_relaxed "${WORKSPACE}/manus_viz_env/bin/activate"
  pip install --upgrade pip
  pip install open3d loop_rate_limiters
  deactivate
}

print_summary() {
  cat <<EOF

Installation finished.

Workspace:
  ${WORKSPACE}

Load the environment:
  source "${WORKSPACE}/setup_manus_ros2.bash"

Run the MANUS data publisher:
  ros2 run manus_ros2 manus_data_publisher

Useful ROS 2 checks:
  ros2 topic list
  ros2 topic echo /manus_glove_0

Notes:
  - Current SDK mode: ${MODE}
  - Direct USB access requires the MANUS udev rules and usually a glove reconnect or a reboot.
  - Remote mode also requires MANUS Core running on a reachable Windows machine.
  - The MANUS SDK requires either a MANUS Bodypack or a MANUS license with the SDK feature enabled.
EOF

  if [[ "${INSTALL_VIZ}" -eq 1 ]]; then
    cat <<EOF

Open3D visualization:
  source "${WORKSPACE}/setup_manus_ros2.bash"
  source "${WORKSPACE}/manus_viz_env/bin/activate"
  python3 "${WORKSPACE}/src/manus_ros2/client_scripts/manus_data_viz.py"
EOF
  fi
}

main() {
  check_ubuntu
  require_command unzip
  require_command python3
  require_command colcon
  if [[ "${SKIP_ROSDEP}" -eq 0 ]]; then
    require_command rosdep
  fi
  if [[ "${MODE}" == "remote" || "${SKIP_SYSTEM_DEPS}" -eq 1 ]]; then
    require_command git
  fi

  detect_ros_distro
  validate_existing_system_dependencies

  if [[ -z "${SDK_ZIP}" ]]; then
    SDK_ZIP="$(pick_default_sdk_zip || true)"
  fi
  [[ -n "${SDK_ZIP}" ]] || die "No MANUS SDK zip archive found next to the script. Use --sdk-zip /path/to/MANUS_Core_x.y.z_SDK.zip"
  [[ -f "${SDK_ZIP}" ]] || die "SDK zip not found: ${SDK_ZIP}"

  prepare_sudo
  install_system_dependencies
  install_udev_rules
  build_grpc_for_remote
  extract_ros2_sdk
  copy_ros2_packages
  patch_manus_ros2_cmake
  build_workspace
  write_helper_setup
  install_visualization_env
  print_summary
}

main "$@"
