"""Unit tests for distance_matrix_service (matrices, road-pair caps, nearest/2nd-nearest)."""

from __future__ import annotations

import io
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest
import requests

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.distance_engine import clear_road_route_cache
from src.analysis.distance_matrix_service import (
    build_distance_matrix,
    extract_nearest_targets_from_matrix,
)


def _sample_origins() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"cell_id": "C_01", "latitude": 13.340, "longitude": 77.100},
            {"cell_id": "C_02", "latitude": 13.350, "longitude": 77.110},
            {"cell_id": "C_03", "latitude": 13.370, "longitude": 77.125},
        ]
    )


def _sample_stations() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"station_id": "S_01", "station_name": "Stn 1", "latitude": 13.340, "longitude": 77.101},
            {"station_id": "S_02", "station_name": "Stn 2", "latitude": 13.368, "longitude": 77.124},
            {"station_id": "S_03", "station_name": "Stn 3", "latitude": 13.310, "longitude": 77.090},
        ]
    )


def test_distance_matrix_labels_and_nearest_second_nearest() -> None:
    origins = _sample_origins()
    stations = _sample_stations()

    bundle = build_distance_matrix(origins, stations, "cell_id", "station_id", method="haversine")
    mat = bundle["matrix_df"]
    assert list(mat.index) == ["C_01", "C_02", "C_03"]
    assert list(mat.columns) == ["S_01", "S_02", "S_03"]
    assert bundle["available_pairs"] == 9
    assert bundle["unavailable_pairs"] == 0

    nearest = extract_nearest_targets_from_matrix(
        mat,
        method_label="Haversine",
        dest_labels={"S_01": "Stn 1", "S_02": "Stn 2", "S_03": "Stn 3"},
        include_second_nearest=True,
    )
    rdf = nearest["ranking_df"]
    assert len(rdf) == 3
    row_c1 = rdf[rdf["demand_cell_id"] == "C_01"].iloc[0]
    assert row_c1["nearest_id"] == "S_01"
    assert row_c1["second_nearest_id"] == "S_03" or row_c1["second_nearest_id"] == "S_02"
    assert row_c1["first_second_diff"] == pytest.approx(
        row_c1["second_nearest_distance"] - row_c1["nearest_distance"], abs=1e-4
    )

    csv_df = pd.read_csv(io.BytesIO(nearest["csv_bytes"]))
    for col in ("demand_cell_id", "nearest_id", "nearest_distance", "second_nearest_id", "first_second_diff", "distance_method", "status", "data_provenance"):
        assert col in csv_df.columns


def test_road_network_matrix_cap_and_unavailable_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_road_route_cache()
    origins = _sample_origins()
    stations = _sample_stations()

    # Request exceeding max_road_pairs raises clear validation error
    with pytest.raises(AnalysisValidationError, match="capped"):
        build_distance_matrix(
            origins, stations, "cell_id", "station_id", method="road network", max_road_pairs=4
        )

    # Partial routing failures remain UNAVAILABLE without Haversine fallback
    def _mock_get(url: str, **_kwargs):
        if "77.100000,13.340000;77.101000,13.340000" in url:
            resp = Mock()
            resp.raise_for_status = Mock()
            resp.json = Mock(return_value={"code": "Ok", "routes": [{"distance": 210.0, "duration": 25.0, "geometry": {"coordinates": []}}]})
            return resp
        raise requests.Timeout("Simulated timeout")

    monkeypatch.setattr(requests, "get", _mock_get)
    bundle = build_distance_matrix(
        origins.head(1),
        stations.head(2),
        "cell_id",
        "station_id",
        method="road network",
        allow_road_network=True,
        max_road_pairs=10,
    )
    assert bundle["available_pairs"] == 1
    assert bundle["unavailable_pairs"] == 1
    assert np.isnan(bundle["matrix_df"].loc["C_01", "S_02"])
    csv_df = pd.read_csv(io.BytesIO(bundle["csv_bytes"]))
    assert csv_df.loc[0, "S_02"] == "UNAVAILABLE"
