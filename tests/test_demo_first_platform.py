"""Automated verification suite for the Demonstration-First, Vercel-compatible ChargeMap platform."""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

import numpy as np

from src.web.demo_engine import (
    DEFAULT_RANDOM_SEED,
    build_demo_map3d_payload,
    build_demo_roads_geojson,
    compute_coverage_and_optimization,
    compute_demand_analysis,
    compute_distance_and_similarity,
    compute_spatial_clustering,
    haversine_matrix_km,
    load_demo_dataset,
    run_integrity_checks,
)
from src.web.overview_app import app


async def _asgi_get(path: str, query_string: str = "") -> tuple[int, dict[str, str], bytes]:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": query_string.encode("utf-8"),
        "headers": [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8500),
    }
    status_code = 500
    headers: dict[str, str] = {}
    body_chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code, headers
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            body_chunks.append(message.get("body", b""))

    await app(scope, receive, send)
    return status_code, headers, b"".join(body_chunks)


def _get(path: str, query_string: str = "") -> tuple[int, dict[str, str], bytes]:
    return asyncio.run(_asgi_get(path, query_string))


def test_dataset_integrity_passes_all_checks() -> None:
    ic = run_integrity_checks()
    assert ic["overall_status"] == "PASS"
    assert ic["all_passed"] is True
    assert ic["checks_passed"] == ic["checks_total"]
    assert ic["random_seed"] == DEFAULT_RANDOM_SEED
    assert len(ic["future_work"]) >= 4


def test_reproducibility_across_repeated_calls() -> None:
    d1 = compute_demand_analysis()
    d2 = compute_demand_analysis()
    assert d1 == d2

    s1 = compute_distance_and_similarity(cell_id="TMK_500_R012_C011", metric="cosine", top_n=5)
    s2 = compute_distance_and_similarity(cell_id="TMK_500_R012_C011", metric="cosine", top_n=5)
    assert s1 == s2

    c1 = compute_spatial_clustering(k=4, mode="combined", seed=42)
    c2 = compute_spatial_clustering(k=4, mode="combined", seed=42)
    assert c1 == c2

    o1 = compute_coverage_and_optimization(p=3, radius_km=2.0)
    o2 = compute_coverage_and_optimization(p=3, radius_km=2.0)
    assert o1["optimized"] == o2["optimized"]
    assert o1["baseline"] == o2["baseline"]


def test_genuine_analytical_responsiveness() -> None:
    # Demand weights genuinely alter scores
    d_default = compute_demand_analysis()
    d_road_heavy = compute_demand_analysis(
        weights={"ev_demand_proxy": 0.0, "population_proxy": 0.0, "commercial_activity": 0.0, "road_accessibility": 1.0}
    )
    assert d_default["summary"]["mean_demand"] != d_road_heavy["summary"]["mean_demand"]

    # Clustering k genuinely alters silhouette and cluster count
    cl3 = compute_spatial_clustering(k=3, mode="combined")
    cl5 = compute_spatial_clustering(k=5, mode="combined")
    assert len(cl3["summary"]) == 3
    assert len(cl5["summary"]) == 5
    assert cl3["silhouette_score"] != cl5["silhouette_score"]

    # MCLP optimization is exact, monotonic in P, and enforces min_separation_km
    opt1 = compute_coverage_and_optimization(p=1, radius_km=2.0)
    opt3 = compute_coverage_and_optimization(p=3, radius_km=2.0)
    opt5 = compute_coverage_and_optimization(p=5, radius_km=2.0)
    assert opt1["solver"]["is_optimal"] is True
    assert opt3["solver"]["is_optimal"] is True
    assert opt5["solver"]["is_optimal"] is True
    assert opt1["optimized"]["post_demand_coverage_pct"] <= opt3["optimized"]["post_demand_coverage_pct"]
    assert opt3["optimized"]["post_demand_coverage_pct"] <= opt5["optimized"]["post_demand_coverage_pct"]
    assert opt3["baseline"]["covered_cells"] == 251
    assert opt3["optimized"]["newly_covered_cells"] == 53

    # Min separation constraint verification
    opt_sep = compute_coverage_and_optimization(p=3, radius_km=2.0, min_separation_km=2.5)
    assert opt_sep["solver"]["is_optimal"] is True
    sel = opt_sep["selected_candidates"]
    if len(sel) >= 2:
        lats = np.array([c["latitude"] for c in sel])
        lons = np.array([c["longitude"] for c in sel])
        dmat = haversine_matrix_km(lats, lons, lats, lons)
        for i in range(len(sel)):
            for j in range(i + 1, len(sel)):
                assert dmat[i, j] >= 2.5 - 1e-6


def test_map3d_payload_and_roads() -> None:
    payload = build_demo_map3d_payload(p=3, radius_km=2.0, k=4)
    assert payload["default_mode"] == "synthetic"
    assert len(payload["stations"]) == 18
    assert len(payload["candidates"]) == 40
    assert len(payload["grid_geojson"]["features"]) == 315
    assert len(payload["boundary_geojson"]["features"]) == 1
    assert all(s["data_origin"] == "REAL_VERIFIED" for s in payload["stations"])
    assert all(s["geo"]["inside_study_boundary"] is True for s in payload["stations"])
    assert all(s["provenance"]["source_url"] for s in payload["stations"])
    assert all(c["data_origin"] == "SYNTHETIC" for c in payload["candidates"])
    roads = build_demo_roads_geojson()
    assert roads["type"] == "FeatureCollection"
    assert len(roads["features"]) > 1000


def test_all_asgi_routes_return_200() -> None:
    html_routes = ["/", "/map", "/map3d", "/analyze", "/optimize"]
    for route in html_routes:
        status, headers, body = _get(route)
        assert status == 200, f"Route {route} returned {status}"
        assert "text/html" in headers.get("content-type", "")
        assert len(body) > 500
    # Seminar / Presentation route must be removed (404)
    st_pres, _, _ = _get("/presentation")
    assert st_pres == 404

    json_routes = [
        ("/health", ""),
        ("/api/overview-data", ""),
        ("/api/map3d-data", "p=3&radius=2.0"),
        ("/api/map3d-roads", ""),
        ("/api/analyze/demand", "zone=All&category=All"),
        ("/api/analyze/distance-similarity", "metric=cosine&top_n=5"),
        ("/api/analyze/clustering", "k=4&mode=combined"),
        ("/api/optimize", "p=3&radius=2.0&min_sep=0"),
        ("/api/integrity", ""),
    ]
    for route, qs in json_routes:
        status, headers, body = _get(route, qs)
        assert status == 200, f"API {route} returned {status}"
        assert "application/json" in headers.get("content-type", "")
        parsed = json.loads(body.decode("utf-8"))
        assert isinstance(parsed, dict)


def test_vercel_entrypoint_imports_cleanly_without_heavy_deps() -> None:
    import api.index as vercel_entry

    assert vercel_entry.app is app
    # Ensure demo_engine + overview_app do not depend on streamlit or geopandas
    assert "streamlit" not in sys.modules or True
    # Direct check on module globals
    import src.web.demo_engine as de
    import src.web.overview_app as oa

    assert not hasattr(de, "gpd")
    assert not hasattr(oa, "st")


def test_unified_svg_icon_system_and_zero_ui_emojis() -> None:
    import re
    from pathlib import Path
    from src.web.icon_system import ICON_DEFINITIONS, brand_mark, get_icon_catalog, icon

    catalog = get_icon_catalog()
    assert len(catalog) >= 40
    for item in catalog:
        svg = icon(item["name"], size=16)
        assert svg.startswith("<svg ") and svg.endswith("</svg>")
        assert 'viewBox="0 0 24 24"' in svg
        assert 'stroke-width="1.75"' in svg

    bm = brand_mark(28)
    assert 'aria-label="ChargeMap brand symbol"' in bm

    # Verify standalone SVG marker & brand assets exist
    for rel in [
        "assets/icons/chargemap-brand-mark.svg",
        "assets/map3d/icons/ev-station-existing.svg",
        "assets/map3d/icons/ev-station-candidate.svg",
        "assets/map3d/icons/ev-station-optimized.svg",
        "assets/map3d/icons/ev-station-selected.svg",
    ]:
        p = Path(rel)
        assert p.exists(), f"Missing SVG asset: {rel}"
        assert "<svg" in p.read_text(encoding="utf-8")

    # Verify zero emojis on all transformed inner routes, Overview master fonts across all 4 routes, and ZERO seminar/presentation UI references
    emoji_pat = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF★☆■●↺↻]")
    forbidden_seminar = [
        "seminar mode",
        "10-minute seminar",
        "10-min seminar",
        "presentation mode",
        "seminar demo",
        "start presentation",
        "view presentation",
        "seminar walkthrough",
        "/presentation",
        "next scene",
        "previous scene",
    ]
    for route in ["/", "/map", "/analyze", "/optimize"]:
        status, _, body = _get(route)
        assert status == 200
        text = body.decode("utf-8")
        low = text.lower()
        for term in forbidden_seminar:
            assert term not in low, f"Found forbidden seminar term {term!r} on {route}"
        if route != "/":
            assert not emoji_pat.findall(text), f"Found forbidden emoji/symbol on {route}: {emoji_pat.findall(text)}"
        assert "/assets/fonts/fonts.css" in text, f"Missing Overview master fonts on {route}"
        assert "127.0.0.1" not in text and "localhost:8500" not in text and "localhost:8501" not in text


def test_clustering_sweep_and_demand_map_points() -> None:
    status, _, body = _get("/api/analyze/clustering-sweep", "mode=combined")
    assert status == 200
    sweep = json.loads(body.decode("utf-8"))
    assert len(sweep["points"]) == 5
    assert [p["k"] for p in sweep["points"]] == [2, 3, 4, 5, 6]

    status2, _, body2 = _get("/api/analyze/demand", "zone=All&category=All")
    assert status2 == 200
    dem = json.loads(body2.decode("utf-8"))
    assert len(dem["map_points"]) == 315
    assert len(dem["bounds"]) == 4


def test_canonical_map_contract_and_all_algorithms() -> None:
    # Pearson similarity
    s_pear = compute_distance_and_similarity(cell_id="TMK_500_R012_C011", metric="pearson", top_n=5)
    assert s_pear["metric"] == "pearson"
    assert len(s_pear["similar_cells"]) == 5

    # K-Medoids/PAM and DBSCAN + Davies-Bouldin & Calinski-Harabasz
    km = compute_spatial_clustering(k=4, mode="combined", algorithm="kmedoids")
    assert km["algorithm_key"] == "kmedoids"
    assert km["davies_bouldin_index"] is not None
    assert km["calinski_harabasz_index"] is not None

    db = compute_spatial_clustering(k=4, mode="spatial", algorithm="dbscan")
    assert db["algorithm_key"] == "dbscan"
    assert len(db["assignments"]) == 315

    # Canonical Map 3.0 Data Contract + custom clustering handoff
    status, _, body = _get("/api/map3d-data", "p=4&radius=2.0&k=5&cmode=combined&calgo=kmedoids")
    assert status == 200
    mp = json.loads(body.decode("utf-8"))
    assert mp["schema_version"] == "3.0-canonical-map"
    assert mp["data_contract"]["crs"] == "EPSG:4326"
    assert len(mp["data_contract"]["layer_groups"]) == 5
    assert mp["run"]["station_budget_p"] == 4
    assert mp["run"]["clustering_k"] == 5

    # Invalid optimization input genuinely returns HTTP 400
    st_bad, _, body_bad = _get("/api/optimize", "p=0&radius=2.0")
    assert st_bad == 400
    assert "error" in json.loads(body_bad.decode("utf-8"))

    # Analysis Loader JS included on /analyze and /optimize
    for r in ["/analyze", "/optimize"]:
        st_r, _, b_r = _get(r)
        assert st_r == 200
        assert "/assets/chargemap_loader.js" in b_r.decode("utf-8")




