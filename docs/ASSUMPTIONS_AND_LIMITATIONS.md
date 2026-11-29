# Assumptions and Limitations

## Key Modelling Assumptions

1. **Synthetic Demand Proxies:** All demand indicators (`ev_demand_proxy`, `population_proxy`, `commercial_activity`, etc.) are simulated `0–100` indices derived from synthetic hotspot anchors and OSM road proximity.
2. **Weighted Composite Score:** `demand_score` is a linear weighted index (`0.40 / 0.30 / 0.20 / 0.10` by default), assuming compensability across indicators.
3. **Synthetic Charging Infrastructure:** The 12 default stations and 40 candidate sites are demonstration artifacts designed to test accessibility gap analysis and optimization workflows.
4. **Static Administrative Boundary:** The KGIS Tumakuru City Corporation boundary (`2020-07-30`) is treated as fixed unless replaced via custom boundary upload.

## What These Results Cannot Prove

- **Not an Actual EV Demand Forecast:** Generated demand scores cannot be cited as measured kWh load, registered EV counts (VAHAN), or real commuter trip volumes.
- **Not an Inventory of Operational Stations:** Synthetic charging stations do not represent real BESCOM, private CPO, or EV Yatra stations in Tumakuru.
- **Not Legally or Electrically Vetted Sites:** Candidate sites carry `land_feasibility = "UNKNOWN"` and `grid_feasibility = "UNKNOWN"` and cannot justify real-world land acquisition, civil works, or transformer capacity without field survey and utility approval.
- **No Route-Network Distance Yet:** Milestone 3 uses projected Euclidean distances (`EPSG:32643`) for road proximity and nearest-station checks; driving-route distances and coverage optimization belong to Milestones 4, 7, and 8.
