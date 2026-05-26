# Stream Relay

Complete self-hosted streaming relay stack for a Proxmox LXC container with
[MediaMTX](https://mediamtx.org/) as the media server, a small settings web UI,
and Raspberry Pi kiosk playback for an attached screen.

This repository is designed for a LAN workflow:

1. A publisher sends a live stream into the relay with OBS, FFmpeg, an IP camera,
   or another RTSP/RTMP source.
2. MediaMTX converts/relays the stream as RTMP, RTSP, HLS, and WebRTC.
3. A Raspberry Pi boots into a fullscreen browser player and displays the stream
   on HDMI.

## What is included

```text
.
├── configs/
│   └── relay-settings.example.yml
├── deploy/systemd/
│   ├── mediamtx.service
│   └── stream-relay-ui.service
├── scripts/
│   ├── relay/install-lxc.sh
│   └── pi/
│       ├── install-kiosk.sh
│       ├── start-kiosk.sh
│       └── player/
│           ├── index.html
│           ├── player.js
│           ├── style.css
│           └── config.example.json
└── server/stream_relay_ui/
    ├── requirements.txt
    └── stream_relay_ui/
        ├── config.py
        ├── cli.py
        ├── main.py
        ├── static/style.css
        └── templates/index.html
```

## Architecture

### Relay container

The Proxmox LXC container runs two systemd services:

| Service | Purpose |
| --- | --- |
| `mediamtx.service` | MediaMTX binary, reading `/etc/mediamtx/mediamtx.yml`. |
| `stream-relay-ui.service` | FastAPI settings UI on port `8080`, writing `/etc/stream-relay/settings.yml` and rendering MediaMTX config. |

The UI does not replace MediaMTX. It manages a small validated settings file and
renders the MediaMTX config from it.

### Default ports

| Purpose | Protocol | Port | URL example |
| --- | --- | --- | --- |
| Settings UI | HTTP | `8080/tcp` | `http://relay-ip:8080/` |
| RTMP ingress | RTMP | `1935/tcp` | `rtmp://user:pass@relay-ip:1935/live` |
| RTSP playback | RTSP over TCP | `8554/tcp` | `rtsp://relay-ip:8554/live` |
| HLS playback | HTTP HLS | `8888/tcp` | `http://relay-ip:8888/live/index.m3u8` |
| WebRTC playback | HTTP + ICE | `8889/tcp`, `8189/udp` | `http://relay-ip:8889/live` |
| MediaMTX API | HTTP | `127.0.0.1:9997` only | Internal UI/status use |

### Authentication defaults

The installer generates:

- one settings UI username/password;
- one MediaMTX publisher username/password.

Playback is anonymous by default so the Raspberry Pi can display the stream
without storing stream credentials. You can disable anonymous playback from the
settings UI if all viewers support authenticated playback.

## Requirements

### Proxmox LXC

Recommended LXC settings:

- Debian 12 container template.
- Unprivileged container.
- Static DHCP lease or static IP address.
- 1 vCPU minimum, 2 vCPU recommended for multiple viewers.
- 512 MB RAM minimum, 1 GB recommended.
- Nesting is not required.

MediaMTX does not transcode. The incoming stream should already be suitable for
your viewers. For Raspberry Pi browser playback, use:

- video: H.264, baseline or main profile;
- audio: AAC for HLS;
- keyframe interval: 1-2 seconds;
- avoid H.265 unless every playback device supports it.

### Raspberry Pi display

Recommended:

- Raspberry Pi 4 or 5.
- Raspberry Pi OS Bookworm 64-bit Desktop.
- Wired Ethernet when possible.
- HDMI screen connected before boot.
- Desktop autologin enabled.
- Screen blanking disabled.

## Quick start

### 1. Install the relay in a Proxmox LXC

Clone or copy this repository into the LXC container, then run:

```bash
sudo scripts/relay/install-lxc.sh
```

Optional environment variables:

```bash
sudo SERVER_HOST=192.168.1.50 STREAM_PATH=live scripts/relay/install-lxc.sh
```

Supported variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `SERVER_HOST` | First IP from `hostname -I` | Hostname/IP printed in stream URLs. |
| `STREAM_PATH` | `live` | MediaMTX stream path. |
| `PUBLISHER_USER` | `publisher` | Username allowed to publish. |
| `PUBLISHER_PASSWORD` | random | Publisher password. |
| `ADMIN_USER` | `admin` | Settings UI user. |
| `ADMIN_PASSWORD` | random | Settings UI password. |

The installer prints a summary and stores it at:

```text
/etc/stream-relay/install-summary.txt
```

Keep that file safe because it contains generated credentials.

### 2. Open the settings UI

Open:

```text
http://RELAY_IP:8080/
```

Log in with the generated UI credentials. From the UI you can change:

- public hostname/IP;
- stream path;
- publisher credentials;
- enabled protocols;
- ports;
- optional upstream RTSP/RTMP/HLS/SRT source URL;
- WebRTC additional hosts.

Saving settings writes:

```text
/etc/stream-relay/settings.yml
/etc/mediamtx/mediamtx.yml
```

Then the UI reloads/restarts MediaMTX through a narrow sudo rule.

### 3. Publish a test stream

From another machine with FFmpeg:

```bash
ffmpeg -re -stream_loop -1 -i sample.mp4 \
  -c:v libx264 -preset veryfast -tune zerolatency \
  -c:a aac -f flv \
  rtmp://PUBLISHER_USER:PUBLISHER_PASSWORD@RELAY_IP:1935/live
```

Replace `live` with your configured stream path.

OBS example:

```text
Service:      Custom
Server:       rtmp://PUBLISHER_USER:PUBLISHER_PASSWORD@RELAY_IP:1935
Stream key:   live
```

Recommended OBS output:

- encoder: H.264;
- rate control: CBR;
- keyframe interval: 1 or 2 seconds;
- audio: AAC.

### 4. View the stream manually

HLS:

```text
http://RELAY_IP:8888/live/index.m3u8
```

MediaMTX HLS page:

```text
http://RELAY_IP:8888/live
```

WebRTC page:

```text
http://RELAY_IP:8889/live
```

RTSP:

```bash
vlc rtsp://RELAY_IP:8554/live
mpv rtsp://RELAY_IP:8554/live
```

## Raspberry Pi kiosk setup

Run this on the Raspberry Pi after installing Raspberry Pi OS Desktop:

```bash
sudo RELAY_HOST=RELAY_IP STREAM_PATH=live scripts/pi/install-kiosk.sh
```

For low latency, prefer WebRTC:

```bash
sudo RELAY_HOST=RELAY_IP STREAM_PATH=live PREFERRED_MODE=webrtc scripts/pi/install-kiosk.sh
```

For maximum reliability, keep the default HLS mode:

```bash
sudo RELAY_HOST=RELAY_IP STREAM_PATH=live PREFERRED_MODE=hls scripts/pi/install-kiosk.sh
```

The installer:

- installs Chromium and Python;
- copies the local player to `/opt/pi-stream-kiosk/player`;
- downloads `hls.js` for Chromium HLS playback;
- writes `/opt/pi-stream-kiosk/player/config.json`;
- creates user systemd services:
  - `kiosk-page.service`;
  - `kiosk-browser.service`;
- creates Bookworm/labwc autostart config;
- adds an XDG autostart fallback for other desktop sessions.

After installation, reboot the Pi:

```bash
sudo reboot
```

The desktop user should autologin and Chromium should open fullscreen.

### Pi installer variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `KIOSK_USER` | `SUDO_USER`, `pi`, or UID 1000 | Desktop user that runs Chromium. |
| `RELAY_HOST` | `stream-relay.local` | Relay hostname/IP. |
| `STREAM_PATH` | `live` | MediaMTX stream path. |
| `PREFERRED_MODE` | `hls` | `hls` or `webrtc`. |
| `HLS_URL` | derived | Full HLS playlist URL override. |
| `WEBRTC_PAGE_URL` | derived | Full WebRTC page URL override. |
| `RTSP_URL` | derived | RTSP fallback URL stored in config. |

### Raspberry Pi OS settings

Run:

```bash
sudo raspi-config
```

Recommended settings:

- `System Options -> Boot / Auto Login -> Desktop Autologin`
- `Advanced Options -> Wayland -> Labwc`
- `Display Options -> Screen Blanking -> No`

Bookworm uses labwc on current Raspberry Pi OS images. The installer writes:

```text
~/.config/labwc/autostart
```

It also writes:

```text
~/.config/autostart/stream-kiosk.desktop
```

as a fallback for other sessions.

### Pi player behavior

The local player is served from the Pi at:

```text
http://127.0.0.1:8080/index.html
```

Configuration lives at:

```text
/opt/pi-stream-kiosk/player/config.json
```

Example:

```json
{
  "streamName": "live",
  "preferredMode": "hls",
  "hlsUrl": "http://192.168.1.50:8888/live/index.m3u8",
  "webrtcPageUrl": "http://192.168.1.50:8889/live",
  "rtspUrl": "rtsp://192.168.1.50:8554/live",
  "retrySeconds": 5,
  "reloadAfterFailures": 30
}
```

HLS mode uses `hls.js` in Chromium. WebRTC mode embeds the MediaMTX WebRTC
page and falls back to HLS if the WebRTC page is not reachable.

## Service operations

Relay:

```bash
sudo systemctl status mediamtx
sudo systemctl status stream-relay-ui
sudo journalctl -u mediamtx -f
sudo journalctl -u stream-relay-ui -f
```

Render config manually:

```bash
sudo STREAM_RELAY_SETTINGS=/etc/stream-relay/settings.yml \
  STREAM_RELAY_MEDIAMTX_CONFIG=/etc/mediamtx/mediamtx.yml \
  /opt/stream-relay-ui/venv/bin/python -m stream_relay_ui.cli render
```

Restart MediaMTX:

```bash
sudo systemctl reload-or-restart mediamtx
```

Pi:

```bash
journalctl --user -u kiosk-page.service -f
journalctl --user -u kiosk-browser.service -f
systemctl --user restart kiosk-page.service kiosk-browser.service
```

## Firewall notes

If `ufw` is installed and active, the relay installer opens:

```text
8080/tcp
1935/tcp
8554/tcp
8888/tcp
8889/tcp
8189/udp
```

For Proxmox firewall rules, allow those ports to the LXC container on trusted
LAN interfaces only. Avoid exposing the settings UI directly to the internet.
For remote access, prefer WireGuard, Tailscale, or another VPN.

## Security notes

- The MediaMTX Control API binds to `127.0.0.1:9997` only.
- The settings UI uses HTTP Basic authentication.
- The UI service can only restart/reload `mediamtx.service` through a narrow
  sudoers rule.
- Publisher credentials are stored in `/etc/stream-relay/settings.yml` and
  rendered into `/etc/mediamtx/mediamtx.yml`.
- The generated install summary contains credentials; protect it.
- If you disable anonymous playback, the Pi player will need authenticated HLS
  or a different playback approach.

For internet-facing deployments, add a reverse proxy with HTTPS and access
control in front of the settings UI. Keep MediaMTX API private.

## Troubleshooting

### The settings UI does not load

Check:

```bash
sudo systemctl status stream-relay-ui
sudo journalctl -u stream-relay-ui -n 100 --no-pager
curl -v http://127.0.0.1:8080/healthz
```

Confirm that port `8080/tcp` is reachable from your workstation.

### MediaMTX does not start

Check rendered config:

```bash
sudo /usr/local/bin/mediamtx /etc/mediamtx/mediamtx.yml
```

Then:

```bash
sudo journalctl -u mediamtx -n 100 --no-pager
```

Common causes:

- invalid port already in use;
- invalid stream path;
- YAML edited manually with bad indentation.

### OBS cannot publish

Verify the URL and stream key:

```text
Server:     rtmp://PUBLISHER_USER:PUBLISHER_PASSWORD@RELAY_IP:1935
Stream key: live
```

Then check:

```bash
sudo journalctl -u mediamtx -f
```

If authentication is the issue, reset the publisher password in the settings UI
and retry.

### HLS opens but video is black or never starts

Most playback failures are codec issues. Use H.264 + AAC, and keep a short
keyframe interval. Test with:

```bash
curl -v http://RELAY_IP:8888/live/index.m3u8
```

If the playlist exists but Chromium cannot play it, check that `hls.min.js`
exists on the Pi:

```bash
ls -l /opt/pi-stream-kiosk/player/hls.min.js
```

Re-run the Pi installer when the Pi has internet access if the file is empty.

### WebRTC fails

Check that both are reachable:

```text
8889/tcp
8189/udp
```

If clients reach the relay through a hostname or NAT address, add that hostname
or public IP under "WebRTC additional hosts" in the settings UI.

### Pi boots to desktop but Chromium does not start

Check the user services:

```bash
journalctl --user -u kiosk-page.service -n 100 --no-pager
journalctl --user -u kiosk-browser.service -n 100 --no-pager
```

Confirm the graphical session is labwc or another session that reads XDG
autostart entries:

```bash
echo "$XDG_SESSION_TYPE"
```

The installer writes both labwc and XDG autostart files.

### Pi screen sleeps

Disable screen blanking:

```bash
sudo raspi-config
```

Use `Display Options -> Screen Blanking -> No`.

## Updating MediaMTX later

Re-run the relay installer from the latest checkout:

```bash
sudo scripts/relay/install-lxc.sh
```

It downloads the latest MediaMTX release again and refreshes the UI files.
Back up `/etc/stream-relay/settings.yml` first if you made manual changes.

## Development

Run the UI locally:

```bash
cd server/stream_relay_ui
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export STREAM_RELAY_SETTINGS=/tmp/stream-relay-settings.yml
export STREAM_RELAY_MEDIAMTX_CONFIG=/tmp/mediamtx.yml
export STREAM_RELAY_RESTART_COMMAND=
python -m stream_relay_ui.cli init --publisher-password change-me-now
uvicorn stream_relay_ui.main:app --reload --port 8080
```

Open:

```text
http://127.0.0.1:8080/
```

Default development login:

```text
admin / admin
```

Do not use the development defaults in production.
