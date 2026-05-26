from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator


DEFAULT_SETTINGS_PATH = Path("/etc/stream-relay/settings.yml")
DEFAULT_MEDIAMTX_CONFIG_PATH = Path("/etc/mediamtx/mediamtx.yml")

STREAM_PATH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-/]{0,127}$")
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,253}$")


class RelaySettings(BaseModel):
    """Validated settings that are rendered into MediaMTX configuration."""

    server_host: str = Field(default="stream-relay.local")
    stream_path: str = Field(default="live")
    publisher_user: str = Field(default="publisher")
    publisher_password: str = Field(default="change-me")
    allow_anonymous_playback: bool = Field(default=True)

    enable_rtmp: bool = Field(default=True)
    enable_rtsp: bool = Field(default=True)
    enable_hls: bool = Field(default=True)
    enable_webrtc: bool = Field(default=True)

    rtmp_port: int = Field(default=1935, ge=1, le=65535)
    rtsp_port: int = Field(default=8554, ge=1, le=65535)
    hls_port: int = Field(default=8888, ge=1, le=65535)
    webrtc_port: int = Field(default=8889, ge=1, le=65535)
    webrtc_udp_port: int = Field(default=8189, ge=1, le=65535)

    source_url: str | None = Field(default=None)
    source_on_demand: bool = Field(default=False)
    webrtc_additional_hosts: list[str] = Field(default_factory=list)

    @field_validator("server_host")
    @classmethod
    def validate_server_host(cls, value: str) -> str:
        value = value.strip()
        if not HOST_RE.match(value):
            raise ValueError("Use a hostname or IP address without scheme or slash.")
        return value

    @field_validator("stream_path")
    @classmethod
    def validate_stream_path(cls, value: str) -> str:
        value = value.strip().strip("/")
        if ".." in value or not STREAM_PATH_RE.match(value):
            raise ValueError("Stream path may contain letters, numbers, dot, dash, underscore and slash.")
        return value

    @field_validator("publisher_user")
    @classmethod
    def validate_publisher_user(cls, value: str) -> str:
        value = value.strip()
        if not value or value == "any" or not re.match(r"^[A-Za-z0-9_.@-]{1,64}$", value):
            raise ValueError("Publisher user must be 1-64 safe characters and cannot be 'any'.")
        return value

    @field_validator("publisher_password")
    @classmethod
    def validate_publisher_password(cls, value: str) -> str:
        if not value or len(value) < 8:
            raise ValueError("Publisher password must be at least 8 characters.")
        return value

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        allowed_prefixes = (
            "rtsp://",
            "rtsps://",
            "rtmp://",
            "rtmps://",
            "http://",
            "https://",
            "srt://",
            "whep://",
            "wheps://",
            "udp+mpegts://",
            "udp+rtp://",
        )
        if not value.startswith(allowed_prefixes):
            raise ValueError("Source URL must be a MediaMTX-supported stream URL.")
        return value

    @field_validator("webrtc_additional_hosts")
    @classmethod
    def validate_webrtc_hosts(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            host = value.strip()
            if not host:
                continue
            if not HOST_RE.match(host):
                raise ValueError(f"Invalid WebRTC additional host: {host}")
            cleaned.append(host)
        return cleaned

    @property
    def rtmp_url(self) -> str:
        return f"rtmp://{self.publisher_user}:{self.publisher_password}@{self.server_host}:{self.rtmp_port}/{self.stream_path}"

    @property
    def rtsp_url(self) -> str:
        return f"rtsp://{self.server_host}:{self.rtsp_port}/{self.stream_path}"

    @property
    def hls_url(self) -> str:
        return f"http://{self.server_host}:{self.hls_port}/{self.stream_path}/index.m3u8"

    @property
    def hls_page_url(self) -> str:
        return f"http://{self.server_host}:{self.hls_port}/{self.stream_path}"

    @property
    def webrtc_page_url(self) -> str:
        return f"http://{self.server_host}:{self.webrtc_port}/{self.stream_path}"

    @property
    def obs_server(self) -> str:
        return f"rtmp://{self.publisher_user}:{self.publisher_password}@{self.server_host}:{self.rtmp_port}"

    @property
    def obs_stream_key(self) -> str:
        return self.stream_path


def settings_path() -> Path:
    return Path(os.environ.get("STREAM_RELAY_SETTINGS", DEFAULT_SETTINGS_PATH))


def mediamtx_config_path() -> Path:
    return Path(os.environ.get("STREAM_RELAY_MEDIAMTX_CONFIG", DEFAULT_MEDIAMTX_CONFIG_PATH))


def model_dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def load_settings(path: Path | None = None) -> RelaySettings:
    path = path or settings_path()
    if not path.exists():
        return RelaySettings()
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    return RelaySettings(**raw)


def atomic_write_yaml(path: Path, data: dict[str, Any], mode: int = 0o660) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        yaml.safe_dump(data, handle, sort_keys=False, default_flow_style=False)
        temp_path = Path(handle.name)
    os.chmod(temp_path, mode)
    temp_path.replace(path)


def save_settings(settings: RelaySettings, path: Path | None = None) -> None:
    atomic_write_yaml(path or settings_path(), model_dump(settings))


def render_mediamtx_config(settings: RelaySettings) -> dict[str, Any]:
    users: list[dict[str, Any]] = [
        {
            "user": settings.publisher_user,
            "pass": settings.publisher_password,
            "ips": [],
            "permissions": [
                {"action": "publish", "path": settings.stream_path},
                {"action": "read", "path": settings.stream_path},
            ],
        }
    ]

    if settings.allow_anonymous_playback:
        users.append(
            {
                "user": "any",
                "pass": "",
                "ips": [],
                "permissions": [
                    {"action": "read", "path": settings.stream_path},
                    {"action": "playback", "path": settings.stream_path},
                ],
            }
        )

    users.append(
        {
            "user": "any",
            "pass": "",
            "ips": ["127.0.0.1", "::1"],
            "permissions": [
                {"action": "api"},
                {"action": "metrics"},
                {"action": "pprof"},
            ],
        }
    )

    path_config: dict[str, Any] = {
        "source": settings.source_url or "publisher",
    }
    if settings.source_url:
        path_config["sourceOnDemand"] = settings.source_on_demand
        if settings.source_url.startswith(("rtsp://", "rtsps://")):
            path_config["rtspTransport"] = "tcp"

    return {
        "logLevel": "info",
        "logDestinations": ["stdout"],
        "readTimeout": "10s",
        "writeTimeout": "10s",
        "writeQueueSize": 512,
        "authMethod": "internal",
        "authInternalUsers": users,
        "api": True,
        "apiAddress": "127.0.0.1:9997",
        "metrics": False,
        "pprof": False,
        "playback": False,
        "rtsp": settings.enable_rtsp,
        "rtspTransports": ["tcp"],
        "rtspAddress": f":{settings.rtsp_port}",
        "rtmp": settings.enable_rtmp,
        "rtmpAddress": f":{settings.rtmp_port}",
        "hls": settings.enable_hls,
        "hlsAddress": f":{settings.hls_port}",
        "hlsAllowOrigins": ["*"],
        "hlsAlwaysRemux": True,
        "hlsVariant": "lowLatency",
        "hlsSegmentCount": 7,
        "hlsSegmentDuration": "1s",
        "hlsPartDuration": "200ms",
        "webrtc": settings.enable_webrtc,
        "webrtcAddress": f":{settings.webrtc_port}",
        "webrtcAllowOrigins": ["*"],
        "webrtcLocalUDPAddress": f":{settings.webrtc_udp_port}",
        "webrtcLocalTCPAddress": "",
        "webrtcAdditionalHosts": settings.webrtc_additional_hosts,
        "srt": False,
        "paths": {
            settings.stream_path: path_config,
        },
    }


def write_mediamtx_config(settings: RelaySettings, path: Path | None = None) -> None:
    atomic_write_yaml(path or mediamtx_config_path(), render_mediamtx_config(settings))


def apply_settings(settings: RelaySettings, restart: bool = True) -> str:
    save_settings(settings)
    write_mediamtx_config(settings)
    if restart:
        return restart_mediamtx()
    return "Configuration written; restart skipped."


def restart_mediamtx() -> str:
    command = os.environ.get("STREAM_RELAY_RESTART_COMMAND", "/usr/bin/systemctl reload-or-restart mediamtx.service")
    if not command.strip():
        return "Restart command is disabled."
    completed = subprocess.run(
        command,
        shell=True,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=30,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stdout.strip() or f"Restart command failed with {completed.returncode}")
    return completed.stdout.strip() or "MediaMTX reloaded."
