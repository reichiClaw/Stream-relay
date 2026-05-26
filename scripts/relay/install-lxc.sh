#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this installer as root: sudo $0" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ ! -f "${REPO_ROOT}/server/stream_relay_ui/requirements.txt" ]]; then
  echo "Could not find repository files. Run this script from the checked-out project." >&2
  exit 1
fi

STREAM_PATH="${STREAM_PATH:-live}"
PUBLISHER_USER="${PUBLISHER_USER:-publisher}"
PUBLISHER_PASSWORD="${PUBLISHER_PASSWORD:-$(openssl rand -hex 16)}"
ADMIN_USER="${ADMIN_USER:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-$(openssl rand -hex 16)}"
SERVER_HOST="${SERVER_HOST:-$(hostname -I 2>/dev/null | awk '{print $1}')}"
SERVER_HOST="${SERVER_HOST:-$(hostname -f 2>/dev/null || hostname)}"

APP_DIR="/opt/stream-relay-ui"
SETTINGS_DIR="/etc/stream-relay"
MEDIAMTX_DIR="/etc/mediamtx"
MEDIAMTX_STATE_DIR="/var/lib/mediamtx"
SYSTEMCTL_BIN="$(command -v systemctl)"

echo "Installing packages..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  ca-certificates \
  curl \
  openssl \
  python3 \
  python3-pip \
  python3-venv \
  sudo \
  tar

echo "Creating service users and directories..."
getent group stream-relay >/dev/null || groupadd --system stream-relay
id -u mediamtx >/dev/null 2>&1 || useradd --system --home "${MEDIAMTX_STATE_DIR}" --shell /usr/sbin/nologin --gid stream-relay mediamtx
id -u stream-relay-ui >/dev/null 2>&1 || useradd --system --home "${APP_DIR}" --shell /usr/sbin/nologin --gid stream-relay stream-relay-ui

install -d -o root -g stream-relay -m 0775 "${SETTINGS_DIR}" "${MEDIAMTX_DIR}"
install -d -o mediamtx -g stream-relay -m 0775 "${MEDIAMTX_STATE_DIR}"
install -d -o stream-relay-ui -g stream-relay -m 0755 "${APP_DIR}"

detect_mediamtx_arch() {
  case "$(uname -m)" in
    x86_64|amd64) echo "amd64" ;;
    aarch64|arm64) echo "arm64" ;;
    armv7l|armv7*) echo "armv7" ;;
    *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
  esac
}

install_mediamtx() {
  local arch url tmp_dir
  arch="$(detect_mediamtx_arch)"
  echo "Downloading latest MediaMTX release for linux_${arch}..."
  url="$(python3 - "${arch}" <<'PY'
import json
import sys
import urllib.request

arch = sys.argv[1]
api = "https://api.github.com/repos/bluenviron/mediamtx/releases/latest"
with urllib.request.urlopen(api, timeout=30) as response:
    release = json.load(response)
for asset in release.get("assets", []):
    name = asset.get("name", "")
    if name.endswith(f"linux_{arch}.tar.gz"):
        print(asset["browser_download_url"])
        break
else:
    raise SystemExit(f"No MediaMTX linux_{arch} asset found in latest release")
PY
)"
  tmp_dir="$(mktemp -d)"
  curl -fsSL "${url}" -o "${tmp_dir}/mediamtx.tar.gz"
  tar -xzf "${tmp_dir}/mediamtx.tar.gz" -C "${tmp_dir}"
  install -o root -g root -m 0755 "${tmp_dir}/mediamtx" /usr/local/bin/mediamtx
  rm -rf "${tmp_dir}"
}

install_mediamtx

echo "Installing settings UI..."
cp -a "${REPO_ROOT}/server/stream_relay_ui/." "${APP_DIR}/"
chown -R stream-relay-ui:stream-relay "${APP_DIR}"
python3 -m venv "${APP_DIR}/venv"
"${APP_DIR}/venv/bin/python" -m pip install --upgrade pip
"${APP_DIR}/venv/bin/python" -m pip install -r "${APP_DIR}/requirements.txt"

echo "Writing initial settings and MediaMTX configuration..."
STREAM_RELAY_SETTINGS="${SETTINGS_DIR}/settings.yml" \
STREAM_RELAY_MEDIAMTX_CONFIG="${MEDIAMTX_DIR}/mediamtx.yml" \
STREAM_RELAY_RESTART_COMMAND="" \
  "${APP_DIR}/venv/bin/python" -m stream_relay_ui.cli init \
    --server-host "${SERVER_HOST}" \
    --stream-path "${STREAM_PATH}" \
    --publisher-user "${PUBLISHER_USER}" \
    --publisher-password "${PUBLISHER_PASSWORD}"

chown root:stream-relay "${SETTINGS_DIR}/settings.yml" "${MEDIAMTX_DIR}/mediamtx.yml"
chmod 0660 "${SETTINGS_DIR}/settings.yml" "${MEDIAMTX_DIR}/mediamtx.yml"

cat >"${SETTINGS_DIR}/ui.env" <<EOF
STREAM_RELAY_ADMIN_USER=${ADMIN_USER}
STREAM_RELAY_ADMIN_PASSWORD=${ADMIN_PASSWORD}
STREAM_RELAY_SETTINGS=${SETTINGS_DIR}/settings.yml
STREAM_RELAY_MEDIAMTX_CONFIG=${MEDIAMTX_DIR}/mediamtx.yml
STREAM_RELAY_RESTART_COMMAND=/usr/bin/sudo ${SYSTEMCTL_BIN} reload-or-restart mediamtx.service
EOF
chown root:stream-relay "${SETTINGS_DIR}/ui.env"
chmod 0640 "${SETTINGS_DIR}/ui.env"

cat >/etc/sudoers.d/stream-relay-ui <<EOF
stream-relay-ui ALL=(root) NOPASSWD: ${SYSTEMCTL_BIN} reload-or-restart mediamtx.service, ${SYSTEMCTL_BIN} restart mediamtx.service, ${SYSTEMCTL_BIN} reload mediamtx.service
EOF
chmod 0440 /etc/sudoers.d/stream-relay-ui

echo "Installing systemd services..."
install -o root -g root -m 0644 "${REPO_ROOT}/deploy/systemd/mediamtx.service" /etc/systemd/system/mediamtx.service
install -o root -g root -m 0644 "${REPO_ROOT}/deploy/systemd/stream-relay-ui.service" /etc/systemd/system/stream-relay-ui.service

systemctl daemon-reload
systemctl enable --now mediamtx.service
systemctl enable --now stream-relay-ui.service

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  echo "Configuring ufw rules..."
  ufw allow 8080/tcp comment "stream relay settings UI"
  ufw allow 1935/tcp comment "MediaMTX RTMP"
  ufw allow 8554/tcp comment "MediaMTX RTSP"
  ufw allow 8888/tcp comment "MediaMTX HLS"
  ufw allow 8889/tcp comment "MediaMTX WebRTC HTTP"
  ufw allow 8189/udp comment "MediaMTX WebRTC UDP"
fi

SUMMARY="${SETTINGS_DIR}/install-summary.txt"
cat >"${SUMMARY}" <<EOF
Stream relay installed.

Settings UI:
  URL:      http://${SERVER_HOST}:8080/
  User:     ${ADMIN_USER}
  Password: ${ADMIN_PASSWORD}

Publish / ingress:
  RTMP URL:        rtmp://${PUBLISHER_USER}:${PUBLISHER_PASSWORD}@${SERVER_HOST}:1935/${STREAM_PATH}
  OBS server:      rtmp://${PUBLISHER_USER}:${PUBLISHER_PASSWORD}@${SERVER_HOST}:1935
  OBS stream key:  ${STREAM_PATH}

Playback:
  HLS playlist:    http://${SERVER_HOST}:8888/${STREAM_PATH}/index.m3u8
  HLS page:        http://${SERVER_HOST}:8888/${STREAM_PATH}
  WebRTC page:     http://${SERVER_HOST}:8889/${STREAM_PATH}
  RTSP URL:        rtsp://${SERVER_HOST}:8554/${STREAM_PATH}

Service commands:
  systemctl status mediamtx
  systemctl status stream-relay-ui
  journalctl -u mediamtx -f
  journalctl -u stream-relay-ui -f
EOF
chmod 0640 "${SUMMARY}"

echo
cat "${SUMMARY}"
echo
echo "Keep ${SUMMARY} safe; it contains generated credentials."
