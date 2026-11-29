"""Automated unit and API integration tests for the ChargeMap 3D EV Infrastructure Intelligence Map."""

from __future__ import annotations

import asyncio
import json

from src.web.map3d_data import NOT_AVAILABLE, build_map3d_payload, build_roads_geojson
from src.web.overview_app import (
    MAP3D_ASSETS_DIR,
    api_map3d_data,
    api_map3d_roads,
    api_overview_data,
    health,
    homepage,
    map3d_page,
)


def test_map3d_payload_structure_and_consistency() -> None:
    payload = build_map3d_payload()

    assert payload["schema_version"] == "1.0"
    assert payload["not_available_label"] == NOT_AVAILABLE
    assert payload["study_area"]["crs_storage"] == "EPSG:4326"
    assert payload["study_area"]["crs_metric"] == "EPSG:32643"
    assert len(payload["study_area"]["bounds"]) == 4

    stations = payload["stations"]
    candidates = payload["candidates"]
    assert len(stations) == 12
    assert len(candidates) == 40
    assert len({s["id"] for s in stations}) == len(stations)
    assert len({c["id"] for c in candidates}) == len(candidates)

    # Every station and candidate must be inside boundary and match its grid cell
    for st in stations:
        assert st["kind"] == "existing"
        assert st["data_origin"] == "SYNTHETIC"
        assert st["geo"]["inside_study_boundary"] is True
        assert st["geo"]["cell_match"] is True
        assert st["geo"]["cell"] is not None
        assert st["bi"]["cells_within_radius"] > 0
        assert len(st["bi"]["distance_bands"]) == 6
        assert len(st["nearby_stations"]) >= 1
        # Honesty: absent fields must never be fabricated
        assert st["basic"]["address"] is None
        assert st["basic"]["public_private"] is None
        assert st["basic"]["operational_status_verified"] is False
        assert st["infrastructure"]["charging_units"] is None
        assert st["infrastructure"]["connector_types"] is None
        assert st["infrastructure"]["availability"] is None

    for ca in candidates:
        assert ca["kind"] == "candidate"
        assert ca["geo"]["inside_study_boundary"] is True
        assert ca["geo"]["cell_match"] is True
        assert ca["land_feasibility"] == "UNKNOWN"
        assert ca["grid_feasibility"] == "UNKNOWN"

    # Zero mismatches against latest analysis run
    run = payload["run"]
    assert run is not None
    assert run["consistency"]["covering_count_mismatches"] == 0
    assert run["consistency"]["nearest_station_mismatches"] == 0
    assert run["consistency"]["station_ids_match_run"] is True
    assert run["covered_cells"] == 217
    assert run["total_cells"] == 315
    assert len(run["optimizer_selected_ids"]) == 3


def test_map3d_roads_geojson() -> None:
    roads = build_roads_geojson()
    assert roads is not None
    assert roads["type"] == "FeatureCollection"
    assert len(roads["features"]) > 1000


def test_starlette_map3d_and_regression_routes() -> None:
    # New 3D map endpoints
    r_html = asyncio.run(map3d_page(None))  # type: ignore[arg-type]
    assert r_html.status_code == 200
    body_html = r_html.body.decode("utf-8")
    assert "maplibre-gl.js" in body_html
    assert "fallback2d.js" in body_html

    r_data = asyncio.run(api_map3d_data(None))  # type: ignore[arg-type]
    assert r_data.status_code == 200
    data = json.loads(r_data.body.decode("utf-8"))
    assert len(data["stations"]) == 18
    assert len(data["candidates"]) == 40

    r_roads = asyncio.run(api_map3d_roads(None))  # type: ignore[arg-type]
    assert r_roads.status_code == 200
    assert json.loads(r_roads.body.decode("utf-8"))["type"] == "FeatureCollection"

    svg_path = MAP3D_ASSETS_DIR / "icons" / "ev-station-existing.svg"
    assert svg_path.exists() and "<svg" in svg_path.read_text(encoding="utf-8")

    # Existing overview endpoints preserved
    assert asyncio.run(health(None)).status_code == 200  # type: ignore[arg-type]
    assert asyncio.run(homepage(None)).status_code == 200  # type: ignore[arg-type]
    assert asyncio.run(api_overview_data(None)).status_code == 200  # type: ignore[arg-type]
