"""Regression tests for defects fixed in the ChargeMap repair cycle."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from src.web.demo_engine import build_demo_map3d_payload
from src.web.overview_app import api_map3d_data, api_optimize


def test_station_local_gap_cells_match_kpi_counts() -> None:
    """DEF-02: Station local_gap_cells must match local_uncovered_cells and sort descending by demand."""
    payload = build_demo_map3d_payload(p=3, radius_km=2.0)
    by_id = {s["id"]: s for s in payload["stations"]}

    for sid in ("BEE_SITE_001", "BEE_SITE_043"):
        stn = by_id[sid]
        expected_count = stn["bi"]["local_uncovered_cells"]
        gaps = stn["bi"]["local_gap_cells"]
        assert len(gaps) == expected_count
        if expected_count > 0:
            scores = [g["demand_score"] for g in gaps]
            assert scores == sorted(scores, reverse=True)
            assert all(g["distance_km"] <= stn["bi"]["local_area_km"] + 1e-6 for g in gaps)
        assert isinstance(stn["geo"]["neighbour_cells"], list)
        assert len(stn["geo"]["neighbour_cells"]) > 0


def test_api_validation_consistency_across_optimize_and_map3d() -> None:
    """Invalid parameters must be rejected consistently with HTTP 400 across /api/optimize and /api/map3d-data."""
    invalid_queries = [
        {"p": "0"},
        {"p": "-2"},
        {"p": "41"},
        {"p": "abc"},
        {"radius": "0"},
        {"radius": "-1"},
        {"radius": "11"},
        {"min_sep": "-0.5"},
        {"k": "1"},
        {"k": "9"},
    ]
    for qp in invalid_queries:
        req = SimpleNamespace(query_params=qp)
        r_opt = asyncio.run(api_optimize(req))  # type: ignore[arg-type]
        r_map = asyncio.run(api_map3d_data(req))  # type: ignore[arg-type]
        assert r_opt.status_code == 400, f"/api/optimize failed to reject {qp}"
        assert r_map.status_code == 400, f"/api/map3d-data failed to reject {qp}"
        assert "error" in json.loads(r_opt.body.decode("utf-8"))
        assert "error" in json.loads(r_map.body.decode("utf-8"))
