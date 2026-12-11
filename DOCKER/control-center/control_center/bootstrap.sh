#!/usr/bin/env bash
# Executed on the selected host as root, only when Docker is missing.
set -euo pipefail
. /etc/os-release
arch=$(dpkg --print-architecture)
case "${ID:-}/${VERSION_CODENAME:-}/$arch" in
    ubuntu/jammy/amd64|ubuntu/noble/amd64|ubuntu/resolute/amd64|debian/bookworm/amd64|debian/trixie/amd64) ;;
    *) echo "Unsupported Docker bootstrap target: ${ID:-unknown}/${VERSION_CODENAME:-unknown}/$arch." >&2; exit 20 ;;
esac
if command -v docker >/dev/null; then
    echo "Docker is already present."
    exit 0
fi

for package in docker.io docker-compose docker-compose-v2 docker-doc podman-docker containerd runc; do
    status=$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)
    if [ "$status" = installed ]; then
        echo "Package $package is already installed. An administrator must review the existing container runtime." >&2
        exit 21
    fi
done
if ! command -v systemctl >/dev/null || [ ! -d /run/systemd/system ]; then
    echo "Docker bootstrap needs a systemd host." >&2
    exit 22
fi

export DEBIAN_FRONTEND=noninteractive
if ! command -v curl >/dev/null || [ ! -s /etc/ssl/certs/ca-certificates.crt ]; then
    apt_options=(-o Acquire::Retries=2 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 -o DPkg::Lock::Timeout=30)
    apt-get "${apt_options[@]}" update
    apt-get "${apt_options[@]}" install -y --no-remove ca-certificates curl
fi

workdir=$(mktemp -d)
trap 'rm -rf -- "$workdir"' EXIT
curl --fail --silent --show-error --location --proto '=https' --max-time 30 \
    https://get.docker.com/ -o "$workdir/get-docker.sh"

# A previous bootstrap attempt may have left a source signed with our old key path.
legacy_sources=/etc/apt/sources.list.d/uni-greifswald-docker.sources
if [ -f "$legacy_sources" ]; then
    mv --backup=numbered -- "$legacy_sources" "$legacy_sources.disabled"
fi

printf 'APT::Get::Remove "false";\n' > "$workdir/apt.conf"
APT_CONFIG="$workdir/apt.conf" sh "$workdir/get-docker.sh"

systemctl enable --now docker.service
docker info --format '{{.ServerVersion}}'
docker compose version --short
