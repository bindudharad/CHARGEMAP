# ChargeMap — Future Work (Post-Seminar Real-World Deployment Roadmap)

## Scope Distinction
The current ChargeMap build is a **Demonstration-First** spatial decision-support platform designed for a reproducible 10-minute classroom seminar:
- **Verified Geographical Context:** Official Karnataka GIS (KGIS) Tumakuru City Corporation boundary (`TMK_CC_KGIS_1810`, `64.12 km²`), derived 500 m analytical grid (`315` cells), and cached OpenStreetMap road network.
- **Validated Synthetic Demonstration Dataset (`TMK_SYN_500M_SEED42_UNEVEN_COVERAGE`, `random_seed=42`):** `12` synthetic existing stations (`SYN_STN_001`–`SYN_STN_012`), `40` synthetic candidate locations (`SYN_CAND_001`–`SYN_CAND_040`), and `315` synthetic demand profiles.
- **Genuine Analytical Execution:** All Haversine distances, weighted demand scores, z-score feature similarities, K-Means++ clusters, baseline coverage evaluations, and SciPy HiGHS MILP (MCLP) optimizations execute live on every request with deterministic reproducibility.

Transitioning ChargeMap from a classroom demonstration to a construction-ready municipal deployment study requires the following four Future Work pillars:

---

## FW-01 · Real-World EV Fleet & Charging Session Acquisition
- **Target Agencies:** Ministry of Road Transport & Highways (VAHAN `KA-06` Tumakuru RTO) and active Charge Point Operators (CPOs).
- **Work Required:** Replace synthetic 0–100 EV demand proxies with ward-level EV registration counts (2W, 3W, 4W, e-bus), temporal kWh charging session logs, dwell-time distributions, and peak-hour queue metrics.

## FW-02 · Electrical Grid & Feeder Capacity Feasibility
- **Target Agency:** BESCOM (Tumakuru Division).
- **Work Required:** Integrate 11 kV / 33 kV feeder topology, distribution transformer (DTC) peak loading, available kVA headroom, and line-extension requirements so DC fast-charging candidates (`50–120 kW`) are filtered for electrical feasibility prior to optimization.

## FW-03 · Municipal Land Availability & Statutory Permitting
- **Target Agencies:** Tumakuru City Corporation (TCC) & Tumakuru Urban Development Authority (TUDA).
- **Work Required:** Cross-reference top-ranked candidate coordinates against cadastral parcel boundaries, public parking bay ownership, right-of-way setbacks, accessibility clearances, and municipal lease terms.

## FW-04 · Capital & Construction-Cost Validation
- **Target Disciplines:** Civil/Electrical EPC Engineering & Techno-Economic Modelling.
- **Work Required:** Incorporate site-specific CAPEX (charger hardware, transformer upgrades, civil bay works, signage), OPEX (energy tariffs, demand charges, maintenance), and expected utilization revenue into a budget-constrained multi-objective MILP formulation.
