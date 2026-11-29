"""Automated unit & API tests for Real-World 3D Map integration (Modes A, B, and C)."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pandas as pd

from src.utils.config import DATA_DIR
from src.web.map3d_data import build_map3d_payload
from src.web.overview_app import api_map3d_data, map3d_page


def test_real_locations_mode_a_validates_all_bee_municipal_stations() -> None:
    bee_csv = DATA_DIR / "processed" / "real_world" / "charging_stations" / "tumakuru_bee_sites_municipal.csv"
    expected_count = len(pd.read_csv(bee_csv))

    mode_a = build_map3d_payload("real_locations")
    assert mode_a["data_mode"] == "real_locations"
    assert len(mode_a["stations"]) == expected_count
    assert expected_count >= 18
    assert len(mode_a["candidates"]) == 0
    assert mode_a["availability"]["demand"] is False
    assert mode_a["availability"]["optimization"] is False
    assert mode_a["availability"]["clusters"] is False

    ids = [s["id"] for s in mode_a["stations"]]
    assert len(set(ids)) == expected_count

    flagged_dup_count = 0
    for st in mode_a["stations"]:
        assert st["data_origin"] == "REAL_BEE_SNAPSHOT"
        assert st["marker_style"] in {"bee_existing", "verified_operational"}
        assert st["geo"]["inside_study_boundary"] is True
        assert st["geo"]["cell"] is not None
        assert st["basic"]["operational_status_verified"] is False
        assert "unverified" in st["basic"]["operational_status_display"].lower()
        assert st["basic"]["source_date"] == "2025-10-26"
        assert st["basic"]["days_since_snapshot"] >= 0
        assert st["infrastructure"]["availability"] is None
        assert st["infrastructure"]["observed_sessions"] is None
        assert st["bi"]["cells_within_radius"] > 0
        assert st["bi"]["unique_cells"] + st["bi"]["shared_cells"] == st["bi"]["cells_within_radius"]
        assert len(st["nearby_stations"]) >= 1
        if st["basic"]["duplicate_review_notes"]:
            flagged_dup_count += 1

    assert flagged_dup_count >= 1


def test_real_modelled_mode_b_has_strict_provenance_and_no_synthetic_mix() -> None:
    mode_b = build_map3d_payload("real_modelled")
    assert mode_b["data_mode"] == "real_modelled"
    assert "MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS" in mode_b["provenance_banner"]
    assert "MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS" in mode_b["demand_disclaimer"]
    assert mode_b["availability"]["demand"] is True
    assert mode_b["availability"]["optimization"] is False
    assert mode_b["run"]["covered_cells"] == 251
    assert mode_b["run"]["total_cells"] == 315
    assert all(s["data_origin"] == "REAL_BEE_SNAPSHOT" for s in mode_b["stations"])
    # Grid cells carry real WorldPop, OSM road density, and modelled proxy score
    sample_props = mode_b["grid_geojson"]["features"][0]["properties"]
    assert sample_props["population_estimate"] is not None
    assert sample_props["osm_road_density_km_per_sqkm"] is not None
    assert sample_props["demand_score"] is not None


def test_starlette_map3d_mode_query_params_and_html_selector() -> None:
    html = asyncio.run(map3d_page(None)).body.decode("utf-8")  # type: ignore[arg-type]
    assert 'data-datamode="real_locations"' in html
    assert 'data-datamode="real_modelled"' in html
    assert 'data-datamode="synthetic"' in html

    req_a = SimpleNamespace(query_params={"mode": "real_locations"})
    resp_a = asyncio.run(api_map3d_data(req_a))  # type: ignore[arg-type]
    assert resp_a.status_code == 200
    data_a = json.loads(resp_a.body.decode("utf-8"))
    assert data_a["data_mode"] == "real_locations"
    assert len(data_a["stations"]) == 18

    req_b = SimpleNamespace(query_params={"mode": "real_modelled"})
    resp_b = asyncio.run(api_map3d_data(req_b))  # type: ignore[arg-type]
    assert resp_b.status_code == 200
    data_b = json.loads(resp_b.body.decode("utf-8"))
    assert data_b["data_mode"] == "real_modelled"
    assert len(data_b["stations"]) == 18
