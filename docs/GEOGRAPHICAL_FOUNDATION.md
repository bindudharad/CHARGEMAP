# Geographical Foundation — Tumakuru Study Area & Grid Methodology

## 1. Selected Study-Area Scope

ChargeMap focuses on the **Tumakuru Municipal Urban Area** (Tumakuru City Corporation, Karnataka, India).

It is critical in urban EV infrastructure planning not to conflate overlapping administrative boundaries:

1. **Tumakuru City Corporation (Municipal Urban Area):** The dense urban municipal jurisdiction (`64.1212 km²` in KGIS `Town_Boundaries`, code `1810`). This is ChargeMap's primary study boundary.
2. **TUDA Local Planning Area (LPA):** A broader regional planning area managed by the Tumakuru Urban Development Authority that extends beyond municipal city limits. If imported separately in future work, it must remain a distinct reference layer and never be labelled as the municipal boundary.
3. **Tumkur Taluk & Tumakuru District:** Sub-district and district boundaries encompassing extensive rural areas outside urban EV charging planning scope.

## 2. Coordinate Reference Systems (CRS)

ChargeMap strictly separates storage/display coordinates from metric spatial calculation coordinates:

- **`EPSG:4326` (WGS84 Geographic, degrees):** Used for GeoJSON/GeoPackage storage, Folium web map rendering, and centroid reporting (`centroid_latitude`, `centroid_longitude`).
- **`EPSG:32643` (WGS 84 / UTM Zone 43N, metres):** Used for all square grid generation, polygon clipping, and area calculations (`area_sqm`, `area_sqkm`). Tumakuru lies at approximately `77.10° E`, squarely inside UTM Zone 43N (`72° E` to `78° E`).

Grid cells are **never** constructed directly in latitude/longitude degrees because degree lengths vary with latitude and produce distorted rectangles instead of equal-area metric squares.

## 3. Grid-Generation Method

Implemented in `src/geospatial/grid_generator.py`:

1. Load and validate the study-area boundary (`Polygon` or `MultiPolygon`, valid geometry, verified CRS).
2. Reproject the unified boundary polygon to `EPSG:32643` (metres).
3. Compute the projected bounding box `(minx, miny, maxx, maxy)` and snap its outer bounds to exact multiples of the chosen grid resolution (`250 m`, `500 m`, or `1000 m`) with a `1e-6 m` numerical tolerance to prevent floating-point round-trip drift.
4. Construct square grid cells (`shapely.geometry.box`) at the chosen resolution (`500 m × 500 m` by default).
5. Intersect each cell with the study-area boundary, retaining only polygonal intersections with area `>= 1.0 m²` and preserving exact clipped geometries along boundary edges.
6. Calculate projected `area_sqm` and `area_sqkm` from the clipped `EPSG:32643` geometries.
7. Compute projected centroids and transform centroids and geometries back to `EPSG:4326` for storage and web mapping.

### Verified Tumakuru City Corporation Grid Counts

| Grid Resolution | Cell Count | Total Clipped Area (`km²`) | Output Files (`EPSG:4326`) |
|---|---|---|---|
| `250 m × 250 m` | 1,142 | 64.1212 | `data/processed/grid_cells_250m.geojson`, `.gpkg` |
| `500 m × 500 m` | 315 | 64.1212 | `data/processed/grid_cells_500m.geojson`, `.gpkg` |
| `1000 m × 1000 m` | 90 | 64.1212 | `data/processed/grid_cells_1000m.geojson`, `.gpkg` |

## 4. Grid-Cell ID Convention

Every cell receives a deterministic identifier of the form:

`TMK_<resolution>_R<row_index>_C<column_index>`

Example: `TMK_500_R001_C001`

- `TMK`: Study-area prefix (`TMK` for verified Tumakuru boundary; `USR` for user-uploaded custom boundaries).
- `<resolution>`: Grid cell size in metres (`250`, `500`, or `1000`).
- `R<row_index>`: 1-based row index running North-to-South (`001` at the northernmost row).
- `C<column_index>`: 1-based column index running West-to-East (`001` at the westernmost column).

Because origin snapping depends only on the boundary extent and grid resolution, cell IDs remain stable across repeated runs.

## 5. Data Provenance & Known Limitations

- **KGIS Municipal Boundary:** Dated `2020-07-30` in KGIS metadata; municipal ward or limit expansions enacted after 2020 are not reflected unless an updated boundary file is uploaded via the UI.
- **OpenStreetMap Roads:** Crowd-sourced vector data (`ODbL 1.0`); completeness of local residential lanes and speed tags varies across Tumakuru. In Milestone 2, roads serve strictly as a visual reference layer — route distances are not calculated yet.
- **Offline Tile Resilience:** If the client browser blocks `tile.openstreetmap.org`, street basemap tiles will not render, though boundary, grid, inspector, and export controls continue operating locally.
