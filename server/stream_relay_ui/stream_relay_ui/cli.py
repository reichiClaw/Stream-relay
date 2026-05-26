from __future__ import annotations

import argparse
import json
import sys

from .config import RelaySettings, load_settings, model_dump, render_mediamtx_config, restart_mediamtx, save_settings, write_mediamtx_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage stream relay settings and MediaMTX config.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("render", help="Render MediaMTX config from the current settings file.")
    subparsers.add_parser("restart", help="Restart or reload the MediaMTX systemd service.")
    subparsers.add_parser("show", help="Print current settings as JSON.")
    subparsers.add_parser("show-mediamtx", help="Print rendered MediaMTX config as JSON.")
    init_parser = subparsers.add_parser("init", help="Create settings and MediaMTX config if missing.")
    init_parser.add_argument("--server-host", default=None)
    init_parser.add_argument("--stream-path", default=None)
    init_parser.add_argument("--publisher-user", default=None)
    init_parser.add_argument("--publisher-password", default=None)

    args = parser.parse_args(argv)

    if args.command == "render":
        write_mediamtx_config(load_settings())
        print("Rendered MediaMTX configuration.")
        return 0

    if args.command == "restart":
        print(restart_mediamtx())
        return 0

    if args.command == "show":
        print(json.dumps(model_dump(load_settings()), indent=2))
        return 0

    if args.command == "show-mediamtx":
        print(json.dumps(render_mediamtx_config(load_settings()), indent=2))
        return 0

    if args.command == "init":
        settings = load_settings()
        updates = {
            "server_host": args.server_host,
            "stream_path": args.stream_path,
            "publisher_user": args.publisher_user,
            "publisher_password": args.publisher_password,
        }
        settings = RelaySettings(**{**model_dump(settings), **{key: value for key, value in updates.items() if value}})
        save_settings(settings)
        write_mediamtx_config(settings)
        print("Initialized stream relay settings and MediaMTX config.")
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
