"""Unit tests for the 12-step source-aware EV registration ingestion pipeline."""

from __future__ import annotations

from pathlib import Path

from src.data_acquisition.ingestion_pipeline import ingest_authorised_ev_registration_file


def test_vahan_ingestion_pipeline_preserves_raw_checksums_and_rto_scope(tmp_path: Path) -> None:
    sample_csv = (
        "state,district,rto_office,rto_code,vehicle_category,fuel_type,year,month,registration_count\n"
        "Karnataka,Tumakuru,Tumkur RTO,KA-06,2W,PURE EV,2025,10,145\n"
        "Karnataka,Tumakuru,Tumkur RTO,KA-06,4W,STRONG HYBRID,2025,10,18\n"
    ).encode("utf-8")

    res = ingest_authorised_ev_registration_file(
        file_bytes=sample_csv,
        filename="ka06_vahan_oct2025.csv",
        source_type="VAHAN",
        source_name="VAHAN Official Dashboard Export (KA-06)",
        publication_date="2025-11-01",
        license_name="Government of India VAHAN Public Portal Terms",
        data_dir=tmp_path,
    )
    assert res["status"] == "Validated"
    assert len(res["sha256"]) == 64
    assert res["is_observed_charging_demand"] is False
    assert "RTO_JURISDICTION" in res["geographic_resolution"]
    assert res["bev_registration_total"] == 145
    assert res["hybrid_registration_total"] == 18
    assert Path(res["raw_preserved_path"]).read_bytes() == sample_csv
    assert Path(res["cleaned_analytical_path"]).exists()
    assert Path(res["quality_report_path"]).exists()


def test_karnataka_ogd_without_ev_column_is_flagged_partially_valid(tmp_path: Path) -> None:
    ogd_csv = (
        "RTO_Office,Month,Two_Wheelers,Four_Wheelers,Total\n"
        "Tumkur KA-06,Jan-2026,1200,340,1540\n"
    ).encode("utf-8")

    res = ingest_authorised_ev_registration_file(
        file_bytes=ogd_csv,
        filename="Vehicle_Stats_Jan_2026.csv",
        source_type="KARNATAKA_OGD",
        source_name="data.gov.in Karnataka Vehicle Statistics 2026",
        publication_date="2026-02-01",
        license_name="Government Open Data License - India (GODL)",
        data_dir=tmp_path,
    )
    assert res["status"] == "Partially valid"
    assert res["supports_ev_filtering"] is False
    assert res["classification"] == "ALL_VEHICLE_CATEGORIES_ONLY_NOT_EV_SPECIFIC"
    assert len(res["warnings"]) >= 1
