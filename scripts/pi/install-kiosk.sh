#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this installer as root: sudo $0" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PLAYER_SRC="${REPO_ROOT}/scripts/pi/player"
if [[ ! -f "${PLAYER_SRC}/index.html" ]]; then
  echo "Could not find Raspberry Pi player files. Run this script from the checked-out project." >&2
  exit 1
fi

default_user() {
  if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
    echo "${SUDO_USER}"
    return
  fi
  if id -u pi >/dev/null 2>&1; then
    echo "pi"
    return
  fi
  getent passwd 1000 | cut -d: -f1
}

KIOSK_USER="${KIOSK_USER:-$(default_user)}"
if [[ -z "${KIOSK_USER}" ]] || ! id -u "${KIOSK_USER}" >/dev/null 2>&1; then
  echo "Could not determine kiosk user. Set KIOSK_USER=youruser." >&2
  exit 1
fi

RELAY_HOST="${RELAY_HOST:-stream-relay.local}"
STREAM_PATH="${STREAM_PATH:-live}"
PREFERRED_MODE="${PREFERRED_MODE:-hls}"
HLS_URL="${HLS_URL:-http://${RELAY_HOST}:8888/${STREAM_PATH}/index.m3u8}"
WEBRTC_PAGE_URL="${WEBRTC_PAGE_URL:-http://${RELAY_HOST}:8889/${STREAM_PATH}}"
RTSP_URL="${RTSP_URL:-rtsp://${RELAY_HOST}:8554/${STREAM_PATH}}"
APP_DIR="/opt/pi-stream-kiosk"
PLAYER_DIR="${APP_DIR}/player"
USER_HOME="$(getent passwd "${KIOSK_USER}" | cut -d: -f6)"
USER_UID="$(id -u "${KIOSK_USER}")"

echo "Installing Raspberry Pi kiosk packages..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  ca-certificates \
  curl \
  python3 \
  x11-xserver-utils

if ! apt-get install -y chromium-browser; then
  apt-get install -y chromium
fi

echo "Installing kiosk player files..."
install -d -o root -g root -m 0755 "${APP_DIR}" "${PLAYER_DIR}"
cp -a "${PLAYER_SRC}/." "${PLAYER_DIR}/"
install -o root -g root -m 0755 "${REPO_ROOT}/scripts/pi/start-kiosk.sh" "${APP_DIR}/start-kiosk.sh"

if ! curl -fsSL "https://cdn.jsdelivr.net/npm/hls.js@latest/dist/hls.min.js" -o "${PLAYER_DIR}/hls.min.js"; then
  echo "Warning: could not download hls.js. Native HLS and WebRTC can still work; retry when internet is available." >&2
  : > "${PLAYER_DIR}/hls.min.js"
fi

python3 - "${PLAYER_DIR}/config.json" <<PY
import json
import sys

path = sys.argv[1]
config = {
    "streamName": "${STREAM_PATH}",
    "preferredMode": "${PREFERRED_MODE}",
    "hlsUrl": "${HLS_URL}",
    "webrtcPageUrl": "${WEBRTC_PAGE_URL}",
    "rtspUrl": "${RTSP_URL}",
    "retrySeconds": 5,
    "reloadAfterFailures": 30,
}
with open(path, "w", encoding="utf-8") as handle:
    json.dump(config, handle, indent=2)
    handle.write("\n")
PY

chown -R root:root "${APP_DIR}"
chmod -R a+rX "${APP_DIR}"

echo "Creating user systemd services for ${KIOSK_USER}..."
install -d -o "${KIOSK_USER}" -g "${KIOSK_USER}" -m 0755 \
  "${USER_HOME}/.config/systemd/user" \
  "${USER_HOME}/.config/labwc" \
  "${USER_HOME}/.config/autostart"

cat >"${USER_HOME}/.config/systemd/user/kiosk-page.service" <<EOF
[Unit]
Description=Local stream kiosk player page

[Service]
ExecStart=/usr/bin/python3 -m http.server 8080 --bind 127.0.0.1 --directory ${PLAYER_DIR}
Restart=always
RestartSec=2

[Install]
WantedBy=default.target
EOF

cat >"${USER_HOME}/.config/systemd/user/kiosk-browser.service" <<EOF
[Unit]
Description=Fullscreen stream kiosk browser
After=kiosk-page.service
Wants=kiosk-page.service

[Service]
Environment=APP_DIR=${APP_DIR}
Environment=KIOSK_URL=http://127.0.0.1:8080/index.html
ExecStart=${APP_DIR}/start-kiosk.sh
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF

cat >"${USER_HOME}/.config/labwc/autostart" <<'EOF'
systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR XDG_SESSION_TYPE XDG_CURRENT_DESKTOP
systemctl --user restart kiosk-page.service kiosk-browser.service
EOF

cat >"${USER_HOME}/.config/autostart/stream-kiosk.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Stream kiosk
Exec=sh -lc 'systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR XDG_SESSION_TYPE XDG_CURRENT_DESKTOP; systemctl --user restart kiosk-page.service kiosk-browser.service'
X-GNOME-Autostart-enabled=true
EOF

chown -R "${KIOSK_USER}:${KIOSK_USER}" "${USER_HOME}/.config/systemd" "${USER_HOME}/.config/labwc" "${USER_HOME}/.config/autostart"

loginctl enable-linger "${KIOSK_USER}" || true
if [[ -d "/run/user/${USER_UID}" ]]; then
  sudo -u "${KIOSK_USER}" XDG_RUNTIME_DIR="/run/user/${USER_UID}" systemctl --user daemon-reload || true
  sudo -u "${KIOSK_USER}" XDG_RUNTIME_DIR="/run/user/${USER_UID}" systemctl --user enable kiosk-page.service kiosk-browser.service || true
fi

cat <<EOF

Raspberry Pi kiosk installed.

Kiosk user:      ${KIOSK_USER}
Local player:    http://127.0.0.1:8080/index.html
Preferred mode:  ${PREFERRED_MODE}
HLS URL:         ${HLS_URL}
WebRTC page:     ${WEBRTC_PAGE_URL}
RTSP fallback:   ${RTSP_URL}

Reboot the Raspberry Pi, log into the graphical desktop as ${KIOSK_USER},
and Chromium should start fullscreen automatically.

Useful logs:
  journalctl --user -u kiosk-page.service -f
  journalctl --user -u kiosk-browser.service -f
EOF
