/* ChargeMap 2D Leaflet Fallback Engine (used automatically when WebGL is unavailable or ?fallback=2d) */
(function initChargeMap2DFallback() {
  "use strict";

  function createFallback2DAdapter(container, payload, callbacks) {
    if (!window.L) {
      throw new Error("Leaflet fallback library is unavailable.");
    }
    const L = window.L;
    const center = payload.study_area.center || [77.11, 13.34];
    const map = L.map(container, {
      center: [center[1], center[0]],
      zoom: 12,
      zoomControl: false,
      attributionControl: true,
    });

    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors (ODbL 1.0)",
      maxZoom: 19,
    }).addTo(map);

    tiles.on("tileerror", () => {
      if (callbacks.onStatus) {
        callbacks.onStatus("2D Fallback Active — External OSM tiles unavailable; local vector GIS layers remain active.");
      }
    });

    const groups = {
      boundary: L.layerGroup().addTo(map),
      grid: L.layerGroup().addTo(map),
      demand: L.layerGroup(),
      clusters: L.layerGroup(),
      coverage_cells: L.layerGroup(),
      underserved: L.layerGroup(),
      coverage_zones: L.layerGroup(),
      roads: L.layerGroup(),
      context: L.layerGroup().addTo(map),
      candidates: L.layerGroup(),
      stations: L.layerGroup().addTo(map),
    };

    const markerMap = new Map();
    const clusterColors = callbacks.clusterColors;

    function populateDataset(data) {
      ["boundary", "grid", "demand", "clusters", "coverage_cells", "underserved", "coverage_zones", "context", "candidates", "stations"].forEach((k) => {
        groups[k].clearLayers();
      });
      markerMap.clear();

      // Boundary
      L.geoJSON(data.boundary_geojson, {
        style: { color: "#00D9FF", weight: 2.2, dashArray: "6 4", fillColor: "#00D9FF", fillOpacity: 0.03 },
      }).addTo(groups.boundary);

      // Grid
      L.geoJSON(data.grid_geojson, {
        style: { color: "#2b4658", weight: 0.7, fillColor: "#00D9FF", fillOpacity: 0.03 },
      }).addTo(groups.grid);

      // Demand Choropleth
      L.geoJSON(data.grid_geojson, {
        style: (f) => {
          const s = Number((f.properties && f.properties.demand_score) || 0);
          const fill = s >= 75 ? "#FF6B6B" : s >= 65 ? "#F5B742" : s >= 35 ? "#00D9FF" : "#0B4F6C";
          return { color: "#101820", weight: 0.5, fillColor: fill, fillOpacity: 0.58 };
        },
      }).addTo(groups.demand);

      // Clusters
      L.geoJSON(data.grid_geojson, {
        style: (f) => {
          const cid = f.properties ? f.properties.cluster_id : 0;
          return { color: "#101820", weight: 0.5, fillColor: clusterColors[(cid || 0) % clusterColors.length] || "#00D9FF", fillOpacity: 0.58 };
        },
      }).addTo(groups.clusters);

      // Coverage cells
      L.geoJSON(data.grid_geojson, {
        style: (f) => {
          const p = f.properties || {};
          if (p.newly_covered_by) return { color: "#F5B742", weight: 0.9, fillColor: "#F5B742", fillOpacity: 0.52 };
          return p.is_covered
            ? { color: "#0c3a3a", weight: 0.5, fillColor: "#00E5B5", fillOpacity: 0.34 }
            : { color: "#3d1b22", weight: 0.5, fillColor: "#FF6B6B", fillOpacity: 0.42 };
        },
      }).addTo(groups.coverage_cells);

      // Underserved cells
      L.geoJSON(data.grid_geojson, {
        filter: (f) => Boolean(f.properties && f.properties.is_underserved),
        style: { color: "#FF6B6B", weight: 1.2, fillColor: "#FF6B6B", fillOpacity: 0.48 },
      }).addTo(groups.underserved);

      // Coverage circles
      L.geoJSON(data.coverage_circles_geojson, {
        style: (f) => {
          const isOpt = f.properties && f.properties.kind === "optimized";
          return {
            color: isOpt ? "#F5B742" : "#00D9FF",
            weight: isOpt ? 2.0 : 1.3,
            dashArray: isOpt ? "6 4" : "3 3",
            fillColor: isOpt ? "#F5B742" : "#00D9FF",
            fillOpacity: isOpt ? 0.08 : 0.05,
          };
        },
      }).addTo(groups.coverage_zones);

      // Build custom EV markers
      function addMarkers(items, targetGroup, kindDefault) {
        (items || []).forEach((item) => {
          const kind =
            item.kind === "candidate"
              ? item.optimizer_selected
                ? "optimized"
                : "candidate"
              : item.marker_style || kindDefault;
          const iconHtml = callbacks.buildMarkerHTML(item, kind, false);
          const size = kind === "candidate" ? [34, 40] : kind === "optimized" ? [42, 48] : [40, 48];
          const icon = L.divIcon({
            className: "",
            html: iconHtml,
            iconSize: size,
            iconAnchor: [size[0] / 2, size[1] - 2],
          });
          const m = L.marker([item.latitude, item.longitude], { icon, keyboard: true });
          m.on("click", () => callbacks.onSelect(item.kind, item.id));
          m.addTo(targetGroup);
          markerMap.set(`${item.kind}:${item.id}`, { marker: m, item, kind });
        });
      }

      addMarkers(data.stations, groups.stations, "existing");
      addMarkers(data.candidates, groups.candidates, "candidate");
    }

    populateDataset(payload);

    const bounds = payload.study_area.bounds;
    if (bounds && bounds.length === 4) {
      map.fitBounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]], { padding: [24, 24] });
    }

    map.on("moveend zoomend", () => {
      callbacks.onCameraChange({
        zoom: map.getZoom(),
        pitch: 0,
        bearing: 0,
      });
    });

    let roadsLoaded = false;

    return {
      engineName: "Leaflet 2D Fallback",
      is3D: false,
      updateDataset(newPayload) {
        populateDataset(newPayload);
      },
      setLayerVisibility(layerState) {
        const setG = (key, show) => {
          const g = groups[key];
          if (!g) return;
          if (show && !map.hasLayer(g)) g.addTo(map);
          if (!show && map.hasLayer(g)) map.removeLayer(g);
        };
        setG("stations", layerState.stations);
        setG("candidates", layerState.candidates);
        setG("boundary", layerState.boundary);
        setG("grid", layerState.grid);
        setG("demand", layerState.demand);
        setG("clusters", layerState.clusters);
        setG("coverage_zones", layerState.coverage_zones);
        setG("coverage_cells", layerState.coverage_cells);
        setG("underserved", layerState.underserved);
        setG("roads", layerState.roads);
        setG("context", layerState.context);
      },
      loadRoads(roadsGeojson) {
        if (roadsLoaded || !roadsGeojson) return;
        roadsLoaded = true;
        L.geoJSON(roadsGeojson, {
          style: (f) => ({
            color: f.properties && f.properties.major ? "#4E7A96" : "#223442",
            weight: f.properties && f.properties.major ? 1.8 : 0.8,
            opacity: 0.72,
          }),
        }).addTo(groups.roads);
      },
      setSelected(kind, id) {
        markerMap.forEach((entry, key) => {
          const isSel = key === `${kind}:${id}`;
          const el = entry.marker.getElement();
          if (el) {
            const inner = el.querySelector(".ev-marker");
            if (inner) inner.classList.toggle("selected", isSel);
          }
        });
      },
      updateSelectionContext(contextData) {
        groups.context.clearLayers();
        if (!contextData) return;
        if (contextData.coveredCells && contextData.coveredCells.features.length) {
          L.geoJSON(contextData.coveredCells, {
            style: (f) => {
              const isUnique = f.properties && f.properties._ctx === "unique";
              return {
                color: isUnique ? "#00E5B5" : "#00D9FF",
                weight: isUnique ? 1.6 : 1.0,
                fillColor: isUnique ? "#00E5B5" : "#00D9FF",
                fillOpacity: isUnique ? 0.34 : 0.16,
              };
            },
          }).addTo(groups.context);
        }
        if (contextData.radiusCircle && contextData.radiusCircle.features.length) {
          L.geoJSON(contextData.radiusCircle, {
            style: { color: "#00D9FF", weight: 2.2, dashArray: "6 4", fillOpacity: 0.04 },
          }).addTo(groups.context);
        }
        if (contextData.links && contextData.links.features.length) {
          L.geoJSON(contextData.links, {
            style: { color: "#00E5B5", weight: 2.0, dashArray: "5 4", opacity: 0.9 },
          }).addTo(groups.context);
        }
      },
      flyTo(lon, lat, zoom) {
        map.flyTo([lat, lon], Math.max(map.getZoom(), zoom || 14), { duration: 0.7 });
      },
      resetCamera() {
        if (bounds && bounds.length === 4) {
          map.fitBounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]], { padding: [24, 24] });
        }
      },
      zoomIn() { map.zoomIn(); },
      zoomOut() { map.zoomOut(); },
      adjustPitch() {},
      adjustBearing() {},
      resetNorth() {},
      set3DMode() {},
      getCameraState() {
        const c = map.getCenter();
        return { zoom: map.getZoom(), pitch: 0, bearing: 0, lat: c.lat, lon: c.lng };
      },
      getBuildingCount() { return 0; },
      resize() { map.invalidateSize(); },
    };
  }

  window.ChargeMapFallback2D = { createFallback2DAdapter };
})();
