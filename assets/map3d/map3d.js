/* ChargeMap — 3D EV Infrastructure Intelligence Map Controller */
(function initChargeMap3D() {
  "use strict";

  const CLUSTER_COLORS = ["#4CBB17", "#C0FF01", "#D0CF4E", "#7ED957", "#95B84B", "#228B22"];
  const OFM_DARK_STYLE = "https://tiles.openfreemap.org/styles/dark";
  const DEFAULT_PITCH_3D = 52;
  const DEFAULT_BEARING_3D = -16;
  const REDUCED_MOTION = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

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
      return `
        <svg viewBox="0 0 44 52" fill="none" aria-hidden="true">
          <circle cx="22" cy="22" r="18.5" fill="#141916" stroke="#D0CF4E" stroke-width="2" stroke-dasharray="4 3"/>
          <rect x="14" y="13" width="10.5" height="16.5" rx="2" fill="none" stroke="#D0CF4E" stroke-width="1.8"/>
          <rect x="16" y="15" width="6.5" height="4" rx="0.6" fill="rgba(208,207,78,0.22)" stroke="#D0CF4E" stroke-width="1.1"/>
          <path d="M19.6 20.8 L17.3 24.4 H19.2 L18.6 27.3 L21.1 23.6 H19.2 Z" fill="#D0CF4E"/>
          <path d="M24.6 17 H26.8 C28 17 28.8 17.8 28.8 19 V24.8 C28.8 26 29.5 26.8 30.5 26.8 C31.4 26.8 32 26.1 32 25.1 V20.8" stroke="#4CBB17" stroke-width="1.6" stroke-linecap="round"/>
          <rect x="30.5" y="17.5" width="3" height="3.2" rx="0.7" fill="none" stroke="#4CBB17" stroke-width="1.4"/>
          <path d="M22 47 L18.5 41.5 H25.5 Z" fill="#D0CF4E"/>
        </svg>`;
    }
    if (kind === "optimized") {
      return `
        <svg viewBox="0 0 48 56" fill="none" aria-hidden="true">
          <circle cx="24" cy="24" r="20.5" fill="#0D110E" stroke="#C0FF01" stroke-width="2.2" stroke-dasharray="5 3"/>
          <circle cx="24" cy="24" r="16.5" fill="none" stroke="#4CBB17" stroke-width="1.3"/>
          <rect x="15.5" y="14.5" width="11" height="17.5" rx="2" fill="rgba(192,255,1,0.16)" stroke="#C0FF01" stroke-width="1.8"/>
          <rect x="17.5" y="16.5" width="7" height="4.2" rx="0.7" fill="#C0FF01"/>
          <path d="M21.4 22.3 L18.8 26.2 H21 L20.2 29.4 L23 25.4 H20.9 Z" fill="#C0FF01"/>
          <path d="M26.6 18.5 H29 C30.2 18.5 31 19.3 31 20.5 V26.5 C31 27.7 31.8 28.5 32.8 28.5 C33.7 28.5 34.4 27.8 34.4 26.8 V22.4" stroke="#4CBB17" stroke-width="1.7" stroke-linecap="round"/>
          <rect x="32.8" y="19" width="3.2" height="3.5" rx="0.7" fill="#4CBB17"/>
          <path d="M24 52 L19.5 45 H28.5 Z" fill="#C0FF01"/>
        </svg>`;
    }
    return `
      <svg viewBox="0 0 44 52" fill="none" aria-hidden="true">
        <path d="M22 49 L16 39 H28 Z" fill="#4CBB17"/>
        <circle cx="22" cy="22" r="18" fill="#141916" stroke="#4CBB17" stroke-width="2.3"/>
        <rect x="13.5" y="12.5" width="11" height="17.5" rx="2" fill="#4CBB17"/>
        <rect x="15.5" y="14.5" width="7" height="4.5" rx="0.8" fill="#0D110E"/>
        <path d="M19.8 20.5 L16.8 24.8 H19.2 L18.3 28.4 L21.4 23.9 H19.0 Z" fill="#0D110E"/>
        <rect x="12" y="29.5" width="14" height="2" rx="1" fill="#C0FF01"/>
        <path d="M24.5 16.5 H26.8 C28.1 16.5 29 17.4 29 18.7 V25.2 C29 26.5 29.8 27.3 30.8 27.3 C31.8 27.3 32.5 26.5 32.5 25.4 V20.5" stroke="#C0FF01" stroke-width="1.8" stroke-linecap="round"/>
        <rect x="30.8" y="16.8" width="3.4" height="3.8" rx="0.8" fill="#C0FF01"/>
        <line x1="31.7" y1="15.2" x2="31.7" y2="16.8" stroke="#F3F6F3" stroke-width="1.2" stroke-linecap="round"/>
        <line x1="33.3" y1="15.2" x2="33.3" y2="16.8" stroke="#F3F6F3" stroke-width="1.2" stroke-linecap="round"/>
      </svg>`;
  }

  function buildMarkerHTML(item, kind, isSelected) {
    const isExisting = kind === "existing" || kind === "bee_existing" || kind === "verified_operational";
    const isReal = item.data_origin === "REAL_BEE_SNAPSHOT";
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
        <span class="ev-marker-label">${esc(item.id)}</span>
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
    { key: "boundary", group: "geographic", label: "Study-Area Boundary", tag: "REAL", availKey: "boundary" },
    { key: "grid", group: "geographic", label: "500 m Grid Cells", tag: "REAL", availKey: "grid" },
    { key: "roads", group: "geographic", label: "Road Network (OSM)", tag: "REAL", availKey: "roads" },
    { key: "buildings", group: "geographic", label: "3D Buildings (OSM Tiles)", tag: "REAL", availKey: "boundary" },
    { key: "stations", group: "infrastructure", label: "Existing EV Stations", tag: "SYN", availKey: "stations" },
    { key: "candidates", group: "infrastructure", label: "Proposed & Optimal Sites", tag: "SYN", availKey: "candidates" },
    { key: "demand", group: "analytical", label: "EV Demand Heatmap", tag: "SYN", availKey: "demand" },
    { key: "clusters", group: "analytical", label: "Spatial Clusters", tag: "CALC", availKey: "clusters" },
    { key: "coverage_zones", group: "coverage", label: "Service Radius Zones", tag: "CALC", availKey: "coverage" },
    { key: "coverage_cells", group: "coverage", label: "Covered / Uncovered Grid", tag: "CALC", availKey: "coverage" },
    { key: "underserved", group: "coverage", label: "Underserved Gap Regions", tag: "CALC", availKey: "underserved" },
    { key: "context", group: "optimization", label: "Selected Feature Context", tag: "CALC", availKey: "stations" },
  ];

  const MODE_PRESETS = {
    infrastructure: {
      title: "3D Infrastructure View",
      layers: {
        stations: true, candidates: false, boundary: true, grid: true, demand: false,
        roads: false, coverage_zones: false, coverage_cells: false, underserved: false,
        clusters: false, buildings: true, context: true,
      },
      pitch3D: 52,
      labels: false,
    },
    stations: {
      title: "Station Intelligence View",
      layers: {
        stations: true, candidates: true, boundary: true, grid: true, demand: false,
        roads: false, coverage_zones: true, coverage_cells: false, underserved: false,
        clusters: false, buildings: true, context: true,
      },
      pitch3D: 42,
      labels: true,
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
    },
  };

  // ---------------------------------------------------------------------------
  // MapLibre 3D Adapter
  // ---------------------------------------------------------------------------
  function createMapLibreAdapter(container, payload, callbacks) {
    const center = payload.study_area.center || [77.11, 13.34];
    const bounds = payload.study_area.bounds;

    const map = new window.maplibregl.Map({
      container,
      style: OFM_DARK_STYLE,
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
    let selectedKey = null;
    let activeMarkers = new Map();
    let clusterMarkers = new Map();
    let roadsLoaded = false;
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
                  0, "#14212c",
                  15, "#1b2e3d",
                  40, "#244054",
                ],
                "fill-extrusion-height": ["coalesce", ["get", "render_height"], 7],
                "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
                "fill-extrusion-opacity": 0.78,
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
      map.addSource("cm-roads", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("cm-ctx-cells", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("cm-ctx-circle", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("cm-ctx-links", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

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
          "line-color": ["case", ["get", "major"], "#4E7A96", "#21323F"],
          "line-width": ["case", ["get", "major"], ["interpolate", ["linear"], ["zoom"], 11, 1.1, 15, 2.8], 0.7],
          "line-opacity": ["case", ["get", "major"], 0.78, 0.45],
        },
      });

      // Demand 2D Choropleth & 3D Data Extrusion
      const demandColorExpr = [
        "interpolate",
        ["linear"],
        ["coalesce", ["get", "demand_score"], 0],
        0, "#0B3A52",
        35, "#00A7CC",
        65, "#D0CF4E",
        85, "#FF6B6B",
      ];
      map.addLayer({
        id: "cm-demand-fill",
        type: "fill",
        source: "cm-grid",
        layout: { visibility: "none" },
        paint: { "fill-color": demandColorExpr, "fill-opacity": 0.56 },
      });
      map.addLayer({
        id: "cm-demand-extrusion",
        type: "fill-extrusion",
        source: "cm-grid",
        layout: { visibility: "none" },
        paint: {
          "fill-extrusion-color": demandColorExpr,
          "fill-extrusion-height": ["*", ["coalesce", ["get", "demand_score"], 0], 4.2],
          "fill-extrusion-base": 0,
          "fill-extrusion-opacity": 0.72,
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
          "fill-opacity": 0.52,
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
            ["!=", ["coalesce", ["get", "newly_covered_by"], ""], ""], "#D0CF4E",
            ["==", ["get", "is_covered"], true], "#C0FF01",
            "#FF6B6B",
          ],
          "fill-opacity": [
            "case",
            ["!=", ["coalesce", ["get", "newly_covered_by"], ""], ""], 0.54,
            ["==", ["get", "is_covered"], true], 0.24,
            0.34,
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
        paint: { "fill-color": "#FF6B6B", "fill-opacity": 0.42 },
      });
      map.addLayer({
        id: "cm-underserved-line",
        type: "line",
        source: "cm-grid",
        filter: ["==", ["get", "is_underserved"], true],
        layout: { visibility: "none" },
        paint: { "line-color": "#FF6B6B", "line-width": 1.2, "line-opacity": 0.85 },
      });

      // Analytical Grid Boundaries
      map.addLayer({
        id: "cm-grid-fill",
        type: "fill",
        source: "cm-grid",
        paint: { "fill-color": "#4CBB17", "fill-opacity": 0.03 },
      });
      map.addLayer({
        id: "cm-grid-line",
        type: "line",
        source: "cm-grid",
        paint: { "line-color": "#2A475C", "line-width": 0.7, "line-opacity": 0.6 },
      });

      // Coverage Radius Zones
      map.addLayer({
        id: "cm-coverage-zones-fill",
        type: "fill",
        source: "cm-coverage-circles",
        layout: { visibility: "none" },
        paint: {
          "fill-color": ["case", ["==", ["get", "kind"], "optimized"], "#D0CF4E", "#4CBB17"],
          "fill-opacity": 0.05,
        },
      });
      map.addLayer({
        id: "cm-coverage-zones-line",
        type: "line",
        source: "cm-coverage-circles",
        layout: { visibility: "none" },
        paint: {
          "line-color": ["case", ["==", ["get", "kind"], "optimized"], "#D0CF4E", "#4CBB17"],
          "line-width": ["case", ["==", ["get", "kind"], "optimized"], 2.0, 1.2],
          "line-dasharray": [4, 3],
          "line-opacity": 0.72,
        },
      });

      // Study-Area Boundary
      map.addLayer({
        id: "cm-boundary-glow",
        type: "line",
        source: "cm-boundary",
        paint: { "line-color": "#4CBB17", "line-width": 6, "line-opacity": 0.14 },
      });
      map.addLayer({
        id: "cm-boundary-line",
        type: "line",
        source: "cm-boundary",
        paint: { "line-color": "#4CBB17", "line-width": 2.2, "line-dasharray": [5, 3], "line-opacity": 0.92 },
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

      // Grid hover tooltip + click-to-inspect grid cell across all grid/thematic layers
      let lastMarkerClickAt = 0;
      const cellClickLayers = [
        "cm-grid-fill",
        "cm-demand-fill",
        "cm-demand-extrusion",
        "cm-clusters-fill",
        "cm-coverage-cells-fill",
        "cm-underserved-fill",
      ];
      cellClickLayers.forEach((lid) => {
        if (!map.getLayer(lid)) return;
        map.on("mousemove", lid, (e) => {
          if (!e.features || !e.features.length) return;
          const p = e.features[0].properties;
          map.getCanvas().style.cursor = "pointer";
          callbacks.onHoverTooltip(
            e.point,
            `<div class="map-tooltip-title">${esc(p.cell_id)} · ${esc(p.zone_type || "Zone")}</div>` +
              `<div class="map-tooltip-meta">Demand (SYN): ${fmtNum(Number(p.demand_score), 1)} (${esc(p.demand_category)}) · ${p.is_covered ? "Covered" : "Uncovered"} · Click to inspect</div>`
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

    // Sync clustered / unclustered HTML EV-pump markers
    function syncHtmlMarkers() {
      if (!map.getSource("cm-stations-src")) return;
      const keepIndividual = new Set();
      const keepClusters = new Set();

      function processSource(sourceId, show, isCandidate) {
        if (!show) return;
        const feats = map.querySourceFeatures(sourceId);
        const seen = new Set();
        for (const f of feats) {
          const props = f.properties || {};
          const coords = f.geometry.coordinates;
          if (props.cluster) {
            const cKey = `${sourceId}:cluster:${props.cluster_id}`;
            if (seen.has(cKey)) continue;
            seen.add(cKey);
            keepClusters.add(cKey);
            if (!clusterMarkers.has(cKey)) {
              const el = document.createElement("div");
              el.className = "ev-cluster-marker";
              el.dataset.clusterSource = sourceId;
              el.innerHTML = `<span>${props.point_count_abbreviated}</span><small>${isCandidate ? "CAND" : "EV"}</small>`;
              el.title = `Expand cluster of ${props.point_count} ${isCandidate ? "proposed candidates" : "EV stations"}`;
              el.addEventListener("click", (ev) => {
                ev.stopPropagation();
                map.getSource(sourceId).getClusterExpansionZoom(props.cluster_id).then((zoom) => {
                  map.easeTo({ center: coords, zoom: Math.max(zoom + 0.6, 13.5), duration: REDUCED_MOTION ? 0 : 500 });
                });
              });
              const m = new window.maplibregl.Marker({ element: el, anchor: "center" }).setLngLat(coords).addTo(map);
              clusterMarkers.set(cKey, m);
            }
          } else {
            const id = props.id;
            const kind = isCandidate ? "candidate" : "existing";
            const mKey = `${kind}:${id}`;
            if (seen.has(mKey)) continue;
            seen.add(mKey);
            keepIndividual.add(mKey);
            if (!activeMarkers.has(mKey)) {
              const item = isCandidate ? candidateLookup.get(id) : stationLookup.get(id);
              if (!item) continue;
              const styleKind = isCandidate
                ? item.optimizer_selected
                  ? "optimized"
                  : "candidate"
                : item.marker_style || "existing";
              const wrap = document.createElement("div");
              wrap.innerHTML = buildMarkerHTML(item, styleKind, selectedKey === mKey).trim();
              const el = wrap.firstElementChild;
              el.addEventListener("click", (ev) => {
                ev.stopPropagation();
                lastMarkerClickAt = Date.now();
                callbacks.onSelect(kind, id);
              });
              el.addEventListener("keydown", (ev) => {
                if (ev.key === "Enter" || ev.key === " ") {
                  ev.preventDefault();
                  callbacks.onSelect(kind, id);
                }
              });
              el.addEventListener("mouseenter", () => {
                const rect = el.getBoundingClientRect();
                const mapRect = container.getBoundingClientRect();
                const sub =
                  kind === "existing"
                    ? `${item.infrastructure.charger_current_type || ""} ${fmtNum(item.infrastructure.power_kw, 1)} kW · ${item.bi.cells_within_radius} cells in ${item.geo.coverage_radius_km} km`
                    : `${item.optimizer_selected ? "OPTIMIZER SELECTED · " : "PROPOSED · "}${item.bi.baseline_uncovered_cells_within_radius} newly coverable cells`;
                callbacks.onHoverTooltip(
                  { x: rect.left - mapRect.left + 20, y: rect.top - mapRect.top },
                  `<div class="map-tooltip-title">${esc(item.id)} — ${esc(item.name || "")}</div><div class="map-tooltip-meta">${esc(sub)}</div>`
                );
              });
              el.addEventListener("mouseleave", () => callbacks.onHoverTooltip(null));

              const m = new window.maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat([item.longitude, item.latitude]).addTo(map);
              activeMarkers.set(mKey, m);
            }
          }
        }
      }

      processSource("cm-stations-src", currentLayerState.stations, false);
      processSource("cm-candidates-src", currentLayerState.candidates, true);

      // Remove markers no longer visible/unclustered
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
        callbacks.onStatus("External vector basemap unavailable — displaying local KGIS boundary, OSM roads & analytical layers on dark canvas.");
        map.setStyle({
          version: 8,
          sources: {},
          layers: [{ id: "bg", type: "background", paint: { "background-color": "#080D12" } }],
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
        const a = Math.max(0.2, Math.min(1.0, Number(alpha) || 0.72));
        if (map.getLayer("cm-demand-fill")) map.setPaintProperty("cm-demand-fill", "fill-opacity", a);
        if (map.getLayer("cm-demand-extrusion")) map.setPaintProperty("cm-demand-extrusion", "fill-extrusion-opacity", Math.min(0.95, a + 0.1));
        if (map.getLayer("cm-clusters-fill")) map.setPaintProperty("cm-clusters-fill", "fill-opacity", a * 0.72);
        if (map.getLayer("cm-coverage-cells-fill")) map.setPaintProperty("cm-coverage-cells-fill", "fill-opacity", a * 0.65);
        if (map.getLayer("cm-underserved-fill")) map.setPaintProperty("cm-underserved-fill", "fill-opacity", a * 0.55);
      },
      loadRoads(roadsGeojson) {
        if (roadsLoaded || !roadsGeojson || !map.getSource("cm-roads")) return;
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
        const empty = { type: "FeatureCollection", features: [] };
        if (!map.getSource("cm-ctx-cells")) return;
        map.getSource("cm-ctx-cells").setData((ctx && ctx.coveredCells) || empty);
        map.getSource("cm-ctx-circle").setData((ctx && ctx.radiusCircle) || empty);
        map.getSource("cm-ctx-links").setData((ctx && ctx.links) || empty);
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
    const cell = st.geo.cell;
    const radius = st.geo.coverage_radius_km;
    const roadTxt = st.geo.road && st.geo.road.nearest_road_name
      ? `Nearest OSM road is ${st.geo.road.nearest_road_name} (${st.geo.road.nearest_road_class}, ${fmtNum(st.geo.road.nearest_road_distance_m, 1)} m away).`
      : "";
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
      const weightCaption = isReal
        ? dataMode === "real_modelled"
          ? "MODELLED POTENTIAL EV DEMAND — NOT OBSERVED SESSIONS"
          : "WorldPop 2020 Population Estimate (Context)"
        : "SYNTHETIC demand score sum";
      const statusBadge = isReal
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
              <span class="badge ${isReal ? "badge-real" : "badge-syn"}">${isReal ? "REAL · BEE SNAPSHOT" : `EXISTING · ${esc(item.data_origin)}`}</span>
              ${statusBadge}
              <span class="badge badge-teal">RANK #${item.bi.rank_by_demand_within_radius}/${item.bi.station_count}</span>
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
        : "Calculated · SYNTHETIC demand";

      const wtTileLabel = isReal
        ? dataMode === "real_modelled"
          ? "Proxy Wt (2 km)"
          : "Pop. in 2 km"
        : `Demand Wt (${item.geo.coverage_radius_km} km)`;

      body.innerHTML = `
        <div class="summary-prose">${esc(buildStationSummary(item, payload.run, dataMode))}</div>

        <section class="detail-card">
          <div class="detail-card-title">Station Spatial &amp; Coverage BI <span class="sub">${esc(biSubtitle)}</span></div>
          <div class="kpi-grid">
            <div class="kpi-tile"><div class="kpi-tile-val">${item.bi.cells_within_radius}</div><div class="kpi-tile-lbl">Cells in ${item.geo.coverage_radius_km} km</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val teal">${fmtNum(item.bi.demand_weight_within_radius, 0)}</div><div class="kpi-tile-lbl">${esc(wtTileLabel)}</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val gold">${item.bi.unique_cells}</div><div class="kpi-tile-lbl">Uniquely Covered</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${item.bi.shared_cells}</div><div class="kpi-tile-lbl">Overlapping Cells</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val">${item.bi.local_underserved_cells ?? "N/A"}</div><div class="kpi-tile-lbl">Uncovered (${item.bi.local_area_km} km)</div></div>
            <div class="kpi-tile"><div class="kpi-tile-val teal">${item.geo.stations_within_radius}</div><div class="kpi-tile-lbl">Peer Stns in ${item.geo.coverage_radius_km} km</div></div>
          </div>
          ${dupNotesHtml}
          ${quirkHtml}
        </section>

        <section class="detail-card">
          <div class="detail-card-title">A. Local Distance-Band Profile <span class="sub">Covered vs uncovered</span></div>
          ${renderDistanceBandsChart(item.bi.distance_bands || [], item.geo.coverage_radius_km, weightCaption)}
        </section>

        <section class="detail-card">
          <div class="detail-card-title">B. Coverage Contribution <span class="sub">Unique vs overlapping peers</span></div>
          ${renderCoverageContributionChart(item)}
        </section>

        <section class="detail-card">
          <div class="detail-card-title">C. Nearby Station Comparison <span class="sub">Click to switch</span></div>
          <div class="nearby-list">${nearbyHtml}</div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">Basic Station Information <span class="sub">${isReal ? "BEE Official Record" : "Record metadata"}</span></div>
          <div class="kv-grid">
            ${kv("Station ID", item.id, "mono")}
            ${kv("Classification", item.basic.existing_or_proposed)}
            ${kv("Operator", item.basic.operator)}
            ${kv("Access Classification", item.basic.public_private)}
            ${kv("Latitude", item.latitude.toFixed(6), "mono")}
            ${kv("Longitude", item.longitude.toFixed(6), "mono")}
            ${kv("Address", item.basic.address)}
            ${kv("Verification Status", item.basic.operational_status_display || item.basic.operational_status_raw)}
            ${isReal ? kv("Source", item.basic.source_name) : ""}
            ${isReal ? kv("Source Snapshot Date", item.basic.source_date, "mono") : ""}
            ${isReal ? kv("Data Freshness", item.basic.data_freshness) : ""}
            ${isReal ? kv("Coordinate Accuracy", item.basic.coordinate_accuracy) : ""}
          </div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">Charging Infrastructure <span class="sub">${isReal ? "BEE Hardware Attributes" : "Hardware attributes"}</span></div>
          <div class="kv-grid">
            ${kv("Charging Points", item.infrastructure.charging_units != null ? `${item.infrastructure.charging_units} point(s)` : null, "mono")}
            ${kv("Connector Types", item.infrastructure.connector_types)}
            ${kv("Charging Power", item.infrastructure.power_kw != null ? `${item.infrastructure.power_kw} kW${item.infrastructure.charger_current_type ? ` (${item.infrastructure.charger_current_type})` : ""}` : null, "mono")}
            ${kv("Speed Class (Derived)", item.infrastructure.speed_class)}
            ${kv("Live Availability", item.infrastructure.availability)}
            ${isReal ? kv("Observed Sessions / kWh", item.infrastructure.observed_sessions) : ""}
          </div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">Geographic Intelligence <span class="sub">KGIS Grid · WorldPop · OSM Roads</span></div>
          <div class="kv-grid">
            ${kv("Study-Area Grid Cell", cell.cell_id, "mono")}
            ${isReal
              ? kv("Cell WorldPop 2020 Est.", cell.population_estimate != null ? `${fmtNum(cell.population_estimate, 0)} residents (${fmtNum(cell.population_density_per_sqkm, 0)}/km²)` : null, "mono")
              : kv("Cell Zone / Demand", cell.zone_type ? `${cell.zone_type} · ${fmtNum(cell.demand_score, 1)} (${cell.demand_category})` : null)}
            ${isReal && dataMode === "real_modelled"
              ? kv("Modelled Potential Demand", cell.demand_score != null ? `${fmtNum(cell.demand_score, 1)}/100 (${cell.demand_category} — Proxy, Not Observed)` : null)
              : ""}
            ${isReal
              ? kv("WorldPop 2020 in 2 km", item.geo.population_within_radius != null ? `${fmtNum(item.geo.population_within_radius, 0)} est. residents` : null, "mono")
              : ""}
            ${kv("Nearest Station", item.geo.nearest_station_id ? `${item.geo.nearest_station_id} (${fmtNum(item.geo.nearest_station_distance_km, 2)} km)` : null, "mono")}
            ${kv("Nearest OSM Road", road.nearest_road_name ? `${road.nearest_road_name} (${road.nearest_road_class}, ${fmtNum(road.nearest_road_distance_m, 1)} m)` : null)}
            ${kv("Road Density (500 m)", road.road_length_within_500m_km != null ? `${road.road_length_within_500m_km} km (${road.major_road_segments_within_500m} major segs)` : null, "mono")}
          </div>
          <div class="kv-k" style="margin:9px 0 4px;">Adjacent Grid Cells (8-neighbour)</div>
          <div class="chip-list">${neighChips}</div>
          <div class="kv-k" style="margin:9px 0 4px;">Top Local Uncovered Gaps (within ${item.bi.local_area_km} km)</div>
          <div class="chip-list">${gapsHtml}</div>
        </section>`;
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
      const metaEl = document.getElementById("studyAreaMeta");
      if (metaEl) {
        if (isReal) {
          const snap = payload.snapshot || {};
          metaEl.textContent = `${payload.study_area.name || "Tumkur CC"} · ${payload.stations.length} BEE Sites (${snap.snapshot_date || "2025-10-26"}) · ${dm === "real_modelled" ? "Modelled Demand Proxy" : "Real Locations Only"}`;
        } else {
          metaEl.textContent = `${payload.study_area.name || "Tumakuru"} · ${payload.scenario ? payload.scenario.grid_size_m : 500} m Grid · ${payload.stations.length} Existing + ${payload.candidates.length} Proposed (SYNTHETIC)`;
        }
      }
      document.getElementById("runIdBadge").textContent = payload.run ? String(payload.run.run_id || "").slice(-14) : "No Run";

      const pill = document.getElementById("dataProvenancePill");
      if (pill) {
        pill.textContent = payload.provenance_banner || payload.data_mode_label || dm;
        pill.className = `datamode-pill mode-${dm}`;
      }
      document.querySelectorAll(".datamode-btn").forEach((b) => {
        const active = b.dataset.datamode === dm;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });

      // Network Snapshot KPIs
      const snapEl = document.getElementById("networkSummaryStrip");
      if (isReal) {
        const snap = payload.snapshot || {};
        const covPct = dm === "real_modelled"
          ? `${payload.run ? payload.run.demand_weighted_coverage_pct : "N/A"}%`
          : `${payload.run ? payload.run.covered_cells_pct : "N/A"}%`;
        const covLbl = dm === "real_modelled" ? "Proxy Wt Cov." : "Cells in 2 km";
        snapEl.innerHTML = `
          <div class="mini-kpi"><div class="mini-kpi-val" style="color:var(--cyan);">${payload.stations.length}</div><div class="mini-kpi-lbl">BEE Sites (Real)</div></div>
          <div class="mini-kpi"><div class="mini-kpi-val" style="color:var(--teal);">${snap.total_charging_points ?? "N/A"}</div><div class="mini-kpi-lbl">Charging Points</div></div>
          <div class="mini-kpi"><div class="mini-kpi-val">${covPct}</div><div class="mini-kpi-lbl">${covLbl}</div></div>
          <div class="mini-kpi"><div class="mini-kpi-val" style="color:var(--coral);">${payload.run ? payload.run.underserved_cells : "N/A"}</div><div class="mini-kpi-lbl">Uncovered Cells</div></div>`;
      } else {
        snapEl.innerHTML = `
          <div class="mini-kpi"><div class="mini-kpi-val" style="color:var(--cyan);">${payload.stations.length}</div><div class="mini-kpi-lbl">Existing (SYN)</div></div>
          <div class="mini-kpi"><div class="mini-kpi-val" style="color:var(--teal);">${payload.candidates.length}</div><div class="mini-kpi-lbl">Candidates (SYN)</div></div>
          <div class="mini-kpi"><div class="mini-kpi-val">${payload.run ? `${payload.run.demand_weighted_coverage_pct}%` : "N/A"}</div><div class="mini-kpi-lbl">Baseline Coverage</div></div>
          <div class="mini-kpi"><div class="mini-kpi-val" style="color:var(--coral);">${payload.run ? payload.run.underserved_cells : "N/A"}</div><div class="mini-kpi-lbl">Underserved Cells</div></div>`;
      }

      // Repopulate Jump-to-Station dropdown
      jumpSel.innerHTML = `<option value="">Jump to station…</option>`;
      const grpStn = document.createElement("optgroup");
      grpStn.label = isReal
        ? `Real BEE Municipal Stations (${payload.stations.length})`
        : `Existing Stations (${payload.stations.length} SYNTHETIC)`;
      payload.stations.forEach((s) => {
        const opt = document.createElement("option");
        opt.value = `existing:${s.id}`;
        const pwr = s.infrastructure && s.infrastructure.power_kw != null ? `${s.infrastructure.power_kw} kW` : "";
        const labelExtra = isReal ? `${s.basic.operator || ""} · ${pwr}` : `${s.infrastructure.charger_current_type || ""} ${pwr}`;
        opt.textContent = `${s.id} · ${labelExtra}`.trim();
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
          `<strong>Mode C — SYNTHETIC DEMONSTRATION DATA:</strong> ${payload.stations.length} synthetic stations, ${payload.candidates.length} synthetic candidates (Seed ${payload.scenario ? payload.scenario.random_seed : "42"}), and synthetic demand scores (0–100) for demonstrating clustering, coverage &amp; MCLP optimization.`;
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
          const tagCls = def.tag === "SYN" ? "syn" : def.tag === "REAL" ? "real" : def.tag === "PROXY" ? "proxy" : "";
          const row = document.createElement("label");
          row.className = `layer-row ${available ? "" : "disabled"}`;
          row.innerHTML = `
            <span class="layer-row-left">
              <input type="checkbox" data-layer="${def.key}" ${state.layers[def.key] && available ? "checked" : ""} ${available ? "" : "disabled"} />
              <span class="layer-name">${esc(def.label)}</span>
            </span>
            <span class="layer-tag ${tagCls}">${def.tag}</span>`;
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
      const curOp = state.thematicOpacity != null ? state.thematicOpacity : 0.72;
      opWrap.innerHTML = `
        <div class="opacity-head"><span>Thematic Opacity</span><span id="thematicOpacityVal">${Math.round(curOp * 100)}%</span></div>
        <input id="thematicOpacitySlider" type="range" min="0.25" max="1" step="0.05" value="${curOp}" aria-label="Thematic layer opacity" />`;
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

    // Dynamic Legend based on active data mode & layers
    function renderLegend() {
      const box = document.getElementById("legendBox");
      const items = [];
      const dm = state.dataMode;
      const isReal = dm !== "synthetic";
      if (state.layers.stations) {
        if (isReal) {
          items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("bee_existing")}</span><span>BEE-Listed EV Station (Status Unverified · 2025-10-26)</span></div>`);
          items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("verified_operational")}</span><span>Independently Verified Operational (0 currently verified)</span></div>`);
        } else {
          items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("existing")}</span><span>Existing EV Station (SYNTHETIC · unverified)</span></div>`);
        }
      }
      if (state.layers.candidates && payload.availability.candidates) {
        items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("candidate")}</span><span>${isReal ? "Candidate Screening Site (Preliminary)" : "Proposed Candidate Location (SYNTHETIC)"}</span></div>`);
        if (payload.availability.optimization) {
          items.push(`<div class="legend-item"><span class="legend-icon">${evPumpSvg("optimized")}</span><span>MCLP Optimizer-Selected Candidate</span></div>`);
        }
      }
      if (state.layers.demand && payload.availability.demand) {
        const dTitle = dm === "real_modelled"
          ? "MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS (WorldPop 2020 + OSM Roads, 0–100)"
          : "EV Demand Score (SYNTHETIC DEMONSTRATION DATA, 0–100)";
        items.push(`<div><div style="font-size:10.5px;color:var(--text-secondary);margin-bottom:3px;">${esc(dTitle)}</div><div class="legend-gradient"></div><div class="legend-scale"><span>0 Low</span><span>35 Med</span><span>65 High</span><span>100</span></div></div>`);
      }
      if (state.layers.clusters && payload.run && payload.run.clusters && payload.run.clusters.length) {
        payload.run.clusters.forEach((c) => {
          const col = CLUSTER_COLORS[c.cluster_id % CLUSTER_COLORS.length];
          items.push(`<div class="legend-item"><span class="legend-swatch" style="background:${col};"></span><span>${esc(c.cluster_label)} (${c.cell_count} cells · ${esc(c.dominant_zone_type)})</span></div>`);
        });
      }
      if (state.layers.coverage_cells) {
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#00E5B5;"></span><span>Covered Cell (≤ ${payload.run ? payload.run.coverage_threshold_km : 2} km)</span></div>`);
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#FF6B6B;"></span><span>Uncovered / Underserved Cell</span></div>`);
        if (state.mode === "optimization" && payload.availability.optimization) {
          items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#F5B742;"></span><span>Newly Covered by Optimal Sites (+${payload.run ? payload.run.newly_covered_cells : 0})</span></div>`);
        }
      }
      if (state.layers.boundary) {
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:transparent;border:2px dashed #00D9FF;"></span><span>Tumkur City Corp. Boundary (KGIS)</span></div>`);
      }
      if (state.layers.context && state.selected) {
        items.push(`<div class="legend-item"><span class="legend-swatch" style="background:#00E5B5;"></span><span>Selected Station Unique Coverage Cells</span></div>`);
      }
      box.innerHTML = items.length ? items.join("") : `<span style="color:var(--text-muted);font-size:11px;">Enable layers above to inspect legend.</span>`;
    }

    // Mode Summary floating pill
    function renderModeSummary() {
      if (!payload.run) {
        modeSummaryCard.hidden = true;
        return;
      }
      const dm = state.dataMode;
      const isReal = dm !== "synthetic";
      if (state.mode === "optimization" && payload.availability.optimization) {
        const rows = (payload.run.improvement || [])
          .slice(0, 4)
          .map(
            (r) =>
              `<div style="display:flex;justify-content:space-between;font-size:11px;margin-top:4px;"><span style="color:var(--text-secondary);">${esc(r.metric)}</span><span style="font-family:var(--font-mono);color:var(--gold);">${fmtNum(r.existing, 1)} → ${fmtNum(r.proposed, 1)}</span></div>`
          )
          .join("");
        modeSummaryCard.innerHTML =
          `<div class="detail-card-title" style="margin-bottom:5px;">MCLP Optimization (p=${payload.run.station_budget_p})</div>` +
          `<div style="font-size:11px;color:var(--text-muted);margin-bottom:6px;">Selected: ${esc(payload.run.optimizer_selected_ids.join(", "))}</div>` +
          rows;
        modeSummaryCard.hidden = false;
      } else if (state.mode === "coverage") {
        const wtLbl = isReal
          ? dm === "real_modelled"
            ? `${payload.run.demand_weighted_coverage_pct}% modelled proxy wt`
            : `${payload.run.population_covered_pct}% WorldPop 2020 est.`
          : `${payload.run.demand_weighted_coverage_pct}% synthetic demand wt`;
        modeSummaryCard.innerHTML =
          `<div class="detail-card-title" style="margin-bottom:5px;">${isReal ? "Real BEE" : "Synthetic"} Coverage (${payload.run.coverage_threshold_km} km)</div>` +
          `<div style="font-family:var(--font-mono);font-size:12px;color:var(--teal);">${payload.run.covered_cells}/${payload.run.total_cells} cells covered (${wtLbl})</div>` +
          `<div style="font-size:11px;color:var(--coral);margin-top:3px;">${payload.run.underserved_cells} cells outside ${payload.run.coverage_threshold_km} km threshold</div>`;
        modeSummaryCard.hidden = false;
      } else if (state.mode === "clusters" && payload.availability.clusters) {
        modeSummaryCard.innerHTML =
          `<div class="detail-card-title" style="margin-bottom:5px;">${esc(payload.run.clustering_algorithm)} (k=${payload.run.clustering_k})</div>` +
          `<div style="font-size:11px;color:var(--text-secondary);">Mode: ${esc(payload.run.clustering_mode)} across ${payload.run.total_cells} Tumakuru cells.</div>`;
        modeSummaryCard.hidden = false;
      } else if (state.mode === "demand" && dm === "real_modelled") {
        modeSummaryCard.innerHTML =
          `<div class="detail-card-title" style="margin-bottom:5px;color:var(--teal);">Modelled Potential EV Demand</div>` +
          `<div style="font-size:11px;color:#fde68a;">MODELLED POTENTIAL EV DEMAND — NOT OBSERVED CHARGING SESSIONS.</div>` +
          `<div style="font-size:10.5px;color:var(--text-secondary);margin-top:3px;">50% WorldPop 2020 + 50% OSM Road Density across ${payload.run.total_cells} Tumkur CC cells.</div>`;
        modeSummaryCard.hidden = false;
      } else {
        modeSummaryCard.hidden = true;
      }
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

    async function setMode(modeKey) {
      const preset = MODE_PRESETS[modeKey];
      if (!preset) return;
      state.mode = modeKey;
      state.layers = { ...preset.layers };
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === modeKey));
      document.body.classList.toggle("show-marker-labels", Boolean(preset.labels));
      renderLayerControls();
      if (state.layers.roads) await ensureRoadsLoaded();
      adapter.setLayerVisibility(state.layers);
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
      if (!collapsed && window.innerWidth <= 780 && detailDrawer.classList.contains("open")) {
        closeDetail();
      }
    });
    document.getElementById("btnCloseLeft").addEventListener("click", () => {
      leftDrawer.classList.add("collapsed");
      document.getElementById("btnToggleLayers").classList.remove("active");
      document.getElementById("btnToggleLayers").setAttribute("aria-expanded", "false");
    });
    document.getElementById("btnResetLayers").addEventListener("click", () => setMode(state.mode));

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
