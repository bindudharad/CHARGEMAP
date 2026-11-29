# ChargeMap – Intelligent EV Charging Infrastructure Planning and Optimization System

> *Find the Demand. Measure the Distance. Place Chargers Smarter.*

ChargeMap is a geospatial decision-support and optimization web application built to help urban planners, researchers, and infrastructure teams analyze electric vehicle (EV) charging demand, inspect existing charging infrastructure, identify underserved areas, and recommend suitable locations for additional charging stations.

The pilot study area is **Tumakuru City Corporation, Karnataka, India** (the municipal urban extent, `64.12 km²`), not the entire Tumakuru District.

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [Project Objectives](#project-objectives)
- [Study Area and Dataset](#study-area-and-dataset)
- [How ChargeMap Works](#how-chargemap-works)
- [Application Modules](#application-modules)
- [Mathematical Methods](#mathematical-methods)
- [Example Optimization Scenario](#example-optimization-scenario)
- [Technology Stack](#technology-stack)
- [Project Architecture](#project-architecture)
- [Installation and Local Setup](#installation-and-local-setup)
- [Vercel Deployment](#vercel-deployment)
- [Data Sources and Attribution](#data-sources-and-attribution)
- [Results and Screenshots](#results-and-screenshots)
- [Limitations and Future Work](#limitations-and-future-work)
- [Testing](#testing)
- [Repository and License](#repository-and-license)

---

## Problem Statement

Planning public EV charging infrastructure in growing cities involves several practical challenges:

- **Uneven distribution of EV charging stations:** Existing stations often cluster along a few commercial corridors while outer residential and mixed-use neighbourhoods remain underserved.
- **Difficulty identifying underserved areas:** Without a uniform spatial grid, planners lack an objective way to see which zones fall outside a reasonable service radius.
- **Need to understand spatial EV charging demand:** Charging demand varies across commercial hubs, residential zones, institutional areas, and major road corridors.
- **Difficulty comparing candidate locations:** Evaluating dozens of potential sites manually makes it hard to balance demand coverage, proximity to existing stations, and site spacing.
- **Need to optimize under limited station budgets:** Municipal and utility budgets typically allow only a small number (`P`) of new stations per phase, requiring mathematically sound placement rather than guesswork.

Data-driven spatial planning gives urban planners a transparent, reproducible way to test scenarios, compare coverage trade-offs, and justify where new charging stations deliver the highest demand coverage.

---

## Project Objectives

1. **Analyze estimated EV charging demand** across a uniform spatial grid using configurable indicator weights.
2. **Visualize existing charging infrastructure** alongside municipal boundaries, road networks, and candidate sites in 2D and 3D.
3. **Analyze geographical distances and similarities** between grid cells, existing stations, and candidate locations.
4. **Identify spatial clusters** of cells that share similar geographical and demand-profile characteristics.
5. **Measure existing charging coverage** using both grid-cell counts and demand-weighted coverage metrics.
6. **Identify underserved grid cells** that lie beyond the configured straight-line service radius from existing stations.
7. **Recommend suitable candidate charging locations** from modelled road-aligned sites.
8. **Maximize demand-weighted coverage** under user-defined station budget (`P`), coverage radius (`R`), and minimum separation constraints.

---

## Study Area and Dataset

ChargeMap focuses on **Tumakuru City Corporation** in Karnataka, India.

| Item | Current Project Data |
|---|---:|
| Study area | Tumakuru City Corporation |
| Geographical area | 64.12 km² |
| Grid resolution | 500 m |
| Grid cells | 315 |
| OSM road segments | 5,417 |
| BEE-listed existing locations | 18 |
| Modelled candidate locations | 40 |

### Data Provenance Distinction

ChargeMap strictly separates verified geographical records, derived spatial layers, and synthetic/modelled demonstration data:

- **Source-listed / geographical data:**
  - Official **KGIS** municipal boundary (`Tumakuru City Corporation`, `EPSG:4326`).
  - **OpenStreetMap** road network extract (`5,417` road segments).
  - **BEE-listed** public charging station records (`18` locations inside the municipal boundary, from the **26 October 2025** Bureau of Energy Efficiency register snapshot).
- **Derived data:**
  - `500 m × 500 m` analytical grid (`315` cells clipped to the municipal boundary).
  - GIS-based road proximity attributes (`nearest_road_name`, `nearest_road_type`, `nearest_road_distance_m`).
  - Spatial coverage and Haversine distance calculations.
- **Synthetic / modelled demonstration data:**
  - EV demand indicators and weighted demand scores (`data/synthetic/ev_demand.csv`, scenario `TMK_SYN_500M_SEED42_UNEVEN_COVERAGE`, seed `42`).
  - `40` modelled candidate charging locations (`data/synthetic/candidate_sites.csv`).

> **Important Data Notices:**
> - The **18 BEE-listed locations** are drawn from the 26 October 2025 BEE register snapshot and are **not necessarily operational today**. Operational status and real-time charger availability have **not** been independently verified.
> - Demand indicators and demand scores are **synthetic demonstration data**, not actual EV charging-session logs or live grid telemetry.

---

## How ChargeMap Works

ChargeMap follows a deterministic, eight-stage analytical and optimization pipeline:

```mermaid
flowchart LR
    A[Data Preparation] --> B[Spatial Grid Generation]
    B --> C[EV Demand Scoring]
    C --> D[Distance and Similarity Analysis]
    D --> E[Spatial Clustering]
    E --> F[Charging Coverage Analysis]
    F --> G[MCLP Optimization]
    G --> H[Results Visualization]
```

1. **Data Preparation:** Loads the verified Tumakuru City Corporation boundary, cached OSM road network, the 18 BEE-listed station records, and the synthetic demand and candidate datasets.
2. **Spatial Grid Generation:** Divides the `64.12 km²` municipal area into `315` uniform `500 m` grid cells (`TMK_500_...`) so every neighbourhood can be compared consistently.
3. **EV Demand Scoring:** Computes a weighted demand score for each grid cell from four normalized demonstration indicators (EV demand proxy, population proxy, commercial activity, and road accessibility).
4. **Distance and Similarity Analysis:** Computes straight-line Haversine distances between cells, stations, and candidates, and ranks cells with similar multi-feature demand profiles using z-score standardized similarity metrics.
5. **Spatial Clustering:** Groups the `315` grid cells into coherent spatial, demand-profile, or combined zones using K-Means++, K-Medoids/PAM, or DBSCAN, scored with Silhouette, Davies–Bouldin, and Calinski–Harabasz metrics.
6. **Charging Coverage Analysis:** Evaluates which grid cells fall within the configured straight-line radius (`R`) of the 18 BEE-listed stations and measures both cell-count coverage and demand-weighted coverage.
7. **MCLP Optimization:** Solves the Maximal Covering Location Problem (MCLP) as a Mixed Integer Linear Program (MILP) using SciPy's HiGHS solver to select up to `P` candidate sites that maximize newly covered demand.
8. **Results Visualization:** Presents the baseline, analytical layers, station directory, and optimized placements across the Overview, 3D/2D Explore Map, Analyze Studio, and Optimize Studio.

---

## Application Modules

The primary Starlette web application serves four integrated pages via a unified navigation bar:

### 1. Overview (`/`)

- Project introduction and pilot study-area overview (`Tumakuru City Corporation`, `64.12 km²`).
- Dataset summary strip (`315` grid cells, `5,417` OSM road segments, `18` BEE-listed locations, `40` modelled candidates).
- End-to-end project workflow explanation.
- Live baseline vs. optimized coverage summary metrics (`84.82%` baseline to `97.26%` optimized demand-weighted coverage in the default scenario).
- Direct navigation cards to **Explore Map**, **Analyze**, **Optimize**, and **Data Integrity**.

### 2. Explore Map (`/map` and `/map3d`)

An interactive MapLibre GL JS map (with automatic Leaflet 2D fallback) supporting six visualization modes:

1. **3D Infrastructure:** Municipal boundary, OSM road network, 3D buildings, grid cells, existing BEE-listed stations, and modelled candidate sites.
2. **Station Intelligence:** Focuses on individual station attributes, connector/power metadata, and nearby demand context.
3. **Demand Heatmap:** Colors the `315` grid cells by estimated EV charging demand score.
4. **Spatial Clusters:** Displays deterministic cluster assignments across the city grid.
5. **Charging Coverage:** Highlights covered vs. underserved grid cells and service radius rings around existing stations.
6. **Optimization Results:** Highlights the MILP-selected candidate sites alongside newly covered grid cells.

Key interactive controls on Explore Map:
- **2D / 3D switching** (pitch and extrusion toggle, with Leaflet 2D fallback if WebGL is unavailable).
- **Light Map / Dark Map** basemap switcher (OpenFreeMap Positron and Dark styles).
- **Searchable `Stations (18)` directory** drawer with search by station name, locality, or operator, plus quick-jump selection.
- **Station details panel** showing coordinates, charger/connector fields, nearest road, and provenance status (`operational_status_verified: false`).
- **Layers & Legend drawer** with grouped layer toggles, opacity/conflict handling, and dynamic legend.
- **Show Station Labels** toggle and **Fit All 18 Stations** quick camera action.
- **Existing vs. proposed site distinction** using distinct custom SVG markers (green pins for BEE-listed existing locations, amber diamonds for modelled candidates, and highlighted markers for selected sites).
- **Map camera and fullscreen controls** (zoom in/out, tilt up/down, rotate left/right, reset bearing to North, reset camera, and fullscreen).

### 3. Analyze (`/analyze`)

A four-tab analytical workspace backed by live JSON APIs:

1. **EV Demand Analysis (`/api/analyze/demand`):** Interactive demand weights (`w_ev`, `w_pop`, `w_com`, `w_rd`), zone/category filters, top demand cells table, and CSV export (`chargemap_synthetic_demand_top50.csv`).
2. **Distance & Similarity (`/api/analyze/distance-similarity`):** Select any reference grid cell to inspect nearest existing stations and candidate sites (Haversine km) alongside most similar cells ranked by **Cosine Similarity**, **Pearson Correlation**, **Euclidean**, or **Manhattan** similarity.
3. **Spatial Clustering (`/api/analyze/clustering` and `/api/analyze/clustering-sweep`):** Compare **K-Means++**, **K-Medoids/PAM**, and **DBSCAN** across `combined`, `spatial`, and `demand` feature modes, inspect cluster quality metrics (Silhouette, Davies–Bouldin, Calinski–Harabasz, and `k=2..6` Elbow/Silhouette sweep), and export cluster summaries as CSV (`chargemap_cluster_summary.csv`).
4. **Data Integrity & Provenance (`/api/integrity`):** Live verification checks confirming dataset completeness, provenance separation, and documented limitations/future work.

### 4. Optimize (`/optimize`)

Interactive coverage and site-selection studio backed by `/api/optimize`:

- **Maximum Covering Location Problem (MCLP)** solved via **Mixed Integer Linear Programming (MILP)** using SciPy's HiGHS solver.
- **Configurable constraints:**
  - **Number of new stations (`P`):** `1` to `40` (default `3`).
  - **Coverage radius (`R`):** Straight-line service radius in km (default `2.0 km`, API-validated `> 0` to `10.0 km`, engine-bounded `0.5` to `6.0 km`).
  - **Minimum separation constraint (`min_sep`):** Optional minimum straight-line distance in km between any two newly selected candidate sites (`0.0` to `5.0 km`, default `0.0 km`).
- **Outputs:**
  - **Baseline vs. optimized coverage:** Side-by-side comparison of covered grid cells, uncovered cells, count-based coverage %, and demand-weighted coverage %.
  - **Selected candidate sites:** Ranked list of chosen candidate IDs (`SYN_CAND_...`), coordinates, associated cells, and newly covered demand contribution.
  - **CSV exports:** Downloadable optimization results table for reporting and further review.

---

## Mathematical Methods

### 1. Weighted Demand Score

Each grid cell $i$ receives a weighted composite demand score from four synthetic demonstration indicators:

$$D_i = 0.4\,P_{\text{ev}} + 0.3\,P_{\text{pop}} + 0.2\,P_{\text{com}} + 0.1\,P_{\text{rd}}$$

Where:
- $P_{\text{ev}}$ (`ev_demand_proxy`): Synthetic EV demand indicator for the cell.
- $P_{\text{pop}}$ (`population_proxy`): Synthetic population density indicator.
- $P_{\text{com}}$ (`commercial_activity`): Synthetic commercial activity indicator.
- $P_{\text{rd}}$ (`road_accessibility`): Synthetic road accessibility indicator.

> These inputs are **synthetic demonstration indicators** (`data/synthetic/ev_demand.csv`), not observed EV charging telemetry. Users can also adjust the four weights interactively in the Analyze module.

### 2. Haversine Great-Circle Distance

The active Starlette application measures straight-line geographical distance between coordinates $(\phi_1, \lambda_1)$ and $(\phi_2, \lambda_2)$ using the Haversine formula with mean Earth radius $R_E = 6371.0088\text{ km}$:

$$d = 2 R_E \arcsin\!\left(\sqrt{\sin^2\!\left(\frac{\phi_2 - \phi_1}{2}\right) + \cos(\phi_1)\cos(\phi_2)\sin^2\!\left(\frac{\lambda_2 - \lambda_1}{2}\right)}\right)$$

> **Scope note:** The active Starlette web application uses straight-line Haversine distance, **not** road-network travel time.

### 3. Feature Similarity Methods

Cell demand profiles are z-score standardized across seven demand features (`ev_demand_proxy`, `population_proxy`, `commercial_activity`, `employment_activity`, `institutional_activity`, `transport_activity`, `road_accessibility`):

- **Cosine Similarity:** Measures angular alignment between standardized feature vectors $\mathbf{z}_a$ and $\mathbf{z}_b$.
- **Pearson Correlation:** Measures linear correlation between centered standardized feature vectors.
- **Euclidean Similarity:** Computed from $L_2$ distance in standardized feature space as $1 / (1 + \|\mathbf{z}_a - \mathbf{z}_b\|_2)$.
- **Manhattan Similarity:** Computed from $L_1$ distance in standardized feature space as $1 / (1 + \|\mathbf{z}_a - \mathbf{z}_b\|_1)$.

### 4. Spatial Clustering Algorithms

All clustering runs deterministically in NumPy on z-score standardized features (`spatial`, `demand`, or `combined` mode):

- **K-Means++:** Deterministic initialization (`seed=42`, `n_init=10`) minimizing within-cluster inertia.
- **K-Medoids / PAM:** Partitioning Around Medoids selecting actual representative grid cells as cluster centers.
- **DBSCAN:** Density-based clustering (`min_samples=5`) that groups dense corridors and marks sparse outliers as noise (`-1`).

Cluster quality is evaluated with **Silhouette Score**, **Davies–Bouldin Index**, and **Calinski–Harabasz Index**.

### 5. Coverage Metrics

- **Count-based coverage (%):** Percentage of the `315` grid cells whose centroid lies within radius $R$ of at least one station.
- **Demand-weighted coverage (%):** Percentage of total city demand score $\sum_i D_i$ located in covered grid cells.

### 6. Maximal Covering Location Problem (MCLP)

Given the set of baseline-uncovered grid cells $U$ (each with demand weight $w_u = D_u$) and candidate sites $K$, ChargeMap solves:

$$\max \sum_{u \in U} w_u y_u$$

subject to:
- **Budget constraint:** $\sum_{k \in K} x_k \le P$ (select at most $P$ new sites).
- **Coverage linking:** $y_u - \sum_{k \in K : d_{ku} \le R} x_k \le 0$ for all $u \in U$ (a cell is newly covered only if at least one selected candidate lies within radius $R$).
- **Minimum separation (optional):** $x_j + x_k \le 1$ for all $j < k$ where $d_{jk} < d_{\min}$.
- **Binary integrality:** $x_k, y_u \in \{0, 1\}$.

Solved to global optimality using `scipy.optimize.milp` (HiGHS backend).

---

## Example Optimization Scenario

Running the default scenario (`P = 3`, `R = 2.0 km`, `min_sep = 0.0 km`) against the `18` BEE-listed existing locations and `40` modelled candidate sites produces:

| Metric | Baseline (18 BEE-Listed Sites) | Post-Optimization (+3 Candidate Sites) | Change |
|---|---:|---:|---:|
| Covered grid cells | 251 / 315 | 304 / 315 | +53 cells |
| Count-based cell coverage | 79.68% | 96.51% | +16.83 percentage points |
| Demand-weighted coverage | 84.82% | 97.26% | +12.44 percentage points |

- **Selected candidate IDs (default run):** `SYN_CAND_037`, `SYN_CAND_040`, `SYN_CAND_022`.
- **Remaining uncovered cells:** `11 / 315`.

> **Disclaimer:** These figures are **model-based demonstration results** computed from synthetic demand scores, modelled candidate coordinates, and straight-line `2.0 km` Haversine coverage. They are not guaranteed real-world operational outcomes.

---

## Technology Stack

### Primary Web Application (Starlette + Vercel Runtime)

Verified dependencies and frontend technologies powering `run_chargemap.py` and `api/index.py`:

| Layer | Technologies |
|---|---|
| Backend & API | Python `3.13`, Starlette, Uvicorn |
| Numerical & Optimization | NumPy, SciPy (`scipy.optimize.milp` with HiGHS MILP solver) |
| Frontend | HTML5, CSS3, Vanilla JavaScript |
| Mapping & GIS Rendering | MapLibre GL JS (3D/vector), Leaflet (2D fallback), GeoJSON, OpenFreeMap vector tiles |
| Data Formats | GeoJSON, CSV, JSON |
| Version Control & Hosting | Git, GitHub, Vercel (Python Serverless Functions) |

### Legacy / Local Analytical Stack (Optional)

The repository also retains an earlier multi-page **Streamlit** analytical workspace (`app.py`, `pages/`) with heavier local GIS/reporting dependencies listed in `requirements-local.txt` and `requirements-local-dev.txt` (Streamlit, Pandas, GeoPandas, Shapely, PyProj, Scikit-learn, Plotly, Folium, NetworkX, PuLP, ReportLab).

> **Important:** The Streamlit workspace is a **legacy/local implementation** and is **not** the primary Starlette application launched through `run_chargemap.py` or deployed via `api/index.py` on Vercel.

---

## Project Architecture

```text
ChargeMap/
├── run_chargemap.py            # Primary local launcher (Uvicorn + Starlette on :8500)
├── api/
│   └── index.py                # Vercel serverless ASGI entrypoint (exports `app`)
├── src/
│   ├── web/
│   │   ├── overview_app.py     # Starlette app, routes, API validation & health endpoint
│   │   ├── demo_engine.py      # Haversine, demand, similarity, clustering & HiGHS MCLP engine
│   │   ├── demo_pages.py       # Overview HTML shell & shared navigation bar
│   │   ├── inner_pages.py      # Analyze & Optimize interactive UI templates
│   │   └── ...                 # Icons, map data helpers & presentation utilities
│   └── ...                     # Legacy/offline GIS, workflow & data-quality modules
├── assets/
│   ├── map3d/                  # MapLibre GL JS controller, styles, icons & Leaflet 2D fallback
│   └── overview/               # Fonts, hero imagery, shared navbar & vendor scripts
├── data/
│   ├── processed/
│   │   ├── boundaries/         # Verified KGIS Tumakuru City Corporation boundary & metadata
│   │   ├── roads/              # Cached OpenStreetMap road network (tumakuru_roads.geojson)
│   │   ├── real_world/
│   │   │   └── charging_stations/
│   │   │       └── tumakuru_verified_stations.csv  # 18 BEE-listed municipal sites
│   │   └── grid_cells_500m.geojson                 # 315-cell 500 m analytical grid
│   └── synthetic/              # Synthetic demand (ev_demand.csv) & 40 candidate_sites.csv
├── tests/                      # Automated pytest suite
├── vercel.json                 # Vercel Python function routing & bundle includeFiles
├── .vercelignore               # Excludes heavy local/dev artifacts from Vercel bundle
└── requirements.txt            # Lightweight runtime dependencies for local & Vercel
```

Key files at a glance:
- **`run_chargemap.py`**: Checks port availability, opens the browser, and starts Uvicorn serving `overview_app` on `http://127.0.0.1:8500`.
- **`api/index.py`**: Adds the repository root to `sys.path` and exposes `src.web.overview_app.app` for Vercel's ASGI runtime.
- **`src/web/`**: Contains the Starlette application (`overview_app.py`), analytical engine (`demo_engine.py`), and HTML/JS page builders (`demo_pages.py`, `inner_pages.py`).
- **`assets/`**: Serves static CSS, JS, fonts, custom station SVG markers, MapLibre GL JS, and Leaflet 2D fallback assets.
- **`data/`**: Holds verified boundaries, cached OSM roads, the 18 BEE-listed station records, the 500 m grid, and synthetic demand/candidate CSVs.
- **`tests/`**: Contains the automated `pytest` suite covering mathematics, data integrity, API validation, and UI rendering.
- **`vercel.json` & `.vercelignore`**: Configure Vercel routing (`/(.*) -> /api/index.py`) and ensure only required runtime code, assets, and datasets are packaged.
- **`requirements.txt`**: Pins the lightweight runtime stack (`starlette`, `uvicorn`, `numpy`, `scipy`).

---

## Installation and Local Setup

Verified on **Windows PowerShell** with **Python 3.13** (`Python 3.13.17`).

```powershell
git clone https://github.com/bindudharad/CHARGEMAP.git
cd CHARGEMAP

py -3.13 -m venv .venv

.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip

pip install -r requirements.txt

python run_chargemap.py
```

Alternative launcher (runs directly with the virtual environment Python without activating):

```powershell
.\.venv\Scripts\python.exe run_chargemap.py
```

Once started, open:

- **Local URL:** `http://127.0.0.1:8500`
  - Overview: `http://127.0.0.1:8500/`
  - Explore Map: `http://127.0.0.1:8500/map`
  - Analyze: `http://127.0.0.1:8500/analyze`
  - Optimize: `http://127.0.0.1:8500/optimize`
  - Health Check: `http://127.0.0.1:8500/health`

> Keep the PowerShell terminal window open while using the local server; closing it stops Uvicorn. Use `--port <port>` or `--no-browser` if needed.

### Troubleshooting

- **Port `8500` already in use:** `run_chargemap.py` exits with a clear message if port `8500` is occupied. Stop the existing server process or launch on another port:
  ```powershell
  .\.venv\Scripts\python.exe run_chargemap.py --port 8505
  ```
- **Missing Python dependencies:** Ensure the `.venv` is activated (or use `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`) so packages install into the project environment rather than global Python.
- **Virtual environment activation blocked in PowerShell:** If `Activate.ps1` is blocked by execution policy, either run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` or bypass activation by calling `.\.venv\Scripts\python.exe run_chargemap.py` directly.
- **Missing dataset files:** `demo_engine.py` enforces strict dataset loading with no silent fallback. Verify that `data/synthetic/ev_demand.csv`, `data/synthetic/candidate_sites.csv`, `data/processed/grid_cells_500m.geojson`, `data/processed/boundaries/study_area.geojson`, and `data/processed/real_world/charging_stations/tumakuru_verified_stations.csv` are present.

---

## Vercel Deployment

ChargeMap is structured for GitHub-to-Vercel deployment using `api/index.py` and `vercel.json`:

1. **Push the project to GitHub** (`main` branch).
2. **Import the repository into Vercel** from your Vercel dashboard.
3. **Select the repository root** (`.`) as the **Root Directory**.
4. **Preserve the existing `vercel.json` configuration**, which routes all requests to `api/index.py` and explicitly bundles required runtime files via `includeFiles`:
   - `assets/**`
   - `data/synthetic/**`
   - `data/processed/boundaries/**`
   - `data/processed/grid_cells_500m.geojson`
   - `data/processed/roads/tumakuru_roads.geojson`
   - `data/processed/real_world/charging_stations/tumakuru_verified_stations.csv` *(required verified station dataset)*
   - `src/web/**`
5. **Deploy** the project in Vercel.
6. **Test all main application routes** once deployment reaches Ready: `/`, `/map`, `/analyze`, `/optimize`, `/health`, `/api/map3d-data`, and `/api/optimize`.

Future pushes to the connected production branch (`main`) will automatically trigger new Vercel deployments.

> **Deployment Status Note:** This repository contains the Vercel configuration (`vercel.json`, `.vercelignore`, `api/index.py`), while live deployment status depends on your connected Vercel project and should be verified directly on Vercel after importing.

---

## Data Sources and Attribution

| Dataset | Source | Link | Provenance & Licensing |
|---|---|---|---|
| Municipal Boundary | Karnataka Geographic Information System (KGIS / KSRSAC) | https://kgis.ksrsac.in/kgis/downloads.aspx | **Source-listed** official GIS boundary (`Tumakuru City Corporation`, `64.12 km²`); KGIS attribution required. |
| Road Network | OpenStreetMap Contributors (via Overpass) | https://www.openstreetmap.org/ | **Source-listed** geometry (`5,417` road segments); © OpenStreetMap contributors, **ODbL 1.0** (attribution & share-alike required). |
| Public Charging Stations | Bureau of Energy Efficiency (BEE) / E-Vehicle Yatra | https://evyatra.beeindia.gov.in/ · [EV_PCS_Data_29277.pdf](https://beeindia.gov.in/sites/default/files/EV_PCS_Data_29277.pdf) | **Source-listed** register snapshot (`26 October 2025`, `18` locations inside municipal boundary); attribution required, operational status unverified. |
| 500 m Grid & Spatial Attributes | Derived in ChargeMap | — | **Derived** (`315` grid cells, road proximity, Haversine distances, coverage masks). |
| EV Demand & Candidate Sites | Synthetic / Modelled in ChargeMap | — | **Modelled / Synthetic** (`TMK_SYN_500M_SEED42_UNEVEN_COVERAGE`, seed `42`, `40` candidate sites). |
| Live Telemetry, Sessions & VAHAN KA-06 | BESCOM / CPOs / VAHAN | — | **Unavailable** in the active web application. |

---

## Results and Screenshots

> **Note:** Rendered UI screenshots are not currently tracked in the Git repository (to avoid broken image links, no unversioned paths are embedded below). Screenshots can be captured from the running app and added later (for example, under `docs/screenshots/`).

The active application provides the following visual views:

- **Overview (`/`):** Hero section, study-area metrics (`64.12 km²`, `315` cells, `18` BEE-listed sites, `40` candidates), workflow summary, and baseline vs. optimized coverage comparison.
- **Explore Map – Light Map (`/map`):** OpenFreeMap Positron light basemap with 3D buildings, municipal boundary, OSM roads, green existing station pins, amber candidate diamonds, and layer legend drawer.
- **Explore Map – Dark Map (`/map`):** OpenFreeMap Dark basemap toggle for high-contrast viewing of demand heatmaps, spatial clusters, coverage rings, and optimization results.
- **Station Directory (`/map` → `Stations (18)`):** Searchable side drawer listing all `18` BEE-listed locations with operator/locality search, quick-jump selector, and station detail cards.
- **Analyze (`/analyze`):** Four-tab studio displaying weighted EV demand tables, Haversine distance & feature similarity rankings, K-Means++/K-Medoids/DBSCAN cluster summaries, and data integrity checks.
- **Optimize (`/optimize`):** Interactive MCLP optimization controls (`P`, `R`, `min_sep`), baseline vs. optimized KPI cards, selected candidate site table, and CSV export.

---

## Limitations and Future Work

### Current Limitations

- **Demand data is synthetic:** Grid-cell demand indicators and scores are synthetic demonstration values, not observed EV charging-session logs.
- **Candidate locations are modelled:** The `40` candidate sites are road-aligned synthetic locations and have not been validated for land ownership or electrical feeder capacity.
- **BEE-listed station operational status is unverified:** The `18` BEE-listed locations come from the 26 October 2025 register snapshot; physical existence and current operating state are unconfirmed.
- **No live charger availability:** Real-time connector status, occupancy, and kWh utilization are not available.
- **Real EV session logs and VAHAN KA-06 data are not active:** VAHAN KA-06 registration counts and BESCOM/CPO session logs are not used by the active Starlette web application.
- **Straight-line Haversine distance:** Active web coverage and optimization calculations use straight-line Haversine distance (`2.0 km` default) rather than road-network travel time or driving distance.
- **Field validation required:** Optimization recommendations are decision-support estimates and require field surveys, BESCOM grid feasibility checks, and real demand data before deployment.

### Planned Future Work

- Integrate official VAHAN KA-06 Tumakuru RTO EV registration statistics once exported.
- Incorporate verified BESCOM distribution transformer / 11 kV–33 kV feeder capacity and land-parcel feasibility data.
- Conduct field verification of the 18 BEE-listed stations and live OCPP/CPO telemetry integration where available.
- Support road-network travel-time and turn-by-turn routing in the primary web runtime.

---

## Testing

Run the automated test suite from the repository root using the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -v --tb=short
```

Latest verified test run: **`183 passed, 1 warning`** in `183.90s` (Python `3.13.17`, `pytest 9.2.0`).

---

## Repository and License

- **Project Name:** ChargeMap – Intelligent EV Charging Infrastructure Planning and Optimization System
- **GitHub Repository:** https://github.com/bindudharad/CHARGEMAP.git
- **License:** Licensing has not yet been specified (no `LICENSE` file is currently present in the repository).
