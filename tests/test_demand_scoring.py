"""Offline unit tests for weighted EV demand scoring and categorization."""

import pandas as pd
import pytest

from src.demand.demand_scoring import categorize_demand_score, compute_demand_scores


def _sample_features_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "cell_id": ["C1", "C2", "C3"],
            "ev_demand_proxy": [80.0, 50.0, 10.0],
            "population_proxy": [70.0, 50.0, 20.0],
            "commercial_activity": [90.0, 40.0, 15.0],
            "road_accessibility": [60.0, 50.0, 30.0],
        }
    )


def test_default_weighted_demand_score_and_categories() -> None:
    df = _sample_features_df()
    scored, summary = compute_demand_scores(df)

    # C1 = 0.4*80 + 0.3*70 + 0.2*90 + 0.1*60 = 32 + 21 + 18 + 6 = 77.0 -> High
    # C2 = 0.4*50 + 0.3*50 + 0.2*40 + 0.1*50 = 20 + 15 + 8 + 5 = 48.0 -> Medium
    # C3 = 0.4*10 + 0.3*20 + 0.2*15 + 0.1*30 = 4 + 6 + 3 + 3 = 16.0 -> Low
    assert list(scored["demand_score"]) == [77.0, 48.0, 16.0]
    assert list(scored["demand_category"]) == ["High", "Medium", "Low"]
    assert summary.was_normalized is False
    assert summary.high_count == 1
    assert summary.medium_count == 1
    assert summary.low_count == 1


def test_weight_normalization_and_validation() -> None:
    df = _sample_features_df()
    # Unnormalized positive weights (sum = 2.0) -> normalized cleanly when enabled
    scored, summary = compute_demand_scores(
        df,
        weights={
            "ev_demand_proxy": 0.8,
            "population_proxy": 0.6,
            "commercial_activity": 0.4,
            "road_accessibility": 0.2,
        },
        normalize_weights=True,
    )
    assert summary.was_normalized is True
    assert list(scored["demand_score"]) == [77.0, 48.0, 16.0]

    # Strict mode rejects non-unit weights
    with pytest.raises(ValueError, match="must sum to 1.0"):
        compute_demand_scores(
            df,
            weights={
                "ev_demand_proxy": 0.5,
                "population_proxy": 0.5,
                "commercial_activity": 0.5,
                "road_accessibility": 0.5,
            },
            normalize_weights=False,
        )

    # Negative weights rejected
    with pytest.raises(ValueError, match="non-negative"):
        compute_demand_scores(
            df,
            weights={
                "ev_demand_proxy": -0.1,
                "population_proxy": 0.5,
                "commercial_activity": 0.4,
                "road_accessibility": 0.2,
            },
        )


def test_out_of_range_features_rejected() -> None:
    df = _sample_features_df()
    df.loc[0, "ev_demand_proxy"] = 120.0
    with pytest.raises(ValueError, match="within \\[0, 100\\]"):
        compute_demand_scores(df)


def test_categorize_boundaries() -> None:
    assert categorize_demand_score(34.99) == "Low"
    assert categorize_demand_score(35.0) == "Medium"
    assert categorize_demand_score(64.99) == "Medium"
    assert categorize_demand_score(65.0) == "High"
