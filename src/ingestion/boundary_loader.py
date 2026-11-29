"""Study-area boundary ingestion, validation, CRS handling, and metadata management."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import io
import json
from pathlib import Path
import tempfile
from typing import BinaryIO
import zipfile

import geopandas as gpd
from pyproj import CRS
from pyproj.exceptions import CRSError
from shapely.validation import explain_validity

from src.utils.config import PROCESSED_BOUNDARIES_DIR, RAW_BOUNDARIES_DIR
from src.utils.constants import CRS_GEOGRAPHIC, CRS_PROJECTED


class BoundaryValidationError(ValueError):
    """Raised when a study-area boundary fails geometry, schema, or bounds validation."""


class MissingCRSError(BoundaryValidationError):
    """Raised when a boundary dataset has no CRS and no explicit CRS was supplied."""


@dataclass
class BoundaryMetadata:
    """Structured provenance and verification metadata for a study-area boundary."""

    boundary_id: str
    boundary_name: str
    source_organization: str
    source_url: str
    collection_date: str
    crs: str
    geographical_type: str
    boundary_classification: str
    verification_status: str
    license: str
    notes: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, str]) -> "BoundaryMetadata":
        return cls(**payload)


@dataclass
class LoadedBoundary:
    """Validated study-area boundary in both geographic and projected CRSs."""

    gdf_wgs84: gpd.GeoDataFrame
    gdf_projected: gpd.GeoDataFrame
    metadata: BoundaryMetadata
    area_sqkm: float
    centroid_lat: float
    centroid_lon: float
    warnings: list[str] = field(default_factory=list)


def default_kgis_metadata() -> BoundaryMetadata:
    """Return metadata for the KGIS Tumakuru City Corporation boundary."""
    meta_path = RAW_BOUNDARIES_DIR / "tumakuru_cc_kgis_metadata.json"
    if meta_path.exists():
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return BoundaryMetadata.from_dict(data)
    return BoundaryMetadata(
        boundary_id="TMK_CC_KGIS_1810",
        boundary_name="Tumakuru City Corporation (Tumkur CC)",
        source_organization="Karnataka Geographic Information System (KGIS) / KSRSAC",
        source_url="https://kgis.ksrsac.in/kgis/downloads.aspx",
        collection_date="2020-07-30",
        crs=CRS_GEOGRAPHIC,
        geographical_type="Polygon",
        boundary_classification="Municipal Urban Area (City Corporation)",
        verification_status="VERIFIED_OFFICIAL_GIS",
        license="Public KGIS spatial data (CC0 mirror)",
        notes="Municipal City Corporation boundary, distinct from District and TUDA LPA.",
    )


def build_uploaded_metadata(filename: str, crs_str: str) -> BoundaryMetadata:
    """Create explicit unverified metadata for a user-uploaded boundary file."""
    return BoundaryMetadata(
        boundary_id=f"UPLOAD_{Path(filename).stem[:24].upper()}",
        boundary_name=Path(filename).stem,
        source_organization="User Upload",
        source_url="Local user file",
        collection_date="User session upload",
        crs=crs_str,
        geographical_type="Polygon / MultiPolygon",
        boundary_classification="User-Uploaded Study Area (Unverified Municipal Status)",
        verification_status="UNVERIFIED_USER_UPLOAD",
        license="User-supplied",
        notes=(
            "Uploaded by user. Verify externally that this polygon represents the "
            "intended municipal urban boundary rather than a district or planning area."
        ),
    )


def _validate_crs_string(crs_input: str) -> CRS:
    try:
        return CRS.from_user_input(crs_input)
    except CRSError as exc:
        raise BoundaryValidationError(f"Invalid CRS specification '{crs_input}': {exc}") from exc


def validate_boundary_gdf(
    gdf: gpd.GeoDataFrame,
    explicit_crs: str | None = None,
    metadata: BoundaryMetadata | None = None,
) -> LoadedBoundary:
    """Validate a GeoDataFrame boundary, reproject to EPSG:4326 & EPSG:32643, and compute stats."""
    if gdf is None or len(gdf) == 0:
        raise BoundaryValidationError("Boundary dataset contains zero features.")

    working = gdf.copy()

    if working.crs is None:
        if not explicit_crs:
            raise MissingCRSError(
                "Boundary file has no Coordinate Reference System (CRS). "
                "Please select or supply the explicit source CRS (e.g., EPSG:4326 or EPSG:32643)."
            )
        parsed_crs = _validate_crs_string(explicit_crs)
        working = working.set_crs(parsed_crs)
    elif explicit_crs:
        _validate_crs_string(explicit_crs)

    if working.geometry is None or working.geometry.isna().any():
        raise BoundaryValidationError("Boundary contains null or missing geometry.")

    if working.geometry.is_empty.any():
        raise BoundaryValidationError("Boundary contains empty geometry.")

    allowed_types = {"Polygon", "MultiPolygon"}
    actual_types = set(working.geometry.geom_type.unique())
    if not actual_types.issubset(allowed_types):
        raise BoundaryValidationError(
            f"Unsupported geometry type(s): {sorted(actual_types)}. "
            "Only Polygon and MultiPolygon are accepted for study-area boundaries."
        )

    invalid_mask = ~working.geometry.is_valid
    if invalid_mask.any():
        first_bad = working.geometry[invalid_mask].iloc[0]
        reason = explain_validity(first_bad)
        raise BoundaryValidationError(f"Boundary contains invalid geometry: {reason}")

    gdf_wgs84 = working.to_crs(CRS_GEOGRAPHIC)

    minx, miny, maxx, maxy = gdf_wgs84.total_bounds
    if not (-180.0 <= minx <= maxx <= 180.0 and -90.0 <= miny <= maxy <= 90.0):
        raise BoundaryValidationError(
            f"Reprojected WGS84 bounds ({minx:.4f}, {miny:.4f}, {maxx:.4f}, {maxy:.4f}) "
            "fall outside valid longitude/latitude ranges."
        )
    if (maxx - minx) <= 0 or (maxy - miny) <= 0:
        raise BoundaryValidationError("Boundary has zero spatial extent (degenerate bounding box).")

    # Dissolve into a single unified study-area record while preserving schema fields
    dissolved_geom = gdf_wgs84.geometry.union_all()
    if dissolved_geom.is_empty or not dissolved_geom.is_valid:
        raise BoundaryValidationError(
            f"Unified boundary geometry is invalid: {explain_validity(dissolved_geom)}"
        )

    meta = metadata or BoundaryMetadata(
        boundary_id="CUSTOM_STUDY_AREA",
        boundary_name="Custom Study Area",
        source_organization="Unknown",
        source_url="N/A",
        collection_date="N/A",
        crs=str(working.crs),
        geographical_type=dissolved_geom.geom_type,
        boundary_classification="Unverified Study Area",
        verification_status="UNVERIFIED_PROVISIONAL",
        license="Unknown",
        notes="",
    )
    meta.geographical_type = dissolved_geom.geom_type

    clean_wgs84 = gpd.GeoDataFrame(
        [
            {
                "boundary_id": meta.boundary_id,
                "name": meta.boundary_name,
                "source": meta.source_organization,
                "provenance": meta.source_url,
                "collection_date": meta.collection_date,
                "boundary_status": meta.verification_status,
                "geometry": dissolved_geom,
            }
        ],
        crs=CRS_GEOGRAPHIC,
    )
    clean_projected = clean_wgs84.to_crs(CRS_PROJECTED)

    area_sqm = float(clean_projected.geometry.area.iloc[0])
    if area_sqm <= 0:
        raise BoundaryValidationError("Projected boundary area is zero.")
    area_sqkm = area_sqm / 1_000_000.0

    proj_centroid = clean_projected.geometry.centroid.iloc[0]
    wgs_centroid = gpd.GeoSeries([proj_centroid], crs=CRS_PROJECTED).to_crs(CRS_GEOGRAPHIC).iloc[0]

    warnings: list[str] = []
    if not (12.5 <= wgs_centroid.y <= 14.5 and 76.0 <= wgs_centroid.x <= 78.0):
        warnings.append(
            f"Boundary centroid ({wgs_centroid.y:.4f}, {wgs_centroid.x:.4f}) is outside "
            "the Tumakuru region; verify that the uploaded dataset covers Tumakuru."
        )
    if area_sqkm > 500.0:
        warnings.append(
            f"Boundary area is {area_sqkm:.1f} km², which is much larger than a typical "
            "municipal urban area and may represent a district or planning-area polygon."
        )
    if meta.verification_status != "VERIFIED_OFFICIAL_GIS":
        warnings.append(
            "Boundary verification status is unverified; treat derived metrics as provisional."
        )

    return LoadedBoundary(
        gdf_wgs84=clean_wgs84,
        gdf_projected=clean_projected,
        metadata=meta,
        area_sqkm=area_sqkm,
        centroid_lat=float(wgs_centroid.y),
        centroid_lon=float(wgs_centroid.x),
        warnings=warnings,
    )


def _read_zipped_shapefile(raw_bytes: bytes) -> gpd.GeoDataFrame:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            for member in zf.infolist():
                member_path = Path(member.filename)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise BoundaryValidationError("Unsafe file path detected inside zip archive.")
            zf.extractall(tmp_path)

        shp_files = list(tmp_path.rglob("*.shp"))
        if not shp_files:
            raise BoundaryValidationError("Zip archive does not contain a .shp file.")
        return gpd.read_file(shp_files[0])


def load_boundary_file(
    source: str | Path | BinaryIO,
    filename: str | None = None,
    explicit_crs: str | None = None,
    metadata: BoundaryMetadata | None = None,
) -> LoadedBoundary:
    """Load a boundary from GeoJSON, GeoPackage, or zipped Shapefile and validate it."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.exists():
            raise BoundaryValidationError(f"Boundary file not found: {path}")
        resolved_name = filename or path.name
        suffix = path.suffix.lower()
        if suffix == ".zip":
            gdf = _read_zipped_shapefile(path.read_bytes())
        elif suffix in {".geojson", ".json", ".gpkg", ".shp"}:
            gdf = gpd.read_file(path)
        else:
            raise BoundaryValidationError(
                f"Unsupported boundary file extension '{suffix}'. "
                "Supported formats: .geojson, .json, .gpkg, .zip (shapefile)."
            )
    else:
        if not filename:
            raise BoundaryValidationError("Filename must be provided when reading uploaded bytes.")
        resolved_name = filename
        suffix = Path(filename).suffix.lower()
        raw_bytes = source.read()
        if hasattr(source, "seek"):
            source.seek(0)
        if not raw_bytes:
            raise BoundaryValidationError("Uploaded boundary file is empty.")

        if suffix == ".zip":
            gdf = _read_zipped_shapefile(raw_bytes)
        elif suffix in {".geojson", ".json", ".gpkg"}:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(raw_bytes)
                tmp_path = Path(tmp.name)
            try:
                gdf = gpd.read_file(tmp_path)
            finally:
                tmp_path.unlink(missing_ok=True)
        else:
            raise BoundaryValidationError(
                f"Unsupported uploaded file format '{suffix}'. "
                "Supported formats: .geojson, .json, .gpkg, .zip (shapefile)."
            )

    resolved_meta = metadata or build_uploaded_metadata(
        resolved_name, explicit_crs or (str(gdf.crs) if gdf.crs else "UNKNOWN")
    )
    return validate_boundary_gdf(gdf, explicit_crs=explicit_crs, metadata=resolved_meta)


def save_processed_boundary(
    loaded: LoadedBoundary,
    output_dir: Path = PROCESSED_BOUNDARIES_DIR,
) -> tuple[Path, Path]:
    """Persist processed study-area GeoJSON (EPSG:4326) and metadata JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    geojson_path = output_dir / "study_area.geojson"
    meta_path = output_dir / "study_area_metadata.json"

    loaded.gdf_wgs84.to_file(geojson_path, driver="GeoJSON")
    meta_path.write_text(json.dumps(loaded.metadata.to_dict(), indent=2), encoding="utf-8")
    return geojson_path, meta_path


def load_default_tumakuru_boundary(save_processed: bool = True) -> LoadedBoundary | None:
    """Load the verified KGIS Tumakuru City Corporation boundary if present on disk."""
    raw_path = RAW_BOUNDARIES_DIR / "tumakuru_cc_kgis_raw.geojson"
    if not raw_path.exists():
        return None
    loaded = load_boundary_file(raw_path, metadata=default_kgis_metadata())
    if save_processed:
        save_processed_boundary(loaded)
    return loaded
