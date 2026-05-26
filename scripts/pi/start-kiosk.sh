#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/pi-stream-kiosk}"
URL="${KIOSK_URL:-http://127.0.0.1:8080/index.html}"
CHROMIUM_BIN="${CHROMIUM_BIN:-}"

if [[ -z "${CHROMIUM_BIN}" ]]; then
  if command -v chromium-browser >/dev/null 2>&1; then
    CHROMIUM_BIN="$(command -v chromium-browser)"
  elif command -v chromium >/dev/null 2>&1; then
    CHROMIUM_BIN="$(command -v chromium)"
  else
    echo "Chromium is not installed." >&2
    exit 1
  fi
fi

mkdir -p "${HOME}/.config/kiosk-chromium"
rm -f "${HOME}/.config/kiosk-chromium/SingletonLock" \
      "${HOME}/.config/kiosk-chromium/SingletonCookie" \
      "${HOME}/.config/kiosk-chromium/SingletonSocket"

for _ in $(seq 1 60); do
  if curl -fsS "${URL}" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if command -v xset >/dev/null 2>&1; then
  xset s off -dpms s noblank || true
fi

exec "${CHROMIUM_BIN}" \
  --kiosk \
  --start-fullscreen \
  --start-maximized \
  --no-first-run \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --disable-features=TranslateUI \
  --disable-translate \
  --disable-notifications \
  --disable-pinch \
  --overscroll-history-navigation=0 \
  --autoplay-policy=no-user-gesture-required \
  --ozone-platform=wayland \
  --enable-features=OverlayScrollbar \
  --user-data-dir="${HOME}/.config/kiosk-chromium" \
  "${URL}"
