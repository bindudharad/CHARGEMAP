/* ChargeMap 5-Card 3D Perspective Capability Gallery + Capability Grid Inspector */
(function initChargeMapGallery() {
  const payload = window.__CHARGEMAP_DATA__ || {};
  const routes = payload.routes || {};
  const mapUrl = routes.infrastructure_map || "/workspace/Infrastructure_Map";
  const demandUrl = routes.ev_demand || "/workspace/EV_Demand_Analysis";
  const distSimUrl = routes.distance_similarity || "/workspace/Distance_Similarity_Analysis";
  const clusteringUrl = routes.spatial_clustering || "/workspace/Spatial_Clustering";
  const optimalUrl = routes.optimal_location || "/workspace/Optimal_Charging_Location";

  const track = document.getElementById("galleryTrack");
  const prevBtn = document.getElementById("galleryPrev");
  const nextBtn = document.getElementById("galleryNext");
  const progressBar = document.getElementById("galleryProgress");
  const detailTitle = document.getElementById("galleryDetailTitle");
  const detailDesc = document.getElementById("galleryDetailDesc");
  const detailLink = document.getElementById("galleryDetailLink");

  const capabilityMeta = [
    {
      title: "01 — Geographic Intelligence",
      desc: "Verified KGIS Tumakuru City Corporation boundary (64.12 km²), metric EPSG:32643 grid tessellation (250m / 500m / 1000m), and 5,417 OSM road segments.",
      href: mapUrl,
      label: "Open Infrastructure Map ↗",
      external: true,
    },
    {
      title: "02 — EV Demand Analysis",
      desc: "Reproducible weighted demand scoring combining EV adoption proxy, population indicators, commercial activity, employment, and road access.",
      href: demandUrl,
      label: "Open EV Demand Analysis ↗",
      external: true,
    },
    {
      title: "03 — Distance and Similarity Measures",
      desc: "Geodesic Haversine, UTM Euclidean & Manhattan, OSRM road-network routing, and Cosine/Pearson demand-profile similarity across Tumakuru zones.",
      href: distSimUrl,
      label: "Open Distance & Similarity Studio ↗",
      external: true,
    },
    {
      title: "04 — Spatial Clustering",
      desc: "K-Means partitioning, DBSCAN density-based hotspot discovery, and PAM K-Medoids clustering across Tumakuru demand cells (Milestone 6).",
      href: clusteringUrl,
      label: "Open Spatial Clustering Studio ↗",
      external: true,
    },
    {
      title: "05 — Optimal Charger Placement",
      desc: "Coverage gap diagnostics and maximum-coverage location-allocation optimization via PuLP MILP for candidate charging sites (M7–M8).",
      href: optimalUrl,
      label: "Open Optimal Location Studio ↗",
      external: true,
    },
  ];

  let activeIndex = 2;

  function renderGallery(idx, scrubOffset) {
    if (!track) return;
    const cards = [...track.querySelectorAll(".gallery-card")];
    if (!cards.length) return;

    activeIndex = ((idx % cards.length) + cards.length) % cards.length;
    const isMobile = window.innerWidth < 720;
    const spacing = isMobile ? 132 : 235;
    const fineShift = typeof scrubOffset === "number" ? scrubOffset : 0;

    cards.forEach((card, i) => {
      const offset = i - activeIndex - fineShift;
      const absOff = Math.abs(offset);
      const tx = offset * spacing;
      const rot = Math.max(-44, Math.min(44, offset * (isMobile ? -26 : -22)));
      const scale = Math.max(0.62, 1.05 - absOff * 0.13);
      const tz = 65 - absOff * 110;
      const opacity = absOff > 2.8 ? 0 : Math.max(0.36, 1 - absOff * 0.2);

      card.classList.toggle("active", Math.round(i - fineShift) === activeIndex || i === activeIndex);
      card.style.transform = `translate3d(${tx.toFixed(1)}px, 0, ${tz.toFixed(1)}px) rotateY(${rot.toFixed(1)}deg) scale(${scale.toFixed(3)})`;
      card.style.opacity = String(opacity.toFixed(3));
      card.style.zIndex = String(Math.round(25 - absOff * 4));
      card.style.pointerEvents = absOff > 2.8 ? "none" : "auto";
    });

    if (progressBar) {
      progressBar.style.width = `${((activeIndex + 1) / cards.length) * 100}%`;
    }

    const meta = capabilityMeta[activeIndex];
    if (meta) {
      if (detailTitle) detailTitle.textContent = meta.title;
      if (detailDesc) detailDesc.textContent = meta.desc;
      if (detailLink) {
        detailLink.textContent = meta.label;
        detailLink.setAttribute("href", meta.href);
        if (meta.external) {
          detailLink.setAttribute("target", "_blank");
          detailLink.setAttribute("rel", "noopener noreferrer");
        } else {
          detailLink.removeAttribute("target");
          detailLink.removeAttribute("rel");
        }
      }
    }
  }

  if (prevBtn) prevBtn.addEventListener("click", () => renderGallery(activeIndex - 1));
  if (nextBtn) nextBtn.addEventListener("click", () => renderGallery(activeIndex + 1));

  if (track) {
    const cards = [...track.querySelectorAll(".gallery-card")];
    cards.forEach((card, i) => {
      card.addEventListener("click", () => renderGallery(i));
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          renderGallery(i);
        }
      });
    });
  }

  window.addEventListener("resize", () => renderGallery(activeIndex));

  // Called continuously by GSAP ScrollTrigger during pinned Scene 02 scrub
  window.__setChargeMapGalleryProgress = function setGalleryProgress(p) {
    if (!track) return;
    const cards = track.querySelectorAll(".gallery-card");
    if (!cards.length) return;
    const continuous = Math.max(0, Math.min(cards.length - 1, p * (cards.length - 1)));
    const nearest = Math.round(continuous);
    renderGallery(nearest, continuous - nearest);
  };

  renderGallery(2);

  // Scene 04: Interactive Capability Grid selection & detail panel
  const capCards = [...document.querySelectorAll(".risk-card")];
  const capTitle = document.getElementById("capDetailTitle");
  const capText = document.getElementById("capDetailText");
  const capStatus = document.getElementById("capDetailStatus");
  const capLink = document.getElementById("capDetailLink");

  const capDetails = [
    {
      title: "01 / Geographic Intelligence — Real Tumakuru GIS Layer",
      text: "Verified KGIS Tumakuru City Corporation boundary (EPSG:4326 storage, EPSG:32643 UTM Zone 43N calculations), deterministic 250m / 500m / 1000m grids, and 5,417 OpenStreetMap street segments.",
      status: "ACTIVE · MILESTONE 2",
      href: mapUrl,
      label: "Open Infrastructure Map ↗",
      external: true,
    },
    {
      title: "02 / EV Demand Analysis — Multi-Factor Spatial Scoring",
      text: "Explicitly labelled SYNTHETIC grid-cell demand dataset generated from urban activity anchors, road proximity, population proxies, and normalized demand weights (0.40 / 0.30 / 0.20 / 0.10).",
      status: "ACTIVE · MILESTONE 3",
      href: demandUrl,
      label: "Open Demand Analysis ↗",
      external: true,
    },
    {
      title: "03 / Distance & Similarity Measures — Spatial & Profile Math",
      text: "Separates geodesic Haversine, projected EPSG:32643 Euclidean & Manhattan, and optional OSRM road routes from Cosine Similarity & Pearson Correlation across Tumakuru zones.",
      status: "ACTIVE · MILESTONE 4–5",
      href: distSimUrl,
      label: "Open Distance & Similarity Studio ↗",
      external: true,
    },
    {
      title: "04 / Spatial Clustering — Demand Hotspot Discovery",
      text: "Applies K-Means partitioning, DBSCAN density hotspot detection (with explicit noise flagging), and genuine PAM K-Medoids representative selection on Tumakuru cells.",
      status: "ACTIVE · MILESTONE 6",
      href: clusteringUrl,
      label: "Open Spatial Clustering Studio ↗",
      external: true,
    },
    {
      title: "05 / Optimal Charger Placement — Location-Allocation Solver",
      text: "Evaluates 40 road-aligned synthetic candidate locations against coverage thresholds and station budgets via PuLP MILP maximum-coverage optimization.",
      status: "ACTIVE · MILESTONE 7–8",
      href: optimalUrl,
      label: "Open Optimal Location Studio ↗",
      external: true,
    },
  ];

  function selectCapability(idx) {
    capCards.forEach((c, i) => c.classList.toggle("selected", i === idx));
    const item = capDetails[idx];
    if (!item) return;
    if (capTitle) capTitle.textContent = item.title;
    if (capText) capText.textContent = item.text;
    if (capStatus) capStatus.textContent = item.status;
    if (capLink) {
      capLink.textContent = item.label;
      capLink.setAttribute("href", item.href);
      if (item.external) {
        capLink.setAttribute("target", "_blank");
        capLink.setAttribute("rel", "noopener noreferrer");
      } else {
        capLink.removeAttribute("target");
        capLink.removeAttribute("rel");
      }
    }
  }

  capCards.forEach((card, i) => {
    card.addEventListener("click", () => selectCapability(i));
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        selectCapability(i);
      }
    });
  });
  if (capCards.length) selectCapability(0);
})();
