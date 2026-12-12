#!/usr/bin/env bash
# Executed on the selected host as root to install Docker or its Compose plugin.
set -euo pipefail
. /etc/os-release
arch=$(dpkg --print-architecture)
case "${ID:-}/${VERSION_CODENAME:-}/$arch" in
    ubuntu/jammy/amd64|ubuntu/noble/amd64|ubuntu/resolute/amd64|debian/bookworm/amd64|debian/trixie/amd64) ;;
    *) echo "Unsupported Docker bootstrap target: ${ID:-unknown}/${VERSION_CODENAME:-unknown}/$arch." >&2; exit 20 ;;
esac
mode=${1:-engine}
packages=(docker-compose-plugin)
if [[ $mode == engine ]]; then
    if docker_path=$(type -P docker) && docker_target=$(readlink -f -- "$docker_path"); then
        case "$docker_target" in
            */Docker/Docker/resources/bin/*|/mnt/wsl/docker-desktop/*) ;;
            *) echo "Docker is already present."; exit 0 ;;
        esac
    fi
    for package in docker.io docker-compose docker-compose-v2 docker-doc docker-buildx podman-docker containerd runc; do
        status=$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)
        if [[ $status == installed ]]; then
            echo "Package $package is already installed. An administrator must review the existing container runtime." >&2
            exit 21
        fi
    done
    if ! command -v systemctl >/dev/null || [[ ! -d /run/systemd/system ]]; then
        echo "Docker bootstrap needs a systemd host. On WSL, enable systemd in /etc/wsl.conf and restart the distribution." >&2
        exit 22
    fi
    packages+=(docker-ce docker-ce-cli containerd.io docker-buildx-plugin)
fi

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o Acquire::Retries=2 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 -o DPkg::Lock::Timeout=30)
sources_dir=/etc/apt/sources.list.d
if [[ ! -f $sources_dir/docker.sources && ! -f $sources_dir/docker.list && ! -f $sources_dir/uni-greifswald-docker.sources ]]; then
    if ! command -v curl >/dev/null || [[ ! -s /etc/ssl/certs/ca-certificates.crt ]]; then
        apt-get "${apt_options[@]}" update
        apt-get "${apt_options[@]}" install -y --no-remove ca-certificates curl
    fi
    workdir=$(mktemp -d)
    trap 'rm -f -- "$workdir/docker.asc" "$workdir/docker.sources"; rmdir -- "$workdir"' EXIT
    docker_repo=https://download.docker.com/linux/$ID
    curl --fail --silent --show-error --location --proto '=https' --max-time 30 \
        "$docker_repo/gpg" -o "$workdir/docker.asc"
    cat > "$workdir/docker.sources" <<EOF
Types: deb
URIs: $docker_repo
Suites: $VERSION_CODENAME
Components: stable
Architectures: $arch
Signed-By: /etc/apt/keyrings/docker.asc
EOF
    install -d -m 0755 /etc/apt/keyrings
    install -m 0644 "$workdir/docker.asc" /etc/apt/keyrings/docker.asc
    install -m 0644 "$workdir/docker.sources" "$sources_dir/docker.sources"
fi

apt-get "${apt_options[@]}" update
apt-get "${apt_options[@]}" install -y --no-install-recommends --no-remove "${packages[@]}"
if [[ $mode == engine ]]; then
    systemctl enable --now docker.service
    docker info --format '{{.ServerVersion}}'
    docker compose version --short
fi
