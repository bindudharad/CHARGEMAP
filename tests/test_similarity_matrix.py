"""Unit tests for similarity_matrix_service (matrix symmetry, diagonals, ranking, exports)."""

from __future__ import annotations

import io

import numpy as np
import pandas as pd
import pytest

from src.analysis.similarity_matrix_service import (
    build_most_similar_areas_ranking,
    build_similarity_matrix,
)


def _sample_demand() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "cell_id": ["Z1", "Z2", "Z3", "Z_ZERO"],
            "latitude": [13.34, 13.39, 13.31, 13.33],
            "longitude": [77.10, 77.14, 77.08, 77.11],
            "zone_type": ["Commercial", "Commercial", "Residential", "Empty"],
            "demand_score": [85.0, 42.5, 40.0, 0.0],
            "demand_category": ["High", "Medium", "Medium", "Low"],
            "ev_demand_proxy": [80.0, 40.0, 10.0, 0.0],
            "population_proxy": [40.0, 20.0, 90.0, 0.0],
            "commercial_activity": [90.0, 45.0, 15.0, 0.0],
        }
    )


def test_similarity_matrix_diagonal_symmetry_and_undefined_pairs() -> None:
    df = _sample_demand()
    feats = ["ev_demand_proxy", "population_proxy", "commercial_activity"]

    cos_bundle = build_similarity_matrix(df, feats, method="cosine", scaling_method="none")
    mat = cos_bundle["matrix_df"]
    assert mat.shape == (4, 4)
    assert mat.loc["Z1", "Z1"] == pytest.approx(1.0)
    assert mat.loc["Z1", "Z2"] == pytest.approx(1.0)
    assert mat.loc["Z1", "Z3"] == pytest.approx(mat.loc["Z3", "Z1"])
    # Zero vector stays NaN (undefined), never silently 0.0
    assert np.isnan(mat.loc["Z_ZERO", "Z1"])
    assert cos_bundle["undefined_pairs"] >= 7

    csv_df = pd.read_csv(io.BytesIO(cos_bundle["csv_bytes"]))
    assert csv_df.loc[csv_df["cell_id"] == "Z_ZERO", "Z1"].iloc[0] == "UNAVAILABLE"


def test_most_similar_areas_ranking_excludes_self_and_flags_negative_pearson() -> None:
    df = _sample_demand().iloc[:3].copy()
    feats = ["ev_demand_proxy", "population_proxy", "commercial_activity"]

    pear_rank = build_most_similar_areas_ranking(
        df, reference_id="Z1", feature_cols=feats, method="pearson", top_n=5, include_negative=True
    )
    rdf = pear_rank["ranked_df"]
    assert "Z1" not in rdf["cell_id"].tolist()
    assert len(rdf) == 2
    assert rdf.iloc[0]["cell_id"] == "Z2"
    assert pear_rank["has_negative_correlations"] is True
    assert "geo_distance_km" in rdf.columns

    csv_df = pd.read_csv(io.BytesIO(pear_rank["csv_bytes"]))
    for col in ("rank", "reference_cell_id", "cell_id", "similarity_score", "geo_distance_km", "status", "data_provenance"):
        assert col in csv_df.columns
