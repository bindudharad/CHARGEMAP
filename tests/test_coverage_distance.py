"""Tests for coverage distance matrix service and road-network failure distinction."""

from __future__ import annotations

from unittest.mock import patch

import networkx as nx
import numpy as np
import pandas as pd
import pytest
import requests
from scipy.spatial import cKDTree

from src.analysis.distance_engine import project_coords_to_utm
from src.analysis.coverage.coverage_distance_service import (
    PAIR_AVAILABLE,
    PAIR_UNAVAILABLE,
    PAIR_UNREACHABLE,
    LocalRoadGraph,
    clear_coverage_distance_cache,
    compute_coverage_distance_matrix,
)
from src.utils.constants import CRS_PROJECTED


def _sample_points():
    origins = pd.DataFrame(
        [
            {"cell_id": "C1", "latitude": 13.3400, "longitude": 77.1000},
            {"cell_id": "C2", "latitude": 13.3500, "longitude": 77.1000},
        ]
    )
    stations = pd.DataFrame(
        [
            {"station_id": "S1", "latitude": 13.3400, "longitude": 77.1000},
            {"station_id": "S2", "latitude": 13.3600, "longitude": 77.1200},
        ]
    )
    return origins, stations


def test_haversine_and_euclidean_distance_matrices() -> None:
    clear_coverage_distance_cache()
    origins, stations = _sample_points()
    hav = compute_coverage_distance_matrix(origins, stations, method="haversine", use_cache=False)
    euc = compute_coverage_distance_matrix(origins, stations, method="euclidean", use_cache=False)

    assert hav.overall_status == "COMPLETE"
    assert euc.overall_status == "COMPLETE"
    assert hav.matrix_km.loc["C1", "S1"] == pytest.approx(0.0, abs=1e-6)
    assert euc.matrix_km.loc["C1", "S1"] == pytest.approx(0.0, abs=1e-6)
    assert hav.matrix_km.loc["C2", "S1"] == pytest.approx(euc.matrix_km.loc["C2", "S1"], abs=0.05)


def test_local_road_graph_distinguishes_reachable_vs_unreachable() -> None:
    # Build tiny directed graph: node 1 -> node 2 (1000 m), node 3 disconnected
    origins = pd.DataFrame(
        [
            {"cell_id": "C1", "latitude": 13.3400, "longitude": 77.1000},
            {"cell_id": "C_ISO", "latitude": 13.3900, "longitude": 77.1500},
        ]
    )
    stations = pd.DataFrame(
        [
            {"station_id": "S1", "latitude": 13.3490, "longitude": 77.1000},
        ]
    )
    ox, oy = project_coords_to_utm([13.3400, 13.3900, 13.3490], [77.1000, 77.1500, 77.1000], CRS_PROJECTED)
    g = nx.DiGraph()
    g.add_edge(1, 3, weight=1000.0)  # C1(1) -> S1(3), C_ISO(2) disconnected
    g.add_node(2)
    node_ids = np.array([1, 2, 3], dtype=np.int64)
    node_xy = np.array([[ox[0], oy[0]], [ox[1], oy[1]], [ox[2], oy[2]]], dtype=float)
    mock_graph = LocalRoadGraph(
        graph=g,
        node_ids=node_ids,
        node_xy_m=node_xy,
        node_latlon={1: (13.3400, 77.1000), 2: (13.3900, 77.1500), 3: (13.3490, 77.1000)},
        kdtree=cKDTree(node_xy),
        projected_crs=CRS_PROJECTED,
        way_count=1,
        edge_count=1,
        source_path="mock",
        snapping_note="mock",
    )

    res = compute_coverage_distance_matrix(
        origins,
        stations,
        method="road_network_local",
        road_graph=mock_graph,
        use_cache=False,
    )
    assert res.status_matrix.loc["C1", "S1"] == PAIR_AVAILABLE
    assert res.matrix_km.loc["C1", "S1"] == pytest.approx(1.0, abs=1e-4)
    assert res.status_matrix.loc["C_ISO", "S1"] == PAIR_UNREACHABLE
    assert pd.isna(res.matrix_km.loc["C_ISO", "S1"])
    assert res.unavailable_pairs == 0
    assert res.unreachable_pairs == 1


def test_osrm_routing_mocked_available_unreachable_timeout_and_no_fallback() -> None:
    clear_coverage_distance_cache()
    origins, stations = _sample_points()

    # 1. Network disabled -> UNAVAILABLE, NO Haversine fallback
    res_off = compute_coverage_distance_matrix(
        origins, stations, method="road_network_osrm", allow_osrm_network=False, use_cache=False
    )
    assert res_off.overall_status == "UNAVAILABLE"
    assert res_off.unavailable_pairs == 4
    assert res_off.matrix_km.isna().all().all()

    # 2. Timeout -> UNAVAILABLE, NO Haversine fallback
    with patch("src.analysis.coverage.coverage_distance_service.requests.get", side_effect=requests.Timeout("timed out")):
        res_to = compute_coverage_distance_matrix(
            origins, stations, method="road_network_osrm", allow_osrm_network=True, use_cache=False
        )
        assert res_to.overall_status == "UNAVAILABLE"
        assert (res_to.status_matrix.to_numpy() == PAIR_UNAVAILABLE).all()
        assert res_to.matrix_km.isna().all().all()

    # 3. Genuine route + null (unreachable) in OSRM table response
    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"code": "Ok", "distances": [[0.0, 3200.0], [1500.0, None]]}

    with patch("src.analysis.coverage.coverage_distance_service.requests.get", return_value=_FakeResp()):
        res_ok = compute_coverage_distance_matrix(
            origins, stations, method="road_network_osrm", allow_osrm_network=True, use_cache=False
        )
        assert res_ok.available_pairs == 3
        assert res_ok.unreachable_pairs == 1
        assert res_ok.unavailable_pairs == 0
        assert res_ok.overall_status == "PARTIAL"
        assert res_ok.matrix_km.loc["C1", "S2"] == pytest.approx(3.2, abs=1e-6)
        assert res_ok.status_matrix.loc["C2", "S2"] == PAIR_UNREACHABLE
