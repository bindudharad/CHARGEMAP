"""Unified 14-artifact export builder and Markdown/HTML/PDF final workflow reports."""

from __future__ import annotations

import html
import io
import json
from typing import Any

import geopandas as gpd
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.geospatial.spatial_helpers import ensure_crs
from src.utils.constants import CRS_GEOGRAPHIC
from src.workflow.workflow_comparison import WorkflowRunComparison
from src.workflow.workflow_models import IntegratedWorkflowRun


def build_workflow_manifest_dict(run: IntegratedWorkflowRun) -> dict[str, Any]:
    """Build complete reproducible workflow manifest JSON dictionary."""
    master = run.master_data
    return {
        "workflow_run_id": run.workflow_run_id,
        "timestamp_utc": run.timestamp_utc,
        "overall_status": run.overall_status,
        "config_fingerprint": run.config_fingerprint,
        "dataset_fingerprint": master.dataset_fingerprint if master else None,
        "study_area": master.study_area_name if master else run.config.pilot_region,
        "boundary_status": master.boundary_status if master else "UNKNOWN",
        "crs": {
            "geographic": master.geographic_crs if master else run.config.geographic_crs,
            "projected": master.projected_crs if master else run.config.projected_crs,
        },
        "demand_weight_definition": master.weight_definition if master else {},
        "provenance": master.provenance_table if master else [],
        "stage_statuses": {
            name: {
                "status": m.status,
                "run_id": m.run_id,
                "input_fingerprint": m.input_fingerprint,
                "output_fingerprint": m.output_fingerprint,
                "config_signature": m.config_signature,
                "runtime_sec": m.runtime_sec,
                "validation_passed": m.validation_passed,
                "warnings": m.warnings,
                "errors": m.errors,
            }
            for name, m in run.stage_meta.items()
        },
        "cross_stage_validation": {
            "passed": run.cross_validation.passed if run.cross_validation else False,
            "checks": run.cross_validation.checks if run.cross_validation else [],
            "blocking_failures": run.cross_validation.blocking_failures if run.cross_validation else [],
            "warnings": run.cross_validation.warnings if run.cross_validation else [],
        },
        "disclaimer": (
            "ChargeMap is an analytical EV infrastructure planning prototype. EV demand, station and "
            "candidate datasets are synthetic. Recommendations depend on the selected distance, coverage, "
            "clustering and optimization assumptions and require real-world validation before implementation."
        ),
    }


def _attach_workflow_export_meta(df: pd.DataFrame, run: IntegratedWorkflowRun, stage_run_id: str | None) -> pd.DataFrame:
    out = df.copy()
    out["workflow_run_id"] = run.workflow_run_id
    out["stage_run_id"] = stage_run_id or "UNAVAILABLE"
    out["dataset_fingerprint"] = run.master_data.dataset_fingerprint if run.master_data else "UNAVAILABLE"
    out["distance_method"] = run.config.distance_method
    out["coverage_threshold_km"] = run.config.coverage_threshold_km
    out["calculation_timestamp_utc"] = run.timestamp_utc
    out["validation_status"] = (
        "PASSED" if (run.cross_validation and run.cross_validation.passed) else "INCOMPLETE_OR_FAILED"
    )
    return out


def build_master_gis_geojson_bytes(run: IntegratedWorkflowRun) -> bytes:
    """
    Build the integrated Master GIS Results GeoJSON in EPSG:4326 joining master grid polygons
    with demand weights, cluster labels, baseline coverage, and MCLP optimization transition.
    """
    if run.master_data is None:
        raise ValueError("Master dataset is missing; cannot build Master GIS GeoJSON.")

    gdf = ensure_crs(run.master_data.grid_demand_gdf.copy(), CRS_GEOGRAPHIC)
    gdf["workflow_run_id"] = run.workflow_run_id
    gdf["dataset_fingerprint"] = run.master_data.dataset_fingerprint

    if run.clustering_result is not None:
        clu_cols = run.clustering_result.assignments_df[["cell_id", "cluster_id", "cluster_label"]]
        gdf = gdf.merge(clu_cols, on="cell_id", how="left")

    if run.coverage_result is not None:
        cov_cols = run.coverage_result.evaluation.cell_results_df[
            ["cell_id", "nearest_station_id", "nearest_distance_km", "coverage_status"]
        ].rename(columns={"coverage_status": "baseline_coverage_status"})
        gdf = gdf.merge(cov_cols, on="cell_id", how="left")

    if run.optimization_result is not None:
        opt_cols = run.optimization_result.run_bundle.demand_assignments_df[
            ["cell_id", "optimized_covered", "newly_covered", "coverage_transition", "covering_selected_candidates"]
        ]
        gdf = gdf.merge(opt_cols, on="cell_id", how="left")

    return gdf.to_json().encode("utf-8")


def build_integrated_markdown_report(run: IntegratedWorkflowRun) -> str:
    """Build the comprehensive 17-section Markdown analytical report grounded strictly in run data."""
    m = run.master_data
    d_res = run.distance_result
    s_res = run.similarity_result
    clu = run.clustering_result
    cov = run.coverage_result
    opt = run.optimization_result
    cv = run.cross_validation

    def _stage_line(key: str, label: str) -> str:
        meta = run.stage_meta.get(key)
        if meta is None:
            return f"- {label}: NOT STARTED"
        return f"- {label}: `{meta.status}` (Run ID: `{meta.run_id or 'N/A'}`, Runtime: `{meta.runtime_sec or 0}s`)"

    lines: list[str] = [
        "# ChargeMap — Integrated EV Charging Infrastructure Planning Report",
        "",
        "## 1. Executive Summary",
        f"- **Workflow Run ID:** `{run.workflow_run_id}`",
        f"- **Generated (UTC):** `{run.timestamp_utc}`",
        f"- **Overall Status:** `{run.overall_status}`",
        f"- **Master Dataset Fingerprint:** `{m.dataset_fingerprint if m else 'UNAVAILABLE'}`",
        "",
        run.recommendation_narrative or "_Workflow incomplete; narrative pending._",
        "",
        "## 2. Study-Area Description",
        f"- **Pilot Area:** {m.study_area_name if m else run.config.pilot_region}",
        f"- **Boundary Status:** `{m.boundary_status if m else 'UNKNOWN'}`",
        f"- **Study Area Extent:** `{m.study_area_sqkm if m else 'N/A'} km²`",
        f"- **Spatial Grid:** `{len(m.grid_demand_gdf) if m else 0}` cells (`{run.config.grid_size_m} m`, `{run.config.projected_crs}` metric / `{run.config.geographic_crs}` storage)",
        "",
        "## 3. Data Sources & Provenance",
        "| Dataset | Provenance | Detail |",
        "|---|---|---|",
    ]
    if m:
        for row in m.provenance_table:
            lines.append(f"| {row['dataset']} | {row['provenance']} | {row['detail']} |")

    lines.extend(["", "## 4. Data Quality & Cross-Stage Validation"])
    for key, label in (
        ("data_validation", "Data Validation"),
        ("distance_similarity", "Distance & Similarity"),
        ("clustering", "Spatial Clustering"),
        ("coverage", "Charging Coverage"),
        ("optimization", "MCLP Optimization"),
        ("reporting", "Final Reporting"),
    ):
        lines.append(_stage_line(key, label))
    if cv:
        lines.append(f"- **Cross-Stage Consistency Checks (1–9):** `{'PASSED' if cv.passed else 'FAILED'}`")
        for chk in cv.checks:
            lines.append(f"  - {chk['check_id']} ({chk['name']}): `{'PASS' if chk['passed'] else 'FAIL'}` — {chk['detail']}")

    lines.extend(["", "## 5. Distance Measurements"])
    if d_res:
        lines.extend(
            [
                f"- **Run ID:** `{d_res.run_id}` | **Method:** `{d_res.distance_method_label}` (`{d_res.crs_used}`)",
                f"- **Station Pairs Available:** `{d_res.availability_summary.get('station_available_pairs')}` | **Unreachable:** `{d_res.availability_summary.get('station_unreachable_pairs')}` | **Unavailable:** `{d_res.availability_summary.get('station_unavailable_pairs')}`",
            ]
        )
    else:
        lines.append("- _Distance analysis stage not completed._")

    lines.extend(["", "## 6. Demand-Profile Similarity Analysis"])
    if s_res:
        top_sim = s_res.ranked_similar_df.head(3)
        top_str = ", ".join(
            f"{r.get('cell_id')} (score={r.get('similarity_score')}, geo={r.get('geo_distance_km')} km)"
            for _, r in top_sim.iterrows()
        ) if len(top_sim) > 0 else "None"
        lines.extend(
            [
                f"- **Run ID:** `{s_res.run_id}` | **Method:** `{s_res.similarity_method}` (Scaling: `{s_res.preprocessing}`)",
                f"- **Features:** `{', '.join(s_res.feature_names)}` | **Reference Cell:** `{s_res.reference_cell_id}`",
                f"- **Top Similar Profiles:** {top_str}",
                "- _Limitation: Profile similarity reflects feature-vector alignment only and does NOT measure geographical proximity._",
            ]
        )
    else:
        lines.append("- _Similarity analysis stage not completed._")

    lines.extend(["", "## 7. Spatial Clustering Results"])
    if clu:
        lines.extend(
            [
                f"- **Run ID:** `{clu.run_id}` | **Algorithm:** `{clu.algorithm}` (`{clu.clustering_mode}` mode)",
                f"- **Clusters:** `{clu.n_clusters}` | **Noise Cells:** `{clu.noise_count}`",
                f"- **Validation Metrics:** Silhouette=`{clu.evaluation_metrics.get('silhouette_score')}`, Davies–Bouldin=`{clu.evaluation_metrics.get('davies_bouldin_index')}`, Calinski–Harabasz=`{clu.evaluation_metrics.get('calinski_harabasz_index')}`",
            ]
        )
    else:
        lines.append("- _Spatial clustering stage not completed._")

    lines.extend(["", "## 8. Existing Charging Coverage"])
    if cov:
        cm = cov.metrics
        lines.extend(
            [
                f"- **Run ID:** `{cov.run_id}` | **Threshold:** `{cov.threshold_km} km` | **Method:** `{cov.distance_method}`",
                f"- **Covered / Evaluated Cells:** `{cm.covered_cells} / {cm.evaluated_cells}` (`{cm.count_coverage_pct}%` count coverage)",
                f"- **Demand-Weighted Coverage:** `{cm.demand_weighted_coverage_pct}%` (Weight field: `{cm.metadata.get('demand_weight_field')}`, SYNTHETIC proxy)",
                f"- **Nearest Distance Stats (km):** Mean=`{cm.mean_nearest_km}`, Median=`{cm.median_nearest_km}`, P90=`{cm.p90_nearest_km}`, Max=`{cm.max_nearest_km}`",
                f"- **Buffer-Union Area Coverage:** `{cov.area_coverage.area_coverage_pct if cov.area_coverage and cov.area_coverage.available else 'Unavailable'}%`",
            ]
        )
    else:
        lines.append("- _Coverage analysis stage not completed._")

    lines.extend(["", "## 9. Underserved Areas"])
    if cov:
        lines.append(
            f"- **Uncovered Cells:** `{cov.gap_analysis.uncovered_count}` | **Uncovered Weight:** `{cov.gap_analysis.uncovered_demand_weight}`"
        )
        for cls_k, cls_v in cov.gap_analysis.classification_counts.items():
            lines.append(f"  - {cls_k}: `{cls_v}` cells")
    else:
        lines.append("- _Coverage gap data unavailable._")

    lines.extend(["", "## 10. Optimization Problem Formulation (MCLP)"])
    lines.extend(
        [
            "- **Objective:** Maximize newly covered demand weight $\\max Z = \\sum_i w_i y_i$ beyond the existing baseline $b_i$.",
            f"- **Budget:** $\\sum_j x_j {'=' if run.config.exact_station_count else '\\le'} {run.config.station_budget_p}$ | **Threshold:** `R = {run.config.coverage_threshold_km} km`",
        ]
    )

    lines.extend(["", "## 11. Solver & Verification Status"])
    if opt:
        lines.extend(
            [
                f"- **Optimization Run ID:** `{opt.run_id}`",
                f"- **Solver:** `{opt.solver_name}` (`{opt.solver_version}`) | **Status:** `{opt.solver_status}` (`is_optimal={opt.is_optimal}`)",
                f"- **Objective Value (Z):** `{opt.objective_value}` | **Runtime:** `{opt.runtime_sec}s`",
                f"- **Independent Recomputed Verification:** `{'PASSED' if opt.validation_report.passed else 'FAILED'}` (diff=`{opt.validation_report.objective_diff}`)",
            ]
        )
    else:
        lines.append("- _Optimization stage not completed._")

    lines.extend(["", "## 12. Selected Candidate Locations (SYNTHETIC)"])
    if opt and len(opt.run_bundle.selected_candidates_df) > 0:
        for _, row in opt.run_bundle.selected_candidates_df.iterrows():
            lines.append(
                f"- **{row['candidate_id']}** ({row['site_type']}): standalone newly coverable weight `{row['standalone_newly_coverable_weight']}`, "
                f"marginal removal loss `{row['marginal_removal_loss_weight']}` ({row['marginal_removal_loss_cells']} cells), "
                f"feasibility `land={row['land_feasibility']}, grid={row['grid_feasibility']}`"
            )
    else:
        lines.append("- _No candidate locations selected or optimization incomplete._")

    lines.extend(["", "## 13. Existing vs. Optimized Comparison"])
    if opt and opt.run_bundle.scenario_comparison is not None:
        comp = opt.run_bundle.scenario_comparison
        lines.extend(
            [
                f"- **Baseline Covered Cells:** `{comp.existing_metrics.covered_cells}` → **Optimized:** `{comp.proposed_metrics.covered_cells}` (`+{len(comp.newly_covered_cell_ids)}` newly covered)",
                f"- **Count Coverage:** `{comp.existing_metrics.count_coverage_pct}%` → `{comp.proposed_metrics.count_coverage_pct}%` (`+{comp.count_coverage_gain_pp} pp`)",
                f"- **Demand-Weighted Coverage:** `{comp.existing_metrics.demand_weighted_coverage_pct}%` → `{comp.proposed_metrics.demand_weighted_coverage_pct}%` (`+{comp.weighted_coverage_gain_pp} pp`)",
                f"- **Uncovered Demand Weight Reduction:** `-{comp.uncovered_weight_reduction}`",
            ]
        )
    else:
        lines.append("- _Scenario comparison unavailable._")

    lines.extend(
        [
            "",
            "## 14. Maps & Visualizations",
            "- Interactive Tumakuru GIS integrated map (boundary, grid, clusters, existing stations, underserved cells, candidate sites, selected MCLP sites, newly covered cells) and stage charts are available in `pages/08_Integrated_Analysis.py`.",
            "",
            "## 15. Limitations & Prototype Disclaimer",
            "- ChargeMap is an analytical EV infrastructure planning prototype. EV demand, station and candidate datasets are **SYNTHETIC**.",
            "- Recommendations depend on the selected distance, coverage, clustering, and optimization assumptions and require real-world land, grid, and traffic validation before implementation.",
            "",
            "## 16. Recommendations",
            run.recommendation_narrative or "_Pending completed optimization._",
            "",
            "## 17. Traceability & Workflow Run Identifier",
            f"- **Workflow Run ID:** `{run.workflow_run_id}`",
            f"- **Traceable Candidate-Cell Links:** `{len(run.traceability_df) if run.traceability_df is not None else 0}` row(s)",
        ]
    )
    return "\n".join(lines)


def build_integrated_html_report(run: IntegratedWorkflowRun) -> str:
    """Render a clean, standalone HTML report for the integrated workflow."""
    md_text = build_integrated_markdown_report(run)
    escaped = html.escape(md_text)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>ChargeMap Report — {html.escape(run.workflow_run_id)}</title>"
        "<style>body{background:#060b11;color:#e2edf5;font-family:Inter,system-ui,sans-serif;"
        "max-width:960px;margin:32px auto;padding:0 20px;line-height:1.6;}"
        "pre{white-space:pre-wrap;background:#0b131d;padding:20px;border:1px solid #1e3a4c;"
        "border-radius:10px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;}"
        "h1{color:#00e5ff;}</style></head><body>"
        f"<h1>ChargeMap Integrated Analytical Report ({html.escape(run.workflow_run_id)})</h1>"
        f"<pre>{escaped}</pre></body></html>"
    )


def build_integrated_pdf_bytes(run: IntegratedWorkflowRun) -> bytes:
    """Generate a structured printable PDF report covering the full ChargeMap workflow."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("WFTitle", parent=styles["Title"], fontSize=15, textColor=colors.HexColor("#0e7490"))
    h2_style = ParagraphStyle("WFH2", parent=styles["Heading2"], fontSize=11.5, textColor=colors.HexColor("#155e75"))
    body_style = styles["BodyText"]

    m = run.master_data
    cov = run.coverage_result
    opt = run.optimization_result

    story: list[Any] = [
        Paragraph("ChargeMap — Integrated EV Charging Planning Report", title_style),
        Paragraph(
            f"<b>Workflow Run ID:</b> {run.workflow_run_id} | <b>Status:</b> {run.overall_status}<br/>"
            f"<b>UTC:</b> {run.timestamp_utc} | <b>Dataset Fingerprint:</b> {m.dataset_fingerprint if m else 'N/A'}<br/>"
            "<b>PROTOTYPE NOTICE:</b> EV demand, existing stations, and candidate sites are SYNTHETIC prototypes; "
            "Tumakuru boundary and OSM roads provide real GIS references.",
            body_style,
        ),
        Spacer(1, 8),
        Paragraph("1. Executive Summary & Recommendations", h2_style),
        Paragraph(run.recommendation_narrative or "Pending completed optimization.", body_style),
        Spacer(1, 8),
        Paragraph("2. Workflow Stage Lineage & Verification", h2_style),
    ]

    stage_rows = [["Stage", "Status", "Run ID", "Runtime (s)"]]
    for s_name, meta in run.stage_meta.items():
        stage_rows.append([s_name, meta.status, meta.run_id or "N/A", str(meta.runtime_sec or 0.0)])
    s_tbl = Table(stage_rows, colWidths=[125, 130, 185, 75])
    s_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#083344")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.extend([s_tbl, Spacer(1, 8)])

    if cov and opt and opt.run_bundle.scenario_comparison is not None:
        comp = opt.run_bundle.scenario_comparison
        story.append(Paragraph("3. Baseline vs. Optimized Coverage", h2_style))
        comp_rows = [
            ["Metric", "Existing Baseline", "Optimized MCLP", "Change"],
            ["Stations (SYNTHETIC)", str(comp.existing_eval.station_count), str(comp.proposed_station_count), f"+{len(opt.selected_candidate_ids)}"],
            ["Covered Cells", str(comp.existing_metrics.covered_cells), str(comp.proposed_metrics.covered_cells), f"+{len(comp.newly_covered_cell_ids)}"],
            ["Count Coverage (%)", f"{comp.existing_metrics.count_coverage_pct}%", f"{comp.proposed_metrics.count_coverage_pct}%", f"+{comp.count_coverage_gain_pp} pp"],
            ["Weighted Coverage (%)", f"{comp.existing_metrics.demand_weighted_coverage_pct}%", f"{comp.proposed_metrics.demand_weighted_coverage_pct}%", f"+{comp.weighted_coverage_gain_pp} pp"],
            ["Uncovered Weight", str(comp.existing_metrics.uncovered_demand_weight), str(comp.proposed_metrics.uncovered_demand_weight), f"-{comp.uncovered_weight_reduction}"],
        ]
        c_tbl = Table(comp_rows, colWidths=[175, 115, 115, 110])
        c_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0e7490")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.extend([c_tbl, Spacer(1, 8)])

    doc.build(story)
    return buf.getvalue()


def build_all_workflow_exports(
    run: IntegratedWorkflowRun,
    comparison: WorkflowRunComparison | None = None,
) -> dict[str, bytes]:
    """
    Generate all 14 standardized export artifacts (CSV, EPSG:4326 GeoJSON, JSON, Markdown, HTML, PDF)
    with workflow run ID, stage run IDs, fingerprints, provenance, and validation metadata.
    """
    exports: dict[str, bytes] = {}
    if run.master_data is not None:
        m_df = _attach_workflow_export_meta(
            run.master_data.grid_demand_gdf.drop(columns=["geometry"]),
            run,
            run.master_data.run_id,
        )
        exports["01_master_analytical_dataset.csv"] = m_df.to_csv(index=False).encode("utf-8")
        exports["11_master_gis_results.geojson"] = build_master_gis_geojson_bytes(run)

    if run.distance_result is not None:
        d_df = _attach_workflow_export_meta(
            run.distance_result.nearest_station_df,
            run,
            run.distance_result.run_id,
        )
        exports["02_distance_analysis.csv"] = d_df.to_csv(index=False).encode("utf-8")

    if run.similarity_result is not None:
        s_df = _attach_workflow_export_meta(
            run.similarity_result.ranked_similar_df,
            run,
            run.similarity_result.run_id,
        )
        exports["03_similarity_results.csv"] = s_df.to_csv(index=False).encode("utf-8")

    if run.clustering_result is not None:
        ca_df = _attach_workflow_export_meta(
            run.clustering_result.assignments_df,
            run,
            run.clustering_result.run_id,
        )
        cs_df = _attach_workflow_export_meta(
            run.clustering_result.cluster_summary_df,
            run,
            run.clustering_result.run_id,
        )
        exports["04_clustering_assignments.csv"] = ca_df.to_csv(index=False).encode("utf-8")
        exports["05_cluster_summaries.csv"] = cs_df.to_csv(index=False).encode("utf-8")

    if run.coverage_result is not None:
        cov_df = _attach_workflow_export_meta(
            run.coverage_result.evaluation.cell_results_df,
            run,
            run.coverage_result.run_id,
        )
        gap_df = _attach_workflow_export_meta(
            run.coverage_result.gap_analysis.uncovered_df,
            run,
            run.coverage_result.run_id,
        )
        exports["06_coverage_results.csv"] = cov_df.to_csv(index=False).encode("utf-8")
        exports["07_underserved_areas.csv"] = gap_df.to_csv(index=False).encode("utf-8")

    if run.optimization_result is not None:
        opt_sel = _attach_workflow_export_meta(
            run.optimization_result.run_bundle.selected_candidates_df,
            run,
            run.optimization_result.run_id,
        )
        exports["08_optimization_selected_locations.csv"] = opt_sel.to_csv(index=False).encode("utf-8")

        if run.optimization_result.run_bundle.scenario_comparison is not None:
            opt_imp = _attach_workflow_export_meta(
                run.optimization_result.run_bundle.scenario_comparison.comparison_table_df,
                run,
                run.optimization_result.run_id,
            )
            exports["09_optimization_coverage_improvement.csv"] = opt_imp.to_csv(index=False).encode("utf-8")

    if comparison is not None:
        sc_df = _attach_workflow_export_meta(comparison.comparison_df, run, run.workflow_run_id)
        exports["10_final_scenario_comparison.csv"] = sc_df.to_csv(index=False).encode("utf-8")
    elif run.optimization_result is not None and run.optimization_result.run_bundle.scenario_comparison is not None:
        sc_df = _attach_workflow_export_meta(
            run.optimization_result.run_bundle.scenario_comparison.comparison_table_df,
            run,
            run.optimization_result.run_id,
        )
        exports["10_final_scenario_comparison.csv"] = sc_df.to_csv(index=False).encode("utf-8")

    exports["12_workflow_configuration.json"] = json.dumps(
        run.config.to_dict(), indent=2, default=str
    ).encode("utf-8")
    exports["13_workflow_manifest.json"] = json.dumps(
        build_workflow_manifest_dict(run), indent=2, default=str
    ).encode("utf-8")
    exports["14_final_analytical_report.pdf"] = build_integrated_pdf_bytes(run)
    exports["15_final_analytical_report.md"] = build_integrated_markdown_report(run).encode("utf-8")
    exports["16_final_analytical_report.html"] = build_integrated_html_report(run).encode("utf-8")

    if run.traceability_df is not None and len(run.traceability_df) > 0:
        exports["17_candidate_cell_traceability.csv"] = run.traceability_df.to_csv(index=False).encode("utf-8")

    return exports
