"""Distance matrix generation and nearest-station/candidate ranking service."""

from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import pandas as pd

from src.analysis.analysis_validation import AnalysisValidationError, validate_required_columns
from src.analysis.distance_engine import (
    OSRM_DEFAULT_BASE_URL,
    compute_distance_matrix,
    road_network_distance,
)
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED

MAX_ROAD_MATRIX_PAIRS = 25


def build_distance_matrix(
    origins_df: pd.DataFrame,
    destinations_df: pd.DataFrame,
    origin_id_col: str = "cell_id",
    dest_id_col: str = "station_id",
    method: str = "haversine",
    unit: str = "km",
    allow_road_network: bool = False,
    osrm_base_url: str = OSRM_DEFAULT_BASE_URL,
    timeout_sec: float = 4.0,
    max_road_pairs: int = MAX_ROAD_MATRIX_PAIRS,
    provenance: str = "REAL_GIS + SYNTHETIC_PROTOTYPE",
) -> dict[str, Any]:
    """
    Generate a pairwise distance matrix between demand cells and charging stations or candidates.

    Supports 'haversine', 'euclidean', 'manhattan', and bounded 'road network' (OSRM).
    """
    validate_required_columns(origins_df, "Origins", [origin_id_col, "latitude", "longitude"])
    validate_required_columns(destinations_df, "Destinations", [dest_id_col, "latitude", "longitude"])

    method_key = method.strip().lower()
    if method_key in ("haversine", "euclidean", "manhattan"):
        matrix_df = compute_distance_matrix(
            origins_df=origins_df,
            destinations_df=destinations_df,
            origin_id_col=origin_id_col,
            dest_id_col=dest_id_col,
            method=method_key,
            projected_crs=CRS_PROJECTED,
            unit=unit,
        )
        crs_used = CRS_GEOGRAPHIC if method_key == "haversine" else CRS_PROJECTED
        available_pairs = int(matrix_df.size)
        unavailable_pairs = 0
    elif method_key in ("road network", "road_network", "osrm"):
        total_pairs = int(len(origins_df) * len(destinations_df))
        if total_pairs > max_road_pairs:
            raise AnalysisValidationError(
                f"Road-network matrix is capped at {max_road_pairs} origin-destination pairs "
                f"(requested {total_pairs}) to prevent uncontrolled external OSRM requests. "
                "Reduce cell/destination count or switch to Haversine/Euclidean/Manhattan."
            )
        o_ids = origins_df[origin_id_col].astype(str).tolist()
        d_ids = destinations_df[dest_id_col].astype(str).tolist()
        vals = np.full((len(o_ids), len(d_ids)), np.nan, dtype=float)
        available_pairs = 0
        unavailable_pairs = 0

        for i, (_, o_row) in enumerate(origins_df.iterrows()):
            for j, (_, d_row) in enumerate(destinations_df.iterrows()):
                res = road_network_distance(
                    float(o_row["latitude"]),
                    float(o_row["longitude"]),
                    float(d_row["latitude"]),
                    float(d_row["longitude"]),
                    base_url=osrm_base_url,
                    timeout_sec=timeout_sec,
                    allow_network=allow_road_network,
                )
                if res.available and res.distance_m is not None:
                    vals[i, j] = res.distance_km if unit == "km" else res.distance_m
                    available_pairs += 1
                else:
                    unavailable_pairs += 1

        matrix_df = pd.DataFrame(vals, index=o_ids, columns=d_ids)
        crs_used = "OSRM Road Network"
    else:
        raise AnalysisValidationError(f"Unsupported matrix distance method '{method}'.")

    arr = matrix_df.to_numpy(dtype=float)
    finite_vals = arr[np.isfinite(arr)]
    min_val = float(np.min(finite_vals)) if finite_vals.size > 0 else None
    mean_val = float(np.mean(finite_vals)) if finite_vals.size > 0 else None
    max_val = float(np.max(finite_vals)) if finite_vals.size > 0 else None

    export_df = matrix_df.round(4).reset_index().rename(columns={"index": origin_id_col})
    # Replace NaN with explicit status string for CSV export when unavailable
    for col in matrix_df.columns:
        export_df[col] = export_df[col].apply(
            lambda v: "UNAVAILABLE" if pd.isna(v) else v
        )
    export_df.insert(1, "distance_method", method)
    export_df.insert(2, "unit", unit)
    export_df.insert(3, "data_provenance", provenance)

    return {
        "matrix_df": matrix_df,
        "export_df": export_df,
        "csv_bytes": export_df.to_csv(index=False).encode("utf-8"),
        "min_val": min_val,
        "mean_val": mean_val,
        "max_val": max_val,
        "method": method,
        "unit": unit,
        "crs_used": crs_used,
        "available_pairs": available_pairs,
        "unavailable_pairs": unavailable_pairs,
    }


def extract_nearest_targets_from_matrix(
    matrix_df: pd.DataFrame,
    method_label: str,
    unit: str = "km",
    dest_labels: Mapping[str, str] | None = None,
    include_second_nearest: bool = True,
    provenance: str = "REAL_GIS + SYNTHETIC_PROTOTYPE",
) -> dict[str, Any]:
    """
    Identify the nearest (and optional second-nearest) destination for every row in matrix_df.

    "Nearest" is strictly relative to the matrix's distance method; unavailable rows
    remain explicitly marked Unavailable without inventing zero values.
    """
    rows: list[dict[str, Any]] = []
    dest_cols = list(matrix_df.columns)

    for origin_id, row_series in matrix_df.iterrows():
        valid = row_series.dropna()
        if len(valid) == 0:
            rec: dict[str, Any] = {
                "demand_cell_id": str(origin_id),
                "nearest_id": "UNAVAILABLE",
                "nearest_label": "Unavailable",
                "nearest_distance": np.nan,
                "unit": unit,
                "distance_method": method_label,
                "status": "UNAVAILABLE",
                "data_provenance": provenance,
            }
            if include_second_nearest:
                rec["second_nearest_id"] = "UNAVAILABLE"
                rec["second_nearest_distance"] = np.nan
                rec["first_second_diff"] = np.nan
            rows.append(rec)
            continue

        ordered = valid.sort_values(ascending=True)
        first_id = str(ordered.index[0])
        first_dist = round(float(ordered.iloc[0]), 4)

        rec = {
            "demand_cell_id": str(origin_id),
            "nearest_id": first_id,
            "nearest_label": dest_labels.get(first_id, first_id) if dest_labels else first_id,
            "nearest_distance": first_dist,
            "unit": unit,
            "distance_method": method_label,
            "status": "AVAILABLE",
            "data_provenance": provenance,
        }
        if include_second_nearest:
            if len(ordered) >= 2 and len(dest_cols) >= 2:
                second_id = str(ordered.index[1])
                second_dist = round(float(ordered.iloc[1]), 4)
                diff = round(second_dist - first_dist, 4)
            else:
                second_id = "N/A"
                second_dist = np.nan
                diff = np.nan
            rec["second_nearest_id"] = second_id
            rec["second_nearest_distance"] = second_dist
            rec["first_second_diff"] = diff
        rows.append(rec)

    ranking_df = pd.DataFrame(rows)
    if len(ranking_df) > 0:
        ranking_df = ranking_df.sort_values(
            by=["status", "nearest_distance"],
            ascending=[True, True],
            na_position="last",
        ).reset_index(drop=True)

    export_df = ranking_df.copy()
    for col in ("nearest_distance", "second_nearest_distance", "first_second_diff"):
        if col in export_df.columns:
            export_df[col] = export_df[col].apply(
                lambda v: "UNAVAILABLE" if pd.isna(v) else v
            )

    return {
        "ranking_df": ranking_df,
        "export_df": export_df,
        "csv_bytes": export_df.to_csv(index=False).encode("utf-8"),
    }
