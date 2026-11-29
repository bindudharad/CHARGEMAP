"""Integrated data & analytical service for the Distance & Similarity Analysis Studio."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd

from src.analysis.analysis_validation import validate_coordinate_pair
from src.analysis.distance_engine import (
    OSRM_DEFAULT_BASE_URL,
    compare_all_distances,
    haversine_distance,
)
from src.analysis.distance_matrix_service import (
    build_distance_matrix,
    extract_nearest_targets_from_matrix,
)
from src.analysis.feature_preprocessing import (
    FEATURE_LABELS,
    FeatureDiscoveryReport,
    discover_demand_features,
    preprocess_demand_features,
)
from src.analysis.similarity_engine import (
    cosine_similarity,
    find_analytical_similarity_cases,
    get_available_demand_features,
    pearson_correlation,
)
from src.analysis.similarity_matrix_service import (
    build_most_similar_areas_ranking,
    build_similarity_matrix,
)
from src.demand.scenario_manager import SyntheticScenarioBundle, load_saved_synthetic_scenario
from src.geospatial.grid_generator import generate_study_grid
from src.geospatial.spatial_helpers import ensure_crs
from src.ingestion.boundary_loader import LoadedBoundary, load_default_tumakuru_boundary
from src.ingestion.road_loader import load_road_reference
from src.utils.config import PROCESSED_DATA_DIR
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED, DEFAULT_GRID_SIZE_M


@dataclass
class DistanceSimilarityWorkspace:
    """Loaded project GIS and synthetic datasets ready for distance & similarity analysis."""

    boundary: LoadedBoundary | None
    grid_gdf: gpd.GeoDataFrame | None
    roads_gdf: gpd.GeoDataFrame | None
    syn_bundle: SyntheticScenarioBundle | None
    demand_df: pd.DataFrame | None
    stations_df: pd.DataFrame | None
    stations_gdf: gpd.GeoDataFrame | None
    candidates_df: pd.DataFrame | None
    candidates_gdf: gpd.GeoDataFrame | None
    available_features: list[str]
    feature_report: FeatureDiscoveryReport
    grid_size_m: int


def _load_cached_or_generated_grid(
    boundary: LoadedBoundary | None,
    grid_size_m: int,
) -> gpd.GeoDataFrame | None:
    path = PROCESSED_DATA_DIR / f"grid_cells_{int(grid_size_m)}m.geojson"
    if path.exists():
        try:
            return ensure_crs(gpd.read_file(path), CRS_GEOGRAPHIC)
        except Exception:
            pass
    if boundary is not None:
        return generate_study_grid(boundary.gdf_wgs84, grid_size_m=int(grid_size_m))
    return None


def load_analysis_workspace() -> DistanceSimilarityWorkspace:
    """Load real Tumakuru GIS layers and saved Milestone 3 synthetic datasets."""
    boundary = load_default_tumakuru_boundary(save_processed=False)
    syn_bundle = load_saved_synthetic_scenario()
    grid_size_m = (
        int(syn_bundle.metadata.get("grid_size_m", DEFAULT_GRID_SIZE_M))
        if syn_bundle is not None
        else DEFAULT_GRID_SIZE_M
    )
    grid_gdf = _load_cached_or_generated_grid(boundary, grid_size_m)
    roads_res = load_road_reference(allow_network=False)

    demand_df = syn_bundle.demand_df.copy() if syn_bundle is not None else None
    stations_df = syn_bundle.stations_df.copy() if syn_bundle is not None else None
    stations_gdf = syn_bundle.stations_gdf.copy() if syn_bundle is not None else None
    candidates_df = syn_bundle.candidates_df.copy() if syn_bundle is not None else None
    candidates_gdf = syn_bundle.candidates_gdf.copy() if syn_bundle is not None else None
    feature_report = discover_demand_features(demand_df)
    available_features = feature_report.available_features

    return DistanceSimilarityWorkspace(
        boundary=boundary,
        grid_gdf=grid_gdf,
        roads_gdf=roads_res.gdf,
        syn_bundle=syn_bundle,
        demand_df=demand_df,
        stations_df=stations_df,
        stations_gdf=stations_gdf,
        candidates_df=candidates_df,
        candidates_gdf=candidates_gdf,
        available_features=available_features,
        feature_report=feature_report,
        grid_size_m=grid_size_m,
    )


def resolve_location_record(
    ws: DistanceSimilarityWorkspace,
    category: str,
    location_id: str,
) -> dict[str, Any]:
    """
    Resolve a cell, charging station, or candidate site into a unified location dict.

    Category must be one of: 'Demand Grid Cell', 'Charging Station (SYNTHETIC)',
    or 'Candidate Location (SYNTHETIC)'.
    """
    if category == "Demand Grid Cell":
        if ws.demand_df is not None and len(ws.demand_df) > 0:
            match = ws.demand_df[ws.demand_df["cell_id"].astype(str) == str(location_id)]
            if len(match) > 0:
                row = match.iloc[0]
                return {
                    "id": str(row["cell_id"]),
                    "label": f"{row['cell_id']} ({row['zone_type']}, Score {row['demand_score']:.1f})",
                    "category": category,
                    "latitude": float(row["latitude"]),
                    "longitude": float(row["longitude"]),
                    "associated_cell_id": str(row["cell_id"]),
                    "zone_type": str(row["zone_type"]),
                    "demand_score": float(row["demand_score"]),
                }
        if ws.grid_gdf is not None:
            match_g = ws.grid_gdf[ws.grid_gdf["cell_id"].astype(str) == str(location_id)]
            if len(match_g) > 0:
                row = match_g.iloc[0]
                return {
                    "id": str(row["cell_id"]),
                    "label": str(row["cell_id"]),
                    "category": category,
                    "latitude": float(row["centroid_latitude"]),
                    "longitude": float(row["centroid_longitude"]),
                    "associated_cell_id": str(row["cell_id"]),
                }
        raise ValueError(f"Demand Grid Cell '{location_id}' not found.")

    if category == "Charging Station (SYNTHETIC)":
        if ws.stations_df is None:
            raise ValueError("Synthetic charging stations are not loaded.")
        match = ws.stations_df[ws.stations_df["station_id"].astype(str) == str(location_id)]
        if len(match) == 0:
            raise ValueError(f"Station '{location_id}' not found.")
        row = match.iloc[0]
        return {
            "id": str(row["station_id"]),
            "label": f"{row['station_id']} — {row['station_name']}",
            "category": category,
            "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]),
            "associated_cell_id": str(row["associated_cell_id"]),
            "charger_type": str(row["charger_type"]),
            "power_kw": float(row["power_kw"]),
        }

    if category == "Candidate Location (SYNTHETIC)":
        if ws.candidates_df is None:
            raise ValueError("Synthetic candidate locations are not loaded.")
        match = ws.candidates_df[ws.candidates_df["candidate_id"].astype(str) == str(location_id)]
        if len(match) == 0:
            raise ValueError(f"Candidate '{location_id}' not found.")
        row = match.iloc[0]
        return {
            "id": str(row["candidate_id"]),
            "label": f"{row['candidate_id']} — {row['site_type']}",
            "category": category,
            "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]),
            "associated_cell_id": str(row["associated_cell_id"]),
            "nearby_demand_score": float(row["nearby_demand_score"]),
        }

    raise ValueError(f"Unsupported location category '{category}'.")


def find_nearest_targets_for_cell(
    ws: DistanceSimilarityWorkspace,
    cell_id: str,
    target_category: str = "Charging Station (SYNTHETIC)",
    method: str = "haversine",
) -> pd.DataFrame:
    """
    Rank all stations or candidate sites by distance from a selected demand grid cell.
    """
    origin = resolve_location_record(ws, "Demand Grid Cell", cell_id)
    if target_category == "Charging Station (SYNTHETIC)":
        if ws.stations_df is None or len(ws.stations_df) == 0:
            raise ValueError("No synthetic charging stations available.")
        targets_df = ws.stations_df.copy()
        id_col = "station_id"
        name_col = "station_name"
    elif target_category == "Candidate Location (SYNTHETIC)":
        if ws.candidates_df is None or len(ws.candidates_df) == 0:
            raise ValueError("No synthetic candidate locations available.")
        targets_df = ws.candidates_df.copy()
        id_col = "candidate_id"
        name_col = "site_type"
    else:
        raise ValueError(f"Unsupported nearest-target category '{target_category}'.")

    origin_df = pd.DataFrame(
        [{"cell_id": origin["id"], "latitude": origin["latitude"], "longitude": origin["longitude"]}]
    )
    hav_mat = build_distance_matrix(origin_df, targets_df, "cell_id", id_col, method="haversine")["matrix_df"]
    euc_mat = build_distance_matrix(origin_df, targets_df, "cell_id", id_col, method="euclidean")["matrix_df"]
    man_mat = build_distance_matrix(origin_df, targets_df, "cell_id", id_col, method="manhattan")["matrix_df"]

    out = pd.DataFrame(
        {
            "target_id": targets_df[id_col].astype(str).values,
            "target_label": targets_df[name_col].astype(str).values,
            "associated_cell_id": targets_df["associated_cell_id"].astype(str).values,
            "latitude": targets_df["latitude"].astype(float).values,
            "longitude": targets_df["longitude"].astype(float).values,
            "haversine_km": np.round(hav_mat.iloc[0].to_numpy(dtype=float), 4),
            "euclidean_km": np.round(euc_mat.iloc[0].to_numpy(dtype=float), 4),
            "manhattan_km": np.round(man_mat.iloc[0].to_numpy(dtype=float), 4),
        }
    )

    sort_col_map = {
        "haversine": "haversine_km",
        "euclidean": "euclidean_km",
        "manhattan": "manhattan_km",
    }
    sort_col = sort_col_map.get(method.strip().lower(), "haversine_km")
    out = out.sort_values(sort_col, ascending=True).reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out


def build_manual_location_record(label: str, latitude: float, longitude: float) -> dict[str, Any]:
    """Create a validated manual-coordinate location record for testing distance math."""
    lat, lon = validate_coordinate_pair(latitude, longitude)
    return {
        "id": label,
        "label": f"{label} ({lat:.5f}, {lon:.5f})",
        "category": "Manual Coordinates",
        "latitude": lat,
        "longitude": lon,
        "associated_cell_id": None,
        "data_provenance": "USER_MANUAL_COORDINATES",
    }


def analyze_distance_pair(
    ws: DistanceSimilarityWorkspace,
    origin_category: str,
    origin_id: str,
    dest_category: str,
    dest_id: str,
    include_road: bool = True,
    allow_road_network: bool = True,
    osrm_base_url: str = OSRM_DEFAULT_BASE_URL,
    timeout_sec: float = 4.5,
    origin_override: dict[str, Any] | None = None,
    dest_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute full multi-method distance comparison and exportable CSV between two locations."""
    origin = origin_override if origin_override is not None else resolve_location_record(ws, origin_category, origin_id)
    dest = dest_override if dest_override is not None else resolve_location_record(ws, dest_category, dest_id)

    comp = compare_all_distances(
        origin["latitude"],
        origin["longitude"],
        dest["latitude"],
        dest["longitude"],
        projected_crs=CRS_PROJECTED,
        include_road=include_road,
        allow_road_network=allow_road_network,
        osrm_base_url=osrm_base_url,
        timeout_sec=timeout_sec,
    )

    provenance = (
        "REAL_GIS + SYNTHETIC_PROTOTYPE"
        if "SYNTHETIC" in origin["category"] or "SYNTHETIC" in dest["category"]
        else "REAL_GIS_DERIVED"
    )
    export_df = comp["comparison_df"].copy()
    export_df.insert(0, "origin_id", origin["id"])
    export_df.insert(1, "origin_category", origin["category"])
    export_df.insert(2, "origin_lat", origin["latitude"])
    export_df.insert(3, "origin_lon", origin["longitude"])
    export_df.insert(4, "destination_id", dest["id"])
    export_df.insert(5, "destination_category", dest["category"])
    export_df.insert(6, "destination_lat", dest["latitude"])
    export_df.insert(7, "destination_lon", dest["longitude"])
    export_df["status"] = export_df["availability"].str.upper()
    export_df["detour_ratio"] = comp["detour_ratio"] if comp["detour_ratio"] is not None else "UNAVAILABLE"
    export_df["data_provenance"] = provenance
    for col in ("distance_km", "distance_m"):
        export_df[col] = export_df[col].apply(lambda v: "UNAVAILABLE" if pd.isna(v) else v)

    return {
        "origin": origin,
        "destination": dest,
        "comparison_df": comp["comparison_df"],
        "export_df": export_df,
        "csv_bytes": export_df.to_csv(index=False).encode("utf-8"),
        "haversine": comp["haversine"],
        "euclidean": comp["euclidean"],
        "manhattan": comp["manhattan"],
        "road_network": comp["road_network"],
        "detour_ratio": comp["detour_ratio"],
        "data_provenance": provenance,
    }


def generate_distance_matrix_payload(
    origins_df: pd.DataFrame,
    destinations_df: pd.DataFrame,
    origin_id_col: str,
    dest_id_col: str,
    method: str = "haversine",
    unit: str = "km",
    allow_road_network: bool = False,
) -> dict[str, Any]:
    """Compute a distance matrix and format exportable CSV bytes."""
    return build_distance_matrix(
        origins_df=origins_df,
        destinations_df=destinations_df,
        origin_id_col=origin_id_col,
        dest_id_col=dest_id_col,
        method=method,
        unit=unit,
        allow_road_network=allow_road_network,
    )


def analyze_similarity_pair(
    demand_df: pd.DataFrame,
    cell_a_id: str,
    cell_b_id: str,
    feature_cols: Sequence[str],
    method: str = "cosine",
    standardize: str = "none",
    missing_policy: str = "exclude",
    top_n: int = 10,
) -> dict[str, Any]:
    """
    Compare two demand grid cells on selected numerical features without mutating demand_df.

    Separately computes geographical Haversine distance so profile similarity and
    geographic proximity are never conflated.
    """
    if demand_df is None or len(demand_df) == 0:
        raise ValueError("Demand dataset is not loaded.")
    if len(feature_cols) == 0:
        raise ValueError("Select at least one numerical demand attribute.")
    method_key = method.strip().lower()
    if method_key == "pearson" and len(feature_cols) < 2:
        raise ValueError("Pearson correlation requires at least 2 selected demand attributes.")

    row_a_raw = demand_df[demand_df["cell_id"].astype(str) == str(cell_a_id)]
    row_b_raw = demand_df[demand_df["cell_id"].astype(str) == str(cell_b_id)]
    if len(row_a_raw) == 0 or len(row_b_raw) == 0:
        raise ValueError("Selected cell IDs were not found in the demand dataset.")

    raw_a = row_a_raw.iloc[0]
    raw_b = row_b_raw.iloc[0]

    scaled_df, scaling_meta = preprocess_demand_features(
        demand_df,
        feature_cols,
        scaling_method=standardize,
        missing_policy=missing_policy,
    )
    scaled_a = scaled_df[scaled_df["cell_id"].astype(str) == str(cell_a_id)].iloc[0]
    scaled_b = scaled_df[scaled_df["cell_id"].astype(str) == str(cell_b_id)].iloc[0]

    vec_a = scaled_a[list(feature_cols)]
    vec_b = scaled_b[list(feature_cols)]
    cos_res = cosine_similarity(vec_a, vec_b, features=feature_cols)
    pear_res = (
        pearson_correlation(vec_a, vec_b, features=feature_cols)
        if len(feature_cols) >= 2
        else None
    )
    sim_res = cos_res if method_key == "cosine" else pear_res

    geo_res = haversine_distance(
        float(raw_a["latitude"]),
        float(raw_a["longitude"]),
        float(raw_b["latitude"]),
        float(raw_b["longitude"]),
    )

    feature_rows: list[dict[str, Any]] = []
    for col in feature_cols:
        va_raw = float(raw_a[col]) if pd.notna(raw_a[col]) else np.nan
        vb_raw = float(raw_b[col]) if pd.notna(raw_b[col]) else np.nan
        va_used = float(scaled_a[col]) if pd.notna(scaled_a[col]) else np.nan
        vb_used = float(scaled_b[col]) if pd.notna(scaled_b[col]) else np.nan
        feature_rows.append(
            {
                "feature": col,
                "feature_label": FEATURE_LABELS.get(col, col),
                "cell_a_raw": round(va_raw, 2) if np.isfinite(va_raw) else np.nan,
                "cell_b_raw": round(vb_raw, 2) if np.isfinite(vb_raw) else np.nan,
                "raw_diff": round(va_raw - vb_raw, 2) if np.isfinite(va_raw) and np.isfinite(vb_raw) else np.nan,
                "cell_a_analysis_val": round(va_used, 4) if np.isfinite(va_used) else np.nan,
                "cell_b_analysis_val": round(vb_used, 4) if np.isfinite(vb_used) else np.nan,
            }
        )
    feature_comparison_df = pd.DataFrame(feature_rows)

    ranked_bundle = build_most_similar_areas_ranking(
        demand_df,
        reference_id=cell_a_id,
        feature_cols=feature_cols,
        method=method_key,
        scaling_method=standardize,
        missing_policy=missing_policy,
        top_n=top_n,
    )
    ranked_df = ranked_bundle["ranked_df"]

    export_df = feature_comparison_df.copy()
    export_df.insert(0, "cell_a_id", str(cell_a_id))
    export_df.insert(1, "cell_b_id", str(cell_b_id))
    export_df["similarity_method"] = sim_res.method if sim_res else method_key
    export_df["preprocessing"] = standardize
    export_df["missing_policy"] = missing_policy
    export_df["similarity_score"] = (
        round(sim_res.score, 6) if sim_res and sim_res.valid and sim_res.score is not None else "UNAVAILABLE"
    )
    export_df["cosine_score"] = (
        round(cos_res.score, 6) if cos_res.valid and cos_res.score is not None else "UNAVAILABLE"
    )
    export_df["pearson_r"] = (
        round(pear_res.score, 6) if pear_res and pear_res.valid and pear_res.score is not None else "UNAVAILABLE"
    )
    export_df["geo_haversine_km"] = round(geo_res.distance_km or 0.0, 4)
    export_df["status"] = "AVAILABLE" if (sim_res and sim_res.valid) else "UNAVAILABLE"
    export_df["data_provenance"] = "SYNTHETIC_PROTOTYPE"

    return {
        "cell_a": raw_a.to_dict(),
        "cell_b": raw_b.to_dict(),
        "similarity": sim_res,
        "cosine_result": cos_res,
        "pearson_result": pear_res,
        "geo_distance_km": round(geo_res.distance_km or 0.0, 4),
        "standardization": standardize,
        "missing_policy": missing_policy,
        "scaling_meta": scaling_meta,
        "feature_comparison_df": feature_comparison_df,
        "ranked_similar_df": ranked_df,
        "has_negative_correlations": ranked_bundle["has_negative_correlations"],
        "export_df": export_df,
        "csv_bytes": export_df.to_csv(index=False).encode("utf-8"),
        "ranked_csv_bytes": ranked_bundle["csv_bytes"],
    }


def generate_similarity_matrix_payload(
    subset_df: pd.DataFrame,
    feature_cols: Sequence[str],
    method: str = "cosine",
    standardize: str = "none",
    missing_policy: str = "exclude",
) -> dict[str, Any]:
    """Compute pairwise similarity matrix and matching geographic distance matrix."""
    sim_bundle = build_similarity_matrix(
        df=subset_df,
        feature_cols=feature_cols,
        id_col="cell_id",
        method=method,
        scaling_method=standardize,
        missing_policy=missing_policy,
    )
    geo_bundle = build_distance_matrix(
        origins_df=subset_df,
        destinations_df=subset_df,
        origin_id_col="cell_id",
        dest_id_col="cell_id",
        method="haversine",
        unit="km",
    )
    return {
        **sim_bundle,
        "geo_distance_matrix_df": geo_bundle["matrix_df"],
    }


MEASURE_EXPLANATIONS: dict[str, dict[str, str]] = {
    "Haversine": {
        "name": "Haversine Distance",
        "category": "Geographical Great-Circle Distance",
        "purpose": "Measures the shortest arc distance between two latitude/longitude points over a spherical Earth model.",
        "formula_latex": (
            r"a = \sin^2\!\left(\frac{\Delta\phi}{2}\right) + \cos(\phi_1)\cos(\phi_2)\sin^2\!\left(\frac{\Delta\lambda}{2}\right), "
            r"\quad d = 2R\arcsin(\sqrt{a})"
        ),
        "useful_when": "Comparing geographical separation directly from WGS84 GPS coordinates anywhere on Earth.",
        "limitation": "Ignores streets, rivers, one-way roads, and elevation; always shorter than or equal to actual driving distance.",
    },
    "Euclidean": {
        "name": "Euclidean Distance (EPSG:32643)",
        "category": "Projected Planar Straight-Line Distance",
        "purpose": "Calculates straight-line metric distance after projecting WGS84 coordinates into Tumakuru's UTM Zone 43N plane (metres).",
        "formula_latex": r"d = \sqrt{(x_2 - x_1)^2 + (y_2 - y_1)^2}",
        "useful_when": "Performing planar GIS geometry, buffer radius checks, and spatial clustering in local projected metres.",
        "limitation": "Never valid on raw latitude/longitude degrees (where 1° longitude shrinks with cos(latitude)); still ignores road geometry.",
    },
    "Manhattan": {
        "name": "Manhattan Distance (L1, EPSG:32643)",
        "category": "Projected Axis-Aligned L1 Distance",
        "purpose": "Sums absolute East–West and North–South coordinate differences in projected metres.",
        "formula_latex": r"d = |x_2 - x_1| + |y_2 - y_1|",
        "useful_when": "Analyzing L1 grid-step separation or axis-aligned urban block layouts relative to straight-line Euclidean distance.",
        "limitation": "Does NOT represent actual Tumakuru road-network travel distance; depends on coordinate axis orientation.",
    },
    "Road network": {
        "name": "Road-Network Distance (OSRM)",
        "category": "Real Street-Network Travel Distance",
        "purpose": "Computes actual drivable route length along OpenStreetMap roads via an optional OSRM routing service.",
        "formula_latex": r"d_{\text{road}} = \sum_{e \in P^*} \text{length}(e)",
        "useful_when": "Estimating realistic EV driver detour and travel distance between demand zones and chargers.",
        "limitation": "Requires live OSRM connectivity; when offline or unreachable, ChargeMap explicitly reports unavailability instead of faking a route.",
    },
    "Cosine Similarity": {
        "name": "Cosine Similarity",
        "category": "Demand-Profile Vector Alignment",
        "purpose": "Measures the cosine of the angle between two demand feature vectors to compare their proportional mix of urban activities.",
        "formula_latex": r"\operatorname{cos}(A, B) = \frac{A \cdot B}{\|A\|\|B\|} = \frac{\sum_{i=1}^{k} A_i B_i}{\sqrt{\sum A_i^2}\sqrt{\sum B_i^2}}",
        "useful_when": "Finding zones with similar demand structure (e.g. two commercial hubs) regardless of whether overall intensity is scaled up or down.",
        "limitation": "Scale-invariant (treats [20, 40] and [60, 120] as 1.0 identical) and says NOTHING about geographical proximity.",
    },
    "Pearson Correlation": {
        "name": "Pearson Correlation (r)",
        "category": "Linear Pattern Co-variation",
        "purpose": "Measures strength and direction of the linear relationship across centered feature profiles.",
        "formula_latex": r"r = \frac{\sum_{i=1}^{k} (A_i - \bar{A})(B_i - \bar{B})}{\sqrt{\sum (A_i - \bar{A})^2}\sqrt{\sum (B_i - \bar{B})^2}}",
        "useful_when": "Testing whether two zones rise and fall together across the same demand indicators relative to their own mean levels.",
        "limitation": "Insensitive to additive offsets and constant scaling, undefined for constant vectors, and does not imply equal demand levels or geographic closeness.",
    },
}
