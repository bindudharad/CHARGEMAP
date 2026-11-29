"""Unified ChargeMap operating-mode adapter isolating Real Verified, Real+Proxy, Synthetic, and Comparative modes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

from src.data_acquisition.real_world_master import build_real_world_master_dataset
from src.data_quality.provenance_validation import (
    ALL_DATA_MODES,
    MODE_COMPARATIVE,
    MODE_LABELS,
    MODE_REAL_PLUS_PROXIES,
    MODE_SYNTHETIC_DEMO,
    MODE_VERIFIED_REAL,
    validate_mode_purity,
)
from src.demand.scenario_manager import load_saved_synthetic_scenario
from src.geospatial.spatial_helpers import ensure_crs
from src.ingestion.boundary_loader import load_default_tumakuru_boundary
from src.ingestion.road_loader import load_road_reference
from src.utils.config import DATA_DIR, PROCESSED_DATA_DIR
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


def load_real_world_bundle(data_dir: Path | None = None, auto_build: bool = True) -> dict[str, Any]:
    """
    Load processed real-world Tumakuru datasets; automatically build them from cached official
    raw files if not yet materialized on disk.
    """
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    proc_rw = base / "processed" / "real_world"
    meta_dir = base / "metadata"

    master_geo = proc_rw / "master_real_dataset" / "tumakuru_master_real_grid.geojson"
    mun_geo = proc_rw / "charging_stations" / "tumakuru_bee_sites_municipal.geojson"
    dist_geo = proc_rw / "charging_stations" / "tumakuru_bee_sites_district_all.geojson"
    cw_csv = proc_rw / "charging_stations" / "tumakuru_bee_source_crosswalk.csv"
    dup_csv = proc_rw / "charging_stations" / "tumakuru_bee_duplicate_review.csv"
    pop_csv = proc_rw / "population" / "tumakuru_grid_population_worldpop2020.csv"
    road_csv = proc_rw / "demand_features" / "tumakuru_grid_road_accessibility.csv"
    proxy_csv = proc_rw / "demand_features" / "tumakuru_modelled_potential_demand_proxy.csv"

    if not master_geo.exists() and auto_build:
        build_real_world_master_dataset(project_root=base.parent if base.name == "data" else None)

    master_gdf = ensure_crs(gpd.read_file(master_geo), CRS_GEOGRAPHIC)
    mun_gdf = ensure_crs(gpd.read_file(mun_geo), CRS_GEOGRAPHIC)
    dist_gdf = ensure_crs(gpd.read_file(dist_geo), CRS_GEOGRAPHIC)
    crosswalk_df = pd.read_csv(cw_csv) if cw_csv.exists() else pd.DataFrame()
    duplicate_review_df = pd.read_csv(dup_csv) if dup_csv.exists() else pd.DataFrame()
    pop_df = pd.read_csv(pop_csv) if pop_csv.exists() else pd.DataFrame()
    road_df = pd.read_csv(road_csv) if road_csv.exists() else pd.DataFrame()
    proxy_df = pd.read_csv(proxy_csv) if proxy_csv.exists() else pd.DataFrame()

    scores_csv = meta_dir / "DATA_QUALITY_SCORES.csv"
    reg_csv = meta_dir / "DATA_SOURCE_REGISTER.csv"
    manifest_json = meta_dir / "DATASET_MANIFEST.json"

    quality_scores_df = pd.read_csv(scores_csv) if scores_csv.exists() else pd.DataFrame()
    source_register_df = pd.read_csv(reg_csv) if reg_csv.exists() else pd.DataFrame()
    manifest_payload = json.loads(manifest_json.read_text(encoding="utf-8")) if manifest_json.exists() else {}

    # Strict provenance check ensuring zero synthetic rows exist in processed real layers
    if "data_provenance" in mun_gdf.columns and len(mun_gdf) > 0:
        validate_mode_purity(MODE_VERIFIED_REAL, mun_gdf["data_provenance"].tolist(), context="municipal_stations")
    if "demand_provenance" in master_gdf.columns and len(master_gdf) > 0:
        validate_mode_purity(
            MODE_REAL_PLUS_PROXIES,
            master_gdf["demand_provenance"].dropna().tolist(),
            context="master_real_grid",
        )

    return {
        "master_gdf": master_gdf,
        "municipal_stations_gdf": mun_gdf,
        "district_stations_gdf": dist_gdf,
        "crosswalk_df": crosswalk_df,
        "duplicate_review_df": duplicate_review_df,
        "population_df": pop_df,
        "road_df": road_df,
        "proxy_df": proxy_df,
        "quality_scores_df": quality_scores_df,
        "source_register_df": source_register_df,
        "manifest": manifest_payload,
    }


def get_mode_metadata(mode: str) -> dict[str, Any]:
    """Return structured UI badge, active layer flags, and honest limitation warnings for an operating mode."""
    m = str(mode).strip().upper()
    if m not in ALL_DATA_MODES:
        raise ValueError(f"Invalid ChargeMap mode '{mode}'.")

    if m == MODE_VERIFIED_REAL:
        return {
            "mode": m,
            "label": MODE_LABELS[m],
            "badge": "VERIFIED REAL OBSERVATIONS ONLY (NO SYNTHETIC / NO PROXY)",
            "severity": "info",
            "allows_demand_proxy": False,
            "allows_synthetic": False,
            "observed_kwh_status": "NOT_AVAILABLE_PUBLICLY",
            "ev_registration_status": "AWAITING_MANUAL_EXPORT",
            "grid_feasibility_status": "UNKNOWN",
            "summary": (
                "Displays only directly observed/official Tumakuru layers: verified KGIS study boundary, "
                "BEE Oct 2025 charging station snapshot (18 physical sites inside Tumkur CC, operational status listed_status_unknown), "
                "WorldPop 2020 gridded population baseline, and cached OSM road accessibility (5,417 ways). "
                "Synthetic EV demand, synthetic candidates, and modelled demand proxies are excluded."
            ),
        }

    if m == MODE_REAL_PLUS_PROXIES:
        return {
            "mode": m,
            "label": MODE_LABELS[m],
            "badge": "REAL OBSERVATIONS + TRANSPARENT MODELLED POTENTIAL PROXY",
            "severity": "warning",
            "allows_demand_proxy": True,
            "allows_synthetic": False,
            "observed_kwh_status": "NOT_AVAILABLE_PUBLICLY",
            "ev_registration_status": "AWAITING_MANUAL_EXPORT",
            "grid_feasibility_status": "UNKNOWN",
            "summary": (
                "Pairs verified real Tumakuru BEE stations (18 Tumkur CC sites) and OSM roads with the explicit "
                "MODELLED_POTENTIAL_DEMAND_PROXY (WorldPop 2020 population + OSM road density). "
                "Proxy scores measure geographical potential, NOT observed kWh sessions or VAHAN registrations."
            ),
        }

    if m == MODE_COMPARATIVE:
        return {
            "mode": m,
            "label": MODE_LABELS[m],
            "badge": "COMPARATIVE AUDIT — REAL VS SYNTHETIC SIDE BY SIDE",
            "severity": "info",
            "allows_demand_proxy": True,
            "allows_synthetic": True,
            "observed_kwh_status": "NOT_AVAILABLE_PUBLICLY (Real) vs PROTOTYPE (Synthetic)",
            "ev_registration_status": "AWAITING_MANUAL_EXPORT",
            "grid_feasibility_status": "UNKNOWN",
            "summary": (
                "Compares verified BEE real-world station topology & real-proxy distribution against the preserved "
                "Synthetic Demonstration Scenario (12 stations, 40 candidates, 315 synthetic demand zones) without blending records."
            ),
        }

    return {
        "mode": MODE_SYNTHETIC_DEMO,
        "label": MODE_LABELS[MODE_SYNTHETIC_DEMO],
        "badge": "SYNTHETIC DEMONSTRATION MODE (PROTOTYPE)",
        "severity": "warning",
        "allows_demand_proxy": True,
        "allows_synthetic": True,
        "observed_kwh_status": "SYNTHETIC PROTOTYPE",
        "ev_registration_status": "SYNTHETIC PROTOTYPE",
        "grid_feasibility_status": "SYNTHETIC PROTOTYPE",
        "summary": (
            "Uses verified Tumakuru KGIS boundary and OSM roads paired with deterministic synthetic demand, "
            "12 synthetic charging stations, and 40 synthetic candidate sites for full end-to-end algorithmic demonstration."
        ),
    }


def build_real_vs_synthetic_comparison(data_dir: Path | None = None) -> pd.DataFrame:
    """
    Construct a quantitative comparison summary between verified real Tumakuru datasets and the
    preserved synthetic prototype scenario without combining them into a mixed table.
    """
    rw = load_real_world_bundle(data_dir=data_dir)
    syn = load_saved_synthetic_scenario()

    mun_st = rw["municipal_stations_gdf"]
    dist_st = rw["district_stations_gdf"]
    master_rw = rw["master_gdf"]

    syn_st_cnt = len(syn.stations_df) if syn and syn.stations_df is not None else 0
    syn_cand_cnt = len(syn.candidates_df) if syn and syn.candidates_df is not None else 0
    syn_demand_mean = round(float(syn.demand_df["demand_score"].mean()), 2) if syn and syn.demand_df is not None else None

    rw_mun_cnt = len(mun_st)
    rw_dist_cnt = len(dist_st)
    rw_conn_cnt = int(mun_st["charging_point_count"].sum()) if "charging_point_count" in mun_st.columns else rw_mun_cnt
    rw_nearest_mean_m = round(float(pd.to_numeric(master_rw["nearest_verified_station_m"], errors="coerce").mean()), 1)

    rows = [
        {
            "Dimension": "Charging Sites inside Tumkur CC (64.12 km^2)",
            "Verified Real World": f"{rw_mun_cnt} canonical sites ({rw_conn_cnt} connectors; BEE Oct 2025)",
            "Synthetic Prototype": f"{syn_st_cnt} synthetic stations",
            "Honest Interpretation": "Real BEE network concentrates along core highway/commercial nodes; excludes post-Oct 2025 additions.",
        },
        {
            "Dimension": "Outer Tumakuru District Sites",
            "Verified Real World": f"{rw_dist_cnt - rw_mun_cnt} outer district sites (strictly outside municipal study boundary)",
            "Synthetic Prototype": "0 outside municipal extent",
            "Honest Interpretation": "City planning KPIs isolate Tumkur CC municipal sites from highway/district sites.",
        },
        {
            "Dimension": "Mean Cell Distance to Nearest Station",
            "Verified Real World": f"{rw_nearest_mean_m:,.1f} m (EPSG:32643)",
            "Synthetic Prototype": "Computed per synthetic topology",
            "Honest Interpretation": "Real distance reflects actual BEE spatial clustering vs prototype distribution.",
        },
        {
            "Dimension": "Population Basis",
            "Verified Real World": f"WorldPop 2020 grid sum {master_rw['population_estimate'].sum():,.0f} (Census 2011 CMC: 302,143)",
            "Synthetic Prototype": "Scaled population proxy feature in [0, 1]",
            "Honest Interpretation": "Real population carries explicit 2020/2011 epoch disclosures.",
        },
        {
            "Dimension": "Demand Signal Type",
            "Verified Real World": "Observed kWh: NOT_AVAILABLE_PUBLICLY | Proxy mean: "
            f"{float(master_rw['potential_demand_proxy_score'].mean()):.2f}/100 (MODELLED_POTENTIAL_DEMAND_PROXY)",
            "Synthetic Prototype": f"Synthetic demand_score mean {syn_demand_mean}/100",
            "Honest Interpretation": "Real proxy uses WorldPop 2020 + OSM roads only; never claims observed charging demand.",
        },
        {
            "Dimension": "Candidate Sites & Electrical Grid Capacity",
            "Verified Real World": f"0 verified municipal land parcels loaded (OSM/road corridors only; BESCOM capacity UNKNOWN)",
            "Synthetic Prototype": f"{syn_cand_cnt} road-snapped prototype candidates",
            "Honest Interpretation": "Real MCLP requires verified municipal land parcels or user-uploaded candidate GeoJSON.",
        },
    ]
    return pd.DataFrame(rows)


def prepare_coverage_inputs_for_mode(mode: str, data_dir: Path | None = None) -> dict[str, Any]:
    """
    Build clean, provenance-validated inputs compatible with ChargeMap analytical engines
    (`build_coverage_workspace`, clustering, distance & similarity) for the chosen operating mode.
    """
    meta = get_mode_metadata(mode)
    rw = load_real_world_bundle(data_dir=data_dir)
    boundary = load_default_tumakuru_boundary(save_processed=False)
    roads_res = load_road_reference(allow_network=False)

    if mode == MODE_SYNTHETIC_DEMO:
        syn = load_saved_synthetic_scenario()
        grid_path = PROCESSED_DATA_DIR / "grid_cells_500m.geojson"
        grid_gdf = ensure_crs(gpd.read_file(grid_path), CRS_GEOGRAPHIC) if grid_path.exists() else rw["master_gdf"][["cell_id", "geometry"]].copy()
        return {
            "mode_meta": meta,
            "grid_gdf": grid_gdf,
            "demand_df": syn.demand_df.copy() if syn and syn.demand_df is not None else pd.DataFrame(),
            "stations_df": syn.stations_gdf if syn and syn.stations_gdf is not None else syn.stations_df,
            "candidates_df": syn.candidates_gdf if syn and syn.candidates_gdf is not None else syn.candidates_df,
            "boundary_gdf": boundary.gdf_wgs84 if boundary else None,
            "roads_gdf": roads_res.gdf,
            "recommended_weight": "demand_score",
        }

    # For VERIFIED_REAL_DATA or REAL_DATA_PLUS_MODELLED_PROXIES
    master_gdf = rw["master_gdf"].copy()
    mun_st = rw["municipal_stations_gdf"].copy()
    mun_st["status"] = mun_st["station_operational_status"]
    mun_st["data_origin"] = mun_st["data_provenance"]

    demand_df = pd.DataFrame(master_gdf.drop(columns=["geometry"])).copy()
    demand_df["population_proxy"] = pd.to_numeric(demand_df["population_estimate"], errors="coerce").fillna(0.0)
    demand_df["road_accessibility"] = pd.to_numeric(demand_df["osm_road_density_km_per_sqkm"], errors="coerce").fillna(0.0)
    if mode == MODE_VERIFIED_REAL:
        # Strictly remove modelled demand proxy so nothing synthetic or modelled leaks into real-only view
        demand_df = demand_df.drop(columns=["potential_demand_proxy_score", "proxy_demand_tier"], errors="ignore")
        demand_df["data_origin"] = "OBSERVED_REAL_WORLD_BASELINES"
        rec_weight = "population_proxy"
    else:
        demand_df["data_origin"] = "MODELLED_POTENTIAL_DEMAND_PROXY"
        # Expose real-grounded analytical feature names cleanly alongside explicit provenance tags
        demand_df["ev_demand_proxy"] = pd.to_numeric(demand_df["potential_demand_proxy_score"], errors="coerce")
        rec_weight = "ev_demand_proxy"

    validate_mode_purity(mode, demand_df["data_origin"].unique().tolist(), context=f"mode_adapter_{mode}")
    return {
        "mode_meta": meta,
        "grid_gdf": master_gdf[["cell_id", "geometry"]].copy(),
        "demand_df": demand_df,
        "stations_df": mun_st,
        "candidates_df": None,  # Real mode has NO fabricated candidates; honest gap unless uploaded
        "boundary_gdf": boundary.gdf_wgs84 if boundary else None,
        "roads_gdf": roads_res.gdf,
        "recommended_weight": rec_weight,
    }


def render_mode_banner_st(st_mod: Any, mode: str) -> None:
    """Render standardized high-visibility operating-mode badge and honest data limitations in Streamlit."""
    meta = get_mode_metadata(mode)
    msg = f"**Operating Mode — {meta['badge']}**  \n{meta['summary']}"
    if meta["severity"] == "warning":
        st_mod.warning(msg)
    else:
        st_mod.info(msg)


def render_sidebar_mode_switcher(
    st_mod: Any,
    key: str,
    default_mode: str = MODE_SYNTHETIC_DEMO,
) -> str:
    """Render shared sidebar operating-mode selector without breaking default legacy workspace assertions."""
    options = list(ALL_DATA_MODES)
    idx = options.index(default_mode) if default_mode in options else 2
    st_mod.markdown("### 🛰️ Operating Data Mode")
    selected = st_mod.selectbox(
        "Active Dataset Mode",
        options=options,
        index=idx,
        format_func=lambda m: MODE_LABELS.get(m, m),
        key=key,
        help="Switch strictly between Verified Real Data (BEE Oct 2025 + WorldPop 2020 + OSM), Real + Modelled Proxy, Synthetic Prototype, or Comparative Audit.",
    )
    return str(selected)
