# ChargeMap Data Sources & Provenance Register

This register documents every geographical dataset acquired or generated during **Milestone 2 (Tumakuru Interactive Map & GIS Foundation)**.

| Dataset Name | Source | Source URL | Download Date | License | Geographic Coverage | Verification Status | Real vs. Provisional |
|---|---|---|---|---|---|---|---|
| **Tumakuru City Corporation Boundary (`Tumkur CC`)** | Karnataka Geographic Information System (KGIS / KSRSAC), extracted from `Town_Boundaries` (`Administ_2='Tumkur'`, `Administ_3='CC'`, Code `1810`) via `samashti/KGIS` mirror | Official portal: https://kgis.ksrsac.in/kgis/downloads.aspx ; Mirror: https://github.com/samashti/KGIS | 2026-11-28 (KGIS attribute date `2020-07-30`) | CC0 1.0 Universal (mirror of public KGIS spatial layer) | Tumakuru Municipal Urban Area (City Corporation), `64.1212 km²` | `VERIFIED_OFFICIAL_GIS` | Real official Karnataka GIS boundary |
| **Tumakuru City Reference Geocode (`Node 571400151`)** | OpenStreetMap Nominatim Lookup API | https://nominatim.openstreetmap.org/ | 2026-11-28 | Data © OpenStreetMap contributors, ODbL 1.0 | Point centroid for Tumakuru City (`13.3400771° N, 77.1006208° E`) | Verified OSM geocoding node | Real geographical reference |
| **Tumakuru OpenStreetMap Road Network** | OpenStreetMap Overpass API (`highway` ways clipped to Tumakuru City Corporation polygon) | https://overpass-api.de/api/interpreter | 2026-11-28 | Data © OpenStreetMap contributors, ODbL 1.0 | 5,417 road segments within Tumakuru City Corporation | Verified OSM reference layer | Real geographical reference |
| **OpenStreetMap Street Basemap Tiles** | OpenStreetMap Standard Tile Server | https://tile.openstreetmap.org/ | Live browser render | © OpenStreetMap contributors (ODbL 1.0) | Global web map centred on Tumakuru | Verified OSM basemap | Real geographical basemap |
| **Analytical Grid Cells (`250 m`, `500 m`, `1000 m`)** | Generated locally in ChargeMap (`EPSG:32643` clipped to KGIS Tumkur CC, exported in `EPSG:4326`) | Local computation (`src/geospatial/grid_generator.py`) | 2026-11-28 | Derived from KGIS Tumkur CC boundary | Tumakuru City Corporation (`1,142` / `315` / `90` cells) | Derived analytical geometry | Derived from verified boundary |

## Notes on Administrative Boundary Scope

- **Tumakuru City Corporation (`Tumkur CC`):** `64.1212 km²` municipal urban boundary used as ChargeMap's primary study area.
- **Tumkur Taluk (`OSM Relation 4451603`):** Subdistrict boundary covering rural and urban areas; **not** used as the city municipal boundary.
- **Tumakuru District (`OSM Relation 2020624`):** Entire district (`10,597+ km²`); **not** used as the city municipal boundary.
- **TUDA Local Planning Area (LPA):** Wider peri-urban planning jurisdiction; **never** labelled or substituted as the municipal boundary.
