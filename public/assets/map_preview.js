/* ChargeMap — Presentation-Ready Interactive Tumakuru Map Preview (Live /api/map3d-data) */
(function initChargeMapPreview() {
  const el = document.getElementById("tumakuruMapPreview");
  const inspectorEl = document.getElementById("cellInspectorBox");
  if (!el || !window.L) return;

  const L = window.L;
  const map = L.map(el, {
    center: [13.3442, 77.1089],
    zoom: 12,
    scrollWheelZoom: false,
    attributionControl: true,
  });

  window.__CHARGEMAP_INVALIDATE_MAP__ = function () {
    try {
      map.invalidateSize();
    } catch (_e) {}
  };

  const tileLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(map);

  tileLayer.on("tileerror", () => {
    const note = document.getElementById("tileOfflineNotice");
    if (note) note.hidden = false;
  });

  function makeEvPumpIcon(variant) {
    const size = variant === "optimal" ? 34 : variant === "existing" ? 30 : 20;
    const cls =
      variant === "optimal"
        ? "ev-marker-wrap ev-marker-optimal"
        : variant === "existing"
        ? "ev-marker-wrap ev-marker-existing"
        : "ev-marker-wrap ev-marker-candidate";

    const svg =
      variant === "candidate"
        ? `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#04080f" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5" fill="#04080f"/></svg>`
        : `<svg width="${variant === "optimal" ? 20 : 17}" height="${variant === "optimal" ? 20 : 17}" viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 20V5a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v15"/><path d="M3 20h15"/><path d="M16 8h2a2 2 0 0 1 2 2v4a2 2 0 0 0 2 2v0"/><path d="M11 7l-2 4h3l-1.5 4"/></svg>`;

    return L.divIcon({
      className: "",
      html: `<div class="${cls}" style="width:${size}px;height:${size}px;">${svg}</div>`,
      iconSize: [size, size],
      iconAnchor: [size / 2, size / 2],
      popupAnchor: [0, -size / 2],
    });
  }

  const layers = {};
  let selectedGridLayer = null;

  function updateInspector(p) {
    if (!inspectorEl || !p) return;
    const statusText = p.is_covered
      ? "Covered within 2.0 km"
      : p.newly_covered_by
      ? `Covered after optimization (${p.newly_covered_by})`
      : "Underserved gap (> 2.0 km)";

    inspectorEl.innerHTML =
      `<div><strong>Selected Grid Cell:</strong> ${p.cell_id || "-"}</div>` +
      `<div><strong>Zone:</strong> ${p.zone_type || "Urban"} &middot; <strong>Demand:</strong> ${p.demand_score ?? "-"} (${p.demand_category || "Synthetic"})</div>` +
      `<div><strong>Nearest Existing Station:</strong> ${p.nearest_station_id || "-"} (${p.nearest_distance_km != null ? Number(p.nearest_distance_km).toFixed(2) + " km" : "-"})</div>` +
      `<div><strong>Status:</strong> ${statusText}</div>`;
  }

  function bindToggle(checkboxId, layerKey) {
    const cb = document.getElementById(checkboxId);
    const layer = layers[layerKey];
    if (!cb) return;
    if (!layer) {
      cb.disabled = true;
      cb.checked = false;
      return;
    }
    cb.addEventListener("change", () => {
      if (cb.checked) layer.addTo(map);
      else map.removeLayer(layer);
    });
  }

  fetch("/api/map3d-data")
    .then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    })
    .then((data) => {
      // 1. Verified KGIS Study Boundary
      if (data.boundary_geojson) {
        layers.boundary = L.geoJSON(data.boundary_geojson, {
          style: () => ({
            color: "#00e5ff",
            weight: 3,
            dashArray: "8 5",
            fillColor: "#00e5ff",
            fillOpacity: 0.04,
          }),
        }).addTo(map);
        try {
          map.fitBounds(layers.boundary.getBounds(), { padding: [20, 20] });
        } catch (_e) {}
      }

      // 2. 315 Analytical Grid Cells (Demand Overlay)
      if (data.grid_geojson && Array.isArray(data.grid_geojson.features)) {
        layers.grid = L.geoJSON(data.grid_geojson, {
          style: (feature) => {
            const score = feature.properties && feature.properties.demand_score;
            let fill = "#0ea5e9";
            let op = 0.16;
            if (typeof score === "number") {
              op = 0.28;
              fill = score >= 65 ? "#fb7185" : score >= 35 ? "#f59e0b" : "#38bdf8";
            }
            return { color: "#00e5ff", weight: 0.8, opacity: 0.45, fillColor: fill, fillOpacity: op };
          },
          onEachFeature: (feature, layer) => {
            const p = feature.properties || {};
            layer.bindPopup(
              `<div style="font-size:15px;line-height:1.5;">` +
                `<strong>${p.cell_id || "Grid Cell"}</strong><br>` +
                `Zone: ${p.zone_type || "Urban"}<br>` +
                `Demand Score: <strong>${p.demand_score ?? "-"}</strong> (${p.demand_category || "Synthetic"})<br>` +
                `Nearest Station: ${p.nearest_distance_km != null ? Number(p.nearest_distance_km).toFixed(2) + " km" : "-"}` +
              `</div>`
            );
            layer.on("click", () => {
              if (selectedGridLayer && layers.grid) {
                layers.grid.resetStyle(selectedGridLayer);
              }
              selectedGridLayer = layer;
              layer.setStyle({ color: "#ffffff", weight: 2.5, fillOpacity: 0.5 });
              updateInspector(p);
            });
          },
        }).addTo(map);

        const topCell = data.grid_geojson.features
          .slice()
          .sort((a, b) => ((b.properties && b.properties.demand_score) || 0) - ((a.properties && a.properties.demand_score) || 0))[0];
        if (topCell && topCell.properties) {
          updateInspector(topCell.properties);
        }
      }

      // 3. Existing Synthetic EV Charging Stations (12)
      if (Array.isArray(data.stations) && data.stations.length) {
        const existingGroup = L.layerGroup();
        const icon = makeEvPumpIcon("existing");
        data.stations.forEach((s) => {
          if (typeof s.latitude !== "number" || typeof s.longitude !== "number") return;
          const power = s.infrastructure && s.infrastructure.power_kw ? `${s.infrastructure.power_kw} kW` : "";
          const ctype = s.infrastructure && s.infrastructure.charger_current_type ? s.infrastructure.charger_current_type : "";
          L.marker([s.latitude, s.longitude], { icon })
            .bindPopup(
              `<div style="font-size:15px;line-height:1.5;">` +
                `<strong>${s.id}</strong> (Synthetic Existing)<br>` +
                `${s.name || "EV Station"}<br>` +
                `${ctype} ${power}` +
              `</div>`
            )
            .addTo(existingGroup);
        });
        layers.stations = existingGroup.addTo(map);
      }

      // 4. Candidate Sites (40) & Recommended Optimal Sites (3)
      if (Array.isArray(data.candidates) && data.candidates.length) {
        const candGroup = L.layerGroup();
        const optGroup = L.layerGroup();
        const candIcon = makeEvPumpIcon("candidate");
        const optIcon = makeEvPumpIcon("optimal");

        data.candidates.forEach((c) => {
          if (typeof c.latitude !== "number" || typeof c.longitude !== "number") return;
          if (c.optimizer_selected) {
            L.marker([c.latitude, c.longitude], { icon: optIcon, zIndexOffset: 500 })
              .bindPopup(
                `<div style="font-size:15px;line-height:1.5;">` +
                  `<strong>${c.id}</strong> — Recommended Site<br>` +
                  `${c.name || "Optimal Candidate"}<br>` +
                  `Selected by Live MILP Optimizer` +
                `</div>`
              )
              .addTo(optGroup);
          } else {
            L.marker([c.latitude, c.longitude], { icon: candIcon })
              .bindPopup(
                `<div style="font-size:15px;line-height:1.5;">` +
                  `<strong>${c.id}</strong> (Synthetic Candidate)<br>` +
                  `${c.name || "Candidate Site"}<br>` +
                  `Nearby Demand: ${c.nearby_demand_score_dataset ?? "-"}` +
                `</div>`
              )
              .addTo(candGroup);
          }
        });

        layers.candidates = candGroup.addTo(map);
        layers.optimal = optGroup.addTo(map);
      }

      bindToggle("toggleBoundary", "boundary");
      bindToggle("toggleGrid", "grid");
      bindToggle("toggleStations", "stations");
      bindToggle("toggleCandidates", "candidates");
      bindToggle("toggleOptimal", "optimal");

      setTimeout(() => map.invalidateSize(), 250);
    })
    .catch((err) => {
      if (inspectorEl) {
        inspectorEl.textContent = `Map data could not be loaded (${err.message}). Open the full Interactive Map to explore.`;
      }
    });
})();
