#!/usr/bin/env bash
set -euo pipefail

deployment_dir=${GREIFSWALD_DIR:-./greifswald-center}
domain_id=${ROS_DOMAIN_ID:-42}
host_id=${STATION_HOST_ID:-recorder}
web_port=${CONTROL_CENTER_PORT:-8501}
compose_file=compose.control-center.yaml
bootstrap_url=https://raw.githubusercontent.com/kennedyk1/greifswald/main/DOCKER/control-center/control_center/bootstrap.sh

find_docker() {
    local candidate binary
    while IFS= read -r candidate; do
        binary=$(readlink -f -- "$candidate") || continue
        case "$binary" in
            */Docker/Docker/resources/bin/*|/mnt/wsl/docker-desktop/*) continue ;;
        esac
        printf '%s\n' "$candidate"
        return
    done < <(type -aP docker || true)
    return 1
}

require_admin() {
    if (( EUID != 0 )) && ! command -v sudo >/dev/null; then
        printf 'Run this launcher as root or as a user with sudo access to set up Docker.\n' >&2
        exit 1
    fi
}

install_docker() (
    require_admin
    if [[ ${1:-engine} == compose ]]; then
        printf 'Installing the Docker Compose plugin on this Linux computer.\n'
    else
        printf 'Installing Docker Engine and Compose on this Linux computer.\n'
    fi

    launcher_path=$(readlink -f -- "${BASH_SOURCE[0]}")
    bootstrap=${launcher_path%/*}/../DOCKER/control-center/control_center/bootstrap.sh
    if [[ ! -r $bootstrap ]]; then
        if ! command -v curl >/dev/null || [[ ! -s /etc/ssl/certs/ca-certificates.crt ]]; then
            if ! command -v apt-get >/dev/null; then
                printf 'Install curl and ca-certificates, then run this launcher again.\n' >&2
                exit 1
            fi
            "${as_admin[@]}" apt-get update
            "${as_admin[@]}" apt-get install -y --no-remove ca-certificates curl
        fi
        workdir=$(mktemp -d)
        bootstrap=$workdir/bootstrap.sh
        trap 'rm -f -- "$bootstrap"; rmdir -- "$workdir"' EXIT
        curl --fail --silent --show-error --location --proto '=https' --max-time 60 \
            "$bootstrap_url" -o "$bootstrap"
    fi

    "${as_admin[@]}" env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
        bash "$bootstrap" "$@"
)

if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
    printf 'Run this script on the Linux x86-64 recorder computer.\n' >&2
    exit 1
fi

if [[ ! $domain_id =~ ^[0-9]{1,3}$ ]] || (( 10#$domain_id > 232 )); then
    printf 'Set ROS_DOMAIN_ID to an integer from 0 to 232.\n' >&2
    exit 1
fi
if [[ ! $host_id =~ ^[A-Za-z0-9_-]+$ ]]; then
    printf 'Use letters, numbers, underscores, or hyphens in STATION_HOST_ID.\n' >&2
    exit 1
fi
if [[ ! $web_port =~ ^[0-9]{1,5}$ ]] || (( 10#$web_port < 1 || 10#$web_port > 65535 )); then
    printf 'Set CONTROL_CENTER_PORT to an integer from 1 to 65535.\n' >&2
    exit 1
fi
domain_id=$((10#$domain_id))
web_port=$((10#$web_port))

as_admin=()
if (( EUID != 0 )); then
    as_admin=(sudo)
fi

if ! docker_bin=$(find_docker); then
    install_docker
    hash -r
    if ! docker_bin=$(find_docker); then
        printf 'Docker was installed but its Linux command is missing from PATH.\n' >&2
        exit 1
    fi
fi

docker_cmd=("$docker_bin")
if ! "$docker_bin" info >/dev/null 2>&1; then
    if (( EUID != 0 )) && command -v sudo >/dev/null; then
        docker_cmd=(sudo -- "$docker_bin")
    fi
    if ! "${docker_cmd[@]}" info >/dev/null 2>&1 && systemctl cat docker.service >/dev/null 2>&1; then
        require_admin
        "${as_admin[@]}" systemctl start docker.service
    fi
    "${docker_cmd[@]}" info >/dev/null
fi
if ! "${docker_cmd[@]}" compose version >/dev/null 2>&1; then
    install_docker compose
    "${docker_cmd[@]}" compose version >/dev/null
fi

mkdir -p -- "$deployment_dir/config" "$deployment_dir/data"
cd -P -- "$deployment_dir"

if [[ ! -e config/station.yaml ]]; then
    (
        set -o noclobber
        cat > config/station.yaml <<EOF
version: 1
ros:
  domain_id: $domain_id
hosts:
  "$host_id":
    label: Recorder computer
recording:
  host: "$host_id"
  output_dir: /data/bags
  startup_timeout_seconds: 30
EOF
    )
fi

if [[ ! -e $compose_file ]]; then
    data_dir="$PWD/data"
    data_dir=${data_dir//\$/\$\$}
    data_dir=${data_dir//\'/\'\'}
    (
        set -o noclobber
        cat > "$compose_file" <<EOF
name: greifswald-center
services:
  control-center:
    image: kennedyk1/uni-greifswald-control-center:jazzy-v0.1.0
    container_name: greifswald-control-center
    network_mode: host
    ipc: host
    init: true
    restart: unless-stopped
    stop_grace_period: 30s
    environment:
      ROS_DOMAIN_ID: "$domain_id"
      ROS_AUTOMATIC_DISCOVERY_RANGE: SUBNET
      RMW_IMPLEMENTATION: rmw_fastrtps_cpp
      STATION_HOST_ID: "$host_id"
      STATION_CONFIG: /config/station.yaml
      CONTROL_CENTER_PORT: "$web_port"
      CONTROL_CENTER_DATA_DIR: '$data_dir'
    volumes:
      - ./config:/config:ro
      - ./data:/data
EOF
    )
fi

existing=$("${docker_cmd[@]}" compose -f "$compose_file" ps --all -q control-center)
if [[ -n $existing ]]; then
    existing_dir=$("${docker_cmd[@]}" inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$existing")
    if [[ $existing_dir != "$PWD" ]]; then
        printf 'The Control Center already uses %s. Run the launcher from that deployment or set GREIFSWALD_DIR to its path.\n' "$existing_dir" >&2
        exit 1
    fi
fi

"${docker_cmd[@]}" compose -f "$compose_file" up -d --no-recreate --wait control-center
container_id=$("${docker_cmd[@]}" compose -f "$compose_file" ps -q control-center)
active_port=$("${docker_cmd[@]}" inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$container_id" \
    | sed -n 's/^CONTROL_CENTER_PORT=//p')

printf '\nOpen http://127.0.0.1:%s on the recorder computer.\n' "${active_port:-8501}"
printf 'Deployment files are in %s\nData files are in %s/data\n' "$PWD" "$PWD"
