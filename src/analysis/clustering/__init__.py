"""Spatial Clustering Studio engines for ChargeMap (K-Means, DBSCAN, PAM K-Medoids)."""

from src.analysis.clustering.cluster_interpretation import summarize_and_interpret_clusters
from src.analysis.clustering.clustering_comparison import (
    ComparisonBundle,
    run_algorithm_comparison,
)
from src.analysis.clustering.clustering_data import (
    ClusteringDataset,
    build_clustering_dataset,
    load_clustering_dataset,
)
from src.analysis.clustering.clustering_export import (
    build_assignment_dataframe,
    create_run_metadata,
    export_assignments_csv_bytes,
    export_cluster_geojson_bytes,
    export_cluster_summary_csv_bytes,
    export_metadata_json_bytes,
)
from src.analysis.clustering.clustering_metrics import (
    ClusterEvaluationReport,
    build_evaluation_comparison_table,
    evaluate_clustering_metrics,
)
from src.analysis.clustering.clustering_preprocessing import (
    PreparedClusteringData,
    normalize_feature_weights,
    prepare_clustering_inputs,
)
from src.analysis.clustering.dbscan_service import (
    DBSCANResult,
    compute_k_distance_curve,
    run_dbscan,
)
from src.analysis.clustering.kmeans_service import (
    KMeansResult,
    compute_pca_projection,
    run_kmeans,
    run_kmeans_k_diagnostics,
)
from src.analysis.clustering.kmedoids_service import (
    KMedoidsResult,
    compute_pairwise_distance_matrix,
    estimate_pairwise_matrix_mb,
    run_kmedoids,
    run_kmedoids_k_diagnostics,
)

__all__ = [
    "ClusterEvaluationReport",
    "ClusteringDataset",
    "ComparisonBundle",
    "DBSCANResult",
    "KMeansResult",
    "KMedoidsResult",
    "PreparedClusteringData",
    "build_assignment_dataframe",
    "build_clustering_dataset",
    "build_evaluation_comparison_table",
    "compute_k_distance_curve",
    "compute_pairwise_distance_matrix",
    "compute_pca_projection",
    "create_run_metadata",
    "estimate_pairwise_matrix_mb",
    "evaluate_clustering_metrics",
    "export_assignments_csv_bytes",
    "export_cluster_geojson_bytes",
    "export_cluster_summary_csv_bytes",
    "export_metadata_json_bytes",
    "load_clustering_dataset",
    "normalize_feature_weights",
    "prepare_clustering_inputs",
    "run_algorithm_comparison",
    "run_dbscan",
    "run_kmeans",
    "run_kmeans_k_diagnostics",
    "run_kmedoids",
    "run_kmedoids_k_diagnostics",
    "summarize_and_interpret_clusters",
]
