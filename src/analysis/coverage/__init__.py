"""ChargeMap Charging Coverage Analysis Studio analytical package."""

from src.analysis.coverage.area_coverage_service import (
    AreaCoverageResult,
    compute_geographical_area_coverage,
)
from src.analysis.coverage.candidate_impact_analysis import (
    CandidateImpactResult,
    compute_candidate_marginal_impacts,
)
from src.analysis.coverage.coverage_data import (
    CoverageWorkspace,
    build_coverage_workspace,
    discover_demand_weight_fields,
    extract_valid_cluster_labels,
    load_coverage_workspace,
)
from src.analysis.coverage.coverage_distance_service import (
    CoverageDistanceMatrix,
    RoadRouteGeometryResult,
    clear_coverage_distance_cache,
    compute_coverage_distance_matrix,
    compute_route_geometry,
    load_local_osm_road_graph,
)
from src.analysis.coverage.coverage_engine import (
    CoverageEvaluationResult,
    evaluate_coverage,
)
from src.analysis.coverage.coverage_export import (
    export_candidate_impact_csv_bytes,
    export_coverage_cells_csv_bytes,
    export_coverage_geojson_bytes,
    export_coverage_summary_csv_bytes,
    export_scenario_comparison_csv_bytes,
    export_sensitivity_csv_bytes,
    export_station_assignments_csv_bytes,
    export_underserved_cells_csv_bytes,
)
from src.analysis.coverage.coverage_gap_analysis import (
    GapAnalysisResult,
    analyze_coverage_gaps,
)
from src.analysis.coverage.coverage_metrics import (
    CoverageMetricsReport,
    compute_cluster_coverage_summary,
    compute_coverage_metrics,
    compute_distance_band_summary,
    compute_station_assignment_summary,
)
from src.analysis.coverage.coverage_preprocessing import (
    DemandWeightStatus,
    PreparedCoverageInputs,
    prepare_coverage_demand_cells,
    prepare_station_records,
    validate_demand_weights,
)
from src.analysis.coverage.scenario_comparison import (
    ScenarioComparisonResult,
    SensitivityCurveResult,
    compare_existing_vs_proposed,
    compute_coverage_sensitivity,
)

__all__ = [
    "AreaCoverageResult",
    "CandidateImpactResult",
    "CoverageDistanceMatrix",
    "CoverageEvaluationResult",
    "CoverageMetricsReport",
    "CoverageWorkspace",
    "DemandWeightStatus",
    "GapAnalysisResult",
    "PreparedCoverageInputs",
    "RoadRouteGeometryResult",
    "ScenarioComparisonResult",
    "SensitivityCurveResult",
    "analyze_coverage_gaps",
    "build_coverage_workspace",
    "clear_coverage_distance_cache",
    "compare_existing_vs_proposed",
    "compute_candidate_marginal_impacts",
    "compute_cluster_coverage_summary",
    "compute_coverage_distance_matrix",
    "compute_coverage_metrics",
    "compute_coverage_sensitivity",
    "compute_distance_band_summary",
    "compute_geographical_area_coverage",
    "compute_route_geometry",
    "compute_station_assignment_summary",
    "discover_demand_weight_fields",
    "evaluate_coverage",
    "export_candidate_impact_csv_bytes",
    "export_coverage_cells_csv_bytes",
    "export_coverage_geojson_bytes",
    "export_coverage_summary_csv_bytes",
    "export_scenario_comparison_csv_bytes",
    "export_sensitivity_csv_bytes",
    "export_station_assignments_csv_bytes",
    "export_underserved_cells_csv_bytes",
    "extract_valid_cluster_labels",
    "load_coverage_workspace",
    "load_local_osm_road_graph",
    "prepare_coverage_demand_cells",
    "prepare_station_records",
    "validate_demand_weights",
]
