"""Concise downloadable optimization reports (Markdown & ReportLab PDF)."""

from __future__ import annotations

import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.optimization.solution_validator import OptimizationRunBundle


def build_optimization_markdown_report(bundle: OptimizationRunBundle) -> str:
    """Generate a concise, factual Markdown report for a completed optimization run."""
    m = bundle.metadata
    res = bundle.model_result
    comp = bundle.scenario_comparison
    val = bundle.validation_report

    lines = [
        "# ChargeMap — Optimal Charging Location Optimization Report",
        "",
        f"- **Run ID:** `{bundle.run_id}`",
        f"- **Timestamp (UTC):** `{bundle.timestamp_utc}`",
        f"- **Provenance:** `{m['data_provenance']}`",
        "",
        "## 1. Problem Definition & Configuration",
        f"- **Model:** Maximum Coverage Location Problem (MCLP)",
        f"- **Demand Weight Field:** `{m['weight_field']}`",
        f"- **Distance Method:** `{m['distance_method_label']}` (`{m['distance_method']}`)",
        f"- **Service-Distance Threshold (R):** `{m['threshold_km']} km`",
        f"- **Station Budget (P):** `{m['station_budget_p']}` ({'Exact' if m['exact_station_count'] else 'At-most'})",
        f"- **Solver Backend:** `{res.solver_name}` ({res.solver_version})",
        f"- **Solver Status:** `{res.solver_status}` (`is_optimal={res.is_optimal}`)",
        f"- **Objective Value (Z):** `{res.objective_value}` (Best Bound: `{res.best_bound}`, Runtime: `{res.runtime_sec} s`)",
        f"- **Independent Solution Verification:** `{'PASSED' if val.passed else 'FAILED'}` (diff = `{val.objective_diff}`)",
        "",
        "## 2. Active Constraints",
    ]
    for c in res.active_constraints:
        lines.append(f"- {c}")

    lines.extend(["", "## 3. Selected Candidate Sites (SYNTHETIC)"])
    if len(bundle.selected_candidates_df) > 0:
        for _, row in bundle.selected_candidates_df.iterrows():
            lines.append(
                f"- **{row['candidate_id']}** ({row['site_type']}, zone `{row['conceptual_zone']}`): "
                f"standalone new weight `{row['standalone_newly_coverable_weight']}`, "
                f"marginal removal loss `{row['marginal_removal_loss_weight']}` "
                f"({row['marginal_removal_loss_cells']} cells); "
                f"feasibility `land={row['land_feasibility']}, grid={row['grid_feasibility']}`"
            )
    else:
        lines.append("- None selected.")

    if comp is not None:
        em = comp.existing_metrics
        pm = comp.proposed_metrics
        lines.extend(
            [
                "",
                "## 4. Baseline vs. Optimized Coverage",
                "| Metric | Baseline (Existing) | Optimized (Existing + Selected) | Improvement |",
                "|---|---:|---:|---:|",
                f"| Station Count | {comp.existing_eval.station_count} | {comp.proposed_station_count} | +{len(res.selected_candidate_ids)} |",
                f"| Covered Cells | {em.covered_cells} / {em.total_cells} | {pm.covered_cells} / {pm.total_cells} | +{len(comp.newly_covered_cell_ids)} |",
                f"| Count Coverage (%) | {em.count_coverage_pct}% | {pm.count_coverage_pct}% | +{comp.count_coverage_gain_pp} pp |",
                f"| Demand-Weighted Coverage (%) | {em.demand_weighted_coverage_pct}% | {pm.demand_weighted_coverage_pct}% | +{comp.weighted_coverage_gain_pp} pp |",
                f"| Uncovered Demand Weight | {em.uncovered_demand_weight} | {pm.uncovered_demand_weight} | -{comp.uncovered_weight_reduction} |",
            ]
        )

    lines.extend(
        [
            "",
            "## 5. Assumptions, Limitations & Synthetic Data Disclaimer",
            "- Optimization recommendations are based on current ChargeMap datasets and configured assumptions.",
            "- EV demand, existing charging stations, and candidate locations are **SYNTHETIC prototype data**; Tumakuru City Corporation boundary and OSM roads provide real GIS geography.",
            "- Candidate land ownership, municipal approval, and electrical grid connection feasibility remain **UNKNOWN**.",
            "- Internal solver optimality proves mathematical optimality relative to the configured model & weights — not real-world deployment readiness.",
        ]
    )
    return "\n".join(lines)


def build_optimization_pdf_bytes(bundle: OptimizationRunBundle) -> bytes:
    """Render a concise printable PDF optimization summary using installed ReportLab."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("CMTitle", parent=styles["Title"], fontSize=16, textColor=colors.HexColor("#0e7490"))
    h2_style = ParagraphStyle("CMH2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#155e75"))
    body_style = styles["BodyText"]

    m = bundle.metadata
    res = bundle.model_result
    comp = bundle.scenario_comparison

    story: list[Any] = [
        Paragraph("ChargeMap — Optimal Charging Location Optimization Report", title_style),
        Paragraph(
            f"Run ID: {bundle.run_id} | UTC: {bundle.timestamp_utc}<br/>"
            f"<b>PROTOTYPE DISCLAIMER:</b> Tumakuru boundary & OSM roads are real GIS data; "
            f"EV demand, stations, and candidates are SYNTHETIC prototype records (feasibility UNKNOWN).",
            body_style,
        ),
        Spacer(1, 10),
        Paragraph("1. Optimization Configuration & Solver Output", h2_style),
    ]

    cfg_rows = [
        ["Parameter", "Value"],
        ["Distance Method & Threshold", f"{m['distance_method']} @ {m['threshold_km']} km"],
        ["Demand Weight Field", str(m["weight_field"])],
        ["Station Budget (P)", f"{m['station_budget_p']} ({'Exact' if m['exact_station_count'] else 'At-most'})"],
        ["Solver", f"{res.solver_name} ({res.solver_version})"],
        ["Solver Status & Verification", f"{res.solver_status} | Verification {'PASSED' if bundle.validation_report.passed else 'FAILED'}"],
        ["Objective Newly Covered Weight", f"{res.objective_value}"],
        ["Selected Candidate IDs", ", ".join(res.selected_candidate_ids) or "None"],
    ]
    tbl = Table(cfg_rows, colWidths=[175, 340])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#083344")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.extend([tbl, Spacer(1, 10)])

    if comp is not None:
        story.append(Paragraph("2. Baseline vs. Optimized Comparison", h2_style))
        comp_df = comp.comparison_table_df
        comp_rows = [list(comp_df.columns)] + comp_df.astype(str).values.tolist()
        c_tbl = Table(comp_rows, colWidths=[170, 115, 115, 115])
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
        story.extend([c_tbl, Spacer(1, 10)])

    doc.build(story)
    return buf.getvalue()
