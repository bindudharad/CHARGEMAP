"""Unified, Vercel-compatible Starlette ASGI application for ChargeMap Demonstration Platform.

Serves all pages and genuine analytical JSON APIs using ONLY lightweight Python dependencies
(Starlette + NumPy + SciPy) — zero Streamlit or GeoPandas runtime required.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from src.web.demo_engine import (
    DEFAULT_CLUSTERING_K,
    DEFAULT_COVERAGE_RADIUS_KM,
    DEFAULT_DEMAND_WEIGHTS,
    DEFAULT_STATION_BUDGET_P,
    build_demo_map3d_payload,
    build_demo_roads_geojson,
    compute_coverage_and_optimization,
    compute_demand_analysis,
    compute_distance_and_similarity,
    compute_spatial_clustering,
    load_demo_dataset,
    run_integrity_checks,
)
from src.web.demo_pages import (
    build_demo_analyze_html,
    build_demo_optimize_html,
    build_demo_overview_html,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = PROJECT_ROOT / "assets"
OVERVIEW_ASSETS_DIR = ASSETS_DIR / "overview"
MAP3D_ASSETS_DIR = ASSETS_DIR / "map3d"


def _qp_int(request: Request, name: str, default: int) -> int:
    try:
        val = request.query_params.get(name)
        return int(float(val)) if val is not None and val != "" else default
    except (TypeError, ValueError):
        return default


def _qp_float(request: Request, name: str, default: float) -> float:
    try:
        val = request.query_params.get(name)
        return float(val) if val is not None and val != "" else default
    except (TypeError, ValueError):
        return default


_FROZEN_OVERVIEW_HTML_CACHE: str | None = None


def _build_frozen_overview_html() -> str:
    """Assemble the exact approved, design-frozen ChargeMap Cinematic Overview HTML."""
    global _FROZEN_OVERVIEW_HTML_CACHE
    if _FROZEN_OVERVIEW_HTML_CACHE is not None:
        return _FROZEN_OVERVIEW_HTML_CACHE

    from src.visualization.overview_metrics import collect_overview_payload
    from src.visualization.overview_sections import build_overview_body_html

    payload = collect_overview_payload()
    payload["routes"] = {
        "overview": "/",
        "app_home": "/map",
        "infrastructure_map": "/map",
        "ev_demand": "/analyze?tab=demand",
        "distance_similarity": "/analyze?tab=similarity",
        "spatial_clustering": "/analyze?tab=clustering",
        "charging_coverage": "/optimize",
        "optimal_location": "/optimize",
        "integrated_analysis": "/analyze",
        "data_quality": "/analyze?tab=integrity",
    }
    safe_json = json.dumps(payload).replace("</", "<\\/")
    body_html = build_overview_body_html(payload)

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="theme-color" content="#030507" />
<title>ChargeMap — Find the Demand. Measure the Distance. Place Chargers Smarter.</title>
<link rel="stylesheet" href="/assets/fonts/fonts.css" />
<link rel="stylesheet" href="/assets/vendor/leaflet.css" />
<link rel="stylesheet" href="/assets/overview.css" />
</head>
<body>
{body_html}
<script>window.__CHARGEMAP_DATA__ = {safe_json};</script>
<script src="/assets/vendor/three.min.js"></script>
<script src="/assets/vendor/gsap.min.js"></script>
<script src="/assets/vendor/ScrollTrigger.min.js"></script>
<script src="/assets/vendor/lenis.min.js"></script>
<script src="/assets/vendor/leaflet.js"></script>
<script src="/assets/hero_scene.js"></script>
<script src="/assets/gallery.js"></script>
<script src="/assets/map_preview.js"></script>
<script src="/assets/scroll_animations.js"></script>
</body>
</html>"""
    _FROZEN_OVERVIEW_HTML_CACHE = html_doc
    return html_doc


async def homepage(_request: Request) -> HTMLResponse:
    """Serve the redesigned ChargeMap Premium EV Hero Overview."""
    ds = load_demo_dataset()
    integrity = run_integrity_checks()
    demand = compute_demand_analysis()
    clustering = compute_spatial_clustering()
    optimization = compute_coverage_and_optimization()
    study_area = {
        "name": ds["boundary_meta"].get("boundary_name", "Tumakuru City Corporation (Tumkur CC)"),
        "area_sqkm": ds["total_area_sqkm"],
        "total_cells": len(ds["cells"]),
        "station_count": len(ds["stations"]),
        "candidate_count": len(ds["candidates"]),
    }
    html_doc = build_demo_overview_html(
        integrity=integrity,
        demand=demand,
        clustering=clustering,
        optimization=optimization,
        study_area=study_area,
    )
    return HTMLResponse(html_doc)


async def map3d_page(_request: Request) -> HTMLResponse:
    """Serve the full-viewport 3D EV Infrastructure Intelligence Map."""
    html_path = MAP3D_ASSETS_DIR / "map3d.html"
    if not html_path.exists():
        return HTMLResponse("<h1>3D Map assets not found</h1>", status_code=500)
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


async def analyze_page(_request: Request) -> HTMLResponse:
    """Serve the interactive 4-tab Analytical Studio."""
    return HTMLResponse(build_demo_analyze_html())


async def optimize_page(_request: Request) -> HTMLResponse:
    """Serve the interactive Coverage & MCLP Location Optimization Studio."""
    return HTMLResponse(build_demo_optimize_html())


async def api_overview_data(_request: Request) -> JSONResponse:
    """Serve live overview summary metrics as JSON."""
    ds = load_demo_dataset()
    return JSONResponse({
        "study_area": {
            "name": ds["boundary_meta"].get("boundary_name", "Tumakuru City Corporation (Tumkur CC)"),
            "area_sqkm": ds["total_area_sqkm"],
            "total_cells": len(ds["cells"]),
            "station_count": len(ds["stations"]),
            "candidate_count": len(ds["candidates"]),
            "verification_status": ds["boundary_meta"].get("verification_status"),
        },
        "integrity": run_integrity_checks(),
        "demand": compute_demand_analysis()["summary"],
        "clustering": {
            k: v for k, v in compute_spatial_clustering().items() if k != "assignments"
        },
        "optimization": {
            k: v for k, v in compute_coverage_and_optimization().items() if k != "spatial_preview"
        },
    })


async def api_map3d_data(request: Request) -> JSONResponse:
    """Serve live 3D map geospatial, clustering, coverage, optimization, and station BI payload."""
    p = _qp_int(request, "p", DEFAULT_STATION_BUDGET_P)
    radius_km = _qp_float(request, "radius", DEFAULT_COVERAGE_RADIUS_KM)
    min_sep = _qp_float(request, "min_sep", 0.0)
    k = _qp_int(request, "k", DEFAULT_CLUSTERING_K)
    cmode = request.query_params.get("cmode") or "combined"
    calgo = request.query_params.get("calgo") or "kmeans"
    payload = build_demo_map3d_payload(
        p=p, radius_km=radius_km, min_separation_km=min_sep, k=k, cmode=cmode, calgo=calgo
    )
    return JSONResponse(payload)


async def api_map3d_roads(_request: Request) -> JSONResponse:
    """Serve cached OSM road network GeoJSON (verified geographical context)."""
    return JSONResponse(build_demo_roads_geojson())


async def api_analyze_demand(request: Request) -> JSONResponse:
    """Serve live weighted EV demand analysis."""
    weights = {
        "ev_demand_proxy": _qp_float(request, "w_ev", DEFAULT_DEMAND_WEIGHTS["ev_demand_proxy"]),
        "population_proxy": _qp_float(request, "w_pop", DEFAULT_DEMAND_WEIGHTS["population_proxy"]),
        "commercial_activity": _qp_float(request, "w_com", DEFAULT_DEMAND_WEIGHTS["commercial_activity"]),
        "road_accessibility": _qp_float(request, "w_rd", DEFAULT_DEMAND_WEIGHTS["road_accessibility"]),
    }
    zone = request.query_params.get("zone") or "All"
    category = request.query_params.get("category") or "All"
    return JSONResponse(compute_demand_analysis(weights=weights, zone_filter=zone, category_filter=category))


async def api_analyze_distance_similarity(request: Request) -> JSONResponse:
    """Serve live Haversine distance and z-score feature similarity for a selected cell."""
    cell_id = request.query_params.get("cell_id") or None
    metric = request.query_params.get("metric") or "cosine"
    top_n = _qp_int(request, "top_n", 8)
    return JSONResponse(compute_distance_and_similarity(cell_id=cell_id, metric=metric, top_n=top_n))


async def api_analyze_clustering(request: Request) -> JSONResponse:
    """Serve live deterministic spatial/demand clustering (K-Means++, K-Medoids/PAM, DBSCAN)."""
    k = _qp_int(request, "k", DEFAULT_CLUSTERING_K)
    mode = request.query_params.get("mode") or "combined"
    algo = request.query_params.get("algo") or "kmeans"
    return JSONResponse(compute_spatial_clustering(k=k, mode=mode, algorithm=algo))


async def api_analyze_clustering_sweep(request: Request) -> JSONResponse:
    """Compute genuine Elbow (inertia) and Silhouette sweep for k=2..6."""
    mode = request.query_params.get("mode") or "combined"
    points = []
    for k_val in range(2, 7):
        res = compute_spatial_clustering(k=k_val, mode=mode)
        points.append({
            "k": k_val,
            "inertia": res["inertia"],
            "silhouette": res["silhouette_score"],
        })
    return JSONResponse({"mode": mode, "points": points})


async def api_optimize(request: Request) -> JSONResponse:
    """Serve live baseline coverage and exact SciPy HiGHS MILP MCLP optimization."""
    p = _qp_int(request, "p", DEFAULT_STATION_BUDGET_P)
    radius_km = _qp_float(request, "radius", DEFAULT_COVERAGE_RADIUS_KM)
    min_sep = _qp_float(request, "min_sep", 0.0)
    if p < 1 or p > 40:
        return JSONResponse({"error": f"Invalid station budget p={p}; must be between 1 and 40."}, status_code=400)
    if radius_km <= 0.0 or radius_km > 10.0:
        return JSONResponse({"error": f"Invalid coverage radius={radius_km}; must be > 0 and <= 10 km."}, status_code=400)
    return JSONResponse(compute_coverage_and_optimization(p=p, radius_km=radius_km, min_separation_km=min_sep))


async def api_integrity(_request: Request) -> JSONResponse:
    """Serve live dataset integrity verification and Future Work documentation."""
    return JSONResponse(run_integrity_checks())


async def health(_request: Request) -> JSONResponse:
    """Health check endpoint."""
    integrity = run_integrity_checks()
    return JSONResponse({
        "status": "ok",
        "service": "chargemap-demo",
        "dataset_integrity": integrity["overall_status"],
        "scenario_id": integrity["scenario_id"],
    })


def create_overview_app() -> Starlette:
    """Create the unified, Vercel-compatible Starlette ASGI app."""
    routes = [
        Route("/", endpoint=homepage, methods=["GET"]),
        Route("/map", endpoint=map3d_page, methods=["GET"]),
        Route("/map3d", endpoint=map3d_page, methods=["GET"]),
        Route("/analyze", endpoint=analyze_page, methods=["GET"]),
        Route("/optimize", endpoint=optimize_page, methods=["GET"]),
        Route("/api/overview-data", endpoint=api_overview_data, methods=["GET"]),
        Route("/api/map3d-data", endpoint=api_map3d_data, methods=["GET"]),
        Route("/api/map3d-roads", endpoint=api_map3d_roads, methods=["GET"]),
        Route("/api/analyze/demand", endpoint=api_analyze_demand, methods=["GET"]),
        Route("/api/analyze/distance-similarity", endpoint=api_analyze_distance_similarity, methods=["GET"]),
        Route("/api/analyze/clustering", endpoint=api_analyze_clustering, methods=["GET"]),
        Route("/api/analyze/clustering-sweep", endpoint=api_analyze_clustering_sweep, methods=["GET"]),
        Route("/api/optimize", endpoint=api_optimize, methods=["GET"]),
        Route("/api/integrity", endpoint=api_integrity, methods=["GET"]),
        Route("/health", endpoint=health, methods=["GET"]),
        Mount("/assets", app=StaticFiles(directory=str(OVERVIEW_ASSETS_DIR)), name="assets"),
        Mount("/map3d-assets", app=StaticFiles(directory=str(MAP3D_ASSETS_DIR)), name="map3d-assets"),
    ]
    return Starlette(debug=False, routes=routes)


overview_app = create_overview_app()
app = overview_app  # Standard ASGI alias for Vercel & Uvicorn

_SERVER_THREAD: threading.Thread | None = None
_SERVER_LOCK = threading.Lock()


def is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex((host, port)) == 0


def ensure_overview_server_running(host: str = "127.0.0.1", port: int = 8500) -> str:
    """Start the unified web server in a background daemon thread if not running."""
    import uvicorn

    global _SERVER_THREAD
    if is_port_open(host, port):
        return f"http://{host}:{port}"

    with _SERVER_LOCK:
        if _SERVER_THREAD is None or not _SERVER_THREAD.is_alive():
            config = uvicorn.Config(overview_app, host=host, port=port, log_level="warning")
            server = uvicorn.Server(config)
            _SERVER_THREAD = threading.Thread(target=server.run, daemon=True, name="chargemap-web")
            _SERVER_THREAD.start()
            for _ in range(25):
                if is_port_open(host, port):
                    break
                time.sleep(0.1)

    return f"http://{host}:{port}"


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("CHARGEMAP_OVERVIEW_PORT", "8500"))
    host = os.environ.get("CHARGEMAP_OVERVIEW_HOST", "127.0.0.1")
    uvicorn.run(overview_app, host=host, port=port, log_level="info")
