"""Unit tests for ChargeMap distance_engine (Haversine, Euclidean, Manhattan, OSRM)."""

from __future__ import annotations

import math
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

from src.analysis.distance_engine import (
    EARTH_RADIUS_MEAN_M,
    clear_road_route_cache,
    compare_all_distances,
    compute_distance_matrix,
    compute_road_detour_ratio,
    euclidean_distance,
    euclidean_from_xy,
    haversine_distance,
    manhattan_distance,
    manhattan_from_xy,
    project_coords_to_utm,
    road_network_distance,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def test_haversine_identical_points_is_zero() -> None:
    res = haversine_distance(13.340077, 77.100621, 13.340077, 77.100621)
    assert res.available is True
    assert res.distance_m == 0.0
    assert res.distance_km == 0.0


def test_haversine_known_value_and_unit_conversion() -> None:
    # 1 degree along equator is ~111.195 km for R = 6,371,008.8 m
    res = haversine_distance(0.0, 0.0, 0.0, 1.0)
    expected_m = EARTH_RADIUS_MEAN_M * math.radians(1.0)
    assert res.distance_m == pytest.approx(expected_m, rel=1e-9)
    assert res.distance_km == pytest.approx(111.195, abs=1e-3)
    assert res.distance_km == pytest.approx(res.distance_m / 1000.0, rel=1e-12)

    # Bengaluru (~12.9716, 77.5946) to Tumakuru (~13.3401, 77.1006): ~67.4 km
    res_bt = haversine_distance(12.9716, 77.5946, 13.3401, 77.1006)
    assert 65.0 < (res_bt.distance_km or 0.0) < 70.0


def test_distance_symmetry_across_methods() -> None:
    p1 = (13.348587, 77.099667)
    p2 = (13.308364, 77.125870)

    h1 = haversine_distance(*p1, *p2)
    h2 = haversine_distance(*p2, *p1)
    assert h1.distance_m == pytest.approx(h2.distance_m, rel=1e-12)

    e1 = euclidean_distance(*p1, *p2)
    e2 = euclidean_distance(*p2, *p1)
    assert e1.distance_m == pytest.approx(e2.distance_m, rel=1e-12)

    m1 = manhattan_distance(*p1, *p2)
    m2 = manhattan_distance(*p2, *p1)
    assert m1.distance_m == pytest.approx(m2.distance_m, rel=1e-12)


@pytest.mark.parametrize(
    "coords",
    [
        (91.0, 77.1, 13.3, 77.1),
        (-90.5, 77.1, 13.3, 77.1),
        (13.3, 181.0, 13.3, 77.1),
        (13.3, -180.1, 13.3, 77.1),
        (float("nan"), 77.1, 13.3, 77.1),
        (13.3, float("inf"), 13.3, 77.1),
        (None, 77.1, 13.3, 77.1),
    ],
)
def test_invalid_coordinates_rejected(coords: tuple) -> None:
    with pytest.raises(ValueError):
        haversine_distance(*coords)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        euclidean_distance(*coords)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        manhattan_distance(*coords)  # type: ignore[arg-type]


def test_euclidean_and_manhattan_use_projected_utm_not_degrees() -> None:
    p1 = (13.3400, 77.1000)
    p2 = (13.3500, 77.1100)

    xs, ys = project_coords_to_utm([p1[0], p2[0]], [p1[1], p2[1]], projected_crs=CRS_PROJECTED)
    dx = abs(xs[1] - xs[0])
    dy = abs(ys[1] - ys[0])

    # Projected UTM coordinates in Tumakuru are ~7.2e5 m Easting, ~1.47e6 m Northing
    assert 700_000 < xs[0] < 760_000
    assert 1_450_000 < ys[0] < 1_510_000

    euc = euclidean_distance(*p1, *p2)
    man = manhattan_distance(*p1, *p2)

    assert euc.crs_used == CRS_PROJECTED
    assert man.crs_used == CRS_PROJECTED
    assert euc.distance_m == pytest.approx(math.hypot(dx, dy), rel=1e-9)
    assert man.distance_m == pytest.approx(dx + dy, rel=1e-9)
    # Straight-line Euclidean <= Manhattan L1, and strictly smaller when both dx, dy > 0
    assert euc.distance_m < man.distance_m
    # Must be ~1.5 km (not 0.014 degrees!)
    assert 1.4 < (euc.distance_km or 0.0) < 1.7
    # Haversine and projected UTM Euclidean agree closely over Tumakuru urban distances
    hav = haversine_distance(*p1, *p2)
    assert abs((euc.distance_m or 0.0) - (hav.distance_m or 0.0)) < 10.0


def test_road_routing_failure_and_no_false_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_road_route_cache()

    def _raise_timeout(*_args, **_kwargs):
        raise requests.Timeout("Simulated timeout")

    monkeypatch.setattr(requests, "get", _raise_timeout)
    res_timeout = road_network_distance(13.34, 77.10, 13.36, 77.12, timeout_sec=1.0)
    assert res_timeout.available is False
    assert res_timeout.status == "UNAVAILABLE"
    assert res_timeout.distance_m is None
    assert res_timeout.distance_km is None
    assert res_timeout.route_coords_latlon == []

    # Invalid OSRM JSON payload also reports UNAVAILABLE without Haversine substitution
    bad_resp = Mock()
    bad_resp.raise_for_status = Mock()
    bad_resp.json = Mock(return_value={"code": "NoRoute", "routes": []})
    monkeypatch.setattr(requests, "get", lambda *_a, **_kw: bad_resp)
    res_noroute = road_network_distance(13.34, 77.10, 13.36, 77.12)
    assert res_noroute.available is False
    assert res_noroute.distance_km is None

    # compare_all_distances preserves Haversine/Euclidean/Manhattan while marking Road network Unavailable
    comp = compare_all_distances(13.34, 77.10, 13.36, 77.12, allow_road_network=False)
    df = comp["comparison_df"]
    road_row = df[df["method"] == "Road network"].iloc[0]
    assert road_row["availability"] == "Unavailable"
    assert pd.isna(road_row["distance_km"])


def test_road_routing_success_and_caching(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_road_route_cache()
    calls = {"count": 0}

    ok_resp = Mock()
    ok_resp.raise_for_status = Mock()
    ok_resp.json = Mock(
        return_value={
            "code": "Ok",
            "routes": [
                {
                    "distance": 3450.5,
                    "duration": 420.0,
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[77.10, 13.34], [77.11, 13.35], [77.12, 13.36]],
                    },
                }
            ],
        }
    )

    def _fake_get(*_args, **_kwargs):
        calls["count"] += 1
        return ok_resp

    monkeypatch.setattr(requests, "get", _fake_get)
    r1 = road_network_distance(13.34, 77.10, 13.36, 77.12)
    r2 = road_network_distance(13.34, 77.10, 13.36, 77.12)

    assert r1.available is True
    assert r1.distance_m == pytest.approx(3450.5)
    assert r1.distance_km == pytest.approx(3.4505)
    assert r1.route_coords_latlon == [(13.34, 77.10), (13.35, 77.11), (13.36, 77.12)]
    assert r1.from_cache is False
    assert r2.from_cache is True
    assert calls["count"] == 1


def test_distance_matrix_shapes_and_consistency() -> None:
    origins = pd.DataFrame(
        [
            {"cell_id": "C1", "latitude": 13.34, "longitude": 77.10},
            {"cell_id": "C2", "latitude": 13.36, "longitude": 77.12},
        ]
    )
    dests = pd.DataFrame(
        [
            {"station_id": "S1", "latitude": 13.34, "longitude": 77.10},
            {"station_id": "S2", "latitude": 13.35, "longitude": 77.13},
        ]
    )

    for method, scalar_fn in (
        ("haversine", haversine_distance),
        ("euclidean", euclidean_distance),
        ("manhattan", manhattan_distance),
    ):
        mat = compute_distance_matrix(origins, dests, "cell_id", "station_id", method=method)
        assert list(mat.index) == ["C1", "C2"]
        assert list(mat.columns) == ["S1", "S2"]
        assert mat.loc["C1", "S1"] == pytest.approx(0.0, abs=1e-9)
        expected = scalar_fn(13.36, 77.12, 13.35, 77.13).distance_km
        assert mat.loc["C2", "S2"] == pytest.approx(expected, rel=1e-9)


def test_euclidean_3_4_5_and_manhattan_3_4_7_and_unprojected_crs_rejected() -> None:
    euc = euclidean_from_xy(0.0, 0.0, 300.0, 400.0, projected_crs=CRS_PROJECTED)
    assert euc.distance_m == pytest.approx(500.0, rel=1e-12)
    assert euc.distance_km == pytest.approx(0.5, rel=1e-12)

    man = manhattan_from_xy(0.0, 0.0, 300.0, 400.0, projected_crs=CRS_PROJECTED)
    assert man.distance_m == pytest.approx(700.0, rel=1e-12)
    assert man.distance_km == pytest.approx(0.7, rel=1e-12)

    # Identical projected points
    assert euclidean_from_xy(100.0, 200.0, 100.0, 200.0).distance_m == 0.0
    assert manhattan_from_xy(100.0, 200.0, 100.0, 200.0).distance_m == 0.0

    # Reject geographic/unprojected CRS for Euclidean/Manhattan
    with pytest.raises(ValueError, match="projected metric CRS"):
        euclidean_distance(13.34, 77.10, 13.35, 77.11, projected_crs=CRS_GEOGRAPHIC)
    with pytest.raises(ValueError, match="projected metric CRS"):
        manhattan_distance(13.34, 77.10, 13.35, 77.11, projected_crs=CRS_GEOGRAPHIC)


def test_road_detour_ratio_handles_valid_zero_and_unavailable() -> None:
    assert compute_road_detour_ratio(1500.0, 1000.0) == pytest.approx(1.5, rel=1e-12)
    assert compute_road_detour_ratio(0.0, 0.0) is None
    assert compute_road_detour_ratio(None, 1000.0) is None
    assert compute_road_detour_ratio(1000.0, None) is None
