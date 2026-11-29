# Synthetic Data Generation Methodology

This document explains how ChargeMap generates reproducible **SYNTHETIC** datasets for the Tumakuru pilot area in Milestone 3 (`src/demand/`).

## 1. Synthetic Hotspot Anchors

To create spatially coherent urban demand patterns instead of uncorrelated random noise, `src/demand/demand_generator.py` deterministically places **5 SYNTHETIC HOTSPOT ANCHORS** inside valid grid cells of the study boundary (computed in `EPSG:32643` metres):

1. `SYN_ANCHOR_1`: Primary Synthetic Commercial & EV Hub (near study centre)
2. `SYN_ANCHOR_2`: Secondary Synthetic Growth & Transit Hub (northeast corridor — intentionally underserved under `uneven_coverage`)
3. `SYN_ANCHOR_3`: Synthetic Institutional & Campus Hub (northwest)
4. `SYN_ANCHOR_4`: Synthetic Industrial & Logistics Hub (southeast)
5. `SYN_ANCHOR_5`: Synthetic High-Density Residential Hub (southwest)

All anchors are stored in `data/synthetic/hotspot_anchors.json` with `data_origin = "SYNTHETIC_HOTSPOT_ANCHOR"`. They are simulation primitives, not claims about actual Tumakuru commercial centres.

## 2. Spatially Coherent Demand Indicators (0–100)

For every grid cell `i`, distance `d(i, j)` in metres (`EPSG:32643`) to each anchor `j` drives a Gaussian distance-decay function:

$$f(d) = \exp\left(-\left(\frac{d}{L}\right)^2\right)$$

where $L = \max(420\text{ m},\ 0.21 \times \text{study\_diagonal})$.

- **Road accessibility (`road_accessibility`)**: When cached OSM roads are available, computed from projected `EPSG:32643` distance to the nearest road geometry ($92 \exp(-d_{\text{road}} / 320) + 6$ plus seeded noise), clipped to `[0, 100]`. Otherwise falls back to spatial centrality.
- **Zone type (`zone_type`)**: Assigned coherently from dominant local anchor gradients (`Commercial`, `Transport corridor`, `Institutional`, `Industrial`, `Residential`, or `Mixed use` where top gradients overlap).
- **Seven indicators**: `ev_demand_proxy`, `population_proxy`, `commercial_activity`, `employment_activity`, `institutional_activity`, `transport_activity`, and `road_accessibility`, each bounded in `[0, 100]`.

## 3. Demand Score Calculation

Implemented in `src/demand/demand_scoring.py`:

$$\text{Demand Score}_i = w_1\,\text{EV}_i + w_2\,\text{Population}_i + w_3\,\text{Commercial}_i + w_4\,\text{Accessibility}_i$$

Default weights: `0.40` (`ev_demand_proxy`), `0.30` (`population_proxy`), `0.20` (`commercial_activity`), `0.10` (`road_accessibility`). Non-negative weights not summing to `1.0` are explicitly normalized when normalization is enabled.

Default categories:
- **Low**: `< 35`
- **Medium**: `35` to `< 65`
- **High**: `>= 65`

## 4. Synthetic Charging Stations

Implemented in `src/demand/station_generator.py` (default `12` stations):

- **`uneven_coverage` (default):** Places ~70% of synthetic stations clustered near `SYN_ANCHOR_1` and ~30% in lower-demand periphery cells while avoiding `SYN_ANCHOR_2`, simulating real-world uneven deployment.
- **`balanced_coverage`:** Uses demand-weighted farthest-first spread across the study area.
- Every station uses `data_origin = "SYNTHETIC"`, `record_type = "SYNTHETIC_DEMO_STATION"`, and `SYNTHETIC Demo Operator ...` labels.

## 5. Synthetic Candidate Locations

Implemented in `src/demand/candidate_generator.py` (default `40` sites, capped at available grid cells):

- Selects spatially diverse cells balancing demand score, distance from existing stations, and road accessibility.
- When OSM roads exist, snaps candidates to the nearest road segment inside the cell (`OSM_ROAD_ALIGNED_SYNTHETIC`); otherwise uses the cell's representative point (`GRID_CELL_REPRESENTATIVE_SYNTHETIC`).
- Computes projected `nearest_station_distance` and `nearest_road_distance_m` in `EPSG:32643`.
- Sets `land_feasibility = "UNKNOWN"` and `grid_feasibility = "UNKNOWN"`.

## 6. Reproducibility & Regeneration

All random draws use `numpy.random.default_rng(seed)` derived from a single integer `random_seed` (default `42`). Changing parameters on **EV Demand Analysis** (`03_EV_Demand_Analysis`) and clicking **Generate Synthetic Scenario** regenerates, validates, and atomically replaces all files in `data/synthetic/`.
