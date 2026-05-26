from __future__ import annotations

import os
import secrets
from typing import Annotated

import httpx
from pydantic import ValidationError
from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import RelaySettings, apply_settings, load_settings, model_dump, restart_mediamtx, write_mediamtx_config


BASE_DIR = os.path.dirname(__file__)
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
security = HTTPBasic()

app = FastAPI(title="Stream Relay Settings", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


def require_auth(credentials: Annotated[HTTPBasicCredentials, Depends(security)]) -> str:
    expected_user = os.environ.get("STREAM_RELAY_ADMIN_USER", "admin")
    expected_password = os.environ.get("STREAM_RELAY_ADMIN_PASSWORD", "admin")
    valid_user = secrets.compare_digest(credentials.username, expected_user)
    valid_password = secrets.compare_digest(credentials.password, expected_password)
    if not (valid_user and valid_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


def checkbox(value: str | None) -> bool:
    return value in {"on", "true", "1", "yes"}


async def mediamtx_status() -> dict[str, object]:
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get("http://127.0.0.1:9997/v3/paths/list")
            response.raise_for_status()
            return {"ok": True, "paths": response.json()}
    except Exception as exc:  # pragma: no cover - depends on local service
        return {"ok": False, "error": str(exc)}


def form_settings(
    current: RelaySettings,
    server_host: str,
    stream_path: str,
    publisher_user: str,
    publisher_password: str,
    allow_anonymous_playback: str | None,
    enable_rtmp: str | None,
    enable_rtsp: str | None,
    enable_hls: str | None,
    enable_webrtc: str | None,
    rtmp_port: int,
    rtsp_port: int,
    hls_port: int,
    webrtc_port: int,
    webrtc_udp_port: int,
    source_url: str,
    source_on_demand: str | None,
    webrtc_additional_hosts: str,
) -> RelaySettings:
    hosts = [line.strip() for line in webrtc_additional_hosts.splitlines() if line.strip()]
    return RelaySettings(
        server_host=server_host,
        stream_path=stream_path,
        publisher_user=publisher_user,
        publisher_password=publisher_password or current.publisher_password,
        allow_anonymous_playback=checkbox(allow_anonymous_playback),
        enable_rtmp=checkbox(enable_rtmp),
        enable_rtsp=checkbox(enable_rtsp),
        enable_hls=checkbox(enable_hls),
        enable_webrtc=checkbox(enable_webrtc),
        rtmp_port=rtmp_port,
        rtsp_port=rtsp_port,
        hls_port=hls_port,
        webrtc_port=webrtc_port,
        webrtc_udp_port=webrtc_udp_port,
        source_url=source_url,
        source_on_demand=checkbox(source_on_demand),
        webrtc_additional_hosts=hosts,
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request, username: Annotated[str, Depends(require_auth)], saved: str | None = None) -> HTMLResponse:
    settings = load_settings()
    status_info = await mediamtx_status()
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "username": username,
            "settings": settings,
            "saved": saved,
            "status": status_info,
            "webrtc_additional_hosts_text": "\n".join(settings.webrtc_additional_hosts),
        },
    )


@app.post("/settings")
async def update_settings(
    request: Request,
    username: Annotated[str, Depends(require_auth)],
    server_host: Annotated[str, Form()],
    stream_path: Annotated[str, Form()],
    publisher_user: Annotated[str, Form()],
    publisher_password: Annotated[str, Form()] = "",
    allow_anonymous_playback: Annotated[str | None, Form()] = None,
    enable_rtmp: Annotated[str | None, Form()] = None,
    enable_rtsp: Annotated[str | None, Form()] = None,
    enable_hls: Annotated[str | None, Form()] = None,
    enable_webrtc: Annotated[str | None, Form()] = None,
    rtmp_port: Annotated[int, Form()] = 1935,
    rtsp_port: Annotated[int, Form()] = 8554,
    hls_port: Annotated[int, Form()] = 8888,
    webrtc_port: Annotated[int, Form()] = 8889,
    webrtc_udp_port: Annotated[int, Form()] = 8189,
    source_url: Annotated[str, Form()] = "",
    source_on_demand: Annotated[str | None, Form()] = None,
    webrtc_additional_hosts: Annotated[str, Form()] = "",
) -> RedirectResponse:
    current = load_settings()
    try:
        settings = form_settings(
            current,
            server_host,
            stream_path,
            publisher_user,
            publisher_password,
            allow_anonymous_playback,
            enable_rtmp,
            enable_rtsp,
            enable_hls,
            enable_webrtc,
            rtmp_port,
            rtsp_port,
            hls_port,
            webrtc_port,
            webrtc_udp_port,
            source_url,
            source_on_demand,
            webrtc_additional_hosts,
        )
        apply_settings(settings, restart=True)
    except (ValidationError, RuntimeError, ValueError) as exc:
        return templates.TemplateResponse(
            "index.html",
            {
                "request": request,
                "username": username,
                "settings": current,
                "saved": None,
                "status": {"ok": False, "error": str(exc)},
                "webrtc_additional_hosts_text": "\n".join(current.webrtc_additional_hosts),
            },
            status_code=400,
        )
    return RedirectResponse("/?saved=1", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/restart")
async def restart(username: Annotated[str, Depends(require_auth)]) -> RedirectResponse:
    restart_mediamtx()
    return RedirectResponse("/?saved=restarted", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/render")
async def render(username: Annotated[str, Depends(require_auth)]) -> RedirectResponse:
    write_mediamtx_config(load_settings())
    return RedirectResponse("/?saved=rendered", status_code=status.HTTP_303_SEE_OTHER)


@app.get("/api/settings")
async def api_settings(username: Annotated[str, Depends(require_auth)]) -> JSONResponse:
    settings = load_settings()
    data = model_dump(settings)
    data["urls"] = {
        "rtmp": settings.rtmp_url,
        "rtsp": settings.rtsp_url,
        "hls": settings.hls_url,
        "hlsPage": settings.hls_page_url,
        "webrtcPage": settings.webrtc_page_url,
        "obsServer": settings.obs_server,
        "obsStreamKey": settings.obs_stream_key,
    }
    return JSONResponse(data)


@app.get("/api/status")
async def api_status(username: Annotated[str, Depends(require_auth)]) -> JSONResponse:
    return JSONResponse(await mediamtx_status())


@app.get("/player-config.json")
async def player_config(username: Annotated[str, Depends(require_auth)]) -> JSONResponse:
    settings = load_settings()
    return JSONResponse(
        {
            "streamName": settings.stream_path,
            "relayBase": f"http://{settings.server_host}",
            "preferredMode": "hls",
            "hlsUrl": settings.hls_url,
            "webrtcPageUrl": settings.webrtc_page_url,
            "rtspUrl": settings.rtsp_url,
        }
    )


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
