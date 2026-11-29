"""Data Quality, Real-World Sources & Verification Studio — ChargeMap Milestone 9."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

import folium
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.data_acquisition.bee_ev_yatra_importer import (
    import_manual_station_export,
    parse_mhi_pib_2246042_html,
)
from src.data_acquisition.bescom_importer import (
    get_electricity_grid_feasibility_status,
    get_public_utilization_status,
)
from src.data_acquisition.data_gov_connector import discover_karnataka_vehicle_resources
from src.data_acquisition.data_mode_service import (
    build_real_vs_synthetic_comparison,
    load_real_world_bundle,
    render_mode_banner_st,
)
from src.data_acquisition.data_normalizer import build_modelled_potential_demand_proxy
from src.data_acquisition.population_importer import CENSUS_2011_TUMKUR_CMC
from src.data_acquisition.real_world_master import build_real_world_master_dataset
from src.data_acquisition.vahan_importer import (
    VAHAN_TEMPLATE_COLUMNS,
    normalize_vahan_export,
)
from src.data_quality.provenance_validation import (
    ALL_DATA_MODES,
    MODE_LABELS,
    MODE_REAL_PLUS_PROXIES,
)
from src.geospatial.spatial_helpers import get_tumakuru_center
from src.ingestion.boundary_loader import load_default_tumakuru_boundary
from src.utils.config import DATA_DIR, RAW_DATA_DIR
from src.utils.constants import APP_NAME

st.set_page_config(
    page_title=f"Data Quality & Real Sources — {APP_NAME}",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_studio_css() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background: radial-gradient(circle at 12% 0%, #0a1824 0%, #05090e 55%, #030507 100%);
            color: #eef5fa;
            color-scheme: dark;
        }
        header[data-testid="stHeader"] {
            background: rgba(5, 9, 14, 0.94) !important;
            border-bottom: 1px solid rgba(0, 229, 255, 0.14);
        }
        header[data-testid="stHeader"] button,
        header[data-testid="stHeader"] span,
        header[data-testid="stHeader"] svg {
            color: #94a3b8 !important;
            fill: #94a3b8 !important;
        }
        [data-testid="stSidebar"] {
            background-color: #070d14;
            border-right: 1px solid rgba(0, 229, 255, 0.14);
        }
        [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] p, [data-testid="stSidebar"] label, [data-testid="stSidebar"] span,
        [data-testid="stSidebar"] a {
            color: #e2edf5 !important;
        }
        .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp p, .stApp label {
            color: #eef5fa;
        }
        div[data-testid="stMetric"] {
            background: rgba(11, 20, 30, 0.85);
            border: 1px solid rgba(0, 229, 255, 0.22);
            border-radius: 10px;
            padding: 12px 14px;
        }
        div[data-testid="stMetricLabel"] p {
            color: #9fb7c9 !important;
            font-size: 0.82rem !important;
        }
        div[data-testid="stMetricValue"] {
            color: #f4fbff !important;
            font-size: 1.18rem !important;
        }
        div[data-testid="stMetricDelta"], div[data-testid="stMetricDelta"] > div {
            background: rgba(16, 185, 129, 0.14) !important;
            color: #6ee7b7 !important;
            border-radius: 6px;
        }
        div[data-testid="stMetricDelta"] p, div[data-testid="stMetricDelta"] svg {
            color: #6ee7b7 !important;
            fill: #6ee7b7 !important;
        }
        div[data-testid="stAlert"], div[data-testid="stAlertContainer"], div[role="alert"] {
            background-color: rgba(12, 24, 38, 0.94) !important;
            border: 1px solid rgba(0, 229, 255, 0.28) !important;
            color: #eef5fa !important;
        }
        div[data-testid="stAlert"] *, div[data-testid="stAlertContainer"] *, div[role="alert"] * {
            color: #eef5fa !important;
        }
        .stButton > button, .stDownloadButton > button {
            background: rgba(11, 24, 38, 0.94) !important;
            border: 1px solid rgba(0, 229, 255, 0.35) !important;
            color: #eef5fa !important;
        }
        .stButton > button:hover, .stDownloadButton > button:hover {
            border-color: #00e5ff !important;
            color: #00e5ff !important;
        }
        button[data-baseweb="tab"] {
            color: #9fb7c9 !important;
        }
        button[data-baseweb="tab"][aria-selected="true"] {
            color: #00e5ff !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_sidebar(active_mode: str) -> str:
    st.sidebar.markdown("## 🛡️ Real-World Data Governance")
    selected_mode = st.sidebar.selectbox(
        "Active Operating Data Mode",
        options=list(ALL_DATA_MODES),
        index=list(ALL_DATA_MODES).index(active_mode) if active_mode in ALL_DATA_MODES else 1,
        format_func=lambda m: MODE_LABELS.get(m, m),
        key="page09_data_mode",
    )
    st.session_state["chargemap_data_mode"] = selected_mode

    if st.sidebar.button("🔄 Rebuild Real Master Dataset", width="stretch"):
        with st.spinner("Re-parsing verified real sources & WorldPop EPSG:32643 raster..."):
            build_real_world_master_dataset()
        st.cache_data.clear()
        st.rerun()

    st.sidebar.divider()
    st.sidebar.markdown("### 🧭 Navigation")
    try:
        st.sidebar.page_link("app.py", label="01 Overview", icon="🏠")
        st.sidebar.page_link("pages/02_Infrastructure_Map.py", label="02 Infrastructure Map", icon="🗺️")
        st.sidebar.page_link("pages/03_EV_Demand_Analysis.py", label="03 EV Demand Analysis", icon="📊")
        st.sidebar.page_link("pages/04_Distance_Similarity_Analysis.py", label="04 Distance & Similarity", icon="📐")
        st.sidebar.page_link("pages/05_Spatial_Clustering.py", label="05 Spatial Clustering", icon="🔬")
        st.sidebar.page_link("pages/06_Charging_Coverage_Analysis.py", label="06 Charging Coverage", icon="📡")
        st.sidebar.page_link("pages/07_Optimal_Charging_Location.py", label="07 Optimal Location (MCLP)", icon="🎯")
        st.sidebar.page_link("pages/08_Integrated_Analysis.py", label="08 Integrated Analysis", icon="🧭")
        st.sidebar.page_link("pages/09_Data_Quality_And_Sources.py", label="09 Data Quality & Sources", icon="🛡️")
    except Exception:
        pass
    return selected_mode


def _build_station_verification_map(
    boundary_gdf: Any,
    mun_sites: Any,
    dist_sites: Any,
    show_outer_district: bool,
) -> folium.Map:
    if boundary_gdf is not None and len(boundary_gdf) > 0:
        c = boundary_gdf.geometry.iloc[0].centroid
        center_lat, center_lon = float(c.y), float(c.x)
    else:
        cinfo = get_tumakuru_center()
        center_lat, center_lon = float(cinfo["lat"]), float(cinfo["lon"])
    fmap = folium.Map(location=[center_lat, center_lon], zoom_start=12 if not show_outer_district else 10, tiles="OpenStreetMap")

    if boundary_gdf is not None and len(boundary_gdf) > 0:
        folium.GeoJson(
            boundary_gdf.__geo_interface__,
            name="KGIS Tumkur CC Municipal Boundary",
            style_function=lambda _: {"color": "#00e5ff", "weight": 2.4, "fillColor": "#00e5ff", "fillOpacity": 0.05},
        ).add_to(fmap)

    if show_outer_district and dist_sites is not None and len(dist_sites) > 0:
        outer = dist_sites[~dist_sites["inside_municipal_boundary"]]
        fg_outer = folium.FeatureGroup(name=f"Outer Tumakuru District BEE Sites ({len(outer)})")
        for _, row in outer.iterrows():
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=5,
                color="#f59e0b",
                fill=True,
                fill_color="#f59e0b",
                fill_opacity=0.8,
                tooltip=f"[OUTER DISTRICT] {row['station_name']} ({row['operator_name']})",
                popup=(
                    f"<b>{row['station_name']}</b><br>"
                    f"Canonical ID: {row['canonical_site_id']}<br>"
                    f"Operator: {row['operator_name']}<br>"
                    f"Status: {row['station_operational_status']}<br>"
                    f"Connectors rolled up: {row['charging_point_count']}"
                ),
            ).add_to(fg_outer)
        fg_outer.add_to(fmap)

    if mun_sites is not None and len(mun_sites) > 0:
        fg_mun = folium.FeatureGroup(name=f"Verified Municipal BEE Sites ({len(mun_sites)})")
        for _, row in mun_sites.iterrows():
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=7,
                color="#00ffa3",
                fill=True,
                fill_color="#00ffa3",
                fill_opacity=0.9,
                tooltip=f"[MUNICIPAL] {row['station_name']} | {row['operator_name']}",
                popup=(
                    f"<b>{row['station_name']}</b><br>"
                    f"Canonical ID: {row['canonical_site_id']}<br>"
                    f"Operator: {row['operator_name']}<br>"
                    f"Power (max kW): {row['charger_power_kw']}<br>"
                    f"Connectors rolled up: {row['charging_point_count']}<br>"
                    f"Status: {row['station_operational_status']} (Snapshot 2025-10-26)<br>"
                    f"Provenance: {row['data_provenance']}"
                ),
            ).add_to(fg_mun)
        fg_mun.add_to(fmap)

    folium.LayerControl(collapsed=False).add_to(fmap)
    return fmap


def main() -> None:
    _inject_studio_css()
    init_mode = st.session_state.get("chargemap_data_mode", MODE_REAL_PLUS_PROXIES)
    active_mode = _render_sidebar(init_mode)

    st.title("🛡️ Real-World Data Acquisition, Quality & Provenance Studio")
    st.caption(
        "Verifiable Tumakuru GIS, BEE 2025 Charging Stations, MHI 2026 Parliamentary Benchmarks, "
        "WorldPop 2020 Gridded Population, OSM Road Accessibility & Transparent Missing-Data Governance"
    )
    render_mode_banner_st(st, active_mode)

    rw = load_real_world_bundle(data_dir=DATA_DIR, auto_build=True)
    mun_sites = rw["municipal_stations_gdf"]
    dist_sites = rw["district_stations_gdf"]
    master_gdf = rw["master_gdf"]
    crosswalk_df = rw["crosswalk_df"]
    dup_df = rw["duplicate_review_df"]
    pop_df = rw["population_df"]
    road_df = rw["road_df"]
    quality_df = rw["quality_scores_df"]
    reg_df = rw["source_register_df"]
    manifest = rw["manifest"]

    boundary = load_default_tumakuru_boundary(save_processed=False)
    boundary_gdf = boundary.gdf_wgs84 if boundary else None

    mhi_html = RAW_DATA_DIR / "real_world" / "government_snapshots" / "mhi_pib_2246042_20260327.html"
    mhi_info = parse_mhi_pib_2246042_html(mhi_html) if mhi_html.exists() else {"karnataka_summary": {}, "tier2_3_disclosure": ""}

    # Top Verified KPI Strip
    k1, k2, k3, k4, k5 = st.columns(5)
    mun_conn = int(mun_sites["charging_point_count"].sum()) if len(mun_sites) and "charging_point_count" in mun_sites else len(mun_sites)
    k1.metric("Verified Sites (Tumkur CC)", f"{len(mun_sites)}", f"{mun_conn} connector rows")
    k2.metric("District Total Sites", f"{len(dist_sites)}", f"{len(dist_sites) - len(mun_sites)} outside city")
    pop_sum = float(pop_df["population_estimate"].sum()) if len(pop_df) else 0.0
    k3.metric("WorldPop 2020 (315 cells)", f"{pop_sum:,.0f}", f"Census 2011 CMC: {CENSUS_2011_TUMKUR_CMC['total_population']:,}")
    k4.metric("Observed kWh / Sessions", "NOT AVAILABLE", "Never fabricated")
    k5.metric("RTO KA-06 Registrations", "AWAITING EXPORT", "Manual VAHAN / OGD ready")

    tabs = st.tabs(
        [
            "📚 Sources & Governance",
            "🔌 BEE Stations & Crosswalk",
            "🚗 VAHAN / OGD EV Uploader",
            "👥 Population & Proxy Explorer",
            "⚖️ Real vs Synthetic Audit",
            "📋 Quality Scores & Gaps",
        ],
        key="page09_data_quality_tabs",
        on_change="rerun",
    )

    with tabs[0]:
        st.subheader("Verified Public Source Register & Provenance Checksums")
        ka_mhi = mhi_info.get("karnataka_summary") or {}
        c1, c2 = st.columns(2)
        with c1:
            st.info(
                f"**MHI PIB Parliamentary Benchmark (27 Mar 2026, PRID=2246042):**  \n"
                f"Karnataka OMC EVPCS: **{ka_mhi.get('omc_total_installed_5yr', 2400):,} installed / "
                f"{ka_mhi.get('omc_total_operational', 2039):,} operational** (up to 01.03.2026).  \n"
                f"*{mhi_info.get('tier2_3_disclosure', '')}*"
            )
        with c2:
            util_st = get_public_utilization_status()
            grid_st = get_electricity_grid_feasibility_status()
            st.warning(
                f"**State Nodal Agency:** {util_st['nodal_agency']}  \n"
                f"**Public Charger Utilization:** `{util_st['availability_status']}`  \n"
                f"**Distribution Feeder Feasibility:** `{grid_st['grid_feasibility']}`"
            )

        if len(reg_df) > 0:
            st.dataframe(reg_df, width="stretch", height=320)
            st.download_button(
                "Download DATA_SOURCE_REGISTER.csv",
                data=reg_df.to_csv(index=False).encode("utf-8"),
                file_name="DATA_SOURCE_REGISTER.csv",
                mime="text/csv",
            )
        if manifest:
            with st.expander("DATASET_MANIFEST.json (Immutable Raw & Processed SHA-256 Checksums)", expanded=False):
                st.json(manifest)

    with tabs[1]:
        st.subheader("Verified Charging Station Topology (BEE Oct 2025 Snapshot)")
        st.warning(
            "Mandatory Temporal Disclosure: `EV_PCS_Data_29277.pdf` is dated **2025-10-26** (>180 days old). "
            "All physical sites carry `station_operational_status = listed_status_unknown` until confirmed live via BESCOM or field audit."
        )
        show_outer = st.checkbox("Overlay 48 Outer Tumakuru District Sites (Outside Tumkur CC Boundary)", value=False)
        fmap = _build_station_verification_map(boundary_gdf, mun_sites, dist_sites, show_outer)
        st_folium(fmap, width=None, height=440, returned_objects=[])

        sc1, sc2 = st.columns([3, 2])
        with sc1:
            st.markdown("#### Canonical Municipal Physical Sites (`Tumkur CC`)")
            show_cols = [c for c in ("canonical_site_id", "station_name", "operator_name", "charging_point_count", "charger_power_kw", "station_operational_status", "quality_status") if c in mun_sites.columns]
            st.dataframe(pd.DataFrame(mun_sites[show_cols]), width="stretch", height=260)
        with sc2:
            st.markdown("#### Ambiguous Duplicate Review Queue (55m < d <= 150m)")
            if len(dup_df) > 0:
                st.dataframe(dup_df, width="stretch", height=260)
            else:
                st.info("No ambiguous pairs awaiting review.")

        with st.expander("Raw-to-Canonical Source Crosswalk & Manual Official Station CSV Upload"):
            if len(crosswalk_df) > 0:
                st.dataframe(crosswalk_df.head(50), width="stretch", height=220)
            up_st = st.file_uploader("Upload Official EV Yatra / BESCOM / CPO Station CSV or GeoJSON", type=["csv", "xlsx", "geojson"], key="manual_st_upload")
            if up_st is not None:
                try:
                    parsed_st = import_manual_station_export(up_st.getvalue(), up_st.name, "USER_OFFICIAL_UPLOAD", boundary_gdf=boundary_gdf)
                    st.success(f"Validated {len(parsed_st)} uploaded station rows ({int(parsed_st['inside_municipal_boundary'].sum())} inside Tumkur CC).")
                    st.dataframe(parsed_st.head(20), width="stretch")
                except Exception as exc:
                    st.error(f"Station upload rejected: {exc}")

    with tabs[2]:
        st.subheader("Official Tumakuru KA-06 EV Registrations — Permitted Manual Importer")
        st.info(
            "VAHAN public dashboard (`vahan.parivahan.gov.in`) enforces CAPTCHA protection and `data.gov.in` monthly files "
            "require manual browser download or API key (`HTTP 403` to automated scripts). ChargeMap strictly never bypasses access controls "
            "and provides schema-validated ingestion here."
        )
        vc1, vc2 = st.columns(2)
        with vc1:
            tpl_csv = pd.DataFrame(columns=list(VAHAN_TEMPLATE_COLUMNS)).to_csv(index=False).encode("utf-8")
            st.download_button(
                "Download VAHAN_TUMAKURU_RTO_IMPORT_TEMPLATE.csv",
                data=tpl_csv,
                file_name="VAHAN_TUMAKURU_RTO_IMPORT_TEMPLATE.csv",
                mime="text/csv",
            )
            if st.button("Query data.gov.in 2026 Karnataka Vehicle Catalog (Metadata Only)"):
                cat = discover_karnataka_vehicle_resources(limit=10)
                if cat.get("ok"):
                    st.dataframe(pd.DataFrame(cat["resources"]), width="stretch")
                else:
                    st.warning(f"Catalog unreachable right now: {cat.get('note')}")
        with vc2:
            up_vahan = st.file_uploader(
                "Upload Official VAHAN / Transport Dept / data.gov.in Registration File (CSV or XLSX)",
                type=["csv", "xlsx"],
                key="vahan_upload_widget",
            )
            if up_vahan is not None:
                try:
                    res = normalize_vahan_export(up_vahan.getvalue(), up_vahan.name)
                    rep = res["schema_report"]
                    st.success(
                        f"Validated '{up_vahan.name}': {len(res['df'])} rows (SHA-256 `{res['sha256'][:12]}...`). "
                        f"BEV vs Hybrid Separated | Zero PII Detected."
                    )
                    for w in rep.warnings:
                        st.warning(w)
                    st.dataframe(res["df"].head(30), width="stretch")
                except Exception as exc:
                    st.error(f"Registration upload rejected by data quality validator: {exc}")

    with tabs[3]:
        st.subheader("WorldPop 2020 Gridded Population, OSM Road Accessibility & Modelled Demand Proxy")
        if active_mode == "VERIFIED_REAL_DATA":
            st.info(
                "You are viewing **VERIFIED_REAL_DATA** mode: WorldPop 2020 and OSM road accessibility metrics are active. "
                "The Modelled Potential Demand Proxy preview below is labeled strictly for exploratory weighting sensitivity."
            )
        w_col1, w_col2, w_col3 = st.columns(3)
        w_pop = w_col1.slider("WorldPop 2020 Weight", min_value=0.0, max_value=1.0, value=0.50, step=0.05)
        w_road = w_col2.slider("OSM Road Density Weight", min_value=0.0, max_value=1.0, value=0.50, step=0.05)
        scaling = w_col3.selectbox("Normalization Method", options=["minmax", "zscore"], index=0)

        if w_pop + w_road > 0 and len(pop_df) > 0 and len(road_df) > 0:
            live_proxy = build_modelled_potential_demand_proxy(
                pop_df,
                road_df,
                weights={"population": w_pop, "road_density": w_road},
                scaling_method=scaling,
            )
            st.caption(f"Active Proxy Formula: `{live_proxy['proxy_weight_formula'].iloc[0]}` | Observed kWh: `NOT_AVAILABLE_PUBLICLY`")
            fig_proxy = px.scatter(
                live_proxy,
                x="population_estimate",
                y="osm_road_density_km_per_sqkm",
                color="potential_demand_proxy_score",
                hover_data=["cell_id", "proxy_demand_tier", "nearest_major_road_m"],
                title="WorldPop 2020 vs OSM Road Density (Potential Demand Proxy)",
                labels={
                    "population_estimate": "WorldPop 2020 Est. Population (EPSG:32643 overlap)",
                    "osm_road_density_km_per_sqkm": "OSM Road Density (km / km²)",
                    "potential_demand_proxy_score": "Proxy Score (0–100)",
                },
                template="plotly_dark",
            )
            st.plotly_chart(fig_proxy, width="stretch")

            st.download_button(
                "Download Master Real Grid CSV (315 Cells)",
                data=pd.DataFrame(master_gdf.drop(columns=["geometry"])).to_csv(index=False).encode("utf-8"),
                file_name="tumakuru_master_real_grid.csv",
                mime="text/csv",
            )

    with tabs[4]:
        st.subheader("Comparative Audit — Verified Real World vs Preserved Synthetic Scenario")
        comp_df = build_real_vs_synthetic_comparison(data_dir=DATA_DIR)
        st.dataframe(comp_df, width="stretch", height=280)

        fig_dist = go.Figure()
        if "nearest_verified_station_m" in master_gdf.columns:
            fig_dist.add_trace(
                go.Histogram(
                    x=pd.to_numeric(master_gdf["nearest_verified_station_m"], errors="coerce").dropna(),
                    name="Real BEE Sites (18 in Tumkur CC)",
                    marker_color="#00ffa3",
                    opacity=0.75,
                )
            )
        fig_dist.update_layout(
            title="Real Verified Cell-to-Nearest BEE Station Distance Distribution (EPSG:32643, metres)",
            xaxis_title="Euclidean Distance to Nearest BEE Site (m)",
            yaxis_title="Grid Cell Count",
            template="plotly_dark",
        )
        st.plotly_chart(fig_dist, width="stretch")

    with tabs[5]:
        st.subheader("Multi-Dimensional Quality Matrix, Identified Gaps & Institutional Request Letters")
        if len(quality_df) > 0:
            st.dataframe(quality_df, width="stretch")
            melt = quality_df.melt(
                id_vars=["dataset_name", "quality_status"],
                value_vars=[
                    "authority_score",
                    "geographic_precision_score",
                    "temporal_recency_score",
                    "completeness_score",
                    "consistency_score",
                    "verification_status_score",
                    "license_clarity_score",
                ],
                var_name="Dimension",
                value_name="Score",
            )
            fig_q = px.bar(
                melt,
                x="Dimension",
                y="Score",
                color="dataset_name",
                barmode="group",
                title="7-Dimension Data Quality Audit (0–100; Never Collapses Unavailable Sources)",
                template="plotly_dark",
            )
            st.plotly_chart(fig_q, width="stretch")

        dc1, dc2 = st.columns(2)
        bescom_path = PROJECT_ROOT / "DATA_REQUEST_BESCOM.md"
        rto_path = PROJECT_ROOT / "DATA_REQUEST_TRANSPORT_DEPARTMENT.md"
        if bescom_path.exists():
            dc1.download_button(
                "Download Formal Request — BESCOM",
                data=bescom_path.read_text(encoding="utf-8").encode("utf-8"),
                file_name="DATA_REQUEST_BESCOM.md",
                mime="text/markdown",
            )
        if rto_path.exists():
            dc2.download_button(
                "Download Formal Request — RTO Tumakuru (KA-06)",
                data=rto_path.read_text(encoding="utf-8").encode("utf-8"),
                file_name="DATA_REQUEST_TRANSPORT_DEPARTMENT.md",
                mime="text/markdown",
            )


if __name__ == "__main__":
    main()
