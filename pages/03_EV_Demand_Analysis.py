"""EV Demand & Synthetic Data Analysis — Milestone 3 Interactive Page."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import streamlit as st
from streamlit_folium import st_folium

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.data_acquisition.data_mode_service import (
    build_real_vs_synthetic_comparison,
    load_real_world_bundle,
    render_mode_banner_st,
    render_sidebar_mode_switcher,
)
from src.data_quality.provenance_validation import MODE_SYNTHETIC_DEMO
from src.demand.scenario_manager import (
    SyntheticScenarioBundle,
    generate_and_save_synthetic_scenario,
    load_saved_synthetic_scenario,
)
from src.geospatial.grid_generator import generate_study_grid
from src.ingestion.boundary_loader import load_default_tumakuru_boundary
from src.ingestion.road_loader import load_road_reference
from src.utils.config import STYLES_PATH
from src.utils.constants import (
    APP_NAME,
    CRS_GEOGRAPHIC,
    DEFAULT_CANDIDATE_COUNT,
    DEFAULT_DEMAND_WEIGHTS,
    DEFAULT_GRID_SIZE_M,
    DEFAULT_RANDOM_SEED,
    DEFAULT_SYNTHETIC_STATION_COUNT,
    STATION_SCENARIOS,
    SUPPORTED_GRID_SIZES_M,
)
from src.visualization.charts import (
    demand_category_chart,
    demand_distribution_histogram,
    demand_ranking_chart,
    zone_demand_comparison_chart,
)
from src.visualization.maps import build_infrastructure_map

st.set_page_config(
    page_title=f"EV Demand & Synthetic Data — {APP_NAME}",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_styles() -> None:
    if STYLES_PATH.exists():
        st.markdown(f"<style>{STYLES_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def main() -> None:
    _inject_styles()

    st.markdown(
        """
        <div class="cm-header-banner">
            <span class="cm-badge-prototype">SYNTHETIC DATA · MILESTONE 3</span>
            <h1 class="cm-title">EV Demand &amp; Synthetic Data Analysis</h1>
            <p class="cm-subtitle">
                Generate and explore simulated EV demand and charging infrastructure across the Tumakuru pilot area.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.session_state.get("demand_data_mode", MODE_SYNTHETIC_DEMO) == MODE_SYNTHETIC_DEMO:
        st.warning(
            "SYNTHETIC PROTOTYPE NOTICE: All EV demand indicators, population proxies, existing "
            "charging stations, and candidate sites on this page are SYNTHETIC demonstration datasets, "
            "not measured EV demand or real operational charging stations."
        )

    boundary = load_default_tumakuru_boundary(save_processed=False)
    if boundary is None:
        st.error(
            "Study-area boundary is missing. Complete Milestone 2 or provide a valid boundary "
            "on the Infrastructure Map page before generating synthetic datasets."
        )
        return

    roads_res = load_road_reference(allow_network=False)

    # UI SECTION A — Scenario configuration (Sidebar)
    with st.sidebar:
        st.header("Scenario Configuration")
        seed = int(
            st.number_input(
                "Random Seed",
                min_value=0,
                max_value=999_999,
                value=DEFAULT_RANDOM_SEED,
                step=1,
            )
        )
        grid_size_m = int(
            st.selectbox(
                "Grid Resolution",
                options=list(SUPPORTED_GRID_SIZES_M),
                index=list(SUPPORTED_GRID_SIZES_M).index(DEFAULT_GRID_SIZE_M),
                format_func=lambda v: f"{v} m × {v} m",
            )
        )
        station_count = int(
            st.number_input(
                "Synthetic Charging Stations",
                min_value=1,
                max_value=100,
                value=DEFAULT_SYNTHETIC_STATION_COUNT,
                step=1,
            )
        )
        candidate_count = int(
            st.number_input(
                "Synthetic Candidate Locations",
                min_value=1,
                max_value=300,
                value=DEFAULT_CANDIDATE_COUNT,
                step=1,
            )
        )
        station_scenario = st.selectbox(
            "Station Distribution Scenario",
            options=list(STATION_SCENARIOS),
            index=0,
            format_func=lambda s: "Uneven Coverage (Gap Demo)" if s == "uneven_coverage" else "Balanced Coverage",
        )

        st.divider()
        st.subheader("Demand Score Weights")
        st.caption("If weights do not sum to 1.0, ChargeMap explicitly normalizes them.")
        w_ev = st.slider("EV Demand Proxy", 0.0, 1.0, float(DEFAULT_DEMAND_WEIGHTS["ev_demand_proxy"]), 0.05)
        w_pop = st.slider("Population Proxy", 0.0, 1.0, float(DEFAULT_DEMAND_WEIGHTS["population_proxy"]), 0.05)
        w_comm = st.slider("Commercial Activity", 0.0, 1.0, float(DEFAULT_DEMAND_WEIGHTS["commercial_activity"]), 0.05)
        w_road = st.slider("Road Accessibility", 0.0, 1.0, float(DEFAULT_DEMAND_WEIGHTS["road_accessibility"]), 0.05)

        weights = {
            "ev_demand_proxy": w_ev,
            "population_proxy": w_pop,
            "commercial_activity": w_comm,
            "road_accessibility": w_road,
        }

        st.divider()
        # UI SECTION B — Explicit Generate button (never auto-runs on every rerun)
        generate_clicked = st.button("Generate Synthetic Scenario", type="primary", use_container_width=True)

        st.divider()
        demand_mode = render_sidebar_mode_switcher(st.sidebar, key="demand_data_mode", default_mode=MODE_SYNTHETIC_DEMO)

        st.divider()
        st.subheader("Analytical Modules")
        try:
            st.page_link(
                "pages/04_Distance_Similarity_Analysis.py",
                label="Distance & Similarity Studio",
                icon="📐",
                help="Explore geographical distance, compare demand profiles and discover spatial relationships.",
            )
            st.page_link(
                "pages/05_Spatial_Clustering.py",
                label="Spatial Clustering Studio",
                icon="🧩",
                help="Discover geographical concentration and compare K-Means, DBSCAN, and K-Medoids.",
            )
            st.page_link(
                "pages/06_Charging_Coverage_Analysis.py",
                label="Charging Coverage Studio",
                icon="📡",
                help="Evaluate station accessibility, demand-weighted coverage, and underserved gaps.",
            )
            st.page_link(
                "pages/07_Optimal_Charging_Location.py",
                label="Optimal Charging Location Studio",
                icon="🎯",
            )
            st.page_link(
                "pages/08_Integrated_Analysis.py",
                label="Integrated Analysis Workspace",
                icon="🧭",
            )
            st.page_link(
                "pages/09_Data_Quality_And_Sources.py",
                label="Data Quality & Real Sources",
                icon="🛡️",
            )
        except Exception:
            pass

    if demand_mode != MODE_SYNTHETIC_DEMO:
        render_mode_banner_st(st, demand_mode)
        rw = load_real_world_bundle(auto_build=True)
        master_df = rw["master_gdf"].drop(columns=["geometry"])
        r1 = st.columns(5)
        r1[0].metric("Verified Tumkur CC Cells", f"{len(master_df):,}")
        r1[1].metric("BEE Real Sites (Tumkur CC)", f"{len(rw['municipal_stations_gdf']):,}")
        r1[2].metric("WorldPop 2020 Grid Pop", f"{float(master_df['population_estimate'].sum()):,.0f}")
        r1[3].metric("Observed kWh / Sessions", "NOT AVAILABLE")
        r1[4].metric("KA-06 EV Registrations", "AWAITING EXPORT")
        if demand_mode == "COMPARATIVE_EVALUATION":
            st.subheader("Real World vs Synthetic Prototype Comparison")
            st.dataframe(build_real_vs_synthetic_comparison(), use_container_width=True)
        else:
            st.subheader("Real-World Population, OSM Road Accessibility & Modelled Demand Proxy")
            show_c = [
                c
                for c in (
                    "cell_id",
                    "population_estimate",
                    "osm_road_density_km_per_sqkm",
                    "nearest_major_road_m",
                    "verified_station_count",
                    "nearest_verified_station_m",
                    "potential_demand_proxy_score",
                    "proxy_demand_tier",
                    "demand_provenance",
                    "observed_utilization_status",
                )
                if c in master_df.columns
            ]
            st.dataframe(master_df[show_c], use_container_width=True, height=440)
        return

    if "synthetic_bundle" not in st.session_state:
        st.session_state["synthetic_bundle"] = load_saved_synthetic_scenario()

    if generate_clicked:
        if sum(weights.values()) <= 0.0:
            st.error("At least one demand weight must be greater than 0.")
        else:
            with st.spinner("Generating, validating, and saving synthetic Tumakuru scenario..."):
                try:
                    grid_gdf = generate_study_grid(boundary.gdf_wgs84, grid_size_m=grid_size_m)
                    bundle = generate_and_save_synthetic_scenario(
                        boundary=boundary,
                        grid_gdf=grid_gdf,
                        roads_gdf=roads_res.gdf,
                        seed=seed,
                        station_count=station_count,
                        candidate_count=candidate_count,
                        station_scenario=station_scenario,
                        weights=weights,
                        grid_size_m=grid_size_m,
                        save_files=True,
                    )
                    st.session_state["synthetic_bundle"] = bundle
                    st.success(
                        f"Generated and validated scenario '{bundle.metadata['scenario_id']}': "
                        f"{len(bundle.demand_df)} demand cells, {len(bundle.stations_df)} synthetic stations, "
                        f"{len(bundle.candidates_df)} candidate sites."
                    )
                except Exception as exc:
                    st.error(f"Scenario generation failed safely without overwriting saved data: {exc}")

    bundle: SyntheticScenarioBundle | None = st.session_state.get("synthetic_bundle")
    if bundle is None:
        st.info(
            "No synthetic scenario has been generated yet. Configure parameters in the sidebar "
            "and click **Generate Synthetic Scenario**."
        )
        return

    demand_df = bundle.demand_df
    meta = bundle.metadata

    # UI SECTION C — Dataset summary
    st.subheader("Synthetic Scenario Summary")
    st.caption(
        f"Scenario ID: `{meta['scenario_id']}` | Seed: `{meta['random_seed']}` | "
        f"Boundary Status: `{meta['boundary_status']}` | Weights Used: `{meta['demand_weights']}`"
    )

    r1 = st.columns(5)
    r1[0].metric("Grid Cells", f"{meta['number_of_grid_cells']:,}")
    r1[1].metric("Demand Records", f"{len(demand_df):,}")
    r1[2].metric("High-Demand Cells", f"{int((demand_df['demand_category'] == 'High').sum()):,}")
    r1[3].metric("Medium-Demand Cells", f"{int((demand_df['demand_category'] == 'Medium').sum()):,}")
    r1[4].metric("Low-Demand Cells", f"{int((demand_df['demand_category'] == 'Low').sum()):,}")

    r2 = st.columns(5)
    r2[0].metric("Synthetic Stations", f"{len(bundle.stations_df):,}")
    r2[1].metric("Candidate Locations", f"{len(bundle.candidates_df):,}")
    r2[2].metric("Avg Demand Score", f"{demand_df['demand_score'].mean():.2f}")
    r2[3].metric("Max Demand Score", f"{demand_df['demand_score'].max():.2f}")
    r2[4].metric("Min Demand Score", f"{demand_df['demand_score'].min():.2f}")

    # UI SECTION D — Demand visualizations
    st.subheader("Synthetic Demand Analytics")
    c_left, c_right = st.columns(2)
    with c_left:
        st.plotly_chart(demand_distribution_histogram(demand_df), use_container_width=True)
    with c_right:
        st.plotly_chart(zone_demand_comparison_chart(demand_df), use_container_width=True)

    c_left2, c_right2 = st.columns(2)
    with c_left2:
        st.plotly_chart(demand_category_chart(demand_df), use_container_width=True)
    with c_right2:
        st.plotly_chart(demand_ranking_chart(demand_df, top_n=15), use_container_width=True)

    # UI SECTION F — Integrated geographical visualization
    st.subheader("Geographical Demand & Synthetic Infrastructure Map")
    active_grid = generate_study_grid(boundary.gdf_wgs84, grid_size_m=int(meta["grid_size_m"]))
    m_col1, m_col2, m_col3, m_col4 = st.columns(4)
    show_heat = m_col1.checkbox("Synthetic Demand Heatmap", value=True)
    show_stn = m_col2.checkbox("Synthetic Stations", value=True)
    show_cand = m_col3.checkbox("Synthetic Candidates", value=True)
    show_anc = m_col4.checkbox("Synthetic Hotspot Anchors", value=False)

    fmap = build_infrastructure_map(
        center_lat=boundary.centroid_lat,
        center_lon=boundary.centroid_lon,
        zoom_start=13,
        boundary_gdf=boundary.gdf_wgs84,
        grid_gdf=active_grid,
        roads_gdf=None,
        show_boundary=True,
        show_grid=True,
        show_roads=False,
        demand_df=demand_df,
        stations_gdf=bundle.stations_gdf,
        candidates_gdf=bundle.candidates_gdf,
        anchors=bundle.anchors,
        show_demand_heatmap=show_heat,
        show_stations=show_stn,
        show_candidates=show_cand,
        show_anchors=show_anc,
    )
    st_folium(
        fmap,
        key=f"demand_map_{meta['scenario_id']}",
        use_container_width=True,
        height=560,
        returned_objects=[],
    )

    # UI SECTION E — Dataset Explorer & Downloads
    st.subheader("Explore & Download Synthetic Datasets")
    f_col1, f_col2 = st.columns(2)
    selected_zones = f_col1.multiselect(
        "Filter by Zone Type",
        options=sorted(demand_df["zone_type"].unique().tolist()),
        default=sorted(demand_df["zone_type"].unique().tolist()),
    )
    selected_cats = f_col2.multiselect(
        "Filter by Demand Category",
        options=["High", "Medium", "Low"],
        default=["High", "Medium", "Low"],
    )

    filtered = demand_df[
        demand_df["zone_type"].isin(selected_zones) & demand_df["demand_category"].isin(selected_cats)
    ].sort_values("demand_score", ascending=False)
    st.dataframe(filtered, use_container_width=True, height=340)

    d1, d2, d3, d4, d5 = st.columns(5)
    d1.download_button(
        "Demand CSV",
        data=demand_df.to_csv(index=False).encode("utf-8"),
        file_name="ev_demand.csv",
        mime="text/csv",
        use_container_width=True,
    )
    d2.download_button(
        "Stations CSV",
        data=bundle.stations_df.to_csv(index=False).encode("utf-8"),
        file_name="charging_stations.csv",
        mime="text/csv",
        use_container_width=True,
    )
    d3.download_button(
        "Stations GeoJSON",
        data=bundle.stations_gdf.to_crs(CRS_GEOGRAPHIC).to_json().encode("utf-8"),
        file_name="charging_stations.geojson",
        mime="application/geo+json",
        use_container_width=True,
    )
    d4.download_button(
        "Candidates CSV",
        data=bundle.candidates_df.to_csv(index=False).encode("utf-8"),
        file_name="candidate_sites.csv",
        mime="text/csv",
        use_container_width=True,
    )
    d5.download_button(
        "Candidates GeoJSON",
        data=bundle.candidates_gdf.to_crs(CRS_GEOGRAPHIC).to_json().encode("utf-8"),
        file_name="candidate_sites.geojson",
        mime="application/geo+json",
        use_container_width=True,
    )

    with st.expander("Scenario Metadata & Provenance JSON"):
        st.code(json.dumps(meta, indent=2), language="json")


if __name__ == "__main__":
    main()
