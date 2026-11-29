/* ChargeMap — 3D EV Infrastructure Intelligence Map Controller */
(function initChargeMap3D() {
  "use strict";

  const CLUSTER_COLORS = ["#16A34A", "#0284C7", "#D97706", "#7C3AED", "#0D9488", "#15803D"];
  const OFM_LIGHT_STYLE = "https://tiles.openfreemap.org/styles/positron";
  const OFM_DARK_STYLE = "https://tiles.openfreemap.org/styles/dark";
  const DEFAULT_PITCH_3D = 52;
  const DEFAULT_BEARING_3D = -16;
  const REDUCED_MOTION = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function shortStationLabel(item) {
    if (!item) return "";
    if (item.kind === "candidate") return item.id || "Candidate";
    const op = item.basic && item.basic.operator ? String(item.basic.operator).trim() : "";
    const raw = String(item.name || item.id || "").trim();
    // Extract concise part after em-dash if present, otherwise use full name truncated cleanly
    const parts = raw.split("—");
    if (parts.length > 1 && op) {
      let loc = parts.slice(1).join("—").replace(/City=.*$/i, "").replace(/,\s*$/, "").trim();
      if (loc.length > 22) loc = loc.slice(0, 20).trim() + "…";
      return `${op} · ${loc}`;
    }
    return raw.length > 26 ? raw.slice(0, 24).trim() + "…" : raw;
  }

  const esc = (v) =>
    String(v == null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const fmtNum = (v, d = 2) => (typeof v === "number" && Number.isFinite(v) ? v.toLocaleString(undefined, { maximumFractionDigits: d }) : "N/A");

  // ---------------------------------------------------------------------------
  // Custom EV Charging-Pump SVG Builders (Zero red pins, zero emoji)
  // ---------------------------------------------------------------------------
  function evPumpSvg(kind) {
    if (kind === "candidate") {
      // Orange/Amber diamond target icon for modelled proposed candidate sites
      return `
        <svg viewBox="0 0 40 40" fill="none" aria-hidden="true">
          <polygon points="20,3 37,20 20,37 3,20" fill="#FFFBEB" stroke="#D97706" stroke-width="2.4"/>
          <polygon points="20,9 31,20 20,31 9,20" fill="#F59E0B" fill-opacity="0.24" stroke="#D97706" stroke-width="1.4"/>
          <circle cx="20" cy="20" r="4.2" fill="#D97706"/>
        </svg>`;
    }
    if (kind === "optimized") {
      // Bold Amber-Gold target icon for MCLP optimizer-selected candidate sites
      return `
        <svg viewBox="0 0 46 46" fill="none" aria-hidden="true">
          <polygon points="23,2 44,23 23,44 2,23" fill="#FEF3C7" stroke="#B45309" stroke-width="2.6"/>
          <circle cx="23" cy="23" r="11" fill="#F59E0B" stroke="#FFFFFF" stroke-width="1.8"/>
          <path d="M24 16.5 L19.8 23.2 H22.8 L21.8 29.5 L26.5 22.4 H23.3 Z" fill="#FFFFFF"/>
        </svg>`;
    }
    // Green EV charging-pin icon for verified BEE-listed existing stations
    return `
      <svg viewBox="0 0 44 52" fill="none" aria-hidden="true">
        <path d="M22 50 L15.5 39 H28.5 Z" fill="#15803D"/>
        <circle cx="22" cy="22" r="18" fill="#16A34A" stroke="#FFFFFF" stroke-width="2.4"/>
        <rect x="14" y="12.5" width="11" height="17" rx="2" fill="#FFFFFF"/>
        <rect x="16" y="14.5" width="7" height="4" rx="0.6" fill="#15803D"/>
        <path d="M19.8 20.2 L17.1 24.4 H19.3 L18.5 27.8 L21.4 23.4 H19.2 Z" fill="#15803D"/>
        <path d="M25 16.5 H27.2 C28.4 16.5 29.2 17.3 29.2 18.5 V24.5 C29.2 25.7 30 26.5 31 26.5 C31.9 26.5 32.5 25.8 32.5 24.8 V20.5" stroke="#FFFFFF" stroke-width="1.8" stroke-linecap="round"/>
        <rect x="30.8" y="17" width="3.2" height="3.4" rx="0.7" fill="#FFFFFF"/>
      </svg>`;
  }

  function buildMarkerHTML(item, kind, isSelected) {
    const isExisting = kind === "existing" || kind === "bee_existing" || kind === "verified_operational";
    const isReal = item.data_origin === "REAL_BEE_SNAPSHOT" || item.data_origin === "REAL_VERIFIED";
    const statusClass = isExisting
      ? item.basic && item.basic.operational_status_verified
        ? "operational"
        : "unverified"
      : "proposed";
    const statusTitle = isExisting
      ? item.basic && item.basic.operational_status_verified
        ? "Independently verified operational"
        : isReal
        ? "BEE-listed — operational status unverified"
        : "Synthetic demonstration station (unverified)"
      : kind === "optimized"
      ? "Optimizer-Selected Proposed Candidate"
      : "Proposed Candidate Location";
    return `
      <div class="ev-marker kind-${kind} ${isSelected ? "selected" : ""}"
           data-kind="${esc(item.kind)}" data-id="${esc(item.id)}" data-marker-style="${esc(kind)}"
           role="button" tabindex="0" aria-label="${esc(item.id)} ${esc(item.name || "")}">
        <span class="marker-ring"></span>
        ${evPumpSvg(kind)}
        <span class="status-dot ${statusClass}" title="${esc(statusTitle)}"></span>
        <span class="ev-marker-label">${esc(shortStationLabel(item))}</span>
      </div>`;
  }

  function supportsWebGL() {
    try {
      const c = document.createElement("canvas");
      return Boolean(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
    } catch (_e) {
      return false;
    }
  }

  // ---------------------------------------------------------------------------
  // Mode presets & Layer definitions
  // ---------------------------------------------------------------------------
  const LAYER_GROUPS = [
    { id: "geographic", title: "A · Geographic Context" },
    { id: "infrastructure", title: "B · EV Infrastructure" },
    { id: "analytical", title: "C · Demand & Analytics" },
    { id: "coverage", title: "D · Charging Coverage" },
    { id: "optimization", title: "E · Optimization & Context" },
  ];

  const THEMATIC_EXCLUSIVE = ["demand", "clusters", "coverage_cells"];

  const LAYER_DEFS = [
    { key: "boundary", group: "geographic", label: "Study-Area Boundary", desc: "Official Tumakuru city boundary (KGIS)", tag: "VERIFIED GIS", tagCls: "gis", availKey: "boundary" },
    { key: "grid", group: "geographic", label: "500 m Grid Cells", desc: "Individual analytical areas", tag: "VERIFIED GIS", tagCls: "gis", availKey: "grid" },
    { key: "roads", group: "geographic", label: "Road Network", desc: "OpenStreetMap roads", tag: "VERIFIED GIS", tagCls: "gis", availKey: "roads" },
    { key: "buildings", group: "geographic", label: "3D Buildings", desc: "OSM 3D building footprints", tag: "VERIFIED GIS", tagCls: "gis", availKey: "boundary" },
    { key: "stations", group: "infrastructure", label: "Existing Stations", desc: "BEE-listed locations (status unverified)", tag: "BEE-LISTED", tagCls: "bee", availKey: "stations" },
    { key: "candidates", group: "infrastructure", label: "Proposed Sites", desc: "Possible new charging locations", tag: "MODELLED", tagCls: "modelled", availKey: "candidates" },
    { key: "demand", group: "analytical", label: "Demand Heatmap", desc: "Estimated charging demand", tag: "MODELLED", tagCls: "modelled", availKey: "demand" },
    { key: "clusters", group: "analytical", label: "Clusters", desc: "Groups of similar areas", tag: "CALC", tagCls: "calc", availKey: "clusters" },
    { key: "coverage_zones", group: "coverage", label: "Coverage Zones", desc: "Areas within the selected service radius", tag: "CALC", tagCls: "calc", availKey: "coverage" },
    { key: "coverage_cells", group: "coverage", label: "Modelled Demand Coverage (2 km)", desc: "Covered vs uncovered grid cells", tag: "CALC", tagCls: "calc", availKey: "coverage" },
    { key: "underserved", group: "coverage", label: "Underserved Gap Regions", desc: "Areas outside existing 2 km coverage", tag: "CALC", tagCls: "calc", availKey: "underserved" },
    { key: "context", group: "optimization", label: "Selected Feature Context", desc: "Local coverage & nearest-station links", tag: "CALC", tagCls: "calc", availKey: "stations" },
  ];

  const MODE_HELP = {
    infrastructure: "Explore the municipal boundary, roads, grid cells and charging infrastructure.",
    stations: "View station details and nearby analytical information.",
    demand: "Explore estimated EV demand across grid cells.",
    clusters: "Identify groups of areas with similar characteristics.",
    coverage: "Identify areas covered or underserved by existing stations.",
    optimization: "Explore model-selected candidate sites and estimated coverage improvement.",
  };

  const MODE_PRESETS = {
    infrastructure: {
      title: "3D Infrastructure",
      layers: {
        stations: true, candidates: false, boundary: true, grid: true, demand: false,
        roads: true, coverage_zones: false, coverage_cells: false, underserved: false,
        clusters: false, buildings: true, context: true,
      },
      pitch3D: 52,
      labels: false,
      defaultOpacity: 0.45,
    },
    stations: {
      title: "Station Intelligence",
      layers: {
        stations: true, candidates: true, boundary: true, grid: true, demand: false,
        roads: false, coverage_zones: true, coverage_cells: false, underserved: false,
        clusters: false, buildings: true, context: true,
      },
      pitch3D: 42,
      labels: true,
      defaultOpacity: 0.45,
    },
    demand: {
      title: "Demand Heatmap",
      layers: {
        stations: true, candidates: false, boundary: true, grid: false, demand: true,
        roads: false, coverage_zones: false, coverage_cells: false, underserved: false,
        clusters: false, buildings: false, context: true,
      },
      pitch3D: 54,
      labels: false,
      defaultOpacity: 0.48,
    },
    clusters: {
      title: "Spatial Clusters",
      layers: {
        stations: true, candidates: false, boundary: true, grid: false, demand: false,
        roads: false, coverage_zones: false, coverage_cells: false, underserved: false,
        clusters: true, buildings: false, context: true,
      },
      pitch3D: 45,
      labels: false,
      defaultOpacity: 0.45,
    },
    coverage: {
      title: "Charging Coverage",
      layers: {
        stations: true, candidates: false, boundary: true, grid: false, demand: false,
        roads: false, coverage_zones: true, coverage_cells: true, underserved: true,
        clusters: false, buildings: false, context: true,
      },
      pitch3D: 38,
      labels: false,
      defaultOpacity: 0.42,
    },
    optimization: {
      title: "Optimization Results",
      layers: {
        stations: true, candidates: true, boundary: true, grid: false, demand: false,
        roads: false, coverage_zones: true, coverage_cells: true, underserved: false,
        clusters: false, buildings: false, context: true,
      },
      pitch3D: 44,
      labels: false,
      defaultOpacity: 0.45,
    },
  };

  // ---------------------------------------------------------------------------
  // MapLibre 3D Adapter
  // ---------------------------------------------------------------------------
  function createMapLibreAdapter(container, payload, callbacks) {
    const center = payload.study_area.center || [77.11, 13.34];
    const bounds = payload.study_area.bounds;
    let basemapTheme = "light";

    const map = new window.maplibregl.Map({
      container,
      style: OFM_LIGHT_STYLE,
      center,
      zoom: 12.6,
      pitch: DEFAULT_PITCH_3D,
      bearing: DEFAULT_BEARING_3D,
      maxPitch: 70,
      minZoom: 10.5,
      maxZoom: 18.5,
      antialias: true,
      attributionControl: true,
    });

    map.addControl(new window.maplibregl.ScaleControl({ maxWidth: 110, unit: "metric" }), "bottom-left");

    let styleFallbackApplied = false;
    let is3D = true;
    let currentLayerState = { ...MODE_PRESETS.infrastructure.layers };
    let currentOpacity = 0.45;
    let selectedKey = null;
    let activeMarkers = new Map();
    let clusterMarkers = new Map();
    let roadsLoaded = false;
    let cachedRoadsGeojson = null;
    let lastSelectionContext = null;
    let listenersBound = false;
    let lastMarkerClickAt = 0;
    let buildingCount = 0;

    let activePayload = payload;
    let stationLookup = new Map();
    let candidateLookup = new Map();
    let stationsGeo = { type: "FeatureCollection", features: [] };
    let candidatesGeo = { type: "FeatureCollection", features: [] };

    function rebuildSourceData(data) {
      activePayload = data;
      stationLookup = new Map((data.stations || []).map((s) => [s.id, s]));
      candidateLookup = new Map((data.candidates || []).map((c) => [c.id, c]));
      stationsGeo = {
        type: "FeatureCollection",
        features: (data.stations || []).map((s) => ({
          type: "Feature",
          properties: { id: s.id, kind: "existing", name: s.name || s.id },
          geometry: { type: "Point", coordinates: [s.longitude, s.latitude] },
        })),
      };
      candidatesGeo = {
        type: "FeatureCollection",
        features: (data.candidates || []).map((c) => ({
          type: "Feature",
          properties: { id: c.id, kind: "candidate", opt: c.optimizer_selected ? 1 : 0 },
          geometry: { type: "Point", coordinates: [c.longitude, c.latitude] },
        })),
      };
    }

    rebuildSourceData(payload);

    function addDataSourcesAndLayers() {
      if (map.getSource("cm-boundary")) return;

      // 3D buildings from OpenMapTiles vector source if present
      if (map.getSource("openmaptiles") && !map.getLayer("cm-3d-buildings")) {
        const layers = map.getStyle().layers || [];
        let labelLayerId;
        for (const l of layers) {
          if (l.type === "symbol" && l.layout && l.layout["text-field"]) {
            labelLayerId = l.id;
            break;
          }
        }
        const bldgColors = basemapTheme === "light"
          ? [0, "#CBD5E1", 15, "#94A3B8", 40, "#64748B"]
          : [0, "#14212c", 15, "#1b2e3d", 40, "#244054"];
        try {
          map.addLayer(
            {
              id: "cm-3d-buildings",
              source: "openmaptiles",
              "source-layer": "building",
              type: "fill-extrusion",
              minzoom: 12.5,
              paint: {
                "fill-extrusion-color": [
                  "interpolate",
                  ["linear"],
                  ["coalesce", ["get", "render_height"], 8],
                  ...bldgColors,
                ],
                "fill-extrusion-height": ["coalesce", ["get", "render_height"], 7],
                "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
                "fill-extrusion-opacity": basemapTheme === "light" ? 0.65 : 0.78,
              },
            },
            labelLayerId
          );
        } catch (_e) {
          // Basemap lacks building source-layer; handled cleanly
        }
      }

      map.addSource("cm-boundary", { type: "geojson", data: activePayload.boundary_geojson });
      map.addSource("cm-grid", { type: "geojson", data: activePayload.grid_geojson });
      map.addSource("cm-coverage-circles", { type: "geojson", data: activePayload.coverage_circles_geojson });
      map.addSource("cm-roads", {
        type: "geojson",
        data: cachedRoadsGeojson || { type: "FeatureCollection", features: [] },
      });
      map.addSource("cm-ctx-cells", {
        type: "geojson",
        data: (lastSelectionContext && lastSelectionContext.coveredCells) || { type: "FeatureCollection", features: [] },
      });
      map.addSource("cm-ctx-circle", {
        type: "geojson",
        data: (lastSelectionContext && lastSelectionContext.radiusCircle) || { type: "FeatureCollection", features: [] },
      });
      map.addSource("cm-ctx-links", {
        type: "geojson",
        data: (lastSelectionContext && lastSelectionContext.links) || { type: "FeatureCollection", features: [] },
      });

      // Clustered GeoJSON sources for marker visibility & cluster expansion
      map.addSource("cm-stations-src", {
        type: "geojson",
        data: stationsGeo,
        cluster: true,
        clusterRadius: 36,
        clusterMaxZoom: 12,
      });
      map.addSource("cm-candidates-src", {
        type: "geojson",
        data: candidatesGeo,
        cluster: true,
        clusterRadius: 40,
        clusterMaxZoom: 13,
      });

      // Invisible hit layers so MapLibre queries clustered sources reliably
      map.addLayer({ id: "cm-stations-query", type: "circle", source: "cm-stations-src", paint: { "circle-radius": 1, "circle-opacity": 0 } });
      map.addLayer({ id: "cm-candidates-query", type: "circle", source: "cm-candidates-src", paint: { "circle-radius": 1, "circle-opacity": 0 } });

      // Roads
      map.addLayer({
        id: "cm-roads-line",
        type: "line",
        source: "cm-roads",
        layout: { visibility: "none" },
        paint: {
          "line-color": basemapTheme === "light"
            ? ["case", ["get", "major"], "#0F766E", "#64748B"]
            : ["case", ["get", "major"], "#4E7A96", "#21323F"],
          "line-width": ["case", ["get", "major"], ["interpolate", ["linear"], ["zoom"], 11, 1.2, 15, 2.8], 0.7],
          "line-opacity": ["case", ["get", "major"], 0.72, 0.35],
        },
      });

      // Demand 2D Choropleth & 3D Data Extrusion
      const demandColorExpr = [
        "interpolate",
        ["linear"],
        ["coalesce", ["get", "demand_score"], 0],
        0, "#0284C7",
        35, "#0D9488",
        65, "#EAB308",
        85, "#DC2626",
      ];
      map.addLayer({
        id: "cm-demand-fill",
        type: "fill",
        source: "cm-grid",
        layout: { visibility: "none" },
        paint: { "fill-color": demandColorExpr, "fill-opacity": currentOpacity },
      });
      map.addLayer({
        id: "cm-demand-extrusion",
        type: "fill-extrusion",
        source: "cm-grid",
        layout: { visibility: "none" },
        paint: {
          "fill-extrusion-color": demandColorExpr,
          "fill-extrusion-height": ["*", ["coalesce", ["get", "demand_score"], 0], 4.0],
          "fill-extrusion-base": 0,
          "fill-extrusion-opacity": Math.min(0.85, currentOpacity + 0.14),
        },
      });

      // Spatial Clusters
      map.addLayer({
        id: "cm-clusters-fill",
        type: "fill",
        source: "cm-grid",
        layout: { visibility: "none" },
        paint: {
          "fill-color": [
            "match",
            ["coalesce", ["get", "cluster_id"], -1],
            0, CLUSTER_COLORS[0],
            1, CLUSTER_COLORS[1],
            2, CLUSTER_COLORS[2],
            3, CLUSTER_COLORS[3],
            4, CLUSTER_COLORS[4],
            "#475569",
          ],
          "fill-opacity": currentOpacity * 0.78,
        },
      });

      // Coverage Cells (covered vs uncovered + newly covered by optimizer)
      map.addLayer({
        id: "cm-coverage-cells-fill",
        type: "fill",
        source: "cm-grid",
        layout: { visibility: "none" },
        paint: {
          "fill-color": [
            "case",
            ["!=", ["coalesce", ["get", "newly_covered_by"], ""], ""], "#F59E0B",
            ["==", ["get", "is_covered"], true], "#16A34A",
            "#EF4444",
          ],
          "fill-opacity": [
            "case",
            ["!=", ["coalesce", ["get", "newly_covered_by"], ""], ""], Math.min(0.75, currentOpacity),
            ["==", ["get", "is_covered"], true], currentOpacity * 0.42,
            currentOpacity * 0.58,
          ],
        },
      });

      // Underserved Regions highlight
      map.addLayer({
        id: "cm-underserved-fill",
        type: "fill",
        source: "cm-grid",
        filter: ["==", ["get", "is_underserved"], true],
        layout: { visibility: "none" },
        paint: { "fill-color": "#EF4444", "fill-opacity": currentOpacity * 0.55 },
      });
      map.addLayer({
        id: "cm-underserved-line",
        type: "line",
        source: "cm-grid",
        filter: ["==", ["get", "is_underserved"], true],
        layout: { visibility: "none" },
        paint: { "line-color": "#DC2626", "line-width": 1.2, "line-opacity": 0.85 },
      });

      // Analytical Grid Boundaries
      map.addLayer({
        id: "cm-grid-fill",
        type: "fill",
        source: "cm-grid",
        paint: { "fill-color": "#16A34A", "fill-opacity": 0.02 },
      });
      map.addLayer({
        id: "cm-grid-line",
        type: "line",
        source: "cm-grid",
        paint: {
          "line-color": basemapTheme === "light" ? "#64748B" : "#2A475C",
          "line-width": 0.7,
          "line-opacity": basemapTheme === "light" ? 0.35 : 0.55,
        },
      });

      // Coverage Radius Zones
      map.addLayer({
        id: "cm-coverage-zones-fill",
        type: "fill",
        source: "cm-coverage-circles",
        layout: { visibility: "none" },
        paint: {
          "fill-color": ["case", ["==", ["get", "kind"], "optimized"], "#D97706", "#16A34A"],
          "fill-opacity": 0.05,
        },
      });
      map.addLayer({
        id: "cm-coverage-zones-line",
        type: "line",
        source: "cm-coverage-circles",
        layout: { visibility: "none" },
        paint: {
          "line-color": ["case", ["==", ["get", "kind"], "optimized"], "#D97706", "#16A34A"],
          "line-width": ["case", ["==", ["get", "kind"], "optimized"], 2.2, 1.3],
          "line-dasharray": [4, 3],
          "line-opacity": 0.78,
        },
      });

      // Study-Area Boundary
      map.addLayer({
        id: "cm-boundary-glow",
        type: "line",
        source: "cm-boundary",
        paint: { "line-color": basemapTheme === "light" ? "#15803D" : "#4CBB17", "line-width": 5, "line-opacity": 0.16 },
      });
      map.addLayer({
        id: "cm-boundary-line",
        type: "line",
        source: "cm-boundary",
        paint: { "line-color": basemapTheme === "light" ? "#15803D" : "#4CBB17", "line-width": 2.4, "line-dasharray": [5, 3], "line-opacity": 0.92 },
      });

      // Selected Station Geographical Context
      map.addLayer({
        id: "cm-ctx-cells-fill",
        type: "fill",
        source: "cm-ctx-cells",
        paint: {
          "fill-color": ["case", ["==", ["get", "_ctx"], "unique"], "#C0FF01", "#4CBB17"],
          "fill-opacity": ["case", ["==", ["get", "_ctx"], "unique"], 0.34, 0.16],
        },
      });
      map.addLayer({
        id: "cm-ctx-cells-line",
        type: "line",
        source: "cm-ctx-cells",
        paint: {
          "line-color": ["case", ["==", ["get", "_ctx"], "unique"], "#C0FF01", "#4CBB17"],
          "line-width": ["case", ["==", ["get", "_ctx"], "unique"], 1.7, 1.0],
        },
      });
      map.addLayer({
        id: "cm-ctx-circle-line",
        type: "line",
        source: "cm-ctx-circle",
        paint: { "line-color": "#4CBB17", "line-width": 2.4, "line-dasharray": [5, 3], "line-opacity": 0.95 },
      });
      map.addLayer({
        id: "cm-ctx-links-line",
        type: "line",
        source: "cm-ctx-links",
        paint: { "line-color": "#C0FF01", "line-width": 2.2, "line-dasharray": [4, 3], "line-opacity": 0.9 },
      });

      // Grid hover tooltip + click-to-inspect grid cell across all grid/thematic layers (bind once)
      if (!listenersBound) {
        listenersBound = true;
        const cellClickLayers = [
          "cm-grid-fill",
          "cm-demand-fill",
          "cm-demand-extrusion",
          "cm-clusters-fill",
          "cm-coverage-cells-fill",
          "cm-underserved-fill",
        ];
        cellClickLayers.forEach((lid) => {
          map.on("mousemove", lid, (e) => {
            if (!e.features || !e.features.length) return;
            const p = e.features[0].properties;
            map.getCanvas().style.cursor = "pointer";
            callbacks.onHoverTooltip(
              e.point,
              `<div class="map-tooltip-title">${esc(p.cell_id)} · ${esc(p.zone_type || "Zone")}</div>` +
                `<div class="map-tooltip-meta">Est. Demand: ${fmtNum(Number(p.demand_score), 1)} (${esc(p.demand_category)}) · ${p.is_covered ? "Covered" : "Uncovered"} · Click to inspect</div>`
            );
          });
          map.on("mouseleave", lid, () => {
            map.getCanvas().style.cursor = "";
            callbacks.onHoverTooltip(null);
          });
          map.on("click", lid, (e) => {
            if (Date.now() - lastMarkerClickAt < 300) return;
            const origTarget = e.originalEvent && e.originalEvent.target;
            if (origTarget && typeof origTarget.closest === "function" && origTarget.closest(".ev-marker, .ev-cluster-marker")) {
              return;
            }
            if (!e.features || !e.features.length) return;
            const cid = e.features[0].properties && e.features[0].properties.cell_id;
            if (cid && typeof callbacks.onSelectCell === "function") {
              callbacks.onSelectCell(String(cid));
            }
          });
        });
      }

      applyVisibility();
      syncHtmlMarkers();
    }

    function setVis(layerId, visible) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", visible ? "visible" : "none");
      }
    }

    function applyVisibility() {
      const s = currentLayerState;
      setVis("cm-boundary-glow", s.boundary);
      setVis("cm-boundary-line", s.boundary);
      setVis("cm-grid-fill", s.grid);
      setVis("cm-grid-line", s.grid);
      setVis("cm-roads-line", s.roads);
      setVis("cm-demand-fill", s.demand && !is3D);
      setVis("cm-demand-extrusion", s.demand && is3D);
      setVis("cm-clusters-fill", s.clusters);
      setVis("cm-coverage-zones-fill", s.coverage_zones);
      setVis("cm-coverage-zones-line", s.coverage_zones);
      setVis("cm-coverage-cells-fill", s.coverage_cells);
      setVis("cm-underserved-fill", s.underserved);
      setVis("cm-underserved-line", s.underserved);
      setVis("cm-3d-buildings", s.buildings && is3D);
      setVis("cm-ctx-cells-fill", s.context);
      setVis("cm-ctx-cells-line", s.context);
      setVis("cm-ctx-circle-line", s.context);
      setVis("cm-ctx-links-line", s.context);
    }

    let lastMarkerAudit = { individualIds: [], clusters: [], totalRepresented: 0, stationCoords: {} };

    function applyLabelCollisionAvoidance() {
      const showAll = document.body.classList.contains("show-marker-labels");
      const placedBoxes = [];
      const entries = [];
      for (const [mKey, m] of activeMarkers.entries()) {
        if (!mKey.startsWith("existing:")) continue;
        const el = m.getElement();
        const lbl = el.querySelector(".ev-marker-label");
        if (!lbl) continue;
        lbl.classList.remove("label-hidden-overlap");
        entries.push({ mKey, m, el, lbl, isSelected: mKey === selectedKey });
      }
      // Prioritize selected marker first
      entries.sort((a, b) => (a.isSelected === b.isSelected ? 0 : a.isSelected ? -1 : 1));
      for (const entry of entries) {
        if (!showAll && !entry.isSelected) continue;
        const pt = map.project(entry.m.getLngLat());
        const estW = Math.min(180, Math.max(70, (entry.lbl.textContent || "").length * 6.5 + 16));
        const box = { left: pt.x - estW / 2, right: pt.x + estW / 2, top: pt.y + 4, bottom: pt.y + 24 };
        const overlaps = !entry.isSelected && placedBoxes.some((b) => !(box.right < b.left || box.left > b.right || box.bottom < b.top || box.top > b.bottom));
        if (overlaps) {
          entry.lbl.classList.add("label-hidden-overlap");
        } else {
          placedBoxes.push(box);
        }
      }
    }

    // Deterministic, geographically anchored marker & cluster renderer (never drops or moves coordinates)
    function syncHtmlMarkers() {
      const keepIndividual = new Set();
      const keepClusters = new Set();
      const zoom = map.getZoom();
      const stationClusterThresholdPx = zoom >= 14.2 ? 0 : 34;
      const candClusterThresholdPx = zoom >= 13.8 ? 0 : 38;

      const auditIndividuals = [];
      const auditClusters = [];
      const stationCoords = {};

      function createItemMarker(item, kind, mKey) {
        const styleKind = kind === "candidate"
          ? (item.optimizer_selected ? "optimized" : "candidate")
          : (item.marker_style || "existing");
        const wrap = document.createElement("div");
        wrap.innerHTML = buildMarkerHTML(item, styleKind, selectedKey === mKey).trim();
        const el = wrap.firstElementChild;
        el.addEventListener("click", (ev) => {
          ev.stopPropagation();
          lastMarkerClickAt = Date.now();
          callbacks.onSelect(kind, item.id);
        });
        el.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            callbacks.onSelect(kind, item.id);
          }
        });
        el.addEventListener("mouseenter", () => {
          const rect = el.getBoundingClientRect();
          const mapRect = container.getBoundingClientRect();
          const sub =
            kind === "existing"
              ? `${item.basic && item.basic.operator ? item.basic.operator + " · " : ""}${item.infrastructure.power_kw != null ? fmtNum(item.infrastructure.power_kw, 1) + " kW" : "Power N/A"} · ${item.bi.cells_within_radius} cells in ${item.geo.coverage_radius_km} km`
              : `${item.optimizer_selected ? "OPTIMIZER SELECTED · " : "PROPOSED · "}${item.bi.baseline_uncovered_cells_within_radius} newly coverable cells`;
          callbacks.onHoverTooltip(
            { x: rect.left - mapRect.left + 20, y: rect.top - mapRect.top },
            `<div class="map-tooltip-title">${esc(item.name || item.id)}</div><div class="map-tooltip-meta">${esc(sub)}</div>`
          );
        });
        el.addEventListener("mouseleave", () => callbacks.onHoverTooltip(null));

        const anchorType = kind === "candidate" ? "center" : "bottom";
        const m = new window.maplibregl.Marker({ element: el, anchor: anchorType })
          .setLngLat([item.longitude, item.latitude])
          .addTo(map);
        return m;
      }

      function renderGroup(items, show, kind, thresholdPx) {
        if (!show || !items || !items.length) return;
        const isCandidate = kind === "candidate";
        const projected = items.map((item) => ({
          item,
          pt: map.project([item.longitude, item.latitude]),
        }));
        const visited = new Array(projected.length).fill(false);

        for (let i = 0; i < projected.length; i++) {
          if (visited[i]) continue;
          visited[i] = true;
          const members = [projected[i].item];
          if (thresholdPx > 0) {
            for (let j = i + 1; j < projected.length; j++) {
              if (visited[j]) continue;
              const dx = projected[i].pt.x - projected[j].pt.x;
              const dy = projected[i].pt.y - projected[j].pt.y;
              if (Math.hypot(dx, dy) <= thresholdPx) {
                visited[j] = true;
                members.push(projected[j].item);
              }
            }
          }

          if (members.length === 1) {
            const item = members[0];
            const mKey = `${kind}:${item.id}`;
            keepIndividual.add(mKey);
            if (!isCandidate) {
              auditIndividuals.push(item.id);
              stationCoords[item.id] = [item.longitude, item.latitude];
            }
            if (!activeMarkers.has(mKey)) {
              activeMarkers.set(mKey, createItemMarker(item, kind, mKey));
            } else {
              // Ensure exact recorded geographic coordinates remain unchanged
              const existingM = activeMarkers.get(mKey);
              const ll = existingM.getLngLat();
              if (Math.abs(ll.lng - item.longitude) > 1e-7 || Math.abs(ll.lat - item.latitude) > 1e-7) {
                existingM.setLngLat([item.longitude, item.latitude]);
              }
              existingM.getElement().classList.toggle("selected", mKey === selectedKey);
            }
          } else {
            // Deterministic cluster keyed by sorted member IDs
            const memberIds = members.map((m) => m.id).sort();
            const cKey = `${kind}:cluster:${memberIds.join("|")}`;
            keepClusters.add(cKey);
            const meanLon = members.reduce((acc, m) => acc + m.longitude, 0) / members.length;
            const meanLat = members.reduce((acc, m) => acc + m.latitude, 0) / members.length;
            if (!isCandidate) {
              auditClusters.push({ memberIds, count: members.length, center: [meanLon, meanLat] });
              members.forEach((m) => { stationCoords[m.id] = [m.longitude, m.latitude]; });
            }
            if (!clusterMarkers.has(cKey)) {
              const el = document.createElement("div");
              el.className = `ev-cluster-marker ${isCandidate ? "cand-cluster" : "bee-cluster"}`;
              el.dataset.clusterKind = kind;
              el.dataset.clusterCount = String(members.length);
              el.innerHTML = `<span>${members.length}</span><small>${isCandidate ? "MODEL" : "BEE"}</small>`;
              el.title = `Cluster of ${members.length} ${isCandidate ? "modelled candidates" : "BEE-listed stations"}:\n${members.map((m) => m.name || m.id).join("\n")}\nClick to zoom in`;
              el.addEventListener("click", (ev) => {
                ev.stopPropagation();
                const lons = members.map((m) => m.longitude);
                const lats = members.map((m) => m.latitude);
                const minLo = Math.min(...lons), maxLo = Math.max(...lons);
                const minLa = Math.min(...lats), maxLa = Math.max(...lats);
                if (maxLo - minLo < 0.0005 && maxLa - minLa < 0.0005) {
                  map.easeTo({ center: [meanLon, meanLat], zoom: Math.max(map.getZoom() + 2.2, 15.6), duration: REDUCED_MOTION ? 0 : 500 });
                } else {
                  map.fitBounds([[minLo, minLa], [maxLo, maxLa]], { padding: 90, maxZoom: 16.0, duration: REDUCED_MOTION ? 0 : 550 });
                }
              });
              const cm = new window.maplibregl.Marker({ element: el, anchor: "center" })
                .setLngLat([meanLon, meanLat])
                .addTo(map);
              clusterMarkers.set(cKey, cm);
            }
          }
        }
      }

      renderGroup(activePayload.stations || [], currentLayerState.stations, "existing", stationClusterThresholdPx);
      renderGroup(activePayload.candidates || [], currentLayerState.candidates, "candidate", candClusterThresholdPx);

      const clusterSum = auditClusters.reduce((acc, c) => acc + c.count, 0);
      lastMarkerAudit = {
        individualIds: auditIndividuals,
        clusters: auditClusters,
        totalRepresented: auditIndividuals.length + clusterSum,
        stationCoords,
      };

      // Remove markers/clusters no longer active at this zoom
      for (const [k, m] of activeMarkers.entries()) {
        if (!keepIndividual.has(k)) {
          m.remove();
          activeMarkers.delete(k);
        }
      }
      for (const [k, m] of clusterMarkers.entries()) {
        if (!keepClusters.has(k)) {
          m.remove();
          clusterMarkers.delete(k);
        }
      }
      applyLabelCollisionAvoidance();
    }

    function updateBuildingCount() {
      if (!map.getSource("openmaptiles")) {
        buildingCount = 0;
        callbacks.onBuildingsMeasured(0, false);
        return;
      }
      try {
        const feats = map.querySourceFeatures("openmaptiles", { sourceLayer: "building" });
        buildingCount = feats.length;
        callbacks.onBuildingsMeasured(buildingCount, true);
      } catch (_e) {
        callbacks.onBuildingsMeasured(0, false);
      }
    }

    map.on("load", () => {
      addDataSourcesAndLayers();
      map.on("render", syncHtmlMarkers);
      map.on("idle", () => {
        syncHtmlMarkers();
        updateBuildingCount();
      });
      callbacks.onCameraChange({ zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() });
    });

    map.on("move", () => {
      callbacks.onCameraChange({ zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() });
    });

    map.on("error", (ev) => {
      const msg = (ev && ev.error && ev.error.message) || "";
      if (!styleFallbackApplied && /failed to fetch|networkerror|style|openfreemap|tiles/i.test(msg)) {
        styleFallbackApplied = true;
        const bgCol = basemapTheme === "light" ? "#F1F5F9" : "#080D12";
        callbacks.onStatus(`External vector basemap unavailable — displaying local KGIS boundary, OSM roads & analytical layers on ${basemapTheme} canvas.`);
        map.setStyle({
          version: 8,
          sources: {},
          layers: [{ id: "bg", type: "background", paint: { "background-color": bgCol } }],
        });
        map.once("style.load", () => {
          addDataSourcesAndLayers();
          callbacks.onBuildingsMeasured(0, false);
        });
      }
    });

    return {
      engineName: "MapLibre GL 3D",
      get is3D() { return is3D; },
      updateDataset(newPayload) {
        rebuildSourceData(newPayload);
        for (const m of activeMarkers.values()) m.remove();
        activeMarkers.clear();
        for (const m of clusterMarkers.values()) m.remove();
        clusterMarkers.clear();
        selectedKey = null;
        if (map.getSource("cm-stations-src")) map.getSource("cm-stations-src").setData(stationsGeo);
        if (map.getSource("cm-candidates-src")) map.getSource("cm-candidates-src").setData(candidatesGeo);
        if (map.getSource("cm-grid")) map.getSource("cm-grid").setData(activePayload.grid_geojson);
        if (map.getSource("cm-coverage-circles")) map.getSource("cm-coverage-circles").setData(activePayload.coverage_circles_geojson);
        if (map.getSource("cm-ctx-cells")) {
          const empty = { type: "FeatureCollection", features: [] };
          map.getSource("cm-ctx-cells").setData(empty);
          map.getSource("cm-ctx-circle").setData(empty);
          map.getSource("cm-ctx-links").setData(empty);
        }
        syncHtmlMarkers();
      },
      setLayerVisibility(layerState) {
        currentLayerState = { ...layerState };
        applyVisibility();
        syncHtmlMarkers();
      },
      setThematicOpacity(alpha) {
        const a = Math.max(0.2, Math.min(1.0, Number(alpha) || 0.45));
        currentOpacity = a;
        if (map.getLayer("cm-demand-fill")) map.setPaintProperty("cm-demand-fill", "fill-opacity", a);
        if (map.getLayer("cm-demand-extrusion")) map.setPaintProperty("cm-demand-extrusion", "fill-extrusion-opacity", Math.min(0.9, a + 0.14));
        if (map.getLayer("cm-clusters-fill")) map.setPaintProperty("cm-clusters-fill", "fill-opacity", a * 0.78);
        if (map.getLayer("cm-coverage-cells-fill")) {
          map.setPaintProperty("cm-coverage-cells-fill", "fill-opacity", [
            "case",
            ["!=", ["coalesce", ["get", "newly_covered_by"], ""], ""], Math.min(0.75, a),
            ["==", ["get", "is_covered"], true], a * 0.42,
            a * 0.58,
          ]);
        }
        if (map.getLayer("cm-underserved-fill")) map.setPaintProperty("cm-underserved-fill", "fill-opacity", a * 0.55);
      },
      loadRoads(roadsGeojson) {
        if (!roadsGeojson) return;
        cachedRoadsGeojson = roadsGeojson;
        if (roadsLoaded || !map.getSource("cm-roads")) return;
        roadsLoaded = true;
        map.getSource("cm-roads").setData(roadsGeojson);
      },
      setSelected(kind, id) {
        selectedKey = kind && id ? `${kind}:${id}` : null;
        for (const [k, m] of activeMarkers.entries()) {
          m.getElement().classList.toggle("selected", k === selectedKey);
        }
      },
      updateSelectionContext(ctx) {
        lastSelectionContext = ctx || null;
        const empty = { type: "FeatureCollection", features: [] };
        if (!map.getSource("cm-ctx-cells")) return;
        map.getSource("cm-ctx-cells").setData((ctx && ctx.coveredCells) || empty);
        map.getSource("cm-ctx-circle").setData((ctx && ctx.radiusCircle) || empty);
        map.getSource("cm-ctx-links").setData((ctx && ctx.links) || empty);
      },
      setBasemapTheme(theme) {
        const nextTheme = theme === "dark" ? "dark" : "light";
        if (nextTheme === basemapTheme) return;
        basemapTheme = nextTheme;
        styleFallbackApplied = false;
        const camCenter = map.getCenter();
        const camZoom = map.getZoom();
        const camPitch = map.getPitch();
        const camBearing = map.getBearing();
        for (const m of activeMarkers.values()) m.remove();
        activeMarkers.clear();
        for (const m of clusterMarkers.values()) m.remove();
        clusterMarkers.clear();

        map.setStyle(basemapTheme === "light" ? OFM_LIGHT_STYLE : OFM_DARK_STYLE);
        map.once("style.load", () => {
          addDataSourcesAndLayers();
          map.jumpTo({
            center: [camCenter.lng, camCenter.lat],
            zoom: camZoom,
            pitch: is3D ? camPitch : 0,
            bearing: is3D ? camBearing : 0,
          });
          setTimeout(() => {
            syncHtmlMarkers();
            updateBuildingCount();
          }, 80);
        });
      },
      getBasemapTheme() {
        return basemapTheme;
      },
      flyTo(lon, lat, zoom) {
        map.flyTo({
          center: [lon, lat],
          zoom: Math.max(map.getZoom(), zoom || 14.3),
          pitch: is3D ? Math.max(map.getPitch(), 48) : 0,
          duration: REDUCED_MOTION ? 0 : 750,
          essential: true,
        });
      },
      fitAllStations(paddingOpts) {
        const stns = activePayload.stations || [];
        if (!stns.length) return;
        const lons = stns.map((s) => s.longitude);
        const lats = stns.map((s) => s.latitude);
        const minLo = Math.min(...lons);
        const maxLo = Math.max(...lons);
        const minLa = Math.min(...lats);
        const maxLa = Math.max(...lats);
        const pad = paddingOpts || { top: 64, bottom: 64, left: 64, right: 64 };
        map.fitBounds([[minLo, minLa], [maxLo, maxLa]], {
          padding: pad,
          pitch: is3D ? 34 : 0,
          bearing: 0,
          maxZoom: 13.4,
          duration: REDUCED_MOTION ? 0 : 650,
        });
      },
      getMarkerAudit() {
        return lastMarkerAudit;
      },
      applyLabelCollisionAvoidance,
      resetCamera() {
        if (bounds && bounds.length === 4) {
          map.fitBounds([[bounds[0], bounds[1]], [bounds[2], bounds[3]]], {
            padding: { top: 44, bottom: 44, left: 320, right: 60 },
            pitch: is3D ? DEFAULT_PITCH_3D : 0,
            bearing: is3D ? DEFAULT_BEARING_3D : 0,
            duration: REDUCED_MOTION ? 0 : 650,
          });
        } else {
          map.easeTo({ center, zoom: 12.6, pitch: is3D ? DEFAULT_PITCH_3D : 0, bearing: is3D ? DEFAULT_BEARING_3D : 0, duration: REDUCED_MOTION ? 0 : 650 });
        }
      },
      zoomIn() { map.zoomIn({ duration: REDUCED_MOTION ? 0 : 250 }); },
      zoomOut() { map.zoomOut({ duration: REDUCED_MOTION ? 0 : 250 }); },
      adjustPitch(delta) {
        const next = Math.max(0, Math.min(70, map.getPitch() + delta));
        is3D = next > 5;
        applyVisibility();
        map.easeTo({ pitch: next, duration: REDUCED_MOTION ? 0 : 260 });
      },
      adjustBearing(delta) {
        map.easeTo({ bearing: map.getBearing() + delta, duration: REDUCED_MOTION ? 0 : 260 });
      },
      resetNorth() {
        map.easeTo({ bearing: 0, duration: REDUCED_MOTION ? 0 : 300 });
      },
      set3DMode(enable3D, targetPitch) {
        is3D = Boolean(enable3D);
        applyVisibility();
        map.easeTo({
          pitch: is3D ? targetPitch || DEFAULT_PITCH_3D : 0,
          bearing: is3D ? (map.getBearing() === 0 ? DEFAULT_BEARING_3D : map.getBearing()) : 0,
          duration: REDUCED_MOTION ? 0 : 450,
        });
      },
      getCameraState() {
        const c = map.getCenter();
        return { zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing(), lat: c.lat, lon: c.lng };
      },
      getBuildingCount() { return buildingCount; },
      resize() { map.resize(); },
    };
  }

  // ---------------------------------------------------------------------------
  // BI Detail Drawer Renderer (Stations & Candidates)
  // ---------------------------------------------------------------------------
  function buildStationSummary(st, run, dataMode) {
    const isReal = st.data_origin === "REAL_BEE_SNAPSHOT";
    const isVerifiedReal = st.data_origin === "REAL_VERIFIED";
    const cell = st.geo.cell;
    const radius = st.geo.coverage_radius_km;
    const roadTxt = st.geo.road && st.geo.road.nearest_road_name
      ? `Nearest OSM road (GIS-derived) is ${st.geo.road.nearest_road_name} (${st.geo.road.nearest_road_class}, ${fmtNum(st.geo.road.nearest_road_distance_m, 1)} m away).`
      : "";
    if (isVerifiedReal) {
      const areaTxt = cell ? `${cell.zone_type} cell ${cell.cell_id} (modelled demand score ${fmtNum(cell.demand_score, 1)}/100)` : "Tumakuru study area";
      const rankTxt = `Modelled analytical rank #${st.bi.rank_by_demand_within_radius} of ${st.bi.station_count} verified stations by demand weight within ${radius} km (${fmtNum(st.bi.demand_weight_within_radius, 1)} vs network mean ${fmtNum(st.bi.network_mean_demand_within_radius, 1)}).`;
      const uniqueTxt = st.bi.unique_cells > 0
        ? `Uniquely covers ${st.bi.unique_cells} cell(s) (${fmtNum(st.bi.unique_weight, 1)} modelled demand weight).`
        : `All ${st.bi.cells_within_radius} cells within ${radius} km overlap with at least one peer verified station.`;
      const gapTxt = st.bi.local_uncovered_cells > 0
        ? `Within ${st.bi.local_area_km} km, ${st.bi.local_uncovered_cells} cell(s) remain uncovered.`
        : `No uncovered cells remain within ${st.bi.local_area_km} km.`;
      return `Verified BEE-listed public charging station (${st.basic.operator || "Operator"}, snapshot ${st.basic.source_date || "2025-10-26"}; operational status unverified) in ${areaTxt}. Within ${radius} km, it covers ${st.bi.cells_within_radius} grid cells (${st.bi.high_demand_cells_within_radius} high-demand). ${rankTxt} ${uniqueTxt} ${gapTxt} ${roadTxt} All analytical coverage & demand figures are Modelled / Estimated / Derived from GIS analysis.`;
    }
    if (isReal) {
      const popTxt = cell && cell.population_estimate != null
        ? `containing cell ${cell.cell_id} (WorldPop 2020 est. ${fmtNum(cell.population_estimate, 0)} residents; ${fmtNum(st.geo.population_within_radius, 0)} within ${radius} km)`
        : "Tumkur City Corporation";
      const weightLabel = dataMode === "real_modelled" ? "modelled potential demand proxy (NOT observed sessions)" : "WorldPop 2020 population estimate";
      const uniqueTxt = st.bi.unique_cells > 0
        ? `Uniquely covers ${st.bi.unique_cells} cell(s) within ${radius} km; ${st.bi.shared_cells} additional cell(s) overlap with neighbouring BEE stations.`
        : `All ${st.bi.cells_within_radius} cells within ${radius} km overlap with at least one peer BEE station (0 uniquely covered cells).`;
      const gapTxt = st.bi.local_uncovered_cells > 0
        ? `Within ${st.bi.local_area_km} km, ${st.bi.local_uncovered_cells} cell(s) lie outside the ${radius} km coverage threshold.`
        : `All cells within ${st.bi.local_area_km} km are covered within ${radius} km.`;
      return `BEE-listed municipal station (${st.basic.operator || "Operator"}, snapshot ${st.basic.source_date || "2025-10-26"}; operational status unverified) in ${popTxt}. Covers ${st.bi.cells_within_radius} grid cells within ${radius} km (ranked #${st.bi.rank_by_demand_within_radius}/${st.bi.station_count} by ${weightLabel}). ${uniqueTxt} ${gapTxt} ${roadTxt}`;
    }
    const areaTxt = cell ? `${cell.zone_type} cell ${cell.cell_id} (demand score ${fmtNum(cell.demand_score, 1)}/100)` : "Tumakuru study area";
    const rankTxt = `Ranked #${st.bi.rank_by_demand_within_radius} of ${st.bi.station_count} synthetic stations by demand weight within ${radius} km (${fmtNum(st.bi.demand_weight_within_radius, 1)} vs network mean ${fmtNum(st.bi.network_mean_demand_within_radius, 1)}).`;
    const uniqueTxt = st.bi.unique_cells > 0
      ? `Removing this station would uniquely uncover ${st.bi.unique_cells} cell(s) (${fmtNum(st.bi.unique_weight, 1)} synthetic demand weight, ${fmtNum(st.bi.unique_share_of_network_covered_pct, 2)}% of network covered weight).`
      : `All ${st.bi.cells_within_radius} cells within ${radius} km are also covered by at least one neighbouring station (0 uniquely covered cells).`;
    const gapTxt = st.bi.local_uncovered_cells > 0
      ? `Within ${st.bi.local_area_km} km, ${st.bi.local_uncovered_cells} cell(s) remain uncovered (${fmtNum(st.bi.local_uncovered_weight, 1)} synthetic demand weight).`
      : `No uncovered cells remain within ${st.bi.local_area_km} km.`;
    const runNote = run ? ` Derived from run ${run.run_id} (${run.distance_method}, ${radius} km threshold; SYNTHETIC demand proxy, not measured sessions).` : "";
    return `This synthetic station is located in ${areaTxt}. Within the configured ${radius} km analysis radius, it covers ${st.bi.cells_within_radius} grid cells (${st.bi.high_demand_cells_within_radius} high-demand). ${rankTxt} ${uniqueTxt} ${gapTxt} ${roadTxt}${runNote}`;
  }

  function buildCandidateSummary(ca, run) {
    const cell = ca.geo.cell;
    const areaTxt = cell ? `${cell.zone_type} cell ${cell.cell_id} (demand score ${fmtNum(cell.demand_score, 1)}/100)` : "Tumakuru study area";
    const radius = ca.geo.coverage_radius_km;
    const optTxt = ca.optimization && ca.optimization.selected
      ? `Selected by the MCLP optimizer (p=${run ? run.station_budget_p : 3}): removing it from the optimal set uniquely loses ${ca.optimization.marginal_removal_loss_cells} cells (${fmtNum(ca.optimization.marginal_removal_loss_weight, 1)} synthetic demand weight).`
      : `Not selected in the current p=${run ? run.station_budget_p : 3} MCLP run; standalone placement would reach ${ca.bi.baseline_uncovered_cells_within_radius} currently uncovered cells (${fmtNum(ca.bi.baseline_uncovered_weight_within_radius, 1)} demand weight).`;
    return `Proposed hypothetical candidate in ${areaTxt}. Nearest existing synthetic station is ${ca.geo.nearest_station_id} (${fmtNum(ca.geo.nearest_station_distance_km, 2)} km away). Within ${radius} km lie ${ca.bi.cells_within_radius} grid cells. ${optTxt} Land & grid interconnection feasibility are UNKNOWN; this is not an operational charger.`;
  }

  function renderDistanceBandsChart(bands, radiusKm, metricLabel) {
    const maxW = Math.max(1, ...bands.map((b) => (b.weight || 0)));
    const rows = bands
      .map((b) => {
        const covPct = ((b.covered_weight || 0) / maxW) * 100;
        const uncovPct = ((b.uncovered_weight || 0) / maxW) * 100;
        const inRadius = b.band.startsWith("0–") || b.band.startsWith("0.5–") || b.band.startsWith("1–") || b.band.startsWith("1.5–");
        return `
          <div class="bar-row">
            <span style="color:${inRadius ? "var(--cyan)" : "var(--text-secondary)"};font-family:var(--font-mono);font-size:10px;">${esc(b.band)}</span>
            <div class="bar-track" title="${esc(b.band)}: ${b.cells} cells · Covered ${fmtNum(b.covered_weight, 1)} / Uncovered ${fmtNum(b.uncovered_weight, 1)}">
              <div class="bar-fill-cov" style="width:${covPct.toFixed(1)}%"></div>
              <div class="bar-fill-uncov" style="width:${uncovPct.toFixed(1)}%"></div>
            </div>
            <span class="bar-val">${fmtNum(b.weight, 0)}</span>
          </div>`;
      })
      .join("");
    return `
      <div class="chart-wrap">
        ${rows}
        <div class="chart-caption">
          <span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:var(--teal);vertical-align:middle;margin-right:4px;"></span>Covered &nbsp;
          <span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:var(--coral);vertical-align:middle;margin-right:4px;"></span>Uncovered &nbsp;·&nbsp;
          Radius: ${radiusKm} km (${esc(metricLabel || "SYNTHETIC demand score sum")})
        </div>
      </div>`;
  }

  function renderCoverageContributionChart(st) {
    const totalR = Math.max(1, st.bi.demand_weight_within_radius || 0);
    const uniqPct = ((st.bi.unique_weight || 0) / totalR) * 100;
    const sharedPct = 100 - uniqPct;
    const meanW = st.bi.network_mean_demand_within_radius || 1;
    const maxRef = Math.max(totalR, meanW, 1);
    return `
      <div class="chart-wrap">
        <div style="font-size:10.5px;color:var(--text-secondary);margin-bottom:4px;">Within ${st.geo.coverage_radius_km} km: Unique vs Shared Demand Weight</div>
        <div class="bar-track" style="height:14px;margin-bottom:6px;">
          <div style="width:${uniqPct.toFixed(1)}%;background:var(--teal);" title="Unique: ${fmtNum(st.bi.unique_weight, 1)}"></div>
          <div style="width:${sharedPct.toFixed(1)}%;background:rgba(0,217,255,0.45);" title="Shared: ${fmtNum(st.bi.shared_weight, 1)}"></div>
        </div>
        <div style="display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:10px;color:var(--text-secondary);margin-bottom:10px;">
          <span>Unique: <b style="color:var(--teal);">${st.bi.unique_cells} cells (${fmtNum(st.bi.unique_weight, 1)})</b></span>
          <span>Shared: <b style="color:var(--cyan);">${st.bi.shared_cells} cells (${fmtNum(st.bi.shared_weight, 1)})</b></span>
        </div>
        <div style="font-size:10.5px;color:var(--text-secondary);margin-bottom:4px;">Station vs Network Mean (Demand Weight in ${st.geo.coverage_radius_km} km)</div>
        <div class="bar-row">
          <span style="font-family:var(--font-mono);font-size:10px;color:var(--cyan);">This Stn</span>
          <div class="bar-track"><div class="bar-fill-cov" style="width:${((totalR / maxRef) * 100).toFixed(1)}%"></div></div>
          <span class="bar-val">${fmtNum(totalR, 0)}</span>
        </div>
        <div class="bar-row">
          <span style="font-family:var(--font-mono);font-size:10px;color:var(--text-muted);">Net Mean</span>
          <div class="bar-track"><div style="width:${((meanW / maxRef) * 100).toFixed(1)}%;background:#64748b;height:100%;"></div></div>
          <span class="bar-val">${fmtNum(meanW, 0)}</span>
        </div>
      </div>`;
  }

  function renderDetailPanel(item, payload, onSelectStation, onClose) {
    const head = document.getElementById("detailHead");
    const body = document.getElementById("detailBody");
    const na = payload.not_available_label || "Not available in current dataset";
    const dataMode = payload.data_mode || "synthetic";
    const isReal = item.data_origin === "REAL_BEE_SNAPSHOT";
    const kv = (k, v, cls = "") =>
      `<div class="kv-item"><div class="kv-k">${esc(k)}</div><div class="kv-v ${v == null ? "na" : cls}">${esc(v == null ? na : v)}</div></div>`;

    if (item.kind === "existing") {
      const road = item.geo.road || {};
      const cell = item.geo.cell || {};
      const isVerifiedReal = item.data_origin === "REAL_VERIFIED";
      const isAnyReal = isReal || isVerifiedReal;
      const weightCaption = isReal
        ? dataMode === "real_modelled"
          ? "MODELLED POTENTIAL EV DEMAND — NOT OBSERVED SESSIONS"
          : "WorldPop 2020 Population Estimate (Context)"
        : "Modelled / Estimated demand score sum";
      const statusBadge = isAnyReal
        ? item.basic.operational_status_verified
          ? '<span class="badge badge-teal">VERIFIED OPERATIONAL</span>'
          : '<span class="badge badge-warn">BEE-LISTED · STATUS UNVERIFIED</span>'
        : item.basic.operational_status_verified
        ? '<span class="badge badge-teal">VERIFIED OPERATIONAL</span>'
        : '<span class="badge badge-warn">SIMULATED / UNVERIFIED</span>';

      head.innerHTML = `
        <div class="detail-head-top">
          <div>
            <div class="detail-id">${esc(item.id)}</div>
            <h2 class="detail-name">${esc(item.name || item.id)}</h2>
            <div class="badge-row">
              <span class="badge ${isAnyReal ? "badge-bee" : "badge-modelled"}">${isAnyReal ? "BEE-LISTED" : `EXISTING · ${esc(item.data_origin)}`}</span>
              ${statusBadge}
              <span class="badge badge-gis">RANK #${item.bi.rank_by_demand_within_radius}/${item.bi.station_count}</span>
            </div>
          </div>
          <button class="close-btn" id="btnCloseDetail" type="button" aria-label="Close station panel">×</button>
        </div>`;

      const nearbyHtml = (item.nearby_stations || [])
        .map(
          (ns) => `
            <button class="nearby-btn" type="button" data-select-kind="existing" data-select-id="${esc(ns.station_id)}">
              <div>
                <div class="nearby-btn-title">${esc(ns.station_id)} · ${esc(ns.operator || ns.charger_type || "")} ${ns.power_kw != null ? `${fmtNum(ns.power_kw, 1)} kW` : ""}</div>
                <div class="nearby-btn-sub">${ns.overlapping_cells} overlapping cells ${ns.within_radius ? "· within 2 km radius" : ""}</div>
              </div>
              <div class="nearby-dist">${fmtNum(ns.distance_km, 2)} km →</div>
            </button>`
        )
        .join("");

      const neighChips = (item.geo.neighbour_cells || [])
        .map((nc) => {
          const val = nc.demand_score != null ? fmtNum(nc.demand_score, 0) : nc.population_estimate != null ? `${fmtNum(nc.population_estimate, 0)} pop` : "";
          return `<span class="chip ${nc.demand_category && String(nc.demand_category).startsWith("High") ? "high" : nc.is_covered ? "cov" : ""}">${esc(nc.cell_id.replace("TMK_500_", ""))} (${esc(val)})</span>`;
        })
        .join("");

      const gapsHtml = (item.bi.local_gap_cells || []).length
        ? item.bi.local_gap_cells
            .map((g) => `<span class="chip high">#${g.gap_rank} ${esc(g.cell_id.replace("TMK_500_", ""))} · ${fmtNum(g.demand_score, 0)} (${fmtNum(g.distance_km, 2)} km)</span>`)
            .join("")
        : `<span class="kv-v na">No uncovered cells within ${item.bi.local_area_km} km.</span>`;

      const dupNotesHtml = isReal && item.basic.duplicate_review_notes && item.basic.duplicate_review_notes.length
        ? `<div class="chart-caption" style="margin-top:8px;color:#fde68a;border:1px solid rgba(245,183,66,0.35);padding:6px 8px;border-radius:6px;background:rgba(245,183,66,0.08);">
            <strong>Duplicate Review Flag (Preserved):</strong> ${item.basic.duplicate_review_notes
              .map((n) => `${esc(n.record_a_id)} (${esc(n.operator_a)}) ↔ ${esc(n.record_b_id)} (${esc(n.operator_b)}), ${n.distance_m} m — ${esc(n.review_reason)}`)
              .join("; ")}
           </div>`
        : "";

      const quirkHtml = isReal && item.basic.district_label_quirk
        ? `<div class="chart-caption" style="margin-top:6px;color:var(--text-secondary);"><strong>Source Note:</strong> ${esc(item.basic.district_label_quirk)}</div>`
        : "";

      const biSubtitle = isReal
        ? dataMode === "real_modelled"
          ? "Spatial BI · Modelled Potential Proxy (Not Observed)"
          : "Spatial BI · WorldPop 2020 & Real Coverage"
        : "Modelled / Estimated / Derived from GIS analysis";

      const wtTileLabel = isReal
        ? dataMode === "real_modelled"
          ? "Proxy Wt (2 km)"
          : "Pop. in 2 km"
        : `Est. Demand Wt (${item.geo.coverage_radius_km} km)`;

      body.innerHTML = `
        <div class="summary-prose">${esc(buildStationSummary(item, payload.run, dataMode))}</div>

        <section class="detail-card">
          <div class="detail-card-title">1. Station Identity <span class="sub">Factual Source Record</span></div>
          <div class="kv-grid">
            <div class="kv-item full"><div class="kv-k">Station Name</div><div class="kv-v">${esc(item.name || item.id)}</div></div>
            <div class="kv-item full"><div class="kv-k">Full Source Address</div><div class="kv-v">${esc(item.basic.address || na)}</div></div>
            ${kv("Operator", item.basic.operator)}
            ${kv("Station ID", item.id, "mono")}
          </div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">2. Charger Details <span class="sub">Factual Source Record</span></div>
          <div class="kv-grid">
            ${kv("Power Rating", item.infrastructure.power_kw != null ? `${item.infrastructure.power_kw} kW${item.infrastructure.charger_current_type ? ` (${item.infrastructure.charger_current_type})` : ""}` : null, "mono")}
            ${kv("Connector Type", item.infrastructure.connector_types)}
            ${kv("Charging Points", item.infrastructure.charging_units != null ? `${item.infrastructure.charging_units} point(s)` : null, "mono")}
            ${kv("Access Classification", item.basic.public_private)}
          </div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">3. Location Details <span class="sub">Verified Coords &amp; GIS Road Linkage</span></div>
          <div class="kv-grid">
            ${kv("Latitude", item.latitude.toFixed(6), "mono")}
            ${kv("Longitude", item.longitude.toFixed(6), "mono")}
            ${kv("Locality", item.basic.locality || "Tumakuru")}
            ${kv("Study-Area Grid Cell", cell.cell_id, "mono")}
            ${kv("Nearest OSM Road", road.nearest_road_name ? `${road.nearest_road_name} (${road.nearest_road_class || "road"})` : null)}
            ${kv("Road Distance (GIS-derived estimate)", road.nearest_road_distance_m != null ? `${fmtNum(road.nearest_road_distance_m, 1)} m (estimated)` : null, "mono")}
          </div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">4. Verification Information <span class="sub">Provenance &amp; Status</span></div>
          <div class="kv-grid">
            ${kv("Listing Status", "BEE-listed location")}
            ${kv("Operational Status", item.basic.operational_status_verified ? "Verified operational" : "Not verified")}
            ${kv("Real-Time Availability", item.infrastructure.availability || "Not available")}
            ${kv("Observed Sessions / kWh", item.infrastructure.observed_sessions || "Not available")}
            <div class="kv-item full"><div class="kv-k">Source Name</div><div class="kv-v">${esc(item.basic.source_name || "Bureau of Energy Efficiency (BEE)")}</div></div>
            ${kv("BEE Snapshot Date", item.basic.source_date || "2025-10-26", "mono")}
            ${kv("Verification Date", item.basic.verification_date || "2026-11-29", "mono")}
            ${isAnyReal && item.basic.source_url ? `<div class="kv-item full"><div class="kv-k">Source URL</div><div class="kv-v"><a href="${esc(item.basic.source_url)}" target="_blank" rel="noopener noreferrer" style="color:#15803d;font-weight:600;text-decoration:underline;">${esc(item.basic.source_url)}</a></div></div>` : ""}
          </div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">5. Analytical Information <span class="sub">Modelled / Estimated / Derived from GIS analysis</span></div>
          <div class="kpi-grid">
            <div class="kpi-tile"><div class="kpi-tile-val">${item.bi.cells_within_radius}</div><div class="kpi-tile-lbl">Covered Cells (${item.geo.coverage_radius_km} km)</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${fmtNum(item.bi.demand_weight_within_radius, 0)}</div><div class="kpi-tile-lbl">${esc(wtTileLabel)}</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${item.bi.unique_cells}</div><div class="kpi-tile-lbl">Uniquely Covered</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${item.bi.local_underserved_cells ?? "N/A"}</div><div class="kpi-tile-lbl">Local Uncovered (${item.bi.local_area_km} km)</div></div>
          </div>
          ${dupNotesHtml}
          ${quirkHtml}
        </section>

        <details class="detail-expand">
          <summary><span>Coverage Contribution &amp; Distance Bands (GIS Estimate)</span><span>▾</span></summary>
          <div class="detail-expand-body">
            <div style="margin-bottom:12px;">
              <div class="kv-k" style="margin-bottom:6px;">Coverage Contribution (Unique vs Overlapping)</div>
              ${renderCoverageContributionChart(item)}
            </div>
            <div>
              <div class="kv-k" style="margin-bottom:6px;">Local Distance-Band Profile</div>
              ${renderDistanceBandsChart(item.bi.distance_bands || [], item.geo.coverage_radius_km, weightCaption)}
            </div>
          </div>
        </details>

        <details class="detail-expand">
          <summary><span>Nearby Station Comparison &amp; Grid Cells</span><span>▾</span></summary>
          <div class="detail-expand-body">
            <div class="kv-k" style="margin-bottom:6px;">Nearby Stations (Click to Inspect)</div>
            <div class="nearby-list">${nearbyHtml}</div>
            <div class="kv-k" style="margin:10px 0 4px;">Adjacent Grid Cells (8-neighbour)</div>
            <div class="chip-list">${neighChips}</div>
            <div class="kv-k" style="margin:10px 0 4px;">Top Local Uncovered Gaps (within ${item.bi.local_area_km} km)</div>
            <div class="chip-list">${gapsHtml}</div>
          </div>
        </details>`;
    } else {
      // Candidate Location BI Detail View
      const cell = item.geo.cell || {};
      const road = item.geo.road || {};
      const opt = item.optimization || {};
      head.innerHTML = `
        <div class="detail-head-top">
          <div>
            <div class="detail-id">${esc(item.id)}</div>
            <h2 class="detail-name">${esc(item.site_type || item.id)}</h2>
            <div class="badge-row">
              <span class="badge badge-teal">PROPOSED CANDIDATE · ${esc(item.data_origin)}</span>
              ${opt.selected ? '<span class="badge badge-opt">MCLP OPTIMIZER SELECTED</span>' : '<span class="badge badge-warn">NOT SELECTED IN CURRENT RUN</span>'}
            </div>
          </div>
          <button class="close-btn" id="btnCloseDetail" type="button" aria-label="Close candidate panel">×</button>
        </div>`;

      body.innerHTML = `
        <div class="summary-prose">${esc(buildCandidateSummary(item, payload.run))}</div>

        <section class="detail-card">
          <div class="detail-card-title">Proposed Placement Impact <span class="sub">Calculated · Not Operational</span></div>
          <div class="kpi-grid">
            <div class="kpi-tile"><div class="kpi-tile-val teal">${item.bi.baseline_uncovered_cells_within_radius}</div><div class="kpi-tile-lbl">Newly Coverable Cells</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val gold">${fmtNum(item.bi.baseline_uncovered_weight_within_radius, 0)}</div><div class="kpi-tile-lbl">Newly Coverable Wt</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${fmtNum(item.geo.nearest_station_distance_km, 2)} km</div><div class="kpi-tile-lbl">To Nearest Stn</div></div>
          </div>
          ${opt.selected ? `<div class="chart-caption" style="margin-top:8px;color:#fde68a;">Optimal set marginal removal loss: ${opt.marginal_removal_loss_cells} cells (${fmtNum(opt.marginal_removal_loss_weight, 1)} demand weight), ${opt.overlap_with_co_selected_cells} overlap cells with co-selected candidates.</div>` : ""}
        </section>

        <section class="detail-card">
          <div class="detail-card-title">Local Demand Profile Around Candidate <span class="sub">By distance band</span></div>
          ${renderDistanceBandsChart(item.bi.distance_bands || [], item.geo.coverage_radius_km)}
        </section>

        <section class="detail-card">
          <div class="detail-card-title">Candidate Site Metadata &amp; Feasibility</div>
          <div class="kv-grid">
            ${kv("Candidate ID", item.id, "mono")}
            ${kv("Site Type (SYNTHETIC)", item.site_type)}
            ${kv("Latitude", item.latitude.toFixed(6), "mono")}
            ${kv("Longitude", item.longitude.toFixed(6), "mono")}
            ${kv("Land Feasibility", item.land_feasibility || "UNKNOWN")}
            ${kv("Grid Feasibility", item.grid_feasibility || "UNKNOWN")}
            ${kv("Grid Cell", cell.cell_id, "mono")}
            ${kv("Nearest Existing Stn", item.geo.nearest_station_id ? `${item.geo.nearest_station_id} (${fmtNum(item.geo.nearest_station_distance_km, 2)} km)` : null, "mono")}
            ${kv("Nearest OSM Road", road.nearest_road_name ? `${road.nearest_road_name} (${road.nearest_road_class}, ${fmtNum(road.nearest_road_distance_m, 1)} m)` : null)}
            ${kv("Generation Method", item.generation_method)}
          </div>
        </section>`;
    }

    const closeBtn = document.getElementById("btnCloseDetail");
    if (closeBtn) closeBtn.addEventListener("click", onClose);
    body.querySelectorAll("[data-select-id]").forEach((btn) => {
      btn.addEventListener("click", () => onSelectStation(btn.dataset.selectKind, btn.dataset.selectId));
    });
  }

  // ---------------------------------------------------------------------------
  // Main Application Bootstrap
  // ---------------------------------------------------------------------------
  async function boot() {
    const banner = document.getElementById("statusBanner");
    const bannerText = document.getElementById("statusBannerText");
    const showStatus = (msg) => {
      if (!msg) {
        banner.hidden = true;
        return;
      }
      bannerText.textContent = msg;
      banner.hidden = false;
    };

    const urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get("embed") === "1") {
      document.querySelectorAll(".topbar-actions .pill-link").forEach((el) => {
        el.style.display = "none";
      });
    }

    const apiParams = new URLSearchParams();
    ["p", "radius", "min_sep", "k", "cmode", "calgo"].forEach((key) => {
      const v = urlParams.get(key);
      if (v !== null && v !== "") apiParams.set(key, v);
    });
    const apiUrl = apiParams.toString() ? `/api/map3d-data?${apiParams.toString()}` : "/api/map3d-data";

    const resp = await fetch(apiUrl);
    if (!resp.ok) {
      showStatus(`Failed to load 3D map dataset (HTTP ${resp.status}).`);
      return;
    }
    const rawPayload = await resp.json();
    const datasets = {
      real_locations: (rawPayload.modes && rawPayload.modes.real_locations) || rawPayload,
      real_modelled: (rawPayload.modes && rawPayload.modes.real_modelled) || rawPayload,
      synthetic: rawPayload,
    };

    const reqDataMode = urlParams.get("mode");
    const initialDataMode =
      reqDataMode && datasets[reqDataMode]
        ? reqDataMode
        : rawPayload.default_mode && datasets[rawPayload.default_mode]
        ? rawPayload.default_mode
        : "synthetic";

    let payload = datasets[initialDataMode];
    let gridById = new Map();
    let circleById = new Map();
    let stationById = new Map();
    let candidateById = new Map();

    function rebuildLookups(p) {
      gridById = new Map((p.grid_geojson && p.grid_geojson.features ? p.grid_geojson.features : []).map((f) => [f.properties.cell_id, f]));
      circleById = new Map((p.coverage_circles_geojson && p.coverage_circles_geojson.features ? p.coverage_circles_geojson.features : []).map((f) => [f.properties.id, f]));
      stationById = new Map((p.stations || []).map((s) => [s.id, s]));
      candidateById = new Map((p.candidates || []).map((c) => [c.id, c]));
    }
    rebuildLookups(payload);

    const jumpSel = document.getElementById("stationJumpSelect");

    function renderDataModeChrome() {
      const dm = payload.data_mode || "synthetic";
      const isReal = dm !== "synthetic";
      const areaSqkm = payload.study_area && payload.study_area.area_sqkm ? Number(payload.study_area.area_sqkm).toFixed(2) : "64.12";
      const totalCells = payload.run ? payload.run.total_cells : 315;
      const metaEl = document.getElementById("studyAreaMeta");
      if (metaEl) {
        metaEl.textContent = `Tumakuru City Corporation · ${areaSqkm} km² · ${totalCells} grid cells · ${payload.stations.length} BEE-listed locations · ${payload.candidates.length} modelled candidate sites`;
      }
      const dirBtnLbl = document.getElementById("btnStationDirLabel");
      if (dirBtnLbl) dirBtnLbl.textContent = `Stations (${payload.stations.length})`;
      const dirTitle = document.getElementById("stationDirTitle");
      if (dirTitle) dirTitle.textContent = `Stations (${payload.stations.length})`;

      document.getElementById("runIdBadge").textContent = payload.run ? String(payload.run.run_id || "").slice(-14) : "No Run";

      const pill = document.getElementById("dataProvenancePill");
      if (pill) {
        pill.textContent = "BEE-listed locations · Operational status unverified";
        pill.className = `datamode-pill mode-${dm}`;
      }
      document.querySelectorAll(".datamode-btn").forEach((b) => {
        const active = b.dataset.datamode === dm;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });

      // Network Snapshot KPIs
      const snapEl = document.getElementById("networkSummaryStrip");
      snapEl.innerHTML = `
        <div class="mini-kpi"><div class="mini-kpi-val">${payload.stations.length}</div><div class="mini-kpi-lbl">BEE-Listed</div></div>
        <div class="mini-kpi"><div class="mini-kpi-val">${payload.candidates.length}</div><div class="mini-kpi-lbl">Modelled Sites</div></div>
        <div class="mini-kpi"><div class="mini-kpi-val">${payload.run ? `${payload.run.demand_weighted_coverage_pct}%` : "N/A"}</div><div class="mini-kpi-lbl">Modelled Cov.</div></div>
        <div class="mini-kpi"><div class="mini-kpi-val">${payload.run ? payload.run.underserved_cells : "N/A"}</div><div class="mini-kpi-lbl">Uncovered Cells</div></div>`;

      // Repopulate Jump-to-Station dropdown
      jumpSel.innerHTML = `<option value="">Quick jump (all stations &amp; candidates)…</option>`;
      const grpStn = document.createElement("optgroup");
      grpStn.label = `BEE-Listed Stations (${payload.stations.length})`;
      payload.stations.forEach((s) => {
        const opt = document.createElement("option");
        opt.value = `existing:${s.id}`;
        const pwr = s.infrastructure && s.infrastructure.power_kw != null ? `${s.infrastructure.power_kw} kW` : "";
        opt.textContent = `${s.name || s.id}${pwr ? ` · ${pwr}` : ""}`;
        grpStn.appendChild(opt);
      });
      jumpSel.appendChild(grpStn);

      const optCands = (payload.candidates || []).filter((c) => c.optimizer_selected);
      const otherCands = (payload.candidates || []).filter((c) => !c.optimizer_selected);
      if (optCands.length) {
        const grpOpt = document.createElement("optgroup");
        grpOpt.label = `Optimizer Selected Candidates (${optCands.length})`;
        optCands.forEach((c) => {
          const opt = document.createElement("option");
          opt.value = `candidate:${c.id}`;
          opt.textContent = `[OPT] ${c.id} · +${c.bi.baseline_uncovered_cells_within_radius} cells`;
          grpOpt.appendChild(opt);
        });
        jumpSel.appendChild(grpOpt);
      }
      if (otherCands.length) {
        const grpCand = document.createElement("optgroup");
        grpCand.label = `Proposed Candidates (${otherCands.length})`;
        otherCands.forEach((c) => {
          const opt = document.createElement("option");
          opt.value = `candidate:${c.id}`;
          opt.textContent = `${c.id} · ${c.feasibility_class || c.site_type || ""}`;
          grpCand.appendChild(opt);
        });
        jumpSel.appendChild(grpCand);
      }

      // Provenance panel
      const prov = document.getElementById("provenanceBox");
      if (dm === "real_locations") {
        const snap = payload.snapshot || {};
        prov.innerHTML =
          `<strong>Mode A — Real Locations:</strong> ${payload.stations.length} validated BEE municipal stations (${snap.snapshot_date || "2025-10-26"}; operational status unverified), KGIS Boundary, 500 m EPSG:32643 Grid, OSM Roads (ODbL).<br>` +
          `<strong>Strictly Excluded:</strong> Synthetic stations, synthetic candidates, and modelled demand proxies.`;
      } else if (dm === "real_modelled") {
        prov.innerHTML =
          `<strong>Mode B — Real Data + Modelled Demand:</strong> ${payload.stations.length} validated BEE municipal stations + WorldPop 2020 population (CC BY 4.0) + OSM road density (ODbL).<br>` +
          `<strong>MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS.</strong> Synthetic stations and synthetic optimization are excluded.`;
      } else {
        prov.innerHTML =
          `<strong>Verified Existing + Modelled Demand:</strong> ${payload.stations.length} verified BEE municipal stations (2025-10-26 snapshot; operational status unverified), ${payload.candidates.length} modelled candidate sites, and modelled/synthetic demand scores (Seed ${payload.scenario ? payload.scenario.random_seed : "42"}) for clustering, coverage &amp; MCLP optimization.`;
      }
    }

    // Application state
    const state = {
      dataMode: initialDataMode,
      mode: "infrastructure",
      layers: { ...MODE_PRESETS.infrastructure.layers },
      selected: null,
      roadsData: null,
      roadsPromise: null,
      buildingsMeasured: false,
      buildingCount: 0,
    };

    const tooltip = document.getElementById("mapTooltip");
    const detailDrawer = document.getElementById("detailDrawer");
    const modeSummaryCard = document.getElementById("modeSummaryCard");
    const leftDrawer = document.getElementById("leftDrawer");

    // On mobile, start with left drawer collapsed so the map is unobstructed
    if (window.innerWidth <= 780) {
      leftDrawer.classList.add("collapsed");
      document.getElementById("btnToggleLayers").classList.remove("active");
      document.getElementById("btnToggleLayers").setAttribute("aria-expanded", "false");
    }

    // Engine selection: WebGL MapLibre 3D or automatic Leaflet 2D fallback
    const force2D = urlParams.get("fallback") === "2d";
    const use3D = !force2D && supportsWebGL() && Boolean(window.maplibregl);

    const callbacks = {
      clusterColors: CLUSTER_COLORS,
      buildMarkerHTML,
      onStatus: showStatus,
      onSelect: (kind, id) => selectFeature(kind, id, true),
      onSelectCell: (cellId) => selectCell(cellId, false),
      onCameraChange: (cam) => {
        document.getElementById("hudZoom").textContent = cam.zoom.toFixed(1);
        document.getElementById("hudPitch").textContent = `${Math.round(cam.pitch)}°`;
        document.getElementById("hudBearing").textContent = `${Math.round(cam.bearing)}°`;
      },
      onBuildingsMeasured: (count, hasSource) => {
        state.buildingsMeasured = true;
        state.buildingCount = count;
        const el = document.getElementById("hudBuildings");
        el.textContent = hasSource ? (count > 0 ? `${count} OSM` : "0 in view") : "Unavailable";
      },
      onHoverTooltip: (pt, html) => {
        if (!pt || !html) {
          tooltip.hidden = true;
          return;
        }
        tooltip.innerHTML = html;
        tooltip.hidden = false;
        const maxX = window.innerWidth - 280;
        tooltip.style.left = `${Math.min(pt.x + 14, maxX)}px`;
        tooltip.style.top = `${Math.max(pt.y - 12, 8)}px`;
      },
    };

    const viewportEl = document.getElementById("mapViewport");
    let adapter;
    if (use3D) {
      adapter = createMapLibreAdapter(viewportEl, payload, callbacks);
    } else {
      adapter = window.ChargeMapFallback2D.createFallback2DAdapter(viewportEl, payload, callbacks);
      showStatus(
        force2D
          ? "2D Fallback Mode active (?fallback=2d) — Displaying Leaflet 2D engine with identical EV symbols and BI analytics."
          : "WebGL unavailable on this browser — Automatically switched to Leaflet 2D fallback engine."
      );
      document.getElementById("btnView3D").disabled = true;
      document.getElementById("btnView3D").textContent = "2D";
      document.getElementById("hudBuildingsWrap").style.display = "none";
    }
    document.getElementById("hudEngine").textContent = adapter.engineName;

    // Lazy-load roads when enabled
    async function ensureRoadsLoaded() {
      if (state.roadsData) {
        adapter.loadRoads(state.roadsData);
        return;
      }
      if (!state.roadsPromise) {
        state.roadsPromise = fetch("/api/map3d-roads")
          .then((r) => (r.ok ? r.json() : null))
          .catch(() => null);
      }
      state.roadsData = await state.roadsPromise;
      if (state.roadsData) adapter.loadRoads(state.roadsData);
    }

    function updateLayerGroupCounts() {
      const list = document.getElementById("layerControlList");
      if (!list) return;
      const badges = list.querySelectorAll(".layer-group-cnt[data-group-id]");
      badges.forEach((badge) => {
        const gid = badge.getAttribute("data-group-id");
        const defs = LAYER_DEFS.filter((d) => d.group === gid);
        const activeCnt = defs.filter((d) => state.layers[d.key] && payload.availability[d.availKey]).length;
        badge.textContent = `${activeCnt}/${defs.length}`;
      });
    }

    // Render Grouped Layer Controls (5 semantic groups + thematic conflict resolution + opacity slider)
    function renderLayerControls() {
      const list = document.getElementById("layerControlList");
      list.innerHTML = "";
      const dm = state.dataMode;
      const isReal = dm !== "synthetic";

      LAYER_GROUPS.forEach((grp) => {
        const defs = LAYER_DEFS.filter((d) => d.group === grp.id);
        if (!defs.length) return;
        const details = document.createElement("details");
        details.className = "layer-group";
        details.open = true;
        const activeCnt = defs.filter((d) => state.layers[d.key] && payload.availability[d.availKey]).length;
        details.innerHTML = `<summary class="layer-group-head"><span>${esc(grp.title)}</span><span class="layer-group-cnt" data-group-id="${esc(grp.id)}">${activeCnt}/${defs.length}</span></summary>`;
        const body = document.createElement("div");
        body.className = "layer-group-body";

        defs.forEach((def) => {
          const available = Boolean(payload.availability[def.availKey]) && (def.key !== "buildings" || use3D);
          const tagCls = def.tagCls || "calc";
          const row = document.createElement("label");
          row.className = `layer-row ${available ? "" : "disabled"}`;
          row.innerHTML = `
            <span class="layer-row-left">
              <input type="checkbox" data-layer="${def.key}" ${state.layers[def.key] && available ? "checked" : ""} ${available ? "" : "disabled"} />
              <span class="layer-label-wrap">
                <span class="layer-name">${esc(def.label)}</span>
                ${def.desc ? `<span class="layer-desc">${esc(def.desc)}</span>` : ""}
              </span>
            </span>
            <span class="layer-tag ${tagCls}">${esc(def.tag)}</span>`;
          const cb = row.querySelector("input");
          cb.addEventListener("change", async () => {
            state.layers[def.key] = cb.checked;
            // Intelligent thematic compatibility: prevent conflicting choropleths from obscuring each other
            if (cb.checked && THEMATIC_EXCLUSIVE.includes(def.key)) {
              THEMATIC_EXCLUSIVE.forEach((other) => {
                if (other !== def.key) state.layers[other] = false;
              });
              renderLayerControls();
            }
            if (def.key === "roads" && cb.checked) await ensureRoadsLoaded();
            updateLayerGroupCounts();
            adapter.setLayerVisibility(state.layers);
            renderLegend();
          });
          body.appendChild(row);
        });
        details.appendChild(body);
        list.appendChild(details);
      });

      // Thematic layer opacity slider (updates paint properties without remounting map)
      const opWrap = document.createElement("div");
      opWrap.className = "opacity-ctrl";
      const curOp = state.thematicOpacity != null ? state.thematicOpacity : 0.45;
      opWrap.innerHTML = `
        <div class="opacity-head"><span>Thematic Opacity</span><span id="thematicOpacityVal">${Math.round(curOp * 100)}%</span></div>
        <input id="thematicOpacitySlider" type="range" min="0.2" max="1" step="0.05" value="${curOp}" aria-label="Thematic layer opacity" />`;
      const slider = opWrap.querySelector("input");
      slider.addEventListener("input", () => {
        state.thematicOpacity = Number(slider.value);
        const valEl = document.getElementById("thematicOpacityVal");
        if (valEl) valEl.textContent = `${Math.round(state.thematicOpacity * 100)}%`;
        if (typeof adapter.setThematicOpacity === "function") {
          adapter.setThematicOpacity(state.thematicOpacity);
        }
      });
      list.appendChild(opWrap);
    }

    // Dynamic Legend based on active layers & clear provenance
    function renderLegend() {
      const box = document.getElementById("legendBox");
      const items = [];
      if (state.layers.stations) {
        items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("existing")}</span><span>BEE-listed location · Operational status unverified <span class="badge badge-bee" style="margin-left:4px;">BEE-LISTED</span></span></div>`);
      }
      if (state.layers.candidates && payload.availability.candidates) {
        items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("candidate")}</span><span>Modelled candidate location · Synthetic demonstration data <span class="badge badge-modelled" style="margin-left:4px;">MODELLED</span></span></div>`);
        if (payload.availability.optimization) {
          items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("optimized")}</span><span>MCLP Optimizer-Selected Candidate</span></div>`);
        }
      }
      if (state.layers.demand && payload.availability.demand) {
        items.push(`<div><div style="font-size:11px;font-weight:600;margin-bottom:4px;">Estimated EV demand · Synthetic demonstration data (0–100)</div><div class="legend-gradient"></div><div class="legend-scale"><span>0 Low</span><span>35 Med</span><span>65 High</span><span>100</span></div></div>`);
      }
      if (state.layers.clusters && payload.run && payload.run.clusters && payload.run.clusters.length) {
        payload.run.clusters.forEach((c) => {
          const col = CLUSTER_COLORS[c.cluster_id % CLUSTER_COLORS.length];
          items.push(`<div class="legend-item"><span class="legend-swatch" style="background:${col};"></span><span>${esc(c.cluster_label)} (${c.cell_count} cells · ${esc(c.dominant_zone_type)})</span></div>`);
        });
      }
      if (state.layers.coverage_cells) {
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#16A34A;"></span><span>Modelled Demand Coverage (≤ ${payload.run ? payload.run.coverage_threshold_km : 2} km)</span></div>`);
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#EF4444;"></span><span>Uncovered / Underserved Cell</span></div>`);
        if (state.mode === "optimization" && payload.availability.optimization) {
          items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#F59E0B;"></span><span>Newly Covered by Optimal Sites (+${payload.run ? payload.run.newly_covered_cells : 0})</span></div>`);
        }
      }
      if (state.layers.boundary) {
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:transparent;border:2px dashed #15803D;"></span><span>Tumkur City Corp. Boundary (KGIS)</span></div>`);
      }
      if (state.layers.context && state.selected) {
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#16A34A;"></span><span>Selected Station Unique Coverage Cells</span></div>`);
      }
      box.innerHTML = items.length ? items.join("") : `<span style="color:var(--text-muted);font-size:11px;">Enable layers above to inspect legend.</span>`;
    }

    // Mode Summary & Contextual Help Card (all 6 modes)
    function renderModeSummary() {
      const preset = MODE_PRESETS[state.mode];
      const title = preset ? preset.title : state.mode;
      const helpDesc = MODE_HELP[state.mode] || "";
      let extraHtml = "";
      if (payload.run) {
        if (state.mode === "optimization" && payload.availability.optimization) {
          const rows = (payload.run.improvement || [])
            .slice(0, 4)
            .map(
              (r) =>
                `<div style="display:flex;justify-content:space-between;font-size:11.5px;margin-top:4px;"><span>${esc(r.metric)}</span><span style="font-family:var(--font-mono);font-weight:700;color:#B45309;">${fmtNum(r.existing, 1)} → ${fmtNum(r.proposed, 1)}</span></div>`
            )
            .join("");
          extraHtml =
            `<div style="font-size:11px;margin-top:6px;font-weight:600;">Selected (p=${payload.run.station_budget_p}): ${esc(payload.run.optimizer_selected_ids.join(", "))}</div>` +
            rows;
        } else if (state.mode === "coverage") {
          extraHtml =
            `<div style="font-family:var(--font-mono);font-size:12px;font-weight:700;color:#15803D;margin-top:6px;">${payload.run.covered_cells}/${payload.run.total_cells} cells covered (${payload.run.demand_weighted_coverage_pct}% modelled demand)</div>` +
            `<div style="font-size:11px;color:#DC2626;margin-top:2px;">${payload.run.underserved_cells} cells outside ${payload.run.coverage_threshold_km} km threshold</div>`;
        } else if (state.mode === "clusters" && payload.availability.clusters) {
          extraHtml = `<div style="font-size:11px;margin-top:6px;font-weight:600;">${esc(payload.run.clustering_algorithm)} (k=${payload.run.clustering_k}) · ${payload.run.total_cells} Tumakuru cells</div>`;
        }
      }
      modeSummaryCard.innerHTML =
        `<div class="detail-card-title" style="margin-bottom:4px;border-bottom:none;padding-bottom:0;">${esc(title)}</div>` +
        `<div class="mode-help-desc">${esc(helpDesc)}</div>` +
        extraHtml;
      modeSummaryCard.hidden = false;
    }

    // Build Geographical Context GeoJSON for selected station/candidate
    function buildSelectionContext(item) {
      const coveredIds = item.bi.cells_within_radius_ids || [];
      const uniqueSet = new Set(item.kind === "existing" ? item.bi.unique_cell_ids || [] : item.bi.newly_coverable_cell_ids || []);
      const coveredFeatures = [];
      coveredIds.forEach((cid) => {
        const f = gridById.get(cid);
        if (f) {
          coveredFeatures.push({
            type: "Feature",
            properties: { ...f.properties, _ctx: uniqueSet.has(cid) ? "unique" : "shared" },
            geometry: f.geometry,
          });
        }
      });
      const circleFeat = circleById.get(item.id);
      const links = [];
      if (item.geo.nearest_station_id) {
        const peer = stationById.get(item.geo.nearest_station_id);
        if (peer) {
          links.push({
            type: "Feature",
            properties: { label: `${item.geo.nearest_station_distance_km} km` },
            geometry: { type: "LineString", coordinates: [[item.longitude, item.latitude], [peer.longitude, peer.latitude]] },
          });
        }
      }
      return {
        coveredCells: { type: "FeatureCollection", features: coveredFeatures },
        radiusCircle: { type: "FeatureCollection", features: circleFeat ? [circleFeat] : [] },
        links: { type: "FeatureCollection", features: links },
      };
    }

    function selectFeature(kind, id, shouldFly) {
      const item = kind === "candidate" ? candidateById.get(id) : stationById.get(id);
      if (!item) return;
      state.selected = { kind, id, item };
      // Ensure layer for selected kind is visible
      if (kind === "candidate" && !state.layers.candidates) {
        state.layers.candidates = true;
        renderLayerControls();
        adapter.setLayerVisibility(state.layers);
      }
      adapter.setSelected(kind, id);
      adapter.updateSelectionContext(buildSelectionContext(item));
      if (shouldFly) adapter.flyTo(item.longitude, item.latitude, 14.3);
      renderDetailPanel(item, payload, (k, i) => selectFeature(k, i, true), closeDetail);
      detailDrawer.classList.add("open");
      detailDrawer.setAttribute("aria-hidden", "false");
      document.body.classList.add("detail-open");
      if (window.innerWidth <= 780 && !leftDrawer.classList.contains("collapsed")) {
        leftDrawer.classList.add("collapsed");
        document.getElementById("btnToggleLayers").classList.remove("active");
        document.getElementById("btnToggleLayers").setAttribute("aria-expanded", "false");
      }
      const targetVal = `${kind}:${id}`;
      const hasOption = Array.from(jumpSel.options).some((o) => o.value === targetVal);
      jumpSel.value = hasOption ? targetVal : "";
      renderLegend();
    }

    function selectCell(cellId, shouldFly) {
      const feat = gridById.get(cellId);
      if (!feat) return;
      const p = feat.properties || {};
      state.selected = { kind: "cell", id: cellId, item: p };
      adapter.setSelected(null, null);
      const links = [];
      if (p.nearest_station_id && stationById.has(p.nearest_station_id)) {
        const stn = stationById.get(p.nearest_station_id);
        links.push({
          type: "Feature",
          properties: { label: `${p.nearest_distance_km} km` },
          geometry: { type: "LineString", coordinates: [[p.rep_lon, p.rep_lat], [stn.longitude, stn.latitude]] },
        });
      }
      adapter.updateSelectionContext({
        coveredCells: { type: "FeatureCollection", features: [{ type: "Feature", properties: { ...p, _ctx: "unique" }, geometry: feat.geometry }] },
        radiusCircle: { type: "FeatureCollection", features: [] },
        links: { type: "FeatureCollection", features: links },
      });
      if (shouldFly && p.rep_lon && p.rep_lat) {
        adapter.flyTo(p.rep_lon, p.rep_lat, 14.3);
      }

      const head = document.getElementById("detailHead");
      const body = document.getElementById("detailBody");
      const covBadge = p.is_covered
        ? `<span class="badge badge-teal">Covered (${p.covering_station_count || 1} stn)</span>`
        : `<span class="badge badge-coral">Underserved Gap${p.gap_rank ? ` · Rank #${p.gap_rank}` : ""}</span>`;
      head.innerHTML = `
        <div class="detail-head-top">
          <div class="detail-badges">
            <span class="badge badge-cyan">500 m Grid Cell</span>
            <span class="badge badge-syn">SYNTHETIC DEMAND</span>
            ${covBadge}
          </div>
          <button class="close-btn" id="btnCloseDetail" type="button" aria-label="Close cell details">×</button>
        </div>
        <h2 class="detail-title">${esc(p.cell_id)}</h2>
        <div class="detail-sub">${esc(p.zone_type || "Mixed use")} · ${fmtNum(p.area_sqkm, 4)} km² · (${fmtNum(p.rep_lat, 5)}, ${fmtNum(p.rep_lon, 5)})</div>`;
      document.getElementById("btnCloseDetail").addEventListener("click", closeDetail);

      const nearestBtn = p.nearest_station_id
        ? `<button type="button" class="nearby-btn" id="btnJumpNearestStn"><span class="nearby-btn-title">${esc(p.nearest_station_id)}</span><span class="nearby-btn-sub">${fmtNum(p.nearest_distance_km, 3)} km (Haversine) · Inspect Station</span></button>`
        : `<div class="muted-note">No nearest station available</div>`;

      body.innerHTML = `
        <div class="detail-card">
          <div class="detail-card-title">A. Analytical Demand &amp; Coverage</div>
          <div class="kpi-grid-4">
            <div class="kpi-tile"><div class="kpi-tile-val" style="color:var(--cyan);">${fmtNum(p.demand_score, 1)}</div><div class="kpi-tile-lbl">Demand Score</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${esc(p.demand_category || "N/A")}</div><div class="kpi-tile-lbl">Demand Tier</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val" style="color:var(--teal);">${fmtNum(p.nearest_distance_km, 2)} km</div><div class="kpi-tile-lbl">Nearest Stn</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${esc(p.cluster_label || "N/A")}</div><div class="kpi-tile-lbl">Spatial Cluster</div></div>
          </div>
        </div>
        <div class="detail-card">
          <div class="detail-card-title">B. Nearest Charging Station</div>
          ${nearestBtn}
        </div>
        <div class="detail-card">
          <div class="detail-card-title">C. Optimization Impact &amp; Provenance</div>
          <div class="kv-list">
            <div class="kv-row"><span>Baseline Status</span><strong>${p.is_covered ? "Covered" : "Uncovered / Underserved"}</strong></div>
            <div class="kv-row"><span>Post-Opt Newly Covered By</span><strong style="color:var(--gold);">${esc(p.newly_covered_by || (p.is_covered ? "Already covered" : "Remaining gap"))}</strong></div>
            <div class="kv-row"><span>Grid Geometry</span><strong>Verified KGIS 500 m Cell (EPSG:4326)</strong></div>
            <div class="kv-row"><span>Demand Provenance</span><strong>SYNTHETIC DEMO (Seed 42)</strong></div>
          </div>
        </div>`;

      const jumpBtn = document.getElementById("btnJumpNearestStn");
      if (jumpBtn && p.nearest_station_id) {
        jumpBtn.addEventListener("click", () => selectFeature("existing", p.nearest_station_id, true));
      }

      detailDrawer.classList.add("open");
      detailDrawer.setAttribute("aria-hidden", "false");
      document.body.classList.add("detail-open");
      if (window.innerWidth <= 780 && !leftDrawer.classList.contains("collapsed")) {
        leftDrawer.classList.add("collapsed");
        document.getElementById("btnToggleLayers").classList.remove("active");
        document.getElementById("btnToggleLayers").setAttribute("aria-expanded", "false");
      }
      jumpSel.value = "";
      renderLegend();
    }

    function closeDetail() {
      state.selected = null;
      adapter.setSelected(null, null);
      adapter.updateSelectionContext(null);
      detailDrawer.classList.remove("open");
      detailDrawer.setAttribute("aria-hidden", "true");
      document.body.classList.remove("detail-open");
      jumpSel.value = "";
      renderLegend();
    }

    const stationDirDrawer = document.getElementById("stationDirectory");
    const stationSearchInput = document.getElementById("stationSearchInput");
    const stationDirList = document.getElementById("stationDirectoryList");
    const stationDirCount = document.getElementById("stationDirCount");
    const btnStationDir = document.getElementById("btnStationDirectory");
    const btnToggleLabels = document.getElementById("btnToggleLabels");
    const btnBasemapLight = document.getElementById("btnBasemapLight");
    const btnBasemapDark = document.getElementById("btnBasemapDark");
    const btnToggleDiagnostics = document.getElementById("btnToggleDiagnostics");
    const cameraHud = document.getElementById("cameraHud");

    function renderStationDirectory(query = "") {
      if (!stationDirList) return;
      const q = String(query || "").trim().toLowerCase();
      const allStations = payload.stations || [];
      const filtered = q
        ? allStations.filter((s) => {
            const hay = `${s.name || ""} ${s.basic && s.basic.address ? s.basic.address : ""} ${s.basic && s.basic.locality ? s.basic.locality : ""} ${s.basic && s.basic.operator ? s.basic.operator : ""} ${s.id || ""}`.toLowerCase();
            return hay.includes(q);
          })
        : allStations;
      if (stationDirCount) {
        stationDirCount.textContent = `Showing ${filtered.length} of ${allStations.length} BEE-listed stations`;
      }
      if (!filtered.length) {
        stationDirList.innerHTML = `<div class="provenance-note" style="padding:12px;">No BEE-listed stations match "${esc(query)}".</div>`;
        return;
      }
      stationDirList.innerHTML = filtered
        .map((s) => {
          const isSel = state.selected && state.selected.kind === "existing" && state.selected.id === s.id;
          const pwr = s.infrastructure && s.infrastructure.power_kw != null ? `${s.infrastructure.power_kw} kW ${s.infrastructure.charger_current_type || ""}`.trim() : "Power N/A";
          const op = s.basic && s.basic.operator ? s.basic.operator : "Operator N/A";
          const addr = s.basic && s.basic.address ? s.basic.address : "Tumakuru";
          return `
            <button type="button" class="dir-card ${isSel ? "selected" : ""}" data-dir-id="${esc(s.id)}">
              <div class="dir-card-title">${esc(s.name || s.id)}</div>
              <div class="dir-card-addr">${esc(addr)}</div>
              <div class="dir-card-meta">
                <span class="badge badge-bee">BEE-LISTED</span>
                <span><strong>${esc(op)}</strong> · ${esc(pwr)}</span>
              </div>
              <div class="dir-card-disclaimer">Operational status unverified</div>
            </button>`;
        })
        .join("");

      stationDirList.querySelectorAll(".dir-card").forEach((btn) => {
        btn.addEventListener("click", () => {
          const sid = btn.getAttribute("data-dir-id");
          if (!sid) return;
          selectFeature("existing", sid, true);
          renderStationDirectory(stationSearchInput ? stationSearchInput.value : "");
          if (window.innerWidth <= 1024) closeDirectory();
        });
      });
    }

    function openDirectory() {
      if (!stationDirDrawer) return;
      renderStationDirectory(stationSearchInput ? stationSearchInput.value : "");
      stationDirDrawer.classList.add("open");
      stationDirDrawer.setAttribute("aria-hidden", "false");
      if (btnStationDir) {
        btnStationDir.classList.add("active");
        btnStationDir.setAttribute("aria-expanded", "true");
      }
      // Mutual exclusion with leftDrawer on all screens and detailDrawer on narrow screens
      if (!leftDrawer.classList.contains("collapsed")) {
        leftDrawer.classList.add("collapsed");
        document.getElementById("btnToggleLayers").classList.remove("active");
        document.getElementById("btnToggleLayers").setAttribute("aria-expanded", "false");
      }
      if (window.innerWidth <= 1024 && detailDrawer.classList.contains("open")) {
        closeDetail();
      }
      if (stationSearchInput) setTimeout(() => stationSearchInput.focus(), 80);
    }

    function closeDirectory() {
      if (!stationDirDrawer) return;
      stationDirDrawer.classList.remove("open");
      stationDirDrawer.setAttribute("aria-hidden", "true");
      if (btnStationDir) {
        btnStationDir.classList.remove("active");
        btnStationDir.setAttribute("aria-expanded", "false");
      }
    }

    function setBasemapTheme(theme) {
      const next = theme === "dark" ? "dark" : "light";
      document.body.setAttribute("data-map-theme", next);
      if (btnBasemapLight) {
        btnBasemapLight.classList.toggle("active", next === "light");
        btnBasemapLight.setAttribute("aria-pressed", String(next === "light"));
      }
      if (btnBasemapDark) {
        btnBasemapDark.classList.toggle("active", next === "dark");
        btnBasemapDark.setAttribute("aria-pressed", String(next === "dark"));
      }
      if (typeof adapter.setBasemapTheme === "function") {
        adapter.setBasemapTheme(next);
      }
    }

    function computeViewportPadding() {
      const w = window.innerWidth;
      const leftOpen = leftDrawer && !leftDrawer.classList.contains("collapsed");
      const dirOpen = stationDirDrawer && stationDirDrawer.classList.contains("open");
      const detailOpen = detailDrawer && detailDrawer.classList.contains("open");
      const leftPad = w > 900 ? (dirOpen ? 388 : leftOpen ? 344 : 56) : 36;
      const rightPad = w > 900 && detailOpen ? 444 : 56;
      return { top: 64, bottom: 56, left: leftPad, right: rightPad };
    }

    function fitAllStationsInView() {
      if (typeof adapter.fitAllStations === "function") {
        adapter.fitAllStations(computeViewportPadding());
      }
    }

    function setLabelsVisible(show) {
      state.showLabels = Boolean(show);
      document.body.classList.toggle("show-marker-labels", state.showLabels);
      if (btnToggleLabels) {
        btnToggleLabels.classList.toggle("active", state.showLabels);
        btnToggleLabels.setAttribute("aria-pressed", String(state.showLabels));
      }
      if (typeof adapter.applyLabelCollisionAvoidance === "function") {
        adapter.applyLabelCollisionAvoidance();
      }
    }

    async function setMode(modeKey) {
      const preset = MODE_PRESETS[modeKey];
      if (!preset) return;
      state.mode = modeKey;
      state.layers = { ...preset.layers };
      state.thematicOpacity = preset.defaultOpacity != null ? preset.defaultOpacity : 0.45;
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === modeKey));
      setLabelsVisible(Boolean(preset.labels));
      renderLayerControls();
      if (state.layers.roads) await ensureRoadsLoaded();
      adapter.setLayerVisibility(state.layers);
      if (typeof adapter.setThematicOpacity === "function") {
        adapter.setThematicOpacity(state.thematicOpacity);
      }
      if (use3D && adapter.is3D) adapter.set3DMode(true, preset.pitch3D);
      renderLegend();
      renderModeSummary();
    }

    function refreshVizModeButtons() {
      const reqMap = { demand: "demand", clusters: "clusters", coverage: "coverage", optimization: "optimization" };
      document.querySelectorAll(".mode-btn").forEach((btn) => {
        const m = btn.dataset.mode;
        const req = reqMap[m];
        const ok = !req || Boolean(payload.availability[req]);
        btn.disabled = !ok;
        btn.title = ok
          ? MODE_PRESETS[m].title
          : `Not available in ${payload.data_mode_label || state.dataMode} (switch to Mode C Synthetic Demo or Mode B where supported)`;
      });
    }

    async function setDataMode(dmKey) {
      if (!datasets[dmKey]) return;
      state.dataMode = dmKey;
      payload = datasets[dmKey];
      rebuildLookups(payload);
      closeDetail();
      if (typeof adapter.updateDataset === "function") {
        adapter.updateDataset(payload);
      }
      renderDataModeChrome();
      refreshVizModeButtons();
      // If active viz mode is unavailable in the new data mode, fall back cleanly to infrastructure
      const reqMap = { demand: "demand", clusters: "clusters", coverage: "coverage", optimization: "optimization" };
      const req = reqMap[state.mode];
      const nextVizMode = req && !payload.availability[req] ? "infrastructure" : state.mode;
      await setMode(nextVizMode);
    }

    // Bind visualization mode buttons once
    document.querySelectorAll(".mode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!btn.disabled) setMode(btn.dataset.mode);
      });
    });

    // Bind 3-mode Data Mode Selector buttons
    document.querySelectorAll(".datamode-btn").forEach((btn) => {
      btn.addEventListener("click", () => setDataMode(btn.dataset.datamode));
    });

    // Topbar & navigation controls
    jumpSel.addEventListener("change", () => {
      if (!jumpSel.value) return;
      const [kind, id] = jumpSel.value.split(":");
      selectFeature(kind, id, true);
    });

    document.getElementById("btnToggleLayers").addEventListener("click", (e) => {
      const collapsed = leftDrawer.classList.toggle("collapsed");
      e.currentTarget.classList.toggle("active", !collapsed);
      e.currentTarget.setAttribute("aria-expanded", String(!collapsed));
      if (!collapsed) {
        closeDirectory();
        if (window.innerWidth <= 780 && detailDrawer.classList.contains("open")) {
          closeDetail();
        }
      }
    });
    document.getElementById("btnCloseLeft").addEventListener("click", () => {
      leftDrawer.classList.add("collapsed");
      document.getElementById("btnToggleLayers").classList.remove("active");
      document.getElementById("btnToggleLayers").setAttribute("aria-expanded", "false");
    });
    document.getElementById("btnResetLayers").addEventListener("click", () => setMode(state.mode));

    if (btnStationDir) {
      btnStationDir.addEventListener("click", () => {
        if (stationDirDrawer && stationDirDrawer.classList.contains("open")) closeDirectory();
        else openDirectory();
      });
    }
    const btnCloseDir = document.getElementById("btnCloseDirectory");
    if (btnCloseDir) btnCloseDir.addEventListener("click", closeDirectory);
    if (stationSearchInput) {
      stationSearchInput.addEventListener("input", () => renderStationDirectory(stationSearchInput.value));
    }
    if (btnBasemapLight) btnBasemapLight.addEventListener("click", () => setBasemapTheme("light"));
    if (btnBasemapDark) btnBasemapDark.addEventListener("click", () => setBasemapTheme("dark"));
    const btnFitAll = document.getElementById("btnFitAllStations");
    if (btnFitAll) btnFitAll.addEventListener("click", fitAllStationsInView);
    if (btnToggleLabels) btnToggleLabels.addEventListener("click", () => setLabelsVisible(!state.showLabels));
    if (btnToggleDiagnostics && cameraHud) {
      btnToggleDiagnostics.addEventListener("click", () => {
        const nextHidden = !cameraHud.hidden;
        cameraHud.hidden = nextHidden;
        btnToggleDiagnostics.setAttribute("aria-expanded", String(!nextHidden));
      });
    }

    const btnView3D = document.getElementById("btnView3D");
    btnView3D.addEventListener("click", () => {
      if (!use3D) return;
      const next = !adapter.is3D;
      adapter.set3DMode(next, MODE_PRESETS[state.mode].pitch3D);
      btnView3D.classList.toggle("active", next);
      btnView3D.textContent = next ? "3D" : "2D";
    });

    document.getElementById("btnResetCamera").addEventListener("click", () => adapter.resetCamera());
    const btnFullscreen = document.getElementById("btnFullscreen");
    function syncFullscreenUI(isFs) {
      btnFullscreen.classList.toggle("active", isFs);
      btnFullscreen.setAttribute("aria-pressed", String(isFs));
      btnFullscreen.textContent = isFs ? "Exit Full" : "Full";
      setTimeout(() => window.dispatchEvent(new Event("resize")), 60);
    }
    document.addEventListener("fullscreenchange", () => {
      const active = Boolean(document.fullscreenElement) || document.body.classList.contains("cm-fullscreen");
      syncFullscreenUI(active);
    });
    btnFullscreen.addEventListener("click", async () => {
      const el = document.documentElement;
      const isNativeFs = Boolean(document.fullscreenElement);
      const isCssFs = document.body.classList.contains("cm-fullscreen");
      if (!isNativeFs && !isCssFs) {
        let enteredNative = false;
        if (el.requestFullscreen) {
          try {
            await el.requestFullscreen();
            enteredNative = Boolean(document.fullscreenElement);
          } catch (_err) {
            enteredNative = false;
          }
        }
        if (!enteredNative) {
          document.body.classList.add("cm-fullscreen");
        }
        syncFullscreenUI(true);
      } else {
        if (isNativeFs && document.exitFullscreen) {
          try {
            await document.exitFullscreen();
          } catch (_err) {
            // ignore
          }
        }
        document.body.classList.remove("cm-fullscreen");
        syncFullscreenUI(false);
      }
    });

    document.getElementById("navZoomIn").addEventListener("click", () => adapter.zoomIn());
    document.getElementById("navZoomOut").addEventListener("click", () => adapter.zoomOut());
    document.getElementById("navTiltUp").addEventListener("click", () => {
      adapter.adjustPitch(12);
      btnView3D.classList.toggle("active", adapter.is3D);
      btnView3D.textContent = adapter.is3D ? "3D" : "2D";
    });
    document.getElementById("navTiltDown").addEventListener("click", () => {
      adapter.adjustPitch(-12);
      btnView3D.classList.toggle("active", adapter.is3D);
      btnView3D.textContent = adapter.is3D ? "3D" : "2D";
    });
    document.getElementById("navRotateLeft").addEventListener("click", () => adapter.adjustBearing(-24));
    document.getElementById("navRotateRight").addEventListener("click", () => adapter.adjustBearing(24));
    document.getElementById("navNorth").addEventListener("click", () => adapter.resetNorth());

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && state.selected) closeDetail();
    });

    window.addEventListener("resize", () => adapter.resize());

    // Initial UI render
    renderDataModeChrome();
    refreshVizModeButtons();
    renderLayerControls();
    renderLegend();
    renderModeSummary();
    renderStationDirectory("");
    if (state.layers.roads) ensureRoadsLoaded();

    // Apply optional initial view mode (?view=optimization|clusters|coverage|demand|stations|infrastructure)
    const reqView = urlParams.get("view");
    if (reqView && MODE_PRESETS[reqView]) {
      setTimeout(() => setMode(reqView), 120);
    }
    // Apply optional initial feature selection (?select=existing:SYN_STN_003 or ?cell=TMK_500_R012_C011)
    const reqSelect = urlParams.get("select");
    const reqCell = urlParams.get("cell");
    if (reqSelect && reqSelect.includes(":")) {
      const [skind, sid] = reqSelect.split(":");
      setTimeout(() => selectFeature(skind, sid, true), 450);
    } else if (reqCell) {
      setTimeout(() => selectCell(reqCell, true), 450);
    }

    // Non-intrusive inspection handle for automated QA verification
    window.__CHARGEMAP_3D__ = {
      getState: () => ({
        engine: adapter.engineName,
        is3D: adapter.is3D,
        basemapTheme: typeof adapter.getBasemapTheme === "function" ? adapter.getBasemapTheme() : "light",
        showLabels: Boolean(state.showLabels),
        dataMode: state.dataMode,
        dataModeLabel: payload.data_mode_label || state.dataMode,
        mode: state.mode,
        layers: { ...state.layers },
        selectedId: state.selected ? state.selected.id : null,
        selectedKind: state.selected ? state.selected.kind : null,
        camera: adapter.getCameraState(),
        buildingCount: adapter.getBuildingCount(),
        stationCount: payload.stations.length,
        candidateCount: payload.candidates.length,
      }),
      getDataMode: () => state.dataMode,
      setDataMode,
      setBasemapTheme,
      openDirectory,
      closeDirectory,
      setLabelsVisible,
      fitAllStations: fitAllStationsInView,
      getMarkerAudit: () => (typeof adapter.getMarkerAudit === "function" ? adapter.getMarkerAudit() : null),
      getStations: () => payload.stations.map((s) => ({ id: s.id, name: s.name, lat: s.latitude, lon: s.longitude, origin: s.data_origin })),
      getCandidates: () => payload.candidates.map((c) => ({ id: c.id, selected: c.optimizer_selected, lat: c.latitude, lon: c.longitude })),
      select: (kind, id) => selectFeature(kind, id, true),
      selectCell: (cellId) => selectCell(cellId, true),
      setThematicOpacity: (a) => adapter.setThematicOpacity && adapter.setThematicOpacity(a),
      closeDetail,
      setMode,
    };
  }

  boot().catch((err) => {
    const banner = document.getElementById("statusBanner");
    const bannerText = document.getElementById("statusBannerText");
    if (banner && bannerText) {
      bannerText.textContent = `Map initialization error: ${err && err.message ? err.message : err}`;
      banner.hidden = false;
    }
  });
})();
