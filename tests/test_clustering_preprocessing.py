"""Unit tests for clustering_preprocessing (modes, scalers, missing data, weights)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from src.analysis.analysis_validation import AnalysisValidationError
from src.analysis.clustering.clustering_data import build_clustering_dataset
from src.analysis.clustering.clustering_preprocessing import prepare_clustering_inputs
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def _sample_ds():
    grid = gpd.GeoDataFrame(
        {
            "cell_id": ["C1", "C2", "C3", "C4"],
            "geometry": [
                box(77.100, 13.340, 77.105, 13.345),
                box(77.105, 13.340, 77.110, 13.345),
                box(77.110, 13.340, 77.115, 13.345),
                box(77.115, 13.340, 77.120, 13.345),
            ],
        },
        crs=CRS_GEOGRAPHIC,
    )
    demand = pd.DataFrame(
        {
            "cell_id": ["C1", "C2", "C3", "C4"],
            "ev_demand_proxy": [10.0, 50.0, 90.0, np.nan],
            "population_proxy": [20.0, 40.0, 60.0, 80.0],
            "commercial_activity": [50.0, 50.0, 50.0, 50.0],  # constant
        }
    )
    return build_clustering_dataset(grid, demand, projected_crs=CRS_PROJECTED)


def test_geographical_mode_uses_utm_metres_and_radians() -> None:
    ds = _sample_ds()
    prep = prepare_clustering_inputs(ds.merged_gdf, mode="geographical", scaling_method="none")
    assert prep.feature_columns == ["proj_x_m", "proj_y_m"]
    assert prep.X_transformed.shape == (4, 2)
    assert prep.coords_radians.shape == (4, 2)
    assert np.all(np.abs(prep.coords_radians) < np.pi)


def test_demand_profile_scaling_missing_policy_and_weights() -> None:
    ds = _sample_ds()
    orig = ds.merged_gdf.copy()

    # Exclude policy drops row C4
    prep_ex = prepare_clustering_inputs(
        ds.merged_gdf,
        mode="demand_profile",
        selected_features=["ev_demand_proxy", "population_proxy", "commercial_activity"],
        scaling_method="standard",
        missing_policy="exclude",
    )
    pd.testing.assert_frame_equal(ds.merged_gdf, orig)
    assert prep_ex.removed_count == 1
    assert len(prep_ex.eligible_gdf) == 3
    assert "commercial_activity" in prep_ex.constant_columns
    assert np.mean(prep_ex.X_transformed[:, 0]) == pytest.approx(0.0, abs=1e-12)

    # Median impute keeps all 4 rows, records imputed entry, and applies minmax + weights
    prep_imp = prepare_clustering_inputs(
        ds.merged_gdf,
        mode="demand_profile",
        selected_features=["ev_demand_proxy", "population_proxy"],
        scaling_method="minmax",
        missing_policy="median_impute",
        feature_weights={"ev_demand_proxy": 3.0, "population_proxy": 1.0},
    )
    assert prep_imp.removed_count == 0
    assert len(prep_imp.imputed_records) == 1
    assert prep_imp.weights_applied is True
    assert prep_imp.weights_normalized["ev_demand_proxy"] == pytest.approx(0.75)

    # Coordinates rejected as demand_profile features
    with pytest.raises(AnalysisValidationError):
        prepare_clustering_inputs(
            ds.merged_gdf,
            mode="demand_profile",
            selected_features=["latitude", "ev_demand_proxy"],
        )


def test_combined_mode_scales_spatial_and_demand_together() -> None:
    ds = _sample_ds()
    prep = prepare_clustering_inputs(
        ds.merged_gdf,
        mode="combined",
        selected_features=["ev_demand_proxy", "population_proxy"],
        scaling_method="none",  # must auto-standardize safely
        missing_policy="median_impute",
        combined_spatial_weight=0.4,
    )
    assert prep.scaling_method == "standard"
    assert prep.scale_warning is not None
    assert prep.X_transformed.shape == (4, 4)
