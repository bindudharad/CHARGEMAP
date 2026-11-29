"""Tests for ChargeMap Cinematic Overview metrics, dark-cyan HTML/CSS, ASGI web server, and Streamlit gateway."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.visualization.overview_metrics import collect_overview_payload
from src.visualization.overview_renderer import OVERVIEW_ASSETS_DIR, build_overview_html
from src.web.overview_app import overview_app

PROJECT_ROOT = Path(__file__).resolve().parents[1]


async def _asgi_get(app, path: str) -> tuple[int, dict[str, str], bytes]:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    sent: list[dict] = []
    req_sent = False
    done_event = asyncio.Event()

    async def receive():
        nonlocal req_sent
        if not req_sent:
            req_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await done_event.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)
        if message.get("type") == "http.response.body" and not message.get("more_body", False):
            done_event.set()

    await asyncio.wait_for(app(scope, receive, send), timeout=5.0)
    status = 500
    headers: dict[str, str] = {}
    body = bytearray()
    for msg in sent:
        if msg["type"] == "http.response.start":
            status = int(msg["status"])
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in msg.get("headers", [])}
        elif msg["type"] == "http.response.body":
            body.extend(msg.get("body", b""))
    return status, headers, bytes(body)


def test_overview_payload_uses_real_project_data() -> None:
    payload = collect_overview_payload()
    m = payload["metrics"]

    assert m["boundary_status"] == "VERIFIED_OFFICIAL_GIS"
    assert m["grid_cells"] == 315
    assert m["demand_records"] == 315
    assert m["synthetic_stations"] == 12
    assert m["candidate_sites"] == 40
    assert m["road_segments"] > 0
    assert m["underserved_cells"] is None
    assert m["demand_weighted_coverage_pct"] is None
    assert payload["distance_sample"]["is_real_calculation"] is True
    assert payload["similarity_sample"]["is_real_calculation"] is True
    assert len(payload["zone_breakdown"]) > 0


def test_overview_dark_theme_scenes_and_no_safeher_copy() -> None:
    html_doc = build_overview_html(inline_assets=True)
    css_text = (OVERVIEW_ASSETS_DIR / "overview.css").read_text(encoding="utf-8")

    # Dark cyan theme tokens
    assert "--bg: #030507;" in css_text
    assert "--cyan: #00e5ff;" in css_text
    assert "Barlow Condensed" in css_text

    # Required scenes & capability labels
    assert "FIND THE" in html_doc
    assert "MEASURE THE" in html_doc
    assert "PLACE CHARGERS" in html_doc
    assert "Geographic Intelligence" in html_doc
    assert "EV Demand Analysis" in html_doc
    assert "Distance and Similarity Measures" in html_doc
    assert "Spatial Clustering" in html_doc
    assert "Optimal Charger Placement" in html_doc
    assert "Define the Study Area" in html_doc
    assert "Optimize Charging Locations" in html_doc
    assert "DISTANCE IS NOT" in html_doc
    assert "ACCESSIBILITY." in html_doc
    assert "CONCEPTUAL 3D EV NETWORK" in html_doc
    assert "window.__CHARGEMAP_DATA__" in html_doc

    # No SafeHER branding or light generic residue
    assert "SafeHER" not in html_doc
    assert "safeher" not in html_doc


def test_overview_asgi_server_routes_and_assets() -> None:
    status_root, headers_root, body_root = asyncio.run(_asgi_get(overview_app, "/"))
    assert status_root == 200
    assert "text/html" in headers_root.get("content-type", "")
    html_text = body_root.decode("utf-8")
    assert "/assets/ev_hero.css" in html_text
    assert "/assets/ev_hero.js" in html_text
    assert "/assets/fonts/fonts.css" in html_text

    status_api, _, body_api = asyncio.run(_asgi_get(overview_app, "/api/overview-data"))
    assert status_api == 200
    data = json.loads(body_api.decode("utf-8"))
    assert data["study_area"]["total_cells"] == 315

    status_health, _, body_health = asyncio.run(_asgi_get(overview_app, "/health"))
    assert status_health == 200
    assert json.loads(body_health.decode("utf-8"))["status"] == "ok"

    status_css, _, _ = asyncio.run(_asgi_get(overview_app, "/assets/ev_hero.css"))
    assert status_css == 200

    status_js, _, _ = asyncio.run(_asgi_get(overview_app, "/assets/ev_hero.js"))
    assert status_js == 200

    status_fonts, _, _ = asyncio.run(_asgi_get(overview_app, "/assets/fonts/fonts.css"))
    assert status_fonts == 200


def test_overview_page_renders_in_streamlit() -> None:
    at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "01_Overview.py"), default_timeout=25)
    at.run()
    assert not at.exception
    metric_values = [m.value for m in at.metric]
    assert "Generated" in metric_values
    assert "315" in metric_values
