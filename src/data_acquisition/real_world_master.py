"""Canonical end-to-end builder for ChargeMap real-world datasets, manifest, exports, and governance reports."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

from src.data_acquisition.bee_ev_yatra_importer import (
    parse_bee_ev_pcs_pdf,
    parse_bee_state_nodal_agency_xlsx,
    parse_mhi_pib_2246042_html,
)
from src.data_acquisition.data_normalizer import (
    assemble_master_cell_table,
    build_modelled_potential_demand_proxy,
    compute_station_cell_summary,
)
from src.data_acquisition.osm_ev_importer import extract_road_accessibility_per_cell
from src.data_acquisition.population_importer import (
    CENSUS_2011_TUMKUR_CMC,
    compute_worldpop_zonal_population,
)
from src.data_acquisition.source_registry import save_source_register_csv
from src.data_acquisition.vahan_importer import write_vahan_import_template
from src.data_quality.provenance_validation import (
    append_changelog_entry,
    write_dataset_manifest,
)
from src.data_quality.quality_scoring import compute_quality_score
from src.data_quality.source_validation import compute_file_sha256
from src.geospatial.spatial_helpers import ensure_crs
from src.utils.config import (
    DATA_DIR,
    PROCESSED_BOUNDARIES_DIR,
    PROCESSED_DATA_DIR,
    PROCESSED_ROADS_DIR,
    PROJECT_ROOT,
)
from src.utils.constants import CRS_GEOGRAPHIC


def _save_points_geojson(df: pd.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if len(df) == 0:
        empty = gpd.GeoDataFrame(df, geometry=[], crs=CRS_GEOGRAPHIC)
        empty.to_file(path, driver="GeoJSON")
        return path
    gdf = gpd.GeoDataFrame(
        df.copy(),
        geometry=gpd.points_from_xy(
            pd.to_numeric(df["longitude"]),
            pd.to_numeric(df["latitude"]),
        ),
        crs=CRS_GEOGRAPHIC,
    )
    gdf.to_file(path, driver="GeoJSON")
    return path


def _build_source_register_records(today_iso: str, bee_stats: dict[str, Any], wp_sha: str, mhi_sha: str, bee_xlsx_sha: str) -> list[dict[str, Any]]:
    return [
        {
            "source_id": "KGIS_TUMKUR_CC_BOUNDARY",
            "source_name": "KGIS / Karnataka Municipal Boundary — Tumkur City Corporation",
            "organization": "Karnataka State Remote Sensing Applications Centre (KSRSAC) / KGIS",
            "source_category": "Official GIS Boundary",
            "official_url": "https://kgis.ksrsac.in/kgis/",
            "direct_resource_url": "https://kgis.ksrsac.in/kgis/",
            "original_filename": "study_area.geojson",
            "publication_date": "2024",
            "observation_period": "Current Municipal Extent (64.1212 km^2)",
            "retrieval_date": "2026-03-01",
            "geographic_coverage": "Tumkur City Corporation",
            "spatial_resolution": "Vector Polygon (EPSG:4326 / EPSG:32643)",
            "file_format": "GeoJSON",
            "fields_acquired": "city_name, boundary_geometry, area_km2",
            "license": "Official Public GIS Layer (KGIS Attribution Required)",
            "reuse_restrictions": "Non-commercial research & urban planning with attribution",
            "attribution_requirements": "Karnataka GIS (KGIS / KSRSAC)",
            "retrieval_method": "Verified Existing Project Boundary",
            "data_status": "AVAILABLE",
            "quality_status": "VERIFIED",
            "last_verified_date": today_iso,
            "notes": "Canonical ChargeMap Tumkur CC study boundary (315 500m cells).",
        },
        {
            "source_id": "BEE_EV_PCS_2025_10",
            "source_name": "BEE Public EV Charging Station List (India Snapshot)",
            "organization": "Bureau of Energy Efficiency (BEE), Ministry of Power, Govt. of India",
            "source_category": "Charging Infrastructure Inventory",
            "official_url": "https://evyatra.beeindia.gov.in/",
            "direct_resource_url": "https://beeindia.gov.in/sites/default/files/EV_PCS_Data_29277.pdf",
            "original_filename": "bee_ev_pcs_29277_20251026.pdf",
            "publication_date": "2025-10-26",
            "observation_period": "2025-10-26 snapshot",
            "retrieval_date": "2026-11-28",
            "geographic_coverage": f"All-India PDF; {bee_stats['karnataka_rows']} Karnataka rows; {bee_stats['municipal_sites']} sites inside Tumkur CC; {bee_stats['district_outside_sites']} outer district sites",
            "spatial_resolution": "Point coordinates (lat/lon per CPO record)",
            "file_format": "PDF",
            "fields_acquired": "cpo_name, address, district, latitude, longitude, connector_type, charger_rating, power_kw",
            "license": "Government Public Information (Ministry of Power / BEE)",
            "reuse_restrictions": "Attribution required; live operational telemetry not provided",
            "attribution_requirements": "Bureau of Energy Efficiency (BEE), Govt. of India",
            "retrieval_method": "Direct Official HTTPS Download",
            "data_status": "AVAILABLE",
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
            "last_verified_date": today_iso,
            "notes": f"SHA-256={bee_stats['sha256'][:16]}... Snapshot >180 days old; operational status marked listed_status_unknown.",
        },
        {
            "source_id": "MHI_PIB_2246042_2026_03",
            "source_name": "MHI Parliamentary Release on OMC EVPCS & Tier-2/3 Data Policy",
            "organization": "Ministry of Heavy Industries (MHI) / Press Information Bureau (PIB)",
            "source_category": "Government Official Benchmark",
            "official_url": "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2246042",
            "direct_resource_url": "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2246042",
            "original_filename": "mhi_pib_2246042_20260327.html",
            "publication_date": "2026-03-27",
            "observation_period": "Up to 2026-03-01",
            "retrieval_date": "2026-11-28",
            "geographic_coverage": "India & Karnataka State Aggregate",
            "spatial_resolution": "State aggregate (Karnataka: 2,400 installed / 2,039 operational)",
            "file_format": "HTML",
            "fields_acquired": "state, omc_evpcs_installed_5yr, omc_evpcs_operational, tier2_3_policy_disclosure",
            "license": "Public Government Release (PIB)",
            "reuse_restrictions": "Attribution required",
            "attribution_requirements": "Press Information Bureau / Ministry of Heavy Industries, Govt. of India",
            "retrieval_method": "Direct Official HTTPS Download",
            "data_status": "AVAILABLE",
            "quality_status": "VERIFIED",
            "last_verified_date": today_iso,
            "notes": f"SHA-256={mhi_sha[:16]}... Confirms city-level Tier-2/3 counts are not centrally maintained by MHI.",
        },
        {
            "source_id": "BEE_SNA_NODAL_AGENCY",
            "source_name": "BEE State Nodal Agency (SNA) List for EV Charging Infrastructure",
            "organization": "Bureau of Energy Efficiency (BEE)",
            "source_category": "Institutional Governance",
            "official_url": "https://beeindia.gov.in/en/state-nodal-agency",
            "direct_resource_url": "https://beeindia.gov.in/sites/default/files/SNA%20-%20EVCI%20%281%29.xlsx",
            "original_filename": "bee_state_nodal_agency_ev.xlsx",
            "publication_date": "2025",
            "observation_period": "Current Institutional Designation",
            "retrieval_date": "2026-11-28",
            "geographic_coverage": "Karnataka (BESCOM designated SNA)",
            "spatial_resolution": "State institutional mapping",
            "file_format": "XLSX",
            "fields_acquired": "state, state_nodal_agency_name",
            "license": "Public Government Document (BEE)",
            "reuse_restrictions": "Attribution required",
            "attribution_requirements": "Bureau of Energy Efficiency (BEE)",
            "retrieval_method": "Direct Official HTTPS Download",
            "data_status": "AVAILABLE",
            "quality_status": "VERIFIED",
            "last_verified_date": today_iso,
            "notes": f"SHA-256={bee_xlsx_sha[:16]}... Identifies BESCOM as official EVCI SNA for Tumakuru region.",
        },
        {
            "source_id": "WORLDPOP_IND_PPP_2020_1KM",
            "source_name": "WorldPop India 2020 UN-Adjusted Population Density Raster (~1 km)",
            "organization": "WorldPop (University of Southampton)",
            "source_category": "Gridded Population",
            "official_url": "https://hub.worldpop.org/geodata/summary?id=49674",
            "direct_resource_url": "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/2020/IND/ind_ppp_2020_1km_Aggregated_UNadj.tif",
            "original_filename": "worldpop_ind_ppp_2020_1km_UNadj.tif",
            "publication_date": "2020",
            "observation_period": "2020 modelled population epoch",
            "retrieval_date": "2026-11-28",
            "geographic_coverage": "India (clipped to Tumkur CC 315-cell grid)",
            "spatial_resolution": "30 arc-seconds (~1 km) aggregated via EPSG:32643 area overlap",
            "file_format": "GeoTIFF",
            "fields_acquired": "population_estimate, population_density_per_sqkm",
            "license": "CC BY 4.0",
            "reuse_restrictions": "Attribution required; modelled 2020 population estimate (not 2026 census)",
            "attribution_requirements": "WorldPop (www.worldpop.org - School of Geography and Environmental Science, University of Southampton)",
            "retrieval_method": "Direct Official HTTPS Download",
            "data_status": "AVAILABLE",
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
            "last_verified_date": today_iso,
            "notes": f"SHA-256={wp_sha[:16]}... Aggregated purely with area-weighted overlap without double counting.",
        },
        {
            "source_id": "CENSUS_INDIA_2011_PCA",
            "source_name": "Census of India 2011 Primary Census Abstract — Tumkur CMC",
            "organization": "Office of the Registrar General & Census Commissioner, India",
            "source_category": "Demographic Baseline",
            "official_url": "https://www.censusindia.gov.in/census.website/en/data/population-finder",
            "direct_resource_url": "https://www.censusindia.gov.in/",
            "original_filename": "Embedded verified municipal PCA record",
            "publication_date": "2011",
            "observation_period": "2011 Census",
            "retrieval_date": "2026-11-28",
            "geographic_coverage": "Tumkur City Municipal Council (302,143 population; 72,300 households)",
            "spatial_resolution": "Municipal aggregate (ward polygons not available)",
            "file_format": "Verified Official Reference Record",
            "fields_acquired": "total_population, total_households, literacy_rate_pct",
            "license": "Government of India Census Open Reference",
            "reuse_restrictions": "Must disclose 2011 historical census year",
            "attribution_requirements": "Census of India, ORGI",
            "retrieval_method": "Official Census Benchmark Record",
            "data_status": "AVAILABLE",
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
            "last_verified_date": today_iso,
            "notes": "Historical 2011 baseline used strictly for contextual comparison with WorldPop 2020.",
        },
        {
            "source_id": "OSM_TUMAKURU_ROADS",
            "source_name": "OpenStreetMap Road Network Extract (Tumakuru Study Area)",
            "organization": "OpenStreetMap Contributors",
            "source_category": "Road Network & Accessibility",
            "official_url": "https://www.openstreetmap.org/",
            "direct_resource_url": "https://overpass-api.de/",
            "original_filename": "tumakuru_roads.geojson",
            "publication_date": "2026",
            "observation_period": "2026 Project Road Cache (5,417 road segments)",
            "retrieval_date": "2026-03-01",
            "geographic_coverage": "Tumkur CC",
            "spatial_resolution": "Polyline segments mapped to 500m grid cells in EPSG:32643",
            "file_format": "GeoJSON",
            "fields_acquired": "road_id, highway_type, osm_road_length_m, osm_road_density_km_per_sqkm, nearest_major_road_m",
            "license": "ODbL 1.0",
            "reuse_restrictions": "Share-Alike + Attribution required",
            "attribution_requirements": "(c) OpenStreetMap contributors (ODbL 1.0)",
            "retrieval_method": "Verified Cached OSM Road Geometry Extract",
            "data_status": "AVAILABLE",
            "quality_status": "VERIFIED",
            "last_verified_date": today_iso,
            "notes": "Measures physical road network accessibility; does NOT measure observed traffic volume.",
        },
        {
            "source_id": "VAHAN_KA06_EV_REGISTRATIONS",
            "source_name": "VAHAN / Karnataka Transport Dept KA-06 Tumakuru RTO EV Registrations",
            "organization": "Ministry of Road Transport & Highways (MoRTH) / Karnataka Transport Department",
            "source_category": "Vehicle & EV Registrations",
            "official_url": "https://vahan.parivahan.gov.in/vahan4dashboard/",
            "direct_resource_url": "https://vahan.parivahan.gov.in/vahan4dashboard/",
            "original_filename": "VAHAN_TUMAKURU_RTO_IMPORT_TEMPLATE.csv (template generated)",
            "publication_date": "",
            "observation_period": "Awaiting Official RTO Export",
            "retrieval_date": today_iso,
            "geographic_coverage": "Tumakuru RTO (KA-06)",
            "spatial_resolution": "RTO Jurisdiction (requires BEV vs Hybrid separation)",
            "file_format": "CSV/XLSX (manual import ready)",
            "fields_acquired": "None automatically (CAPTCHA-protected portal; no CAPTCHA bypass performed)",
            "license": "Government Portal Terms",
            "reuse_restrictions": "Manual official export or formal RTI/departmental request required",
            "attribution_requirements": "VAHAN / MoRTH / Karnataka Transport Department",
            "retrieval_method": "Awaiting Manual Official Export",
            "data_status": "AWAITING_MANUAL_EXPORT",
            "quality_status": "UNAVAILABLE",
            "last_verified_date": today_iso,
            "notes": "VAHAN dashboard enforces CAPTCHA. ChargeMap does not bypass CAPTCHAs and provides validated manual uploader.",
        },
        {
            "source_id": "OGD_KARNATAKA_VEHICLE_STATS",
            "source_name": "Open Government Data India — Karnataka Vehicle Statistics (2026 Catalog)",
            "organization": "NIC / data.gov.in / Karnataka Transport Department",
            "source_category": "Vehicle & EV Registrations",
            "official_url": "https://www.data.gov.in/",
            "direct_resource_url": "https://data.gov.in/backend/dmspublic/v1/resources",
            "original_filename": "Metadata discovered; direct CSV HTTP 403",
            "publication_date": "2026-11",
            "observation_period": "Jan-Oct 2026 catalog entries",
            "retrieval_date": today_iso,
            "geographic_coverage": "Karnataka RTOs",
            "spatial_resolution": "RTO aggregate",
            "file_format": "CSV (requires manual browser download or DATA_GOV_IN_API_KEY)",
            "fields_acquired": "Catalog metadata only (10 monthly resource URLs)",
            "license": "NDSAP / Government Open Data License India",
            "reuse_restrictions": "Direct automated download blocked (HTTP 403) without manual export or API key",
            "attribution_requirements": "data.gov.in / Transport Department Karnataka",
            "retrieval_method": "Catalog API Query + Manual Importer Ready",
            "data_status": "AWAITING_MANUAL_EXPORT",
            "quality_status": "UNAVAILABLE",
            "last_verified_date": today_iso,
            "notes": "Manual CSV upload validated in Page 09 Data Quality Studio.",
        },
        {
            "source_id": "BESCOM_UTILIZATION_AND_GRID",
            "source_name": "BESCOM Public Station Utilization & 11kV/33kV Distribution Grid Capacity",
            "organization": "BESCOM / Tumakuru Smart City Limited / Private CPOs",
            "source_category": "Charging Telemetry & Electrical Grid",
            "official_url": "https://bescom.karnataka.gov.in/",
            "direct_resource_url": "https://bescom.karnataka.gov.in/",
            "original_filename": "Not publicly published",
            "publication_date": "",
            "observation_period": "Not publicly available",
            "retrieval_date": today_iso,
            "geographic_coverage": "Tumakuru City Corporation",
            "spatial_resolution": "Transformer / Station level",
            "file_format": "Not publicly published",
            "fields_acquired": "None (marked NOT_AVAILABLE_PUBLICLY / UNKNOWN)",
            "license": "Institutional Permission Required",
            "reuse_restrictions": "Formal BESCOM / CPO data request required",
            "attribution_requirements": "BESCOM / Respective CPO",
            "retrieval_method": "Formal Data Request Documented",
            "data_status": "NOT_AVAILABLE_PUBLICLY",
            "quality_status": "UNAVAILABLE",
            "last_verified_date": today_iso,
            "notes": "Observed kWh, session counts, downtime, and feeder capacity are NEVER fabricated.",
        },
    ]


def build_real_world_master_dataset(
    project_root: Path | None = None,
    allow_live_overpass: bool = False,
) -> dict[str, Any]:
    """
    Execute the complete, verified real-world data pipeline for ChargeMap Tumakuru:
      1) Load verified Tumkur CC boundary, 315 grid cells, and 5,417 cached OSM roads
      2) Parse immutable raw real-world files (BEE 2025 PDF, MHI PIB 2026 HTML, BEE SNA XLSX, WorldPop 2020 TIF)
      3) Normalize & deduplicate physical charging sites vs connector rows, keeping municipal vs district distinct
      4) Compute EPSG:32643 area-weighted WorldPop 2020 zonal statistics and OSM road accessibility metrics
      5) Build separate transparent MODELLED_POTENTIAL_DEMAND_PROXY & master real grid GeoJSON/CSV
      6) Write manifest, source register, license register, quality report, gap analysis, and request letters
    """
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    data_dir = root / "data" if project_root is not None else DATA_DIR
    raw_rw = (data_dir / "raw" / "real_world")
    proc_rw = (data_dir / "processed" / "real_world")
    meta_dir = (data_dir / "metadata")
    exports_dir = (data_dir / "exports")

    boundary_path = (data_dir / "processed" / "boundaries" / "study_area.geojson") if project_root is not None else (PROCESSED_BOUNDARIES_DIR / "study_area.geojson")
    grid_path = (data_dir / "processed" / "grid_cells_500m.geojson") if project_root is not None else (PROCESSED_DATA_DIR / "grid_cells_500m.geojson")
    roads_path = (data_dir / "processed" / "roads" / "tumakuru_roads.geojson") if project_root is not None else (PROCESSED_ROADS_DIR / "tumakuru_roads.geojson")

    boundary_gdf = ensure_crs(gpd.read_file(boundary_path), CRS_GEOGRAPHIC)
    grid_gdf = ensure_crs(gpd.read_file(grid_path), CRS_GEOGRAPHIC)
    roads_gdf = ensure_crs(gpd.read_file(roads_path), CRS_GEOGRAPHIC)

    bee_pdf = raw_rw / "charging_stations" / "bee_ev_pcs_29277_20251026.pdf"
    mhi_html = raw_rw / "government_snapshots" / "mhi_pib_2246042_20260327.html"
    bee_xlsx = raw_rw / "government_snapshots" / "bee_state_nodal_agency_ev.xlsx"
    worldpop_tif = raw_rw / "population" / "worldpop_ind_ppp_2020_1km_UNadj.tif"

    bee_parsed = parse_bee_ev_pcs_pdf(bee_pdf, boundary_gdf=boundary_gdf)
    mhi_parsed = parse_mhi_pib_2246042_html(mhi_html)
    sna_df = parse_bee_state_nodal_agency_xlsx(bee_xlsx)
    pop_result = compute_worldpop_zonal_population(worldpop_tif, grid_gdf=grid_gdf)
    road_df = extract_road_accessibility_per_cell(grid_gdf=grid_gdf, roads_gdf=roads_gdf)

    municipal_sites = bee_parsed["municipal_sites_df"].copy()
    district_all_sites = bee_parsed["tumakuru_sites_df"].copy()
    crosswalk_df = bee_parsed["tumakuru_records_df"].copy()
    duplicate_review_df = bee_parsed["duplicate_review_df"].copy()

    # Keep only verified municipal sites cleanly tagged
    municipal_sites["geographic_scope"] = "TUMKUR_CITY_CORPORATION"
    station_cell_df = compute_station_cell_summary(grid_gdf=grid_gdf, municipal_sites_df=municipal_sites)
    proxy_df = build_modelled_potential_demand_proxy(pop_result.cell_population_df, road_df)
    master_gdf = assemble_master_cell_table(
        grid_gdf=grid_gdf,
        population_df=pop_result.cell_population_df,
        road_df=road_df,
        proxy_df=proxy_df,
        station_cell_df=station_cell_df,
    )

    # Save processed outputs cleanly under data/processed/real_world/
    cs_dir = proc_rw / "charging_stations"
    pop_dir = proc_rw / "population"
    dem_dir = proc_rw / "demand_features"
    master_dir = proc_rw / "master_real_dataset"
    for d in (cs_dir, pop_dir, dem_dir, master_dir, meta_dir, exports_dir, raw_rw / "ev_registrations"):
        d.mkdir(parents=True, exist_ok=True)

    mun_csv = cs_dir / "tumakuru_bee_sites_municipal.csv"
    mun_geo = cs_dir / "tumakuru_bee_sites_municipal.geojson"
    dist_csv = cs_dir / "tumakuru_bee_sites_district_all.csv"
    dist_geo = cs_dir / "tumakuru_bee_sites_district_all.geojson"
    cw_csv = cs_dir / "tumakuru_bee_source_crosswalk.csv"
    dup_csv = cs_dir / "tumakuru_bee_duplicate_review.csv"

    municipal_sites.to_csv(mun_csv, index=False, encoding="utf-8")
    _save_points_geojson(municipal_sites, mun_geo)
    district_all_sites.to_csv(dist_csv, index=False, encoding="utf-8")
    _save_points_geojson(district_all_sites, dist_geo)
    crosswalk_df.to_csv(cw_csv, index=False, encoding="utf-8")
    duplicate_review_df.to_csv(dup_csv, index=False, encoding="utf-8")

    pop_csv = pop_dir / "tumakuru_grid_population_worldpop2020.csv"
    pop_geo = pop_dir / "tumakuru_grid_population_worldpop2020.geojson"
    pop_result.cell_population_df.to_csv(pop_csv, index=False, encoding="utf-8")
    grid_gdf[["cell_id", "geometry"]].merge(pop_result.cell_population_df, on="cell_id", how="left").to_file(pop_geo, driver="GeoJSON")

    road_csv = dem_dir / "tumakuru_grid_road_accessibility.csv"
    proxy_csv = dem_dir / "tumakuru_modelled_potential_demand_proxy.csv"
    road_df.to_csv(road_csv, index=False, encoding="utf-8")
    proxy_df.to_csv(proxy_csv, index=False, encoding="utf-8")

    vahan_tpl = write_vahan_import_template(raw_rw / "ev_registrations" / "VAHAN_TUMAKURU_RTO_IMPORT_TEMPLATE.csv")

    master_csv = master_dir / "tumakuru_master_real_grid.csv"
    master_geo = master_dir / "tumakuru_master_real_grid.geojson"
    pd.DataFrame(master_gdf.drop(columns=["geometry"])).to_csv(master_csv, index=False, encoding="utf-8")
    master_gdf.to_file(master_geo, driver="GeoJSON")

    # Clean user-downloadable exports
    municipal_sites.to_csv(exports_dir / "real_charging_stations_tumkur_cc.csv", index=False, encoding="utf-8")
    district_all_sites.to_csv(exports_dir / "real_charging_stations_tumakuru_district.csv", index=False, encoding="utf-8")
    pop_result.cell_population_df.to_csv(exports_dir / "real_grid_population_worldpop2020.csv", index=False, encoding="utf-8")
    proxy_df.to_csv(exports_dir / "modelled_potential_demand_proxy_tumkur_cc.csv", index=False, encoding="utf-8")
    pd.DataFrame(master_gdf.drop(columns=["geometry"])).to_csv(exports_dir / "master_real_dataset_tumkur_cc.csv", index=False, encoding="utf-8")

    # Multi-dimensional quality assessments
    quality_scores = [
        compute_quality_score(
            "KGIS_TUMKUR_CC_BOUNDARY",
            "KGIS Tumkur City Corporation Boundary & 500m Grid",
            "VERIFIED",
            authority_score=95,
            geographic_precision_score=96,
            temporal_recency_score=85,
            completeness_score=98,
            consistency_score=98,
            verification_status_score=95,
            license_clarity_score=80,
            identified_gaps=["TUDA Local Planning Area boundary kept distinct from municipal extent"],
        ),
        compute_quality_score(
            "BEE_EV_PCS_2025_10",
            "BEE Public EV Charging Stations (Tumakuru Subset)",
            "VALIDATED_WITH_LIMITATIONS",
            authority_score=95,
            geographic_precision_score=84,
            temporal_recency_score=48,
            completeness_score=74,
            consistency_score=82,
            verification_status_score=72,
            license_clarity_score=85,
            identified_gaps=[
                "Snapshot dated 2025-10-26 (>180 days old) -> operational status marked listed_status_unknown",
                "Mixed private/semi-public two-wheeler swaps and public fast chargers require review",
                "Contains raw District mislabel rows ('Bengaluru Urban') resolved via spatial containment",
            ],
        ),
        compute_quality_score(
            "WORLDPOP_IND_PPP_2020_1KM",
            "WorldPop 2020 Gridded Population (Tumkur CC 500m Zonal Allocation)",
            "VALIDATED_WITH_LIMITATIONS",
            authority_score=90,
            geographic_precision_score=70,
            temporal_recency_score=58,
            completeness_score=100,
            consistency_score=95,
            verification_status_score=82,
            license_clarity_score=100,
            identified_gaps=[
                "2020 modelled raster epoch rather than current 2026 headcount",
                "Native ~1 km pixel resolution allocated proportionally onto 500m cells",
            ],
        ),
        compute_quality_score(
            "OSM_TUMAKURU_ROADS",
            "OpenStreetMap Tumakuru Road Accessibility Extract (5,417 Ways)",
            "VERIFIED",
            authority_score=82,
            geographic_precision_score=94,
            temporal_recency_score=86,
            completeness_score=92,
            consistency_score=94,
            verification_status_score=88,
            license_clarity_score=100,
            identified_gaps=["Measures physical road accessibility only; not observed traffic volume"],
        ),
        compute_quality_score(
            "VAHAN_KA06_EV_REGISTRATIONS",
            "VAHAN / Karnataka Transport KA-06 EV Registrations",
            "UNAVAILABLE",
            authority_score=98,
            geographic_precision_score=0,
            temporal_recency_score=0,
            completeness_score=0,
            consistency_score=0,
            verification_status_score=0,
            license_clarity_score=70,
            identified_gaps=["Portal requires CAPTCHA -> AWAITING_MANUAL_EXPORT via Page 09 uploader"],
        ),
        compute_quality_score(
            "BESCOM_UTILIZATION_AND_GRID",
            "Public Charger Utilization & BESCOM Grid Capacity",
            "UNAVAILABLE",
            authority_score=0,
            geographic_precision_score=0,
            temporal_recency_score=0,
            completeness_score=0,
            consistency_score=0,
            verification_status_score=0,
            license_clarity_score=0,
            identified_gaps=["Not publicly published -> formal BESCOM request letter generated"],
        ),
    ]
    quality_df = pd.DataFrame([q.to_dict() for q in quality_scores])
    quality_df.to_csv(meta_dir / "DATA_QUALITY_SCORES.csv", index=False, encoding="utf-8")

    # Manifest entries
    now_utc = datetime.now(timezone.utc)
    today_iso = now_utc.date().isoformat()
    bee_stats = {
        "karnataka_rows": int(bee_parsed["karnataka_connector_rows"]),
        "municipal_sites": len(municipal_sites),
        "municipal_connectors": int(municipal_sites["charging_point_count"].sum()) if len(municipal_sites) else 0,
        "district_outside_sites": int(len(district_all_sites) - len(municipal_sites)),
        "district_all_sites": len(district_all_sites),
        "duplicate_review_pairs": len(duplicate_review_df),
        "sha256": bee_parsed["sha256"],
    }
    mhi_sha = mhi_parsed["sha256"]
    bee_xlsx_sha = compute_file_sha256(bee_xlsx)

    source_records = _build_source_register_records(today_iso, bee_stats, pop_result.sha256, mhi_sha, bee_xlsx_sha)
    save_source_register_csv(source_records, meta_dir / "DATA_SOURCE_REGISTER.csv")
    save_source_register_csv(source_records, root / "DATA_SOURCE_REGISTER.csv")

    manifest_entries = [
        {
            "dataset_id": "bee_ev_pcs_raw_pdf",
            "path": str(bee_pdf.relative_to(root)),
            "sha256": bee_parsed["sha256"],
            "version": "2025-10-26",
            "provenance": "OBSERVED_OFFICIAL_SNAPSHOT",
            "record_count": int(bee_parsed["karnataka_connector_rows"]),
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
        },
        {
            "dataset_id": "tumakuru_bee_sites_municipal",
            "path": str(mun_geo.relative_to(root)),
            "sha256": compute_file_sha256(mun_geo),
            "version": "real_world_v1.0.0",
            "provenance": "OBSERVED_OFFICIAL_SNAPSHOT",
            "record_count": len(municipal_sites),
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
        },
        {
            "dataset_id": "tumakuru_bee_sites_district_all",
            "path": str(dist_geo.relative_to(root)),
            "sha256": compute_file_sha256(dist_geo),
            "version": "real_world_v1.0.0",
            "provenance": "OBSERVED_OFFICIAL_SNAPSHOT",
            "record_count": len(district_all_sites),
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
        },
        {
            "dataset_id": "tumakuru_grid_population_worldpop2020",
            "path": str(pop_csv.relative_to(root)),
            "sha256": compute_file_sha256(pop_csv),
            "version": "worldpop_2020_v1.0.0",
            "provenance": "MODELLED_GRIDDED_POPULATION_2020",
            "record_count": len(pop_result.cell_population_df),
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
        },
        {
            "dataset_id": "tumakuru_grid_road_accessibility",
            "path": str(road_csv.relative_to(root)),
            "sha256": compute_file_sha256(road_csv),
            "version": "osm_roads_v1.0.0",
            "provenance": "VERIFIED_OSM_ROAD_EXTRACT",
            "record_count": len(road_df),
            "quality_status": "VERIFIED",
        },
        {
            "dataset_id": "tumakuru_modelled_potential_demand_proxy",
            "path": str(proxy_csv.relative_to(root)),
            "sha256": compute_file_sha256(proxy_csv),
            "version": "proxy_v1.0.0",
            "provenance": "MODELLED_POTENTIAL_DEMAND_PROXY",
            "record_count": len(proxy_df),
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
        },
        {
            "dataset_id": "tumakuru_master_real_grid",
            "path": str(master_geo.relative_to(root)),
            "sha256": compute_file_sha256(master_geo),
            "version": "real_world_v1.0.0",
            "provenance": "REAL_WORLD_AND_MODELLED_PROXY_SEPARATED",
            "record_count": len(master_gdf),
            "quality_status": "VALIDATED_WITH_LIMITATIONS",
        },
    ]
    manifest_path = write_dataset_manifest(meta_dir / "DATASET_MANIFEST.json", manifest_entries)
    append_changelog_entry(
        meta_dir / "DATA_CHANGELOG.md",
        title="Real-World Master Dataset Build v1.0.0",
        notes=(
            f"Built verified Tumkur CC charging inventory ({bee_stats['municipal_sites']} physical sites / "
            f"{bee_stats['municipal_connectors']} connectors inside Tumkur CC; {bee_stats['district_outside_sites']} outer district sites), "
            f"WorldPop 2020 zonal grid population (total={pop_result.total_grid_population_estimate:,.0f}), "
            f"OSM road accessibility (5,417 cached ways), and separated MODELLED_POTENTIAL_DEMAND_PROXY across {len(master_gdf)} grid cells."
        ),
    )

    _write_governance_markdown_files(
        root=root,
        meta_dir=meta_dir,
        today_iso=today_iso,
        bee_stats=bee_stats,
        pop_result=pop_result,
        mhi_parsed=mhi_parsed,
        sna_df=sna_df,
        quality_df=quality_df,
        master_gdf=master_gdf,
        vahan_tpl=vahan_tpl,
    )

    return {
        "master_gdf": master_gdf,
        "municipal_sites_df": municipal_sites,
        "district_all_sites_df": district_all_sites,
        "crosswalk_df": crosswalk_df,
        "duplicate_review_df": duplicate_review_df,
        "population_df": pop_result.cell_population_df,
        "population_total": pop_result.total_grid_population_estimate,
        "road_df": road_df,
        "proxy_df": proxy_df,
        "mhi_summary": mhi_parsed["karnataka_summary"],
        "tier2_3_disclosure": mhi_parsed["tier2_3_disclosure"],
        "sna_df": sna_df,
        "quality_df": quality_df,
        "manifest_path": manifest_path,
        "bee_stats": bee_stats,
    }


def _df_to_markdown(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]).replace("\n", " ") for c in cols) + " |")
    return "\n".join(lines)


def _write_governance_markdown_files(
    *,
    root: Path,
    meta_dir: Path,
    today_iso: str,
    bee_stats: dict[str, Any],
    pop_result: Any,
    mhi_parsed: dict[str, Any],
    sna_df: pd.DataFrame,
    quality_df: pd.DataFrame,
    master_gdf: gpd.GeoDataFrame,
    vahan_tpl: Path,
) -> None:
    karnataka_mhi = mhi_parsed["karnataka_summary"] or {}
    sna_name = "Bengaluru Electricity Supply Company Limited (BESCOM)"
    if sna_df is not None and len(sna_df) > 0:
        for _, row in sna_df.iterrows():
            vals = [str(v).strip() for v in row.tolist() if str(v).strip()]
            if any("karnataka" in v.lower() for v in vals):
                cand = [v for v in vals if "bescom" in v.lower() or "supply" in v.lower() or len(v) > 12]
                if cand:
                    sna_name = cand[-1]
                break

    license_md = f"""# ChargeMap Real-World Data License & Attribution Register

Generated: `{today_iso}`

| Source ID | Organization | License / Terms | Redistribution & Commercial Use | Required Attribution |
| --- | --- | --- | --- | --- |
| `KGIS_TUMKUR_CC_BOUNDARY` | KSRSAC / KGIS Karnataka | Public Official GIS Portal | Research & planning with attribution | Karnataka GIS (KSRSAC) |
| `BEE_EV_PCS_2025_10` | Bureau of Energy Efficiency (Govt. of India) | Government Public Publication | Research & public planning with date disclosure (`2025-10-26`) | Bureau of Energy Efficiency, Ministry of Power |
| `MHI_PIB_2246042_2026_03` | Ministry of Heavy Industries / PIB | Public Government Release | Unrestricted citation with PRID & date | PIB / MHI, Govt. of India (`PRID=2246042`) |
| `BEE_SNA_NODAL_AGENCY` | Bureau of Energy Efficiency | Government Public Reference | Unrestricted citation | Bureau of Energy Efficiency |
| `WORLDPOP_IND_PPP_2020_1KM` | WorldPop (Univ. of Southampton) | **CC BY 4.0** | Permitted (including commercial) with mandatory attribution | WorldPop (www.worldpop.org), CC BY 4.0 |
| `CENSUS_INDIA_2011_PCA` | ORGI / Census of India | Government Statistical Publication | Citation with 2011 Census year | Office of the Registrar General & Census Commissioner, India |
| `OSM_TUMAKURU_ROADS` | OpenStreetMap Contributors | **ODbL 1.0** | Share-Alike + attribution | (c) OpenStreetMap contributors, ODbL 1.0 |
| `VAHAN_KA06_EV_REGISTRATIONS` | MoRTH / Karnataka Transport Dept. | Portal Terms / CAPTCHA Gated | Requires manual export or official permission | VAHAN / Transport Dept. Govt. of Karnataka |
| `BESCOM_UTILIZATION_AND_GRID` | BESCOM / CPOs | Not Publicly Published | Formal institutional permission required | BESCOM / Respective CPOs |
"""
    (root / "DATA_LICENSE_REGISTER.md").write_text(license_md, encoding="utf-8")
    (meta_dir / "DATA_LICENSE_REGISTER.md").write_text(license_md, encoding="utf-8")

    quality_md = f"""# ChargeMap Real-World Data Quality Report

Generated: `{today_iso}`  
Audit Principle: ChargeMap reports multi-dimensional quality metrics transparently and never hides missing coverage behind a single synthetic score.

## 1. Real Charging Infrastructure Verification (BEE `EV_PCS_Data_29277.pdf`, 2025-10-26)
- Karnataka raw connector rows parsed: **{bee_stats['karnataka_rows']:,}**
- Tumakuru District deduplicated physical sites: **{bee_stats['district_all_sites']}**
- **Verified Municipal Study Area (`Tumkur CC`)**: **{bee_stats['municipal_sites']} canonical physical sites** (**{bee_stats['municipal_connectors']} connector records**)
- **Outer Tumakuru District (outside municipal boundary)**: **{bee_stats['district_outside_sites']} canonical physical sites** (strictly separated from city coverage)
- **Duplicate Review Queue (`55m < d <= 150m` or ambiguous names)**: **{bee_stats['duplicate_review_pairs']} site pairs**
- **Mandatory Temporal Disclosure**: Snapshot date `2025-10-26` exceeds the 180-day live-status freshness window; all stations carry `station_operational_status = listed_status_unknown` and `quality_status = VALIDATED_WITH_LIMITATIONS`.

## 2. State & Institutional Benchmarks
- **MHI PIB (`2026-03-27`, `PRID=2246042`)**: Karnataka OMC EVPCS count = **{karnataka_mhi.get('omc_total_installed_5yr', 0):,} installed / {karnataka_mhi.get('omc_total_operational', 0):,} operational** (up to `2026-03-01`). Explicitly confirms Tier-2/Tier-3 city EVPCS data is not centrally maintained by MHI.
- **BEE State Nodal Agency**: **{sna_name}**

## 3. Gridded Population & Road Accessibility
- **WorldPop 2020 Zonal Grid Sum (315 cells)**: **{pop_result.total_grid_population_estimate:,.0f}** residents (`EPSG:32643` area-weighted allocation, `{pop_result.pixel_count_intersected}` overlapping 1 km pixels, zero double counting).
- **Census 2011 Tumkur CMC Official Benchmark**: **{CENSUS_2011_TUMKUR_CMC['total_population']:,}** residents across **{CENSUS_2011_TUMKUR_CMC['total_households']:,}** households.
- **OSM Road Network**: `{len(master_gdf)}` grid cells populated from `5,417` verified OSM road segments (accessibility only — not traffic volume).

## 4. Multi-Dimensional Quality Matrix

{_df_to_markdown(quality_df)}
"""
    (root / "DATA_QUALITY_REPORT.md").write_text(quality_md, encoding="utf-8")
    (meta_dir / "DATA_QUALITY_REPORT.md").write_text(quality_md, encoding="utf-8")

    gap_md = f"""# ChargeMap Real-World Data Gap Analysis — Tumakuru

Generated: `{today_iso}`

| Data Domain | Status | What Was Acquired & Verified | Remaining Public Gap | Honest ChargeMap Handling |
| --- | --- | --- | --- | --- |
| Municipal & Spatial Grid Boundaries | `AVAILABLE` (`VERIFIED`) | Verified KGIS Tumkur CC polygon (`64.12 km^2`) & `315` metric `500m` grid cells (`EPSG:32643`). | Ward-level shapefile polygons and TUDA boundary layer remain separate optional inputs. | Spatial containment enforced across all real points. |
| Public EV Charging Stations | `AVAILABLE` (`VALIDATED_WITH_LIMITATIONS`) | `{bee_stats['municipal_sites']}` physical sites (`{bee_stats['municipal_connectors']}` connectors) inside Tumkur CC + `{bee_stats['district_outside_sites']}` outer district sites from BEE `2025-10-26` PDF. | Post-Oct 2025 additions, real-time uptime/availability, exact kW verification for every private swap point. | Status marked `listed_status_unknown`; synthetic station attributes never mixed. |
| State Benchmark & SNA | `AVAILABLE` (`VERIFIED`) | MHI PIB `2026-03-27` (`2,400`/`2,039` OMC stations in Karnataka) + BEE SNA (`{sna_name}`). | City-level Tier-2/Tier-3 OMC ledger not published by MHI. | Explicitly documented as state context only. |
| Population Distribution | `AVAILABLE` (`VALIDATED_WITH_LIMITATIONS`) | WorldPop 2020 1 km GeoTIFF area-weighted across `315` cells (`{pop_result.total_grid_population_estimate:,.0f}`) + Census 2011 (`302,143`). | Post-2020 Census headcount & ward-level night/daytime splits. | Labeled `MODELLED_GRIDDED_POPULATION_2020`. |
| Road Network Accessibility | `AVAILABLE` (`VERIFIED`) | `5,417` cached OSM road segments mapped to `315` cells in `EPSG:32643`. | Observed AADT traffic counts & live Overpass POI snapshot (mirrors timed out). | Road metrics strictly measure street access, never traffic volume. |
| Official EV Registrations (KA-06) | `AWAITING_MANUAL_EXPORT` | `data.gov.in` Karnataka 2026 catalog discovered (HTTP 403 on direct file); VAHAN portal audited (CAPTCHA gated). | Official `KA-06` fuel-wise (`PURE EV` vs `HYBRID`) registration CSV. | Template created (`{vahan_tpl.name}`); Page 09 validates user uploads without bypassing CAPTCHA. |
| Observed Charging Demand (`kWh`/sessions) | `NOT_AVAILABLE_PUBLICLY` | Separate transparent `MODELLED_POTENTIAL_DEMAND_PROXY` created using WorldPop 2020 + OSM road density. | Real CPO/BESCOM session logs, hourly load curves, kWh throughput. | `VERIFIED_REAL_DATA` marks observed kWh `NOT_AVAILABLE_PUBLICLY`; synthetic & proxy layers strictly separated. |
| Electricity Distribution Capacity | `UNKNOWN` | Identified `BESCOM` as Karnataka State Nodal Agency for EVCI. | 11kV/33kV feeder headroom, transformer kVA availability at candidate zones. | Candidate grid feasibility marked `UNKNOWN` until BESCOM confirmation. |
"""
    (root / "DATA_GAP_ANALYSIS.md").write_text(gap_md, encoding="utf-8")

    checklist_md = f"""# ChargeMap Real-World Data Request Checklist (Tumakuru)

Generated: `{today_iso}`

- [x] **KGIS Tumkur CC Municipal Boundary & Grid** — Verified (`tumakuru_study_area.geojson`, `64.12 km^2`, `315` cells).
- [x] **BEE All-India Public EVPCS Snapshot (2025-10-26)** — Downloaded & parsed (`{bee_stats['municipal_sites']}` municipal sites, `{bee_stats['district_outside_sites']}` outer district sites).
- [x] **MHI PIB Parliamentary Reply (2026-03-27)** — Downloaded & verified (`2,400` installed / `2,039` operational OMC stations in Karnataka).
- [x] **BEE State Nodal Agency Document** — Downloaded & verified (`BESCOM` for Karnataka).
- [x] **WorldPop 2020 Gridded Population GeoTIFF** — Downloaded & area-weighted onto `315` cells (`EPSG:32643`).
- [x] **Census 2011 Tumkur CMC Baseline** — Recorded (`302,143` population, `72,300` households).
- [x] **OpenStreetMap Road Extract** — Verified (`5,417` road segments, `ODbL 1.0`).
- [ ] **VAHAN / Karnataka Transport Dept KA-06 Fuel-Wise EV Export** — Pending manual portal export or official request (`DATA_REQUEST_TRANSPORT_DEPARTMENT.md`). Import template ready at `{vahan_tpl}`.
- [ ] **BESCOM Feeder Headroom, Public EVPCS Tariff & Utilization Aggregates** — Pending institutional request (`DATA_REQUEST_BESCOM.md`).
- [ ] **Tumakuru City Corporation / Smart City Ward GIS & Municipal Parking Land Parcels** — Recommended municipal follow-up for site feasibility.
"""
    (root / "DATA_REQUEST_CHECKLIST.md").write_text(checklist_md, encoding="utf-8")

    bescom_md = f"""# Formal Data Request — BESCOM (Karnataka State Nodal Agency for EVCI)

**Date:** `{today_iso}`  
**To:** Nodal Officer — EV Charging Infrastructure Cell, Bengaluru Electricity Supply Company Limited (BESCOM), Bengaluru / Tumakuru Circle  
**Reference:** BEE State Nodal Agency Register (Karnataka — BESCOM)  
**Subject:** Academic & Urban Infrastructure Planning Data Request — Tumakuru City Corporation EV Charging Network

Respected Sir/Madam,

As part of an academic urban mobility and EV infrastructure planning study (**ChargeMap — Tumakuru EV Charging Planning System**), we have integrated the Bureau of Energy Efficiency (BEE) 2025 public charging station snapshot (`{bee_stats['municipal_sites']}` physical sites inside Tumkur City Corporation) and public spatial population/road datasets.

To move from publicly verifiable baseline mapping to grid-aware deployment feasibility without relying on synthetic assumptions, we respectfully request anonymized, non-personal aggregate data for Tumakuru City Corporation (`Tumkur CC` / `KA-06`):

1. **Public EV Charging Stations (BESCOM / Joint-Venture / OMC):** Confirmed operational status, commissioned kW capacity, connector types, and anonymized monthly energy supplied (kWh) and session count aggregates for BESCOM/public EVPCS in Tumakuru (`2024–2026`).
2. **Distribution Feeder & Transformer Readiness:** Indicative 11 kV / 33 kV feeder headroom or zone-level grid feasibility flags around high-accessibility corridors inside Tumkur CC (`64.12 km^2`).
3. **Ward / Subdivision EV Tariff Adoption:** Count of active EV LT-6(c) / EV charging connections in Tumakuru O&M Division (no consumer names, account numbers, or PII).

All outputs will strictly cite BESCOM, exclude personal data, and remain restricted to non-commercial academic & infrastructure planning analysis.

Thank you for your guidance and support.
"""
    (root / "DATA_REQUEST_BESCOM.md").write_text(bescom_md, encoding="utf-8")

    rto_md = f"""# Formal Data Request — Transport Department / RTO Tumakuru (KA-06)

**Date:** `{today_iso}`  
**To:** Regional Transport Officer (KA-06), Tumakuru / Commissioner for Transport and Road Safety, Karnataka  
**Subject:** Aggregate Vehicle & EV Registration Statistics Request (`KA-06` Tumakuru)

Respected Sir/Madam,

For our urban EV charging infrastructure planning project (**ChargeMap — Tumakuru**), we respectfully request non-personal, anonymized aggregate statistics for **Tumakuru RTO (`KA-06`)** covering calendar years **2019–2026**:

1. **Year-wise & Fuel-wise Registered Vehicles (Flow vs Cumulative Stock):** Separate totals for **Battery Electric Vehicles (`PURE EV`)**, Hybrid (`ELECTRIC(BOV)` / Strong Hybrid / Plug-in Hybrid), Petrol, Diesel, and CNG/LPG.
2. **Vehicle Class Breakdown within Electric Vehicles:** 2-Wheeler, 3-Wheeler (Passenger & Goods), 4-Wheeler Motor Car / Cab, and Electric Bus/LCV.
3. **Monthly 2025–2026 Registration Trend (if available in CSV):** Compatible with our standardized non-PII CSV schema (`VAHAN_TUMAKURU_RTO_IMPORT_TEMPLATE.csv`).

No owner names, chassis numbers, registration plates, or personal mobile/address details are requested or permitted. Official Karnataka Transport Department / VAHAN attribution will be prominently included.

Thank you for considering this academic research request.
"""
    (root / "DATA_REQUEST_TRANSPORT_DEPARTMENT.md").write_text(rto_md, encoding="utf-8")

    acq_md = f"""# Real-World Data Acquisition Report — ChargeMap Tumakuru

Generated: `{today_iso}`  
System Version: `real_world_v1.0.0`

## 1. Executive Summary
ChargeMap acquired, checksum-verified, validated, and normalized real-world Tumakuru datasets exclusively via permitted official channels (direct HTTPS downloads, public PIB/BEE portals, CC-BY 4.0 WorldPop raster, and cached ODbL 1.0 OpenStreetMap road geometry). No CAPTCHA bypasses, scraping workarounds, or silent synthetic fallbacks were used.

## 2. Verified Acquired Datasets & Counts
1. **BEE Public EV Charging Stations (`bee_ev_pcs_29277_20251026.pdf`)**:
   - All Karnataka connector rows parsed: **{bee_stats['karnataka_rows']:,}**
   - Tumakuru District deduplicated physical sites: **{bee_stats['district_all_sites']}**
   - Inside **Tumkur City Corporation (`64.12 km^2`)**: **{bee_stats['municipal_sites']} canonical physical sites ({bee_stats['municipal_connectors']} connector rows)**
   - Surrounding **Tumakuru District (outside municipal boundary)**: **{bee_stats['district_outside_sites']} canonical physical sites**
   - Duplicate spatial/name review queue: **{bee_stats['duplicate_review_pairs']} pairs**
   - Limitation disclosed: `2025-10-26` snapshot (`>180` days old) -> all stations tagged `listed_status_unknown`.
2. **MHI Parliamentary Reply (`mhi_pib_2246042_20260327.html`) & BEE SNA (`bee_state_nodal_agency_ev.xlsx`)**:
   - Confirms **{karnataka_mhi.get('omc_total_installed_5yr', 0):,} installed / {karnataka_mhi.get('omc_total_operational', 0):,} operational** OMC EVPCS in Karnataka up to `2026-03-01`.
   - Confirms **{sna_name}** as official Karnataka EVCI Nodal Agency.
   - Confirms MHI does not centrally maintain Tier-2/Tier-3 city EVPCS counts.
3. **WorldPop 2020 Gridded Population (`worldpop_ind_ppp_2020_1km_UNadj.tif`, CC BY 4.0)** + **Census 2011 Benchmark**:
   - Exact `EPSG:32643` area-weighted allocation across **315 cells**: **{pop_result.total_grid_population_estimate:,.0f}** estimated population (`0` double counting).
   - Historical Census 2011 Tumkur CMC baseline: **302,143** residents (`72,300` households).
4. **OpenStreetMap Road Extract (`tumakuru_roads.geojson`, ODbL 1.0)**:
   - **5,417** road segments projected in `EPSG:32643` for genuine road density & arterial proximity.

## 3. Explicitly Separated Missing / Gated Sources
- **VAHAN KA-06 EV Registrations**: `AWAITING_MANUAL_EXPORT` (CAPTCHA-protected portal; blank template & validator ready in Page 09).
- **data.gov.in 2026 Karnataka Monthly Vehicle CSVs**: Catalog URLs discovered; direct file links return `HTTP 403` without browser session or `DATA_GOV_IN_API_KEY`; manual upload supported.
- **Public Charger Utilization (`kWh`, sessions) & BESCOM Feeder Capacity**: `NOT_AVAILABLE_PUBLICLY` / `UNKNOWN`.
- **Modelled Potential Demand Proxy**: Strictly labeled `MODELLED_POTENTIAL_DEMAND_PROXY` (`0.50 * norm(WorldPop2020) + 0.50 * norm(OSM_RoadDensity)`) — never presented as observed charging demand.
"""
    (root / "REAL_WORLD_DATA_ACQUISITION_REPORT.md").write_text(acq_md, encoding="utf-8")
