"""Unified launcher for the ChargeMap Demonstration Platform (local & Vercel-compatible)."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import webbrowser

import uvicorn

from src.web.overview_app import overview_app


def _is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch ChargeMap Unified Demonstration Platform.")
    parser.add_argument("--port", "--overview-port", dest="port", type=int, default=8500, help="Port for ChargeMap web server.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host.")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the browser.")
    args = parser.parse_args()

    if _is_port_in_use(args.host, args.port):
        print(
            f"\n[ChargeMap] Port {args.port} on {args.host} is already in use. "
            f"Stop the existing server process or pass --port <port>.\n",
            file=sys.stderr,
        )
        sys.exit(1)

    os.environ["CHARGEMAP_OVERVIEW_PORT"] = str(args.port)
    url = f"http://{args.host}:{args.port}"
    print(f"\nChargeMap Demonstration Platform : {url}")
    print(f"  - Overview          : {url}/")
    print(f"  - 3D Map & BI       : {url}/map")
    print(f"  - Analytics Studio  : {url}/analyze")
    print(f"  - MCLP Optimization : {url}/optimize\n")

    if not args.no_browser:
        webbrowser.open(url)

    uvicorn.run(overview_app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
