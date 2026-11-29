"""Unit tests for ChargeMap feature_preprocessing (discovery, scaling, missing policy)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.analysis.feature_preprocessing import (
    discover_demand_features,
    preprocess_demand_features,
)


def test_discover_demand_features_excludes_identifiers_and_coords() -> None:
    df = pd.DataFrame(
        {
            "cell_id": ["C1", "C2", "C3"],
            "latitude": [13.34, 13.35, 13.36],
            "longitude": [77.10, 77.11, 77.12],
            "zone_type": ["Commercial", "Residential", "Mixed use"],
            "ev_demand_proxy": [80.0, 40.0, 60.0],
            "population_proxy": [50.0, 90.0, 70.0],
            "demand_score": [68.0, 60.0, 64.0],
            "data_origin": ["SYNTHETIC", "SYNTHETIC", "SYNTHETIC"],
        }
    )
    report = discover_demand_features(df)
    assert report.available_features == ["ev_demand_proxy", "population_proxy"]
    excluded_cols = {item["column"] for item in report.excluded_columns}
    assert {"cell_id", "latitude", "longitude", "zone_type", "demand_score", "data_origin"}.issubset(excluded_cols)


def test_preprocess_missing_data_exclude_vs_median_imputation() -> None:
    df = pd.DataFrame(
        {
            "cell_id": ["C1", "C2", "C3", "C4"],
            "ev_demand_proxy": [10.0, 30.0, 50.0, np.nan],
            "population_proxy": [20.0, 40.0, 60.0, 80.0],
        }
    )
    orig = df.copy()

    # Exclude policy preserves NaN without mutating source
    out_ex, meta_ex = preprocess_demand_features(
        df, ["ev_demand_proxy", "population_proxy"], scaling_method="minmax", missing_policy="exclude"
    )
    pd.testing.assert_frame_equal(df, orig)
    assert np.isnan(out_ex.loc[3, "ev_demand_proxy"])
    assert meta_ex["imputed_records"] == []

    # Median imputation fills only missing value with median(10, 30, 50) = 30.0 and tracks it
    out_imp, meta_imp = preprocess_demand_features(
        df, ["ev_demand_proxy", "population_proxy"], scaling_method="none", missing_policy="median_impute"
    )
    assert out_imp.loc[3, "ev_demand_proxy"] == pytest.approx(30.0)
    assert len(meta_imp["imputed_records"]) == 1
    assert meta_imp["imputed_records"][0]["record_id"] == "C4"
    assert meta_imp["imputed_records"][0]["feature"] == "ev_demand_proxy"
    assert meta_imp["medians_used"]["ev_demand_proxy"] == pytest.approx(30.0)
