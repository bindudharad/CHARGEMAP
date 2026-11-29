# ChargeMap Data Dictionary

## 1. `data/synthetic/ev_demand.csv` (Synthetic)

| Column | Type | Range / Values | Description |
|---|---|---|---|
| `cell_id` | string | e.g. `TMK_500_R001_C001` | Unique identifier matching `grid_cells_*.geojson` |
| `latitude` | float | WGS84 degrees | Representative interior latitude of the cell |
| `longitude` | float | WGS84 degrees | Representative interior longitude of the cell |
| `zone_type` | string | 6 zone classes | Simulated urban zone classification |
| `ev_demand_proxy` | float | `0.0 – 100.0` | Synthetic EV demand indicator |
| `population_proxy` | float | `0.0 – 100.0` | Synthetic population indicator |
| `commercial_activity` | float | `0.0 – 100.0` | Synthetic commercial activity indicator |
| `employment_activity` | float | `0.0 – 100.0` | Synthetic employment activity indicator |
| `institutional_activity` | float | `0.0 – 100.0` | Synthetic institutional activity indicator |
| `transport_activity` | float | `0.0 – 100.0` | Synthetic transport corridor activity indicator |
| `road_accessibility` | float | `0.0 – 100.0` | Road-proximity accessibility score |
| `demand_score` | float | `0.0 – 100.0` | Configurable weighted synthetic priority score |
| `demand_category` | string | `Low`, `Medium`, `High` | Threshold-based synthetic demand category |
| `data_origin` | string | `SYNTHETIC` | Explicit synthetic provenance tag |
| `scenario_id` | string | e.g. `TMK_SYN_500M_SEED42_UNEVEN_COVERAGE` | Generation scenario identifier |
| `random_seed` | int | e.g. `42` | Seed used for reproducible generation |

## 2. `data/synthetic/charging_stations.csv` & `.geojson` (Synthetic)

| Column | Type | Values | Description |
|---|---|---|---|
| `station_id` | string | `SYN_STN_001` ... | Unique synthetic station identifier |
| `station_name` | string | `SYNTHETIC Charger ...` | Descriptive synthetic label |
| `latitude` / `longitude` | float | WGS84 degrees | Point location inside study boundary |
| `charger_type` | string | `AC`, `DC` | Simulated charger technology |
| `power_kw` | float | `7.4`, `22.0`, `50.0`, `60.0`, `120.0` | Simulated rated output (kW) |
| `operator` | string | `SYNTHETIC Demo Operator ...` | Non-commercial demonstration operator label |
| `operational_status` | string | `SIMULATED_OPERATIONAL` | Simulated status |
| `associated_cell_id` | string | `TMK_...` | Containing grid cell ID |
| `record_type` | string | `SYNTHETIC_DEMO_STATION` | Explicit record classification |
| `data_origin` | string | `SYNTHETIC` | Explicit synthetic provenance tag |
| `scenario_id` | string | string | Generation scenario identifier |
| `random_seed` | int | int | Random seed used |

## 3. `data/synthetic/candidate_sites.csv` & `.geojson` (Synthetic)

| Column | Type | Values | Description |
|---|---|---|---|
| `candidate_id` | string | `SYN_CAND_001` ... | Unique synthetic candidate site ID |
| `latitude` / `longitude` | float | WGS84 degrees | Candidate point inside study boundary |
| `associated_cell_id` | string | `TMK_...` | Containing grid cell ID |
| `site_type` | string | `SYNTHETIC ...` | Zone-linked demonstration site category |
| `nearby_demand_score` | float | `0.0 – 100.0` | Associated cell's synthetic demand score |
| `nearest_station_distance` | float | `>= 0.0` (metres) | `EPSG:32643` distance to nearest synthetic station |
| `nearest_road_distance_m` | float / null | `>= 0.0` (metres) or null | `EPSG:32643` distance to nearest OSM road |
| `land_feasibility` | string | `UNKNOWN` | Unverified parcel/land suitability status |
| `grid_feasibility` | string | `UNKNOWN` | Unverified electrical feeder capacity status |
| `candidate_generation_method` | string | `OSM_ROAD_ALIGNED_SYNTHETIC` or `GRID_CELL_REPRESENTATIVE_SYNTHETIC` | Point generation method |
| `data_origin` | string | `SYNTHETIC` | Explicit synthetic provenance tag |
| `scenario_id` | string | string | Generation scenario identifier |
| `random_seed` | int | int | Random seed used |
