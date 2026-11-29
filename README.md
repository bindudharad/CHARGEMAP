# ChargeMap

**Intelligent EV Charging Infrastructure Planning & Optimization System**

> *Find the Demand. Measure the Distance. Place Chargers Smarter.*

## Overview

ChargeMap is a modular geospatial decision-support platform designed to analyze EV charging demand, measure straight-line and network accessibility, compare zone demand profiles, detect spatial hotspots, evaluate coverage gaps, and recommend optimal new charging station locations.

**Pilot Study Area:** Tumakuru City Corporation (Municipal Urban Area), Karnataka, India (`64.1212 km²`).

> **Prototype Data Notice:** Version 1 combines real geographical reference data (KGIS Tumakuru City Corporation boundary and OpenStreetMap street/road layers) with explicitly labelled **SYNTHETIC** EV demand, existing charging station, and candidate location datasets (added in subsequent milestones).

## Project Structure

```text
ChargeMap/
├── app.py                              # Streamlit application entry point
├── requirements.txt                    # Pinned Python dependencies
├── .streamlit/config.toml                # Unified Obsidian-Cyan dark theme & server configuration
├── assets/                             # Static styling, 3D map, and cinematic Overview assets
├── pages/
│   ├── 01_Overview.py                       # Overview gateway page
│   ├── 02_Infrastructure_Map.py             # Milestone 2 interactive Tumakuru GIS page
│   ├── 03_EV_Demand_Analysis.py             # Milestone 3 synthetic & real-proxy EV demand page
│   ├── 04_Distance_Similarity_Analysis.py   # Milestone 4–5 Distance & Similarity Studio
│   ├── 05_Spatial_Clustering.py             # Milestone 6 Spatial Clustering Studio
│   ├── 06_Charging_Coverage_Analysis.py     # Milestone 7 Charging Coverage Analysis Studio
│   ├── 07_Optimal_Charging_Location.py      # Milestone 8 Optimal Charging Location Studio (MCLP)
│   ├── 08_Integrated_Analysis.py            # Milestone 9 End-to-End Integrated Analysis Studio
│   ├── 09_3D_Intelligence_Map.py            # MapLibre GL 3D EV Infrastructure Intelligence Map
│   └── 09_Data_Quality_And_Sources.py       # Real-World Data Quality, BEE/WorldPop/VAHAN & Sources Studio
├── src/
│   ├── analysis/                            # Distance, similarity, clustering & coverage engines (M4–M7)
│   ├── data_acquisition/                    # Real-world connectors (BEE, MHI, WorldPop, VAHAN, OSM, Mode Adapter)
│   ├── data_quality/                        # Schema, temporal, duplicate, geospatial & provenance validators
│   ├── ingestion/                           # Boundary & road loaders, validators
│   ├── geospatial/                     # Metric grid generator & spatial helpers
│   ├── demand/                         # Synthetic demand generation & scoring (Milestone 3)
│   ├── similarity/                     # Cosine similarity & matrix analysis (Milestone 5)
│   ├── clustering/                     # K-Means, DBSCAN, K-Medoids (Milestone 6)
│   ├── coverage/                       # Coverage gap & underserved areas (Milestone 7)
│   ├── optimization/                   # PuLP MILP MCLP optimizer, sensitivity & exports (Milestone 8)
│   ├── workflow/                       # End-to-end integrated pipeline, contracts & reports (Milestone 9)
│   ├── visualization/                  # Folium maps, heatmaps & charts
│   ├── reporting/                      # Markdown & ReportLab PDF export (Milestone 8)
│   └── utils/                          # Config, constants & shared helpers
├── data/
│   ├── raw/                            # Raw KGIS boundary & Overpass road cache
│   ├── processed/                      # Clipped grids (250m/500m/1000m), roads, boundary
│   ├── synthetic/
│   ├── boundaries/
│   └── sample/
├── tests/                              # Offline automated pytest suite
└── docs/
    ├── DATA_SOURCES.md                 # Data provenance, licenses & verification status
    └── GEOGRAPHICAL_FOUNDATION.md      # CRS, grid methodology & scope documentation
```

## Local Setup (Windows PowerShell)

1. Activate the project virtual environment (Python 3.13.17):

```powershell
.\.venv\Scripts\Activate.ps1
```

2. (If setting up from scratch) create the virtual environment and install dependencies:

```powershell
uv venv .venv --python 3.13
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
```

3. Run the complete ChargeMap experience (Full-Viewport Cinematic Overview on `:8500` + Streamlit Analytics on `:8501`):

```powershell
.\.venv\Scripts\python.exe run_chargemap.py
```

Or run the Streamlit GIS & Demand workspace directly:

```powershell
.\.venv\Scripts\streamlit.exe run app.py
```

Or run only the standalone Overview web server:

```powershell
.\.venv\Scripts\python.exe -m src.web.overview_app
```

4. Run the offline automated test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Using the Tumakuru Infrastructure Map (Milestone 2)

1. Launch the app (`.\.venv\Scripts\streamlit.exe run app.py`) and select **Infrastructure Map** (`02_Infrastructure_Map`) in the left sidebar.
2. **Study-Area Boundary:** By default, ChargeMap loads the verified **KGIS Tumakuru City Corporation** boundary (`EPSG:4326` storage, `EPSG:32643` metric calculations). Alternatively, switch to **Upload Custom Boundary** in the sidebar to upload a `.geojson`, `.gpkg`, or zipped `.shp` file (and specify its CRS if missing).
3. **Select Grid Resolution:** Choose **250 m × 250 m** (`1,142` cells), **500 m × 500 m** (`315` cells, default), or **1000 m × 1000 m** (`90` cells), then click **Generate Grid**.
4. **Inspect Grid Cells:** Toggle **Show Boundary**, **Show Grid**, and **Show Road Network** (`5,417` cached OSM road segments), and click any cell on the map (or select its `cell_id`) to view exact area and centroid coordinates.
5. **Download GIS Outputs:** Use the **Download GIS Data** buttons in the right panel to export the generated grid as **GeoJSON** (`EPSG:4326`), **CSV** attribute table, or the study-area boundary **GeoJSON**.

## Using EV Demand & Synthetic Data Analysis (Milestone 3)

1. Open **EV Demand Analysis** (`03_EV_Demand_Analysis`) in the Streamlit sidebar.
2. Configure the **Random Seed** (default `42`), **Grid Resolution** (`500 m`), **Synthetic Charging Stations** (`12`, `uneven_coverage` or `balanced_coverage`), **Candidate Locations** (`40`), and **Demand Score Weights** (`0.40 / 0.30 / 0.20 / 0.10`).
3. Click **Generate Synthetic Scenario** to generate, validate, and atomically save `ev_demand.csv`, `charging_stations.{csv,geojson}`, `candidate_sites.{csv,geojson}`, `hotspot_anchors.json`, and `scenario_metadata.json` under `data/synthetic/`.
4. Explore the Plotly demand charts, interactive Folium heatmap/station/candidate layers, filterable cell table, and CSV/GeoJSON downloads. All synthetic datasets are visibly labelled **SYNTHETIC**.

## Using the Distance & Similarity Analysis Studio (Milestones 4–5)

1. Open **Distance & Similarity Studio** (`04_Distance_Similarity_Analysis`) from the Streamlit sidebar or the Cinematic Overview.
2. **Distance Explorer (Tab 1):** Compare Haversine (`EPSG:4326`), Euclidean (`EPSG:32643`), Manhattan L1 (`EPSG:32643`), and optional OSRM road-network distances (plus Road Detour Ratio when available) across demand cells, synthetic stations, candidate locations, or manual coordinates, synchronized on the Tumakuru GIS map.
3. **Distance Matrix (Tab 2):** Compute Mode A (Demand Cells vs Existing Stations) or Mode B (Demand Cells vs Candidate Sites) matrices, inspect the Plotly heatmap, identify nearest and second-nearest stations per method, and export CSVs.
4. **Similarity Explorer & Matrix (Tabs 3–4):** Compare numerical demand-profile indicators from `ev_demand.csv` using Cosine Similarity and Pearson Correlation with Raw, Min-Max, or Z-Score preprocessing, inspect feature-pair scatter plots and ranked comparable zones (separately from geographical separation), and export CSVs.
5. **Method Lab (Tab 5):** Inspect LaTeX mathematical formulas, live worked calculation steps from selected project records, and method limitations.

## Milestone Progress

- [x] **Milestone 1 — Project Foundation**: Environment setup, directory architecture, `requirements.txt`, theme configuration, `app.py`, and initial `README.md`.
- [x] **Milestone 2 — Tumakuru Interactive Map & GIS Foundation**: Verified KGIS Tumakuru City Corporation boundary, cached OSM road reference layer, metric `EPSG:32643` grid generator (`250 m` / `500 m` / `1000 m`), interactive Folium map page, downloadable GeoJSON/CSV exports, GIS documentation, and offline tests.
- [x] **Milestone 3 — Synthetic Data Generation & Geospatial Data Foundation**: Reproducible synthetic EV demand, weighted scoring, synthetic stations (`uneven_coverage` / `balanced_coverage`), road-aligned candidate sites, spatial/schema validator, atomic scenario export, `03_EV_Demand_Analysis.py`, dashboard integration, and methodology/dictionary docs.
- [x] **Milestones 4 & 5 — Distance & Similarity Analysis Studio**: Geodesic Haversine, `EPSG:32643` Euclidean & Manhattan, optional OSRM road routing & detour ratio, feature discovery/preprocessing, Cosine Similarity & Pearson Correlation, pairwise matrices, interactive Plotly charts & Folium maps, `04_Distance_Similarity_Analysis.py`, worked calculation Method Lab, and CSV exports.
- [x] **Milestone 6 — Spatial Clustering Studio**: Genuine K-Means, DBSCAN (with UTM & Haversine radians), and PAM K-Medoids across geographical, demand-profile, and combined modes; Silhouette / Davies–Bouldin / Calinski–Harabasz validation, rule-based cluster interpretation, side-by-side comparison + ARI, interactive maps/charts, `05_Spatial_Clustering.py`, and CSV / `EPSG:4326` GeoJSON exports.
- [x] **Milestone 7 — Charging Coverage Analysis Studio**: Count & demand-weighted accessibility, `EPSG:32643` area union, distance bands, sensitivity curves, scenario comparison, and `06_Charging_Coverage_Analysis.py`.
- [x] **Milestone 8 — Optimal Charging Location Studio (MCLP)**: Genuine PuLP + HiGHS MILP solver (`scipy.optimize.milp`), independent objective verification, greedy vs exact comparison, step-by-step selection reveal, budget/threshold sensitivity, and `07_Optimal_Charging_Location.py`.
- [x] **Milestone 9 — Integrated Analysis Workspace & Real-World Data Integration**: End-to-end validated pipeline (`08_Integrated_Analysis.py`), verified BEE Oct 2025 sites (`18` municipal / `66` district), WorldPop 2020 `EPSG:32643` zonal population (`163,925`), MHI/BESCOM benchmarks, strict 4-mode provenance isolation, `09_Data_Quality_And_Sources.py`, unified Obsidian-Cyan design system, and 8-scene Guided Judge Demo (`159` passing tests).
- [x] **Milestone 7 — Charging Coverage Analysis Studio**: Binary & nearest-station accessibility, demand-weighted coverage, projected union area coverage, single-candidate marginal impacts, underserved gap diagnostics, and `06_Charging_Coverage_Analysis.py`.
- [x] **Milestone 8 — Optimal Charging Location Optimization Studio (MCLP)**: Genuine PuLP mixed-integer linear programming formulation (`src/optimization/`) with embedded HiGHS MILP backend (`scipy.optimize.milp` + CBC/solver detection), independent solution verification, candidate marginal removal impact, baseline-vs-optimized comparison, budget/threshold sensitivity, greedy heuristic baseline, ReportLab PDF / Markdown / 10 exports, and `07_Optimal_Charging_Location.py`.
- [x] **Milestone 9 — Complete Integrated Analytical Workflow**: Canonical `MasterAnalysisDataset` (`src/workflow/master_data.py`), typed inter-stage data contracts (`workflow_models.py`), deterministic workflow orchestration with stale-stage & failure/blocked propagation (`workflow_orchestrator.py`), 9 cross-stage consistency checks (`workflow_validation.py`), scenario comparison (`workflow_comparison.py`), persistent run artifacts (`data/analysis_runs/`), 17 unified exports including PDF/HTML/Markdown/`EPSG:4326` GeoJSON (`workflow_report.py`), integrated map & Plotly charts, and `08_Integrated_Analysis.py`.
