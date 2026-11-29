"""ChargeMap Real-World Data Quality & Provenance Validation Framework."""

from src.data_quality.duplicate_detection import resolve_station_duplicates
from src.data_quality.geospatial_validation import (
    classify_coordinate_accuracy,
    validate_points_against_study_boundary,
)
from src.data_quality.provenance_validation import (
    ALL_DATA_MODES,
    MODE_COMPARATIVE,
    MODE_LABELS,
    MODE_REAL_PLUS_PROXIES,
    MODE_SYNTHETIC_DEMO,
    MODE_VERIFIED_REAL,
    diff_dataset_snapshots,
    append_changelog_entry,
    validate_mode_purity,
    write_dataset_manifest,
)
from src.data_quality.quality_scoring import (
    QUALITY_STATUSES,
    MultiDimensionalQualityScore,
    compute_quality_score,
)
from src.data_quality.schema_validation import (
    ALLOWED_ACCESS_TYPES,
    ALLOWED_COUNT_DEFINITIONS,
    ALLOWED_OPERATIONAL_STATUSES,
    SchemaValidationReport,
    validate_ev_registration_schema,
    validate_station_inventory_schema,
)
from src.data_quality.source_validation import (
    SOURCE_TIER_LABELS,
    compute_file_sha256,
    detect_pii_columns,
    validate_license_metadata,
    validate_no_pii,
    validate_source_tier,
)
from src.data_quality.temporal_validation import (
    TemporalAssessment,
    assess_temporal_freshness,
)

__all__ = [
    "ALL_DATA_MODES",
    "ALLOWED_ACCESS_TYPES",
    "ALLOWED_COUNT_DEFINITIONS",
    "ALLOWED_OPERATIONAL_STATUSES",
    "MODE_COMPARATIVE",
    "MODE_LABELS",
    "MODE_REAL_PLUS_PROXIES",
    "MODE_SYNTHETIC_DEMO",
    "MODE_VERIFIED_REAL",
    "MultiDimensionalQualityScore",
    "QUALITY_STATUSES",
    "SOURCE_TIER_LABELS",
    "SchemaValidationReport",
    "TemporalAssessment",
    "assess_temporal_freshness",
    "append_changelog_entry",
    "classify_coordinate_accuracy",
    "compute_file_sha256",
    "compute_quality_score",
    "detect_pii_columns",
    "diff_dataset_snapshots",
    "resolve_station_duplicates",
    "validate_ev_registration_schema",
    "validate_license_metadata",
    "validate_mode_purity",
    "validate_no_pii",
    "validate_points_against_study_boundary",
    "validate_source_tier",
    "validate_station_inventory_schema",
    "write_dataset_manifest",
]
