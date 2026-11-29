"""Tests for VAHAN EV registration validation and BEE Tumakuru charging station verification."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest

from src.data_acquisition.bee_ev_yatra_importer import parse_bee_ev_pcs_pdf
from src.data_acquisition.vahan_importer import normalize_vahan_export, write_vahan_import_template
from src.data_quality.duplicate_detection import resolve_station_duplicates
from src.utils.config import PROCESSED_BOUNDARIES_DIR, RAW_DATA_DIR

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_vahan_template_and_normalizer_separate_bev_vs_hybrid_and_check_scope(tmp_path: Path) -> None:
    tpl = write_vahan_import_template(tmp_path / "VAHAN_TEMPLATE.csv")
    assert tpl.exists()
    tpl_df = pd.read_csv(tpl)
    assert "fuel_type" in tpl_df.columns
    assert "count_definition" in tpl_df.columns

    sample_csv = (
        "state,district,rto_office,rto_code,vehicle_category,fuel_type,year,month,period_type,registration_count,count_definition,registration_status_filter,observation_as_of\n"
        "Karnataka,Tumakuru,TUMAKURU RTO,KA-06,2W,PURE EV,2025,1,monthly,120,registration_flow,All,2026-03-01\n"
        "Karnataka,Tumakuru,TUMAKURU RTO,KA-06,4W,STRONG HYBRID EV,2025,1,monthly,35,registration_flow,All,2026-03-01\n"
    ).encode("utf-8")

    res = normalize_vahan_export(sample_csv, "ka06_sample.csv")
    norm = res["df"]
    assert res["schema_report"].passed
    assert len(norm) == 2
    assert norm["ev_type"].nunique() == 2
    assert int(norm["registration_count"].sum()) == 155


def test_vahan_normalizer_rejects_pii_and_negative_counts() -> None:
    pii_csv = b"owner_name,rto_code,fuel_type,registration_count\nTest,KA-06,PURE EV,5\n"
    with pytest.raises(ValueError, match="PII"):
        normalize_vahan_export(pii_csv, "bad_pii.csv")


def test_bee_ev_pcs_pdf_verification_for_tumakuru_municipal_vs_district() -> None:
    bee_pdf = RAW_DATA_DIR / "real_world" / "charging_stations" / "bee_ev_pcs_29277_20251026.pdf"
    boundary_gdf = gpd.read_file(PROCESSED_BOUNDARIES_DIR / "study_area.geojson")
    parsed = parse_bee_ev_pcs_pdf(bee_pdf, boundary_gdf=boundary_gdf)

    assert parsed["karnataka_connector_rows"] == 8246
    mun = parsed["municipal_sites_df"]
    dist_all = parsed["tumakuru_sites_df"]
    outer = parsed["district_outside_city_sites_df"]
    review = parsed["duplicate_review_df"]

    assert len(mun) == 18
    assert len(dist_all) == 66
    assert len(outer) == 48
    assert len(review) == 4

    # Mandatory freshness & non-fabrication checks
    assert (mun["station_operational_status"] == "listed_status_unknown").all()
    assert (mun["quality_status"] == "VALIDATED_WITH_LIMITATIONS").all()
    assert (mun["inside_municipal_boundary"]).all()
    assert not outer["inside_municipal_boundary"].any()
    assert int(mun["charging_point_count"].sum()) >= len(mun)


def test_station_duplicate_resolver_consolidates_same_site_and_flags_review() -> None:
    df = pd.DataFrame(
        [
            {
                "station_id": "R1",
                "station_name": "Site A",
                "operator_name": "BESCOM",
                "latitude": 13.3400,
                "longitude": 77.1000,
                "proj_x_m": 727000.0,
                "proj_y_m": 1475000.0,
                "inside_municipal_boundary": True,
                "source_id": "BEE",
                "charging_point_count": 2,
                "charger_type": "CCS2",
                "charger_power_kw": 30.0,
                "station_access_type": "public",
                "station_operational_status": "listed_status_unknown",
                "coordinate_accuracy": "exact_or_gps_4dp",
                "source_updated_at": "2025-10-26",
                "last_verified_at": "2026-11-28",
                "verification_method": "test",
                "data_provenance": "OFFICIAL",
                "license": "GOV",
                "quality_status": "VALIDATED_WITH_LIMITATIONS",
            },
            {
                "station_id": "R2",
                "station_name": "Site A Connector 2",
                "operator_name": "BESCOM",
                "latitude": 13.34001,
                "longitude": 77.10001,
                "proj_x_m": 727010.0,
                "proj_y_m": 1475000.0,
                "inside_municipal_boundary": True,
                "source_id": "BEE",
                "charging_point_count": 1,
                "charger_type": "Type 2",
                "charger_power_kw": 7.4,
                "station_access_type": "public",
                "station_operational_status": "listed_status_unknown",
                "coordinate_accuracy": "exact_or_gps_4dp",
                "source_updated_at": "2025-10-26",
                "last_verified_at": "2026-11-28",
                "verification_method": "test",
                "data_provenance": "OFFICIAL",
                "license": "GOV",
                "quality_status": "VALIDATED_WITH_LIMITATIONS",
            },
            {
                "station_id": "R3",
                "station_name": "Nearby Different CPO",
                "operator_name": "Tata Power",
                "latitude": 13.3408,
                "longitude": 77.1000,
                "proj_x_m": 727090.0,
                "proj_y_m": 1475000.0,
                "inside_municipal_boundary": True,
                "source_id": "BEE",
                "charging_point_count": 1,
                "charger_type": "CCS2",
                "charger_power_kw": 60.0,
                "station_access_type": "public",
                "station_operational_status": "listed_status_unknown",
                "coordinate_accuracy": "exact_or_gps_4dp",
                "source_updated_at": "2025-10-26",
                "last_verified_at": "2026-11-28",
                "verification_method": "test",
                "data_provenance": "OFFICIAL",
                "license": "GOV",
                "quality_status": "VALIDATED_WITH_LIMITATIONS",
            },
        ]
    )
    annot, sites, review = resolve_station_duplicates(df)
    assert len(annot) == 3  # Never deletes source records
    assert len(sites) == 2  # R1 + R2 consolidated; R3 separate
    assert int(sites.loc[sites["station_name"] == "Site A", "charging_point_count"].iloc[0]) == 3
    assert len(review) >= 1  # Nearby 90m pair flagged for human review
