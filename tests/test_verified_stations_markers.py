"""Verification tests for the 18 geographically fixed BEE-listed Tumakuru stations."""

from __future__ import annotations

import asyncio
import csv
import json
from pathlib import Path

from shapely.geometry import Point, shape

from src.web.demo_engine import PROJECT_ROOT, build_demo_map3d_payload
from src.web.overview_app import api_map3d_data, map3d_page

VERIFIED_CSV = PROJECT_ROOT / "data" / "processed" / "real_world" / "charging_stations" / "tumakuru_verified_stations.csv"
BOUNDARY_GEOJSON = PROJECT_ROOT / "data" / "processed" / "boundaries" / "study_area.geojson"


def test_verified_csv_has_18_unique_stations_inside_boundary() -> None:
    assert VERIFIED_CSV.exists()
    with VERIFIED_CSV.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    assert len(rows) == 18
    ids = [r["station_id"] for r in rows]
    assert len(set(ids)) == 18
    assert all(sid.startswith("BEE_SITE_") for sid in ids)
    assert all(r["data_origin"] == "REAL_VERIFIED" for r in rows)

    boundary_data = json.loads(BOUNDARY_GEOJSON.read_text(encoding="utf-8"))
    poly = shape(boundary_data["features"][0]["geometry"])
    for r in rows:
        pt = Point(float(r["longitude"]), float(r["latitude"]))
        assert poly.contains(pt), f"{r['station_id']} fell outside Tumakuru boundary"


def test_map3d_api_returns_exact_18_bee_stations_and_40_separate_candidates() -> None:
    with VERIFIED_CSV.open("r", encoding="utf-8-sig", newline="") as fh:
        csv_by_id = {r["station_id"]: r for r in csv.DictReader(fh)}

    resp = asyncio.run(api_map3d_data(None))
    assert resp.status_code == 200
    payload = json.loads(resp.body.decode("utf-8"))

    stations = payload["stations"]
    candidates = payload["candidates"]
    assert len(stations) == 18
    assert len(candidates) == 40

    # No legacy synthetic station markers in existing stations
    assert all(s["data_origin"] == "REAL_VERIFIED" for s in stations)
    assert all(not s["id"].startswith("SYN_STN_") for s in stations)

    # Exact coordinate match with authoritative CSV
    for st in stations:
        src = csv_by_id[st["id"]]
        assert abs(st["latitude"] - round(float(src["latitude"]), 6)) < 1e-6
        assert abs(st["longitude"] - round(float(src["longitude"]), 6)) < 1e-6

    # Candidates remain strictly separate
    assert all(c["data_origin"] == "SYNTHETIC" for c in candidates)
    assert all(c["id"].startswith("SYN_CAND_") for c in candidates)


def test_map3d_assets_include_fit_all_directory_and_basemap_controls() -> None:
    html = asyncio.run(map3d_page(None)).body.decode("utf-8")  # type: ignore[arg-type]
    assert 'id="btnFitAllStations"' in html
    assert 'id="btnStationDirectory"' in html
    assert 'id="btnBasemapLight"' in html
    assert 'id="btnBasemapDark"' in html
    assert 'id="btnToggleLabels"' in html

    js_text = (PROJECT_ROOT / "assets" / "map3d" / "map3d.js").read_text(encoding="utf-8")
    assert "getMarkerAudit" in js_text
    assert "fitAllStations" in js_text
    assert "setBasemapTheme" in js_text
    assert "applyLabelCollisionAvoidance" in js_text


def _is_vercel_ignored(rel_posix: str, rules: list[str]) -> bool:
    """Evaluate .vercelignore rules using standard gitignore-style last-match-wins semantics."""
    import fnmatch

    parts = rel_posix.split("/")
    ignored = False
    for raw in rules:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        pat = line[1:] if negated else line
        dir_only = pat.endswith("/")
        pat_clean = pat.rstrip("/")

        matched = False
        if "/" in pat_clean:
            if dir_only:
                matched = rel_posix.startswith(pat_clean + "/")
            elif pat_clean.endswith("/*"):
                prefix = pat_clean[:-1]
                matched = rel_posix.startswith(prefix)
            else:
                matched = fnmatch.fnmatch(rel_posix, pat_clean) or rel_posix.startswith(pat_clean + "/")
        else:
            if dir_only:
                matched = pat_clean in parts[:-1]
            else:
                matched = any(fnmatch.fnmatch(seg, pat_clean) for seg in parts)

        if matched:
            ignored = not negated
    return ignored


def test_vercel_bundle_includes_verified_stations_and_boots_cleanly(tmp_path: Path) -> None:
    import shutil
    import subprocess
    import sys

    vercel_json = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
    fn_cfg = vercel_json["functions"]["api/index.py"]
    assert "runtime" not in fn_cfg, "vercel.json must not specify invalid @vercel/python runtime"
    include_expr = fn_cfg["includeFiles"]
    assert "data/processed/real_world/charging_stations/tumakuru_verified_stations.csv" in include_expr

    # Expand brace-list {a,b,c} from vercel.json includeFiles
    inner = include_expr.strip()
    if inner.startswith("{") and inner.endswith("}"):
        inner = inner[1:-1]
    patterns = [p.strip() for p in inner.split(",") if p.strip()]

    ignore_rules = (PROJECT_ROOT / ".vercelignore").read_text(encoding="utf-8").splitlines()

    bundled_rel_paths: set[str] = {"api/index.py"}
    for pat in patterns:
        for hit in PROJECT_ROOT.glob(pat):
            if hit.is_file():
                rel = hit.relative_to(PROJECT_ROOT).as_posix()
                if not _is_vercel_ignored(rel, ignore_rules):
                    bundled_rel_paths.add(rel)

    required_rel = "data/processed/real_world/charging_stations/tumakuru_verified_stations.csv"
    assert required_rel in bundled_rel_paths, f"Missing {required_rel} from Vercel bundle!"
    assert "data/synthetic/ev_demand.csv" in bundled_rel_paths
    assert "data/synthetic/candidate_sites.csv" in bundled_rel_paths
    assert "data/synthetic/scenario_metadata.json" in bundled_rel_paths
    assert "data/processed/boundaries/study_area.geojson" in bundled_rel_paths
    assert "data/processed/grid_cells_500m.geojson" in bundled_rel_paths
    assert "data/processed/roads/tumakuru_roads.geojson" in bundled_rel_paths
    # Unnecessary real-world and legacy synthetic station files must stay excluded
    assert "data/processed/real_world/charging_stations/tumakuru_bee_sites_district_all.csv" not in bundled_rel_paths
    assert "data/synthetic/charging_stations.csv" not in bundled_rel_paths

    # Materialize the exact bundle into tmp_path and boot api/index.py in an isolated subprocess
    for rel in bundled_rel_paths:
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT_ROOT / rel, dst)

    probe = """
import asyncio, json
from api.index import app

async def call_asgi(path: str) -> tuple[int, bytes]:
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"", "headers": [], "scheme": "http", "server": ("testserver", 80)}
    status_code = 500
    body_parts = []
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}
    async def send(message):
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
        elif message["type"] == "http.response.body":
            body_parts.append(message.get("body", b""))
    await app(scope, receive, send)
    return status_code, b"".join(body_parts)

async def main():
    for route in ["/", "/map", "/analyze", "/optimize", "/health", "/api/overview-data", "/api/analyze/demand", "/api/optimize"]:
        code, _ = await call_asgi(route)
        assert code == 200, f"{route} returned {code}"
    code, body = await call_asgi("/api/map3d-data")
    assert code == 200
    m = json.loads(body.decode("utf-8"))
    assert len(m["stations"]) == 18, f"Expected 18 stations, got {len(m['stations'])}"
    assert len(m["candidates"]) == 40
    assert all(s["data_origin"] == "REAL_VERIFIED" for s in m["stations"])
    assert all(s["name"] and s["basic"]["address"] and s["latitude"] and s["longitude"] and "bi" in s for s in m["stations"])
    print("BUNDLE_OK", len(m["stations"]), len(m["candidates"]))

asyncio.run(main())
"""
    res = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(tmp_path),
        env={"PYTHONPATH": str(tmp_path), "SYSTEMROOT": "C:\\Windows"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Isolated bundle boot failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    assert "BUNDLE_OK 18 40" in res.stdout

    # Verify missing verified station CSV raises FileNotFoundError (no silent fallback to 12 synthetic stations)
    (tmp_path / required_rel).unlink()
    missing_probe = """
from src.web.demo_engine import load_demo_dataset
try:
    load_demo_dataset()
    raise AssertionError("Expected FileNotFoundError when verified station CSV is missing")
except FileNotFoundError as exc:
    assert "no fallback permitted" in str(exc)
    print("NO_FALLBACK_OK")
"""
    res_missing = subprocess.run(
        [sys.executable, "-c", missing_probe],
        cwd=str(tmp_path),
        env={"PYTHONPATH": str(tmp_path), "SYSTEMROOT": "C:\\Windows"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_missing.returncode == 0, f"Missing-file check failed:\n{res_missing.stdout}\n{res_missing.stderr}"
    assert "NO_FALLBACK_OK" in res_missing.stdout
