"""HTTP and WebSocket reverse proxy to the internal Streamlit analytical workspace."""

from __future__ import annotations

import asyncio
import http.client
import os
from typing import Iterable

from starlette.requests import Request
from starlette.responses import Response
from starlette.websockets import WebSocket, WebSocketDisconnect
import websockets

HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)


def _get_internal_target() -> tuple[str, int]:
    host = os.environ.get("CHARGEMAP_INTERNAL_HOST", "127.0.0.1")
    port = int(os.environ.get("CHARGEMAP_INTERNAL_APP_PORT", "8501"))
    return host, port


def _filter_request_headers(headers: Iterable[tuple[str, str]], target_host: str, target_port: int) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in headers:
        kl = k.lower()
        if kl in HOP_BY_HOP_HEADERS:
            continue
        out[k] = v
    out["Host"] = f"{target_host}:{target_port}"
    return out


def _sync_http_forward(
    host: str,
    port: int,
    method: str,
    path_with_query: str,
    headers: dict[str, str],
    body: bytes,
) -> tuple[int, list[tuple[str, str]], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=60)
    try:
        conn.request(method, path_with_query, body=body if body else None, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = resp.getheaders()
        return resp.status, resp_headers, data
    finally:
        conn.close()


async def proxy_streamlit_http(request: Request) -> Response:
    """Reverse-proxy HTTP requests under /workspace to the internal Streamlit server."""
    host, port = _get_internal_target()
    path = request.url.path
    if "/_stcore/" in path and not path.startswith("/workspace/_stcore/"):
        path = "/workspace/_stcore/" + path.split("/_stcore/", 1)[1]
    if request.url.query:
        path = f"{path}?{request.url.query}"

    req_headers = _filter_request_headers(request.headers.items(), host, port)
    body = await request.body()

    try:
        status, raw_headers, data = await asyncio.to_thread(
            _sync_http_forward,
            host,
            port,
            request.method,
            path,
            req_headers,
            body,
        )
    except Exception as exc:
        return Response(
            content=f"Analytical workspace unavailable: {exc}",
            status_code=502,
            media_type="text/plain",
        )

    out_headers: dict[str, str] = {}
    for k, v in raw_headers:
        kl = k.lower()
        if kl in HOP_BY_HOP_HEADERS:
            continue
        if kl == "location":
            v = v.replace(f"http://{host}:{port}", "").replace(f"http://localhost:{port}", "")
        out_headers[k] = v

    return Response(content=data, status_code=status, headers=out_headers)


async def proxy_streamlit_ws(websocket: WebSocket) -> None:
    """Reverse-proxy WebSocket connections (e.g. /workspace/_stcore/stream) to Streamlit."""
    host, port = _get_internal_target()
    path = websocket.url.path
    if websocket.url.query:
        path = f"{path}?{websocket.url.query}"

    subprotocols = websocket.scope.get("subprotocols") or []
    await websocket.accept(subprotocol=subprotocols[0] if subprotocols else None)

    ws_url = f"ws://{host}:{port}{path}"
    extra_headers = {}
    if "cookie" in websocket.headers:
        extra_headers["Cookie"] = websocket.headers["cookie"]

    try:
        async with websockets.connect(
            ws_url,
            additional_headers=extra_headers if extra_headers else None,
            subprotocols=subprotocols if subprotocols else None,
            max_size=None,
        ) as upstream:

            async def client_to_upstream() -> None:
                try:
                    while True:
                        msg = await websocket.receive()
                        if msg["type"] == "websocket.disconnect":
                            break
                        if "text" in msg and msg["text"] is not None:
                            await upstream.send(msg["text"])
                        elif "bytes" in msg and msg["bytes"] is not None:
                            await upstream.send(msg["bytes"])
                except WebSocketDisconnect:
                    pass

            async def upstream_to_client() -> None:
                try:
                    async for msg in upstream:
                        if isinstance(msg, bytes):
                            await websocket.send_bytes(msg)
                        else:
                            await websocket.send_text(msg)
                except websockets.exceptions.ConnectionClosed:
                    pass

            done, pending = await asyncio.wait(
                [
                    asyncio.create_task(client_to_upstream()),
                    asyncio.create_task(upstream_to_client()),
                ],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except Exception:
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
