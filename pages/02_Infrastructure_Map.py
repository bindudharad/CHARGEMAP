"""Tumakuru Infrastructure Map — Milestone 2 Interactive GIS Interface."""

from __future__ import annotations

from pathlib import Path
import sys

import streamlit as st
from streamlit_folium import st_folium

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.geospatial.grid_generator import (
    generate_study_grid,
    grid_attributes_csv_bytes,
    grid_geojson_bytes,
    save_grid_outputs,
)
from src.geospatial.spatial_helpers import get_tumakuru_center
from src.data_acquisition.data_mode_service import (
    load_real_world_bundle,
    render_mode_banner_st,
    render_sidebar_mode_switcher,
)
from src.data_quality.provenance_validation import (
    MODE_REAL_PLUS_PROXIES,
    MODE_SYNTHETIC_DEMO,
    MODE_VERIFIED_REAL,
)
from src.demand.scenario_manager import load_saved_synthetic_scenario
from src.ingestion.boundary_loader import (
    BoundaryValidationError,
    LoadedBoundary,
    MissingCRSError,
    load_boundary_file,
    load_default_tumakuru_boundary,
)
from src.ingestion.road_loader import RoadLoadResult, fetch_osm_roads_overpass, load_road_reference
from src.utils.config import STYLES_PATH
from src.utils.constants import (
    APP_NAME,
    CRS_GEOGRAPHIC,
    CRS_PROJECTED,
    DEFAULT_GRID_SIZE_M,
    SUPPORTED_GRID_SIZES_M,
)
from src.visualization.maps import build_infrastructure_map, extract_clicked_cell_id

st.set_page_config(
    page_title=f"Tumakuru Infrastructure Map — {APP_NAME}",
    page_icon="🗺️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_styles() -> None:
    if STYLES_PATH.exists():
        st.markdown(f"<style>{STYLES_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def _cached_default_boundary() -> LoadedBoundary | None:
    return load_default_tumakuru_boundary(save_processed=False)


@st.cache_data(show_spinner=False)
def _cached_grid_for_wkt(boundary_wkt: str, grid_size_m: int, prefix: str):
    import geopandas as gpd
    from shapely import wkt

    geom = wkt.loads(boundary_wkt)
    gdf = gpd.GeoDataFrame([{"geometry": geom}], crs=CRS_GEOGRAPHIC)
    return generate_study_grid(gdf, grid_size_m=grid_size_m, prefix=prefix)


@st.cache_data(show_spinner=False)
def _cached_roads() -> RoadLoadResult:
    return load_road_reference(allow_network=False)


def _init_session_state() -> None:
    if "grid_resolution_m" not in st.session_state:
        st.session_state["grid_resolution_m"] = DEFAULT_GRID_SIZE_M
    if "selected_cell_id" not in st.session_state:
        st.session_state["selected_cell_id"] = None
    if "active_boundary_mode" not in st.session_state:
        st.session_state["active_boundary_mode"] = "Default (KGIS Verified)"
    if "uploaded_boundary" not in st.session_state:
        st.session_state["uploaded_boundary"] = None
    if "grid_generated" not in st.session_state:
        st.session_state["grid_generated"] = True
    if "map_reset_counter" not in st.session_state:
        st.session_state["map_reset_counter"] = 0


def main() -> None:
    _inject_styles()
    _init_session_state()

    st.markdown(
        """
        <div class="cm-header-banner">
            <span class="cm-badge-prototype">MILESTONE 2 · GIS FOUNDATION</span>
            <h1 class="cm-title">Tumakuru Infrastructure Map</h1>
            <p class="cm-subtitle">
                Explore the geographical study area, city roads, study boundary and analytical grid.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    center_info = get_tumakuru_center(allow_network=False)
    default_boundary = _cached_default_boundary()

    with st.sidebar:
        st.header("GIS Controls")

        boundary_mode = st.radio(
            "Study-Area Boundary Source",
            options=["Default (KGIS Verified)", "Upload Custom Boundary"],
            index=0 if st.session_state["active_boundary_mode"] == "Default (KGIS Verified)" else 1,
        )
        st.session_state["active_boundary_mode"] = boundary_mode

        active_boundary: LoadedBoundary | None = None
        upload_error: str | None = None

        if boundary_mode == "Default (KGIS Verified)":
            active_boundary = default_boundary
        else:
            uploaded_file = st.file_uploader(
                "Upload GeoJSON, GeoPackage, or Zipped Shapefile",
                type=["geojson", "json", "gpkg", "zip"],
                help="Polygon or MultiPolygon study boundary. Distinct from District or TUDA LPA.",
            )
            crs_choice = st.selectbox(
                "Source CRS (required if file lacks CRS)",
                options=["Auto-detect", "EPSG:4326", "EPSG:32643", "EPSG:32644", "EPSG:7755"],
                index=0,
            )
            explicit_crs = None if crs_choice == "Auto-detect" else crs_choice

            if uploaded_file is not None:
                try:
                    loaded_up = load_boundary_file(
                        uploaded_file,
                        filename=uploaded_file.name,
                        explicit_crs=explicit_crs,
                    )
                    st.session_state["uploaded_boundary"] = loaded_up
                    active_boundary = loaded_up
                except MissingCRSError as exc:
                    upload_error = str(exc)
                except BoundaryValidationError as exc:
                    upload_error = str(exc)
            elif st.session_state["uploaded_boundary"] is not None:
                active_boundary = st.session_state["uploaded_boundary"]

        st.divider()
        st.subheader("Grid Configuration")
        selected_res = st.selectbox(
            "Grid Resolution (metres)",
            options=list(SUPPORTED_GRID_SIZES_M),
            index=list(SUPPORTED_GRID_SIZES_M).index(st.session_state["grid_resolution_m"]),
            format_func=lambda v: f"{v} m × {v} m",
        )

        col_gen, col_rst = st.columns(2)
        with col_gen:
            if st.button("Generate Grid", type="primary", use_container_width=True):
                st.session_state["grid_resolution_m"] = int(selected_res)
                st.session_state["grid_generated"] = True
                st.session_state["selected_cell_id"] = None
        with col_rst:
            if st.button("Reset Map", use_container_width=True):
                st.session_state["selected_cell_id"] = None
                st.session_state["map_reset_counter"] += 1

        if int(selected_res) != st.session_state["grid_resolution_m"]:
            st.session_state["grid_resolution_m"] = int(selected_res)
            st.session_state["selected_cell_id"] = None

        st.divider()
        st.subheader("Map Layers")
        show_boundary = st.checkbox("Show Boundary", value=True)
        show_grid = st.checkbox("Show Grid", value=True)

        road_result = _cached_roads()
        roads_available = road_result.gdf is not None and len(road_result.gdf) > 0
        show_roads = st.checkbox(
            "Show Road Network",
            value=False,
            disabled=not roads_available,
            help=(
                "Displays cached OpenStreetMap streets (Milestone 2 reference layer only; "
                "route-distance calculations arrive in Milestone 4)."
            ),
        )

        if not roads_available and active_boundary is not None:
            if st.button("Fetch OSM Roads (Overpass)", use_container_width=True):
                with st.spinner("Fetching OpenStreetMap road network inside study boundary..."):
                    fetch_res = fetch_osm_roads_overpass(active_boundary.gdf_wgs84)
                st.cache_data.clear()
                if fetch_res.gdf is None:
                    st.warning(fetch_res.message)
                else:
                    st.success(fetch_res.message)
                    st.rerun()

        syn_bundle = load_saved_synthetic_scenario()
        syn_matches_res = (
            syn_bundle is not None
            and int(syn_bundle.metadata.get("grid_size_m", -1)) == int(selected_res)
        )
        show_syn_heatmap = False
        show_syn_stations = False
        show_syn_candidates = False
        if syn_bundle is not None:
            st.divider()
            st.subheader("Synthetic Layers (Milestone 3)")
            if not syn_matches_res:
                st.caption(
                    f"Saved synthetic scenario uses {syn_bundle.metadata.get('grid_size_m')} m grid. "
                    "Regenerate on EV Demand Analysis for this resolution."
                )
            show_syn_heatmap = st.checkbox("Demand Heatmap (SYNTHETIC)", value=False, disabled=not syn_matches_res)
            show_syn_stations = st.checkbox("Existing Stations (SYNTHETIC)", value=syn_matches_res, disabled=not syn_matches_res)
            show_syn_candidates = st.checkbox("Candidate Sites (SYNTHETIC)", value=False, disabled=not syn_matches_res)

        st.divider()
        infra_mode = render_sidebar_mode_switcher(st.sidebar, key="infra_data_mode", default_mode=MODE_SYNTHETIC_DEMO)
        show_real_bee_sites = st.checkbox(
            "Verified Real BEE Sites (Tumkur CC)",
            value=infra_mode in (MODE_VERIFIED_REAL, MODE_REAL_PLUS_PROXIES),
            key="infra_show_real_bee",
        )

        st.divider()
        st.subheader("3D Intelligence Map")
        st.markdown(
            "Explore Tumakuru in interactive 3D with custom EV charging-pump markers, "
            "per-station BI intelligence panels, and analytical map modes."
        )
        try:
            st.page_link(
                "pages/09_3D_Intelligence_Map.py",
                label="Open 3D EV Intelligence Map",
                icon="🌐",
            )
        except Exception:
            pass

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
            )
            st.page_link(
                "pages/06_Charging_Coverage_Analysis.py",
                label="Charging Coverage Studio",
                icon="📡",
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

    # Display clear warnings/errors without crashing
    if upload_error:
        st.error(f"Boundary validation issue: {upload_error}")

    if active_boundary is None:
        st.warning(
            "Verified Tumakuru municipal boundary data is not available for the current selection. "
            "The OpenStreetMap basemap is displayed, but grid generation requires an uploaded or "
            "verified study-area polygon."
        )
    else:
        for warn in active_boundary.warnings:
            st.warning(warn)

    if not roads_available:
        st.info(road_result.message)

    # Generate / retrieve grid if boundary is present
    grid_gdf = None
    grid_error: str | None = None
    active_res = int(st.session_state["grid_resolution_m"])
    if active_boundary is not None and st.session_state["grid_generated"]:
        try:
            geom_wkt = active_boundary.gdf_wgs84.geometry.iloc[0].wkt
            prefix = "TMK" if active_boundary.metadata.verification_status == "VERIFIED_OFFICIAL_GIS" else "USR"
            grid_gdf = _cached_grid_for_wkt(geom_wkt, active_res, prefix)
            # Persist default KGIS grids cleanly when missing on disk
            if prefix == "TMK":
                save_grid_outputs(grid_gdf, active_res)
        except Exception as exc:
            grid_error = f"Grid generation failed: {exc}"

    if grid_error:
        st.error(grid_error)

    # Top KPI summary strip
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        st.metric(
            "Study Area",
            active_boundary.metadata.boundary_name if active_boundary else "Tumakuru (Basemap Only)",
        )
    with k2:
        status_label = (
            "Verified (KGIS)"
            if active_boundary and active_boundary.metadata.verification_status == "VERIFIED_OFFICIAL_GIS"
            else ("Unverified Upload" if active_boundary else "Missing Boundary")
        )
        st.metric("Boundary Status", status_label)
    with k3:
        st.metric("Grid Resolution", f"{active_res} m × {active_res} m")
    with k4:
        st.metric("Grid Cells", f"{len(grid_gdf):,}" if grid_gdf is not None else "0")
    with k5:
        total_area = float(grid_gdf["area_sqkm"].sum()) if grid_gdf is not None else 0.0
        st.metric("Clipped Grid Area", f"{total_area:.2f} km²")

    # Main interactive map + inspector panel
    map_col, info_col = st.columns([3, 1.15], gap="medium")

    with map_col:
        center_lat = active_boundary.centroid_lat if active_boundary else center_info["lat"]
        center_lon = active_boundary.centroid_lon if active_boundary else center_info["lon"]

        use_syn_overlay = syn_matches_res and infra_mode in (MODE_SYNTHETIC_DEMO, "COMPARATIVE_EVALUATION")
        real_mun_gdf = load_real_world_bundle(auto_build=True)["municipal_stations_gdf"] if show_real_bee_sites else None
        fmap = build_infrastructure_map(
            center_lat=center_lat,
            center_lon=center_lon,
            zoom_start=13,
            boundary_gdf=active_boundary.gdf_wgs84 if active_boundary else None,
            grid_gdf=grid_gdf,
            roads_gdf=road_result.gdf if roads_available else None,
            selected_cell_id=st.session_state["selected_cell_id"],
            show_boundary=show_boundary,
            show_grid=show_grid,
            show_roads=show_roads,
            demand_df=syn_bundle.demand_df if use_syn_overlay else None,
            stations_gdf=syn_bundle.stations_gdf if use_syn_overlay else None,
            candidates_gdf=syn_bundle.candidates_gdf if use_syn_overlay else None,
            show_demand_heatmap=show_syn_heatmap and use_syn_overlay,
            show_stations=show_syn_stations and use_syn_overlay,
            show_candidates=show_syn_candidates and use_syn_overlay,
            real_stations_gdf=real_mun_gdf,
            show_real_stations=show_real_bee_sites,
        )
        if infra_mode != MODE_SYNTHETIC_DEMO:
            render_mode_banner_st(st, infra_mode)

        map_state = st_folium(
            fmap,
            key=f"tumakuru_infra_map_{st.session_state['map_reset_counter']}_{infra_mode}_{int(show_real_bee_sites)}",
            use_container_width=True,
            height=620,
            returned_objects=["last_active_drawing", "last_clicked"],
        )

        clicked_id = extract_clicked_cell_id(map_state, grid_gdf)
        if clicked_id and clicked_id != st.session_state["selected_cell_id"]:
            st.session_state["selected_cell_id"] = clicked_id
            st.rerun()

        st.caption(
            "Basemap: © OpenStreetMap contributors (ODbL 1.0). "
            f"Storage CRS: {CRS_GEOGRAPHIC} | Metric Grid CRS: {CRS_PROJECTED}. "
            "If external map tiles are blocked by your network, grid controls and exports still function."
        )

    with info_col:
        st.subheader("Grid Cell Inspector")
        if grid_gdf is not None and len(grid_gdf) > 0:
            cell_ids = grid_gdf["cell_id"].tolist()
            current_idx = (
                cell_ids.index(st.session_state["selected_cell_id"])
                if st.session_state["selected_cell_id"] in cell_ids
                else 0
            )
            chosen_id = st.selectbox(
                "Click a cell on the map or pick Cell ID:",
                options=cell_ids,
                index=current_idx,
            )
            if chosen_id != st.session_state["selected_cell_id"]:
                st.session_state["selected_cell_id"] = chosen_id

            row = grid_gdf[grid_gdf["cell_id"] == chosen_id].iloc[0]
            st.markdown(
                f"""
                <div class="cm-card">
                    <h4>{row['cell_id']}</h4>
                    <p><strong>Resolution:</strong> {int(row['grid_size_m'])} m × {int(row['grid_size_m'])} m</p>
                    <p><strong>Area:</strong> {row['area_sqm']:,.2f} m² ({row['area_sqkm']:.4f} km²)</p>
                    <p><strong>Centroid Lat:</strong> {row['centroid_latitude']:.6f}</p>
                    <p><strong>Centroid Lon:</strong> {row['centroid_longitude']:.6f}</p>
                    <p><strong>Boundary Status:</strong> {active_boundary.metadata.verification_status}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.info("Load or upload a valid study-area boundary to inspect grid cells.")

        if active_boundary is not None:
            st.subheader("Boundary Provenance")
            meta = active_boundary.metadata
            st.markdown(
                f"""
                <div class="cm-card">
                    <h4>{meta.boundary_name}</h4>
                    <p><strong>Classification:</strong> {meta.boundary_classification}</p>
                    <p><strong>Source:</strong> {meta.source_organization}</p>
                    <p><strong>Date:</strong> {meta.collection_date}</p>
                    <p><strong>License:</strong> {meta.license}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.subheader("Download GIS Data")
        if grid_gdf is not None:
            st.download_button(
                label=f"Download Grid GeoJSON ({active_res}m)",
                data=grid_geojson_bytes(grid_gdf),
                file_name=f"tumakuru_grid_{active_res}m.geojson",
                mime="application/geo+json",
                use_container_width=True,
            )
            st.download_button(
                label=f"Download Grid CSV ({active_res}m)",
                data=grid_attributes_csv_bytes(grid_gdf),
                file_name=f"tumakuru_grid_{active_res}m.csv",
                mime="text/csv",
                use_container_width=True,
            )
        if active_boundary is not None:
            st.download_button(
                label="Download Boundary GeoJSON",
                data=active_boundary.gdf_wgs84.to_json().encode("utf-8"),
                file_name="tumakuru_study_boundary.geojson",
                mime="application/geo+json",
                use_container_width=True,
            )


if __name__ == "__main__":
    main()
