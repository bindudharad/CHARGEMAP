"""Verification tests for the 18 geographically fixed BEE-listed Tumakuru stations."""

from __future__ import annotations

import asyncio
import csv
import json
from pathlib import Path

from shapely.geometry import Point, shape

from src.web.demo_engine import PROJECT_ROOT, build_demo_map3d_payload
from src.web.overview_app import api_map3d_data, map3d_page

VERIFIED_CSV = PROJECT_ROOT / "data" / "processed" / "real_world" / "charging_stations" / "tumakuru_verified_stations.csv"
BOUNDARY_GEOJSON = PROJECT_ROOT / "data" / "processed" / "boundaries" / "study_area.geojson"


def test_verified_csv_has_18_unique_stations_inside_boundary() -> None:
    assert VERIFIED_CSV.exists()
    with VERIFIED_CSV.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    assert len(rows) == 18
    ids = [r["station_id"] for r in rows]
    assert len(set(ids)) == 18
    assert all(sid.startswith("BEE_SITE_") for sid in ids)
    assert all(r["data_origin"] == "REAL_VERIFIED" for r in rows)

    boundary_data = json.loads(BOUNDARY_GEOJSON.read_text(encoding="utf-8"))
    poly = shape(boundary_data["features"][0]["geometry"])
    for r in rows:
        pt = Point(float(r["longitude"]), float(r["latitude"]))
        assert poly.contains(pt), f"{r['station_id']} fell outside Tumakuru boundary"


def test_map3d_api_returns_exact_18_bee_stations_and_40_separate_candidates() -> None:
    with VERIFIED_CSV.open("r", encoding="utf-8-sig", newline="") as fh:
        csv_by_id = {r["station_id"]: r for r in csv.DictReader(fh)}

    resp = asyncio.run(api_map3d_data(None))
    assert resp.status_code == 200
    payload = json.loads(resp.body.decode("utf-8"))

    stations = payload["stations"]
    candidates = payload["candidates"]
    assert len(stations) == 18
    assert len(candidates) == 40

    # No legacy synthetic station markers in existing stations
    assert all(s["data_origin"] == "REAL_VERIFIED" for s in stations)
    assert all(not s["id"].startswith("SYN_STN_") for s in stations)

    # Exact coordinate match with authoritative CSV
    for st in stations:
        src = csv_by_id[st["id"]]
        assert abs(st["latitude"] - round(float(src["latitude"]), 6)) < 1e-6
        assert abs(st["longitude"] - round(float(src["longitude"]), 6)) < 1e-6

    # Candidates remain strictly separate
    assert all(c["data_origin"] == "SYNTHETIC" for c in candidates)
    assert all(c["id"].startswith("SYN_CAND_") for c in candidates)


def test_map3d_assets_include_fit_all_directory_and_basemap_controls() -> None:
    html = asyncio.run(map3d_page(None)).body.decode("utf-8")  # type: ignore[arg-type]
    assert 'id="btnFitAllStations"' in html
    assert 'id="btnStationDirectory"' in html
    assert 'id="btnBasemapLight"' in html
    assert 'id="btnBasemapDark"' in html
    assert 'id="btnToggleLabels"' in html

    js_text = (PROJECT_ROOT / "assets" / "map3d" / "map3d.js").read_text(encoding="utf-8")
    assert "getMarkerAudit" in js_text
    assert "fitAllStations" in js_text
    assert "setBasemapTheme" in js_text
    assert "applyLabelCollisionAvoidance" in js_text
