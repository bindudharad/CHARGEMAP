/* ChargeMap Tumakuru Dark-Cyber GIS Control Room + 3D Analytical Insights Deck */
(function initChargeMapMapAndDeck() {
  const payload = window.__CHARGEMAP_DATA__ || {};
  const mapData = payload.map_data || {};

  function haversineKm(lat1, lon1, lat2, lon2) {
    const toRad = (deg) => (deg * Math.PI) / 180;
    const R = 6371.0088;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
    return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  const el = document.getElementById("tumakuruMapPreview");
  const inspectorEl = document.getElementById("cellInspectorBox");

  if (el && window.L) {
    const L = window.L;
    const map = L.map(el, {
      center: [mapData.center_lat || 13.34, mapData.center_lon || 77.1],
      zoom: 12,
      scrollWheelZoom: false,
      attributionControl: true,
    });

    const tileLayer = L.tileLayer(
      "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
      {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 19,
      }
    ).addTo(map);

    tileLayer.on("tileerror", () => {
      const note = document.getElementById("tileOfflineNotice");
      if (note) note.hidden = false;
    });

    const layers = {};
    const stationPoints = [];
    if (mapData.stations_geojson && Array.isArray(mapData.stations_geojson.features)) {
      mapData.stations_geojson.features.forEach((f) => {
        if (f.geometry && Array.isArray(f.geometry.coordinates)) {
          stationPoints.push({
            id: (f.properties && f.properties.station_id) || "STN",
            name: (f.properties && f.properties.station_name) || "Station",
            lon: f.geometry.coordinates[0],
            lat: f.geometry.coordinates[1],
          });
        }
      });
    }

    let activeNearestLine = null;
    let selectedGridLayer = null;

    function updateInspectorForCell(p) {
      if (!inspectorEl || !p) return;
      let nearestTxt = "Generate synthetic stations to measure proximity.";
      const clat = Number(p.centroid_latitude);
      const clon = Number(p.centroid_longitude);
      if (stationPoints.length && Number.isFinite(clat) && Number.isFinite(clon)) {
        let best = null;
        let bestDist = Infinity;
        stationPoints.forEach((s) => {
          const d = haversineKm(clat, clon, s.lat, s.lon);
          if (d < bestDist) {
            bestDist = d;
            best = s;
          }
        });
        if (best) {
          nearestTxt = `${best.id} (${bestDist.toFixed(2)} km Haversine straight-line)`;
          if (activeNearestLine) map.removeLayer(activeNearestLine);
          activeNearestLine = L.polyline(
            [
              [clat, clon],
              [best.lat, best.lon],
            ],
            {
              color: "#00e5ff",
              weight: 2.2,
              dashArray: "6 5",
              opacity: 0.92,
            }
          ).addTo(map);
        }
      }

      const demandTxt =
        p.demand_score != null
          ? `${p.demand_score} · ${p.demand_category} (SYNTHETIC)`
          : "Not scored";

      inspectorEl.innerHTML =
        `<div><strong>CELL:</strong> ${p.cell_id || "-"}</div>` +
        `<div><strong>AREA:</strong> ${p.area_sqkm || "-"} km²</div>` +
        `<div><strong>ZONE:</strong> ${p.zone_type || "N/A"}</div>` +
        `<div><strong>DEMAND:</strong> ${demandTxt}</div>` +
        `<div><strong>NEAREST SYNTHETIC STN:</strong> ${nearestTxt}</div>`;
    }

    if (mapData.roads_geojson && mapData.roads_geojson.features && mapData.roads_geojson.features.length) {
      layers.roads = L.geoJSON(mapData.roads_geojson, {
        style: () => ({ color: "#385263", weight: 1.2, opacity: 0.55 }),
      });
    }

    if (mapData.boundary_geojson) {
      layers.boundary = L.geoJSON(mapData.boundary_geojson, {
        style: () => ({
          color: "#00e5ff",
          weight: 2.2,
          dashArray: "6 4",
          fillColor: "#00e5ff",
          fillOpacity: 0.03,
        }),
      }).addTo(map);
      try {
        map.fitBounds(layers.boundary.getBounds(), { padding: [16, 16] });
      } catch (_e) {}
    }

    if (mapData.grid_geojson && mapData.grid_geojson.features && mapData.grid_geojson.features.length) {
      layers.grid = L.geoJSON(mapData.grid_geojson, {
        style: (feature) => {
          const score = feature.properties && feature.properties.demand_score;
          let fill = "#0ea5e9";
          let op = 0.09;
          if (typeof score === "number") {
            op = 0.25;
            fill = score >= 65 ? "#ff6b6b" : score >= 35 ? "#f59e0b" : "#00e5ff";
          }
          return { color: "#00e5ff", weight: 0.7, opacity: 0.45, fillColor: fill, fillOpacity: op };
        },
        onEachFeature: (feature, layer) => {
          const p = feature.properties || {};
          const scoreTxt =
            p.demand_score != null ? `${p.demand_score} (${p.demand_category}, SYNTHETIC)` : "Not scored";
          layer.bindPopup(
            `<strong>${p.cell_id || "Cell"}</strong><br>` +
              `Area: ${p.area_sqkm || "-"} km²<br>` +
              `Zone: ${p.zone_type || "N/A"}<br>` +
              `Demand: ${scoreTxt}`
          );
          layer.on("click", () => {
            if (selectedGridLayer && layers.grid) {
              layers.grid.resetStyle(selectedGridLayer);
            }
            selectedGridLayer = layer;
            layer.setStyle({ color: "#ffffff", weight: 2.2, fillOpacity: 0.45 });
            updateInspectorForCell(p);
          });
        },
      }).addTo(map);

      // Populate initial inspector with top demand cell
      const firstFeat = mapData.grid_geojson.features
        .slice()
        .sort((a, b) => ((b.properties && b.properties.demand_score) || 0) - ((a.properties && a.properties.demand_score) || 0))[0];
      if (firstFeat && firstFeat.properties) {
        updateInspectorForCell(firstFeat.properties);
      }
    }

    if (mapData.stations_geojson && mapData.stations_geojson.features && mapData.stations_geojson.features.length) {
      layers.stations = L.geoJSON(mapData.stations_geojson, {
        pointToLayer: (_feat, latlng) =>
          L.circleMarker(latlng, {
            radius: 6.5,
            color: "#ffffff",
            weight: 1.8,
            fillColor: "#00e5ff",
            fillOpacity: 0.95,
          }),
        onEachFeature: (feat, layer) => {
          const p = feat.properties || {};
          layer.bindPopup(
            `<strong>[SYNTHETIC STATION] ${p.station_id}</strong><br>` +
              `${p.station_name || ""}<br>` +
              `${p.charger_type || ""} (${p.power_kw || ""} kW)`
          );
        },
      }).addTo(map);
    }

    if (mapData.candidates_geojson && mapData.candidates_geojson.features && mapData.candidates_geojson.features.length) {
      layers.candidates = L.geoJSON(mapData.candidates_geojson, {
        pointToLayer: (_feat, latlng) =>
          L.circleMarker(latlng, {
            radius: 4.5,
            color: "#030507",
            weight: 1.2,
            fillColor: "#f59e0b",
            fillOpacity: 0.9,
          }),
        onEachFeature: (feat, layer) => {
          const p = feat.properties || {};
          layer.bindPopup(
            `<strong>[SYNTHETIC CANDIDATE] ${p.candidate_id}</strong><br>` +
              `Demand Score: ${p.nearby_demand_score || "-"}<br>` +
              `Feasibility: ${p.land_feasibility || "UNKNOWN"}`
          );
        },
      });
    }

    const bindToggle = (checkboxId, layerKey) => {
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
    };

    bindToggle("toggleBoundary", "boundary");
    bindToggle("toggleGrid", "grid");
    bindToggle("toggleRoads", "roads");
    bindToggle("toggleStations", "stations");
    bindToggle("toggleCandidates", "candidates");

    // Invalidate Leaflet size after initial layout/scroll settle
    setTimeout(() => map.invalidateSize(), 350);
  }

  // Stacked 3D Analytical Insights Card Deck (inspired by reference video deck)
  const deckCards = [...document.querySelectorAll(".deck-card")];
  const deckPrev = document.getElementById("deckPrev");
  const deckNext = document.getElementById("deckNext");
  let deckIdx = 0;

  function renderDeck() {
    if (!deckCards.length) return;
    const total = deckCards.length;
    deckCards.forEach((card, i) => {
      const pos = (i - deckIdx + total) % total;
      if (pos === 0) {
        card.style.transform = "translate3d(0px, 0px, 0px)";
        card.style.opacity = "1";
        card.style.zIndex = "10";
        card.style.borderColor = "rgba(0, 229, 255, 0.55)";
      } else {
        const ty = -pos * 18;
        const tz = -pos * 46;
        const sc = Math.max(0.84, 1 - pos * 0.045);
        card.style.transform = `translate3d(${pos * 10}px, ${ty}px, ${tz}px) scale(${sc})`;
        card.style.opacity = pos > 3 ? "0.18" : String(Math.max(0.32, 1 - pos * 0.22));
        card.style.zIndex = String(10 - pos);
        card.style.borderColor = "rgba(0, 229, 255, 0.16)";
      }
    });
  }

  if (deckPrev) {
    deckPrev.addEventListener("click", () => {
      deckIdx = (deckIdx - 1 + deckCards.length) % deckCards.length;
      renderDeck();
    });
  }
  if (deckNext) {
    deckNext.addEventListener("click", () => {
      deckIdx = (deckIdx + 1) % deckCards.length;
      renderDeck();
    });
  }
  deckCards.forEach((c) => {
    c.addEventListener("click", () => {
      deckIdx = (deckIdx + 1) % deckCards.length;
      renderDeck();
    });
  });
  renderDeck();
})();
