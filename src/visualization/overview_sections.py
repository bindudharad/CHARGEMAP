"""Modular HTML section builders for the rebuilt ChargeMap Cinematic Overview."""

from __future__ import annotations

import html
from typing import Any


def build_overview_body_html(payload: dict[str, Any]) -> str:
    """Build the dark-cyan cinematic HTML body across all 8 ChargeMap scenes and footer."""
    m = payload["metrics"]
    dist = payload["distance_sample"]
    sim = payload["similarity_sample"]
    routes = payload["routes"]
    zone_breakdown = payload.get("zone_breakdown", [])

    study_area = html.escape(str(m["study_area_name"]))
    boundary_label = html.escape(str(m["boundary_label"]))
    area_sqkm_str = f"{m['area_sqkm']:.2f} km²" if m["area_sqkm"] else "Pending"
    grid_res_label = f"{m['grid_size_m']} m × {m['grid_size_m']} m"
    grid_cells_str = f"{m['grid_cells']:,}" if m["grid_cells"] else "0"
    stations_str = f"{m['synthetic_stations']:,}" if m["synthetic_generated"] else "0 (Pending)"
    candidates_str = f"{m['candidate_sites']:,}" if m["synthetic_generated"] else "0 (Pending)"
    high_cells_str = f"{m['high_demand_cells']:,}" if m["synthetic_generated"] else "Pending"
    road_str = f"{m['road_segments']:,}" if m["road_segments"] else "Unavailable"
    mean_score_str = f"{m['mean_demand_score']:.2f}" if m["synthetic_generated"] else "Pending"

    map_url = html.escape(str(routes.get("infrastructure_map", "/workspace/Infrastructure_Map")))
    demand_url = html.escape(str(routes.get("ev_demand", "/workspace/EV_Demand_Analysis")))
    dist_sim_url = html.escape(
        str(routes.get("distance_similarity", "/workspace/Distance_Similarity_Analysis"))
    )
    clustering_url = html.escape(
        str(routes.get("spatial_clustering", "/workspace/Spatial_Clustering"))
    )
    coverage_url = html.escape(
        str(routes.get("charging_coverage", "/workspace/Charging_Coverage_Analysis"))
    )
    optimal_url = html.escape(
        str(routes.get("optimal_location", "/workspace/Optimal_Charging_Location"))
    )
    integrated_url = html.escape(
        str(routes.get("integrated_analysis", "/workspace/Integrated_Analysis"))
    )
    data_quality_url = html.escape(
        str(routes.get("data_quality", "/workspace/Data_Quality_And_Sources"))
    )
    real_mun_cnt = m.get("real_municipal_sites")
    real_mun_str = f"{real_mun_cnt:,}" if real_mun_cnt is not None else "0"
    real_dist_cnt = m.get("real_district_sites")
    worldpop_cnt = m.get("worldpop_2020_total")
    worldpop_str = f"{worldpop_cnt:,}" if worldpop_cnt is not None else "Pending"

    if m["boundary_status"] == "NOT_LOADED":
        map_notice = (
            '<div style="padding:12px 14px;border:1px solid #f59e0b;background:rgba(245,158,11,0.1);'
            'margin-bottom:12px;font:400 11px var(--mono);color:#fcd34d;">'
            "Study-area boundary not loaded yet. Launch "
            f'<a href="{map_url}" target="_blank" rel="noopener noreferrer" style="color:#00e5ff;text-decoration:underline;">'
            "Tumakuru Infrastructure Map</a> to load or upload a boundary polygon.</div>"
        )
    elif m["boundary_status"] != "VERIFIED_OFFICIAL_GIS":
        map_notice = (
            '<div style="padding:10px 14px;border:1px solid #f59e0b;background:rgba(245,158,11,0.1);'
            'margin-bottom:12px;font:400 11px var(--mono);color:#fcd34d;">'
            "Provisional / unverified study-area boundary active.</div>"
        )
    else:
        map_notice = ""

    dist_summary = (
        f"{html.escape(dist['origin_id'])} → {html.escape(dist['dest_id'])}: {dist['haversine_km']} km (Haversine)"
        if dist.get("is_real_calculation")
        else html.escape(dist["note"])
    )
    sim_summary = (
        f"{sim['cosine_similarity']} ({html.escape(sim['cell_a_id'])} vs {html.escape(sim['cell_b_id'])}, {sim['separation_km']} km apart)"
        if sim.get("is_real_calculation")
        else "Generate synthetic scenario to compute live Cosine Similarity"
    )

    if zone_breakdown:
        top_zone = zone_breakdown[0]
        zone_card_text = (
            f"Top synthetic demand zone: {html.escape(top_zone['zone_type'])} "
            f"({top_zone['cell_count']} cells, mean score {top_zone['mean_score']}, "
            f"{top_zone['high_count']} high-demand cells). Across all {grid_cells_str} cells, mean score is {mean_score_str}."
        )
    else:
        zone_card_text = "No synthetic zone breakdown generated yet. Run Milestone 3 scenario generation to inspect zone metrics."

    return f"""
<div class="cursor-glow" id="cursorGlow" aria-hidden="true"></div>
<div class="scroll-progress" id="scrollProgress" aria-hidden="true"></div>
<div class="story-scrub-label" id="storyScrubLabel" aria-hidden="true">SCROLL TO EXPLORE</div>

<header class="topbar" id="topbar">
  <a class="brand" href="#home" aria-label="ChargeMap Home">
    <span class="brand-mark"><span>⚡</span></span>
    <span>CHARGEMAP<small>EV INFRASTRUCTURE INTELLIGENCE</small></span>
  </a>
  <nav class="nav-links" id="navLinks" aria-label="Primary navigation">
    <a class="active" href="#home">Home</a>
    <a href="#experience">Capabilities</a>
    <a href="#pipeline">Pipeline</a>
    <a href="#capabilities">Coverage</a>
    <a href="#tumakuru-map">Tumakuru Map</a>
    <a href="#architecture">Engine</a>
  </nav>
  <a class="btn pill-cta nav-cta" href="{map_url}" target="_blank" rel="noopener noreferrer">Open GIS App ↗</a>
  <button class="menu-toggle" id="menuToggle" aria-label="Open menu" aria-expanded="false"><i></i><i></i></button>
</header>

<main>
  <!-- SCENE 01: FULL-VIEWPORT CINEMATIC HERO -->
  <section class="hero" id="home">
    <div class="hero-grid" aria-hidden="true"></div>
    <div class="hero-visual" aria-label="Conceptual 3D EV charging network visualization">
      <canvas id="hero3d"></canvas>
    </div>
    <div class="hero-scrim" aria-hidden="true"></div>

    <div class="hud hud-c">
      <small>SPATIAL ENGINE · EPSG:32643</small>
      <strong><span class="dot"></span> {grid_cells_str} GRID CELLS</strong>
      <small>{grid_res_label} METRIC TESSELLATION</small>
    </div>
    <div class="hud hud-a">
      <small>STUDY BOUNDARY · {boundary_label}</small>
      <strong><span class="dot teal"></span> {area_sqkm_str} TUMAKURU</strong>
      <small>{road_str} OSM ROAD SEGMENTS</small>
    </div>
    <div class="hud hud-b">
      <small>SYNTHETIC SCENARIO · SEED {m['random_seed']}</small>
      <strong><span class="dot amber"></span> {stations_str} STATIONS · {candidates_str} CANDIDATES</strong>
      <small>EXPLICITLY LABELLED SYNTHETIC DATA</small>
    </div>

    <div class="wrap hero-layout">
      <div class="hero-copy">
        <div class="eyebrow">GEOSPATIAL DECISION SUPPORT / TUMAKURU PILOT</div>
        <h1 class="hero-title">
          <span class="h-line">FIND THE <span class="h-cyan">DEMAND.</span></span>
          <span class="h-line">MEASURE THE <span class="h-cyan">DISTANCE.</span></span>
          <span class="h-line">PLACE CHARGERS <span class="h-script">Smarter.</span></span>
        </h1>
        <p class="hero-desc">
          An intelligent EV charging infrastructure planning platform combining verified municipal GIS geometry,
          multi-factor spatial demand scoring, geodesic accessibility, and optimization analytics.
        </p>
        <div class="hero-actions">
          <a class="btn primary" href="#experience">Explore the Experience <span aria-hidden="true">↓</span></a>
          <a class="btn" href="{map_url}" target="_blank" rel="noopener noreferrer">Explore Infrastructure Map <span aria-hidden="true">↗</span></a>
          <button class="btn judge-cta" id="openJudgeDemoBtn" type="button" aria-haspopup="dialog">🎯 Guided Judge Demo</button>
        </div>
        <div class="hero-meta">
          <span><b>01</b> / {study_area}</span>
          <span><b>02</b> / {grid_cells_str} Grid Cells</span>
          <span><b>03</b> / Real GIS + Synthetic EV</span>
        </div>
      </div>
    </div>

    <div class="hero-coord">13°20' N&nbsp;&nbsp; 77°06' E&nbsp;&nbsp; /&nbsp;&nbsp; TUMAKURU URBAN GRID</div>
    <div class="hero-scene-tag">CONCEPTUAL 3D EV NETWORK · NOT AN ACTUAL RECONSTRUCTION OF TUMAKURU</div>
    <div class="scroll-cue">SCROLL TO EXPLORE</div>
  </section>

  <!-- MARQUEE TICKER -->
  <div class="ticker" aria-hidden="true">
    <div class="ticker-track">
      <span>FIND THE DEMAND <i>✳</i></span>
      <span>MEASURE THE DISTANCE <i>✳</i></span>
      <span>PLACE CHARGERS SMARTER <i>✳</i></span>
      <span>TUMAKURU CITY CORPORATION · {area_sqkm_str.upper()} <i>✳</i></span>
      <span>HAVERSINE &amp; ROAD ACCESSIBILITY <i>✳</i></span>
      <span>COSINE SIMILARITY &amp; CLUSTERING <i>✳</i></span>
      <span>FIND THE DEMAND <i>✳</i></span>
      <span>MEASURE THE DISTANCE <i>✳</i></span>
      <span>PLACE CHARGERS SMARTER <i>✳</i></span>
      <span>TUMAKURU CITY CORPORATION · {area_sqkm_str.upper()} <i>✳</i></span>
    </div>
  </div>

  <!-- SCENE 02: 3D PERSPECTIVE CAPABILITY GALLERY (5 CARDS) -->
  <section class="gallery-section" id="experience">
    <div class="wrap">
      <div class="gallery-head">
        <div class="eyebrow">01 / FIVE-LAYER PLATFORM</div>
        <h2 class="display">PROVEN <span class="script-accent">Spatial</span> SCALE.</h2>
        <p class="gallery-sub">
          Scroll or step through the five analytical pillars transforming raw city geography into defensible EV charger placement.
        </p>
      </div>
    </div>

    <div class="gallery-stage">
      <div class="gallery-track" id="galleryTrack">
        <article class="gallery-card" data-card="0" tabindex="0" role="button" aria-label="Geographic Intelligence">
          <div class="card-art">
            <svg viewBox="0 0 180 180" aria-hidden="true">
              <g fill="none" stroke="#00e5ff" stroke-width="1.2">
                <polygon points="90,16 156,54 142,132 58,154 24,84" opacity="0.85"/>
                <line x1="24" y1="84" x2="156" y2="54" stroke-dasharray="3 5" opacity="0.45"/>
                <line x1="90" y1="16" x2="58" y2="154" stroke-dasharray="3 5" opacity="0.45"/>
                <rect x="64" y="64" width="52" height="52" stroke="#14b8a6" stroke-width="1.4"/>
                <circle cx="90" cy="90" r="6" fill="#00e5ff"/>
              </g>
            </svg>
          </div>
          <div class="card-caption">
            <small>01 / GIS</small>
            <h3>Geographic Intelligence</h3>
            <p>KGIS boundary, metric grids &amp; 5,417 OSM roads.</p>
          </div>
        </article>

        <article class="gallery-card" data-card="1" tabindex="0" role="button" aria-label="EV Demand Analysis">
          <div class="card-art">
            <svg viewBox="0 0 180 180" aria-hidden="true">
              <g fill="none" stroke="#00e5ff" stroke-width="1.2">
                <circle cx="90" cy="90" r="62" opacity="0.3"/>
                <circle cx="90" cy="90" r="38" stroke-dasharray="4 5"/>
                <path d="M96 36 L68 94 H94 L84 144 L118 82 H90 Z" fill="rgba(0,229,255,0.16)" stroke="#00e5ff" stroke-width="1.6"/>
              </g>
            </svg>
          </div>
          <div class="card-caption">
            <small>02 / DEMAND</small>
            <h3>EV Demand Analysis</h3>
            <p>Multi-factor weighted synthetic cell scoring.</p>
          </div>
        </article>

        <article class="gallery-card active" data-card="2" tabindex="0" role="button" aria-label="Distance and Similarity Measures">
          <div class="card-art">
            <svg viewBox="0 0 180 180" aria-hidden="true">
              <g fill="none" stroke="#00e5ff" stroke-width="1.3">
                <line x1="34" y1="136" x2="146" y2="44" stroke-dasharray="5 5"/>
                <polyline points="34,136 90,136 90,90 146,90 146,44" stroke="#14b8a6" stroke-width="2"/>
                <circle cx="34" cy="136" r="7" fill="#00e5ff"/>
                <circle cx="146" cy="44" r="7" fill="#14b8a6"/>
                <path d="M58 136 A24 24 0 0 0 51 118" stroke="#ffffff"/>
              </g>
            </svg>
          </div>
          <div class="card-caption">
            <small>03 / PROXIMITY</small>
            <h3>Distance and Similarity Measures</h3>
            <p>Geodesic, Manhattan &amp; Cosine vector math.</p>
          </div>
        </article>

        <article class="gallery-card" data-card="3" tabindex="0" role="button" aria-label="Spatial Clustering">
          <div class="card-art">
            <svg viewBox="0 0 180 180" aria-hidden="true">
              <g fill="none" stroke="#00e5ff" stroke-width="1.2">
                <circle cx="62" cy="64" r="28" stroke-dasharray="3 4"/>
                <circle cx="122" cy="74" r="26" stroke="#14b8a6" stroke-dasharray="3 4"/>
                <circle cx="88" cy="126" r="26" stroke-dasharray="3 4"/>
                <circle cx="56" cy="60" r="4.5" fill="#00e5ff"/>
                <circle cx="68" cy="68" r="4.5" fill="#00e5ff"/>
                <circle cx="122" cy="70" r="4.5" fill="#14b8a6"/>
                <circle cx="86" cy="128" r="4.5" fill="#00e5ff"/>
                <circle cx="136" cy="134" r="3" fill="#ff7a6b"/>
              </g>
            </svg>
          </div>
          <div class="card-caption">
            <small>04 / CLUSTERS</small>
            <h3>Spatial Clustering</h3>
            <p>K-Means, DBSCAN &amp; PAM K-Medoids hotspots.</p>
          </div>
        </article>

        <article class="gallery-card" data-card="4" tabindex="0" role="button" aria-label="Optimal Charger Placement">
          <div class="card-art">
            <svg viewBox="0 0 180 180" aria-hidden="true">
              <g fill="none" stroke="#00e5ff" stroke-width="1.2">
                <circle cx="90" cy="90" r="56" opacity="0.35"/>
                <circle cx="90" cy="90" r="34" stroke="#14b8a6"/>
                <polygon points="90,38 136,118 44,118" stroke="#00e5ff" stroke-width="1.5"/>
                <circle cx="90" cy="90" r="7" fill="#00e5ff"/>
              </g>
            </svg>
          </div>
          <div class="card-caption">
            <small>05 / SOLVER</small>
            <h3>Optimal Charger Placement</h3>
            <p>MILP maximum-coverage candidate selection.</p>
          </div>
        </article>
      </div>
    </div>

    <div class="gallery-controls">
      <button class="circle-btn" id="galleryPrev" type="button" aria-label="Previous capability">←</button>
      <div class="gallery-progress"><span id="galleryProgress"></span></div>
      <button class="circle-btn" id="galleryNext" type="button" aria-label="Next capability">→</button>
    </div>

    <div class="wrap">
      <div class="gallery-detail-bar">
        <div>
          <h4 id="galleryDetailTitle">03 — Distance and Similarity Measures</h4>
          <p id="galleryDetailDesc">Geodesic Haversine, UTM Manhattan, and road-network accessibility paired with vector Cosine Similarity.</p>
        </div>
        <a class="btn sm primary" id="galleryDetailLink" href="#tumakuru-map">Inspect Live GIS Room ↓</a>
      </div>
    </div>
  </section>

  <!-- SCENE 03: CONNECTED ANALYSIS JOURNEY (GLOWING CYAN SVG S-CURVE) -->
  <section class="path-section" id="pipeline">
    <div class="wrap">
      <div class="section-head">
        <div>
          <div class="eyebrow">02 / CONNECTED WORKFLOW</div>
          <h2 class="display" style="margin-top:14px">FROM RAW GIS<br><span class="script-accent">to</span> PLACEMENT.</h2>
        </div>
        <p class="copy">
          Every recommendation traces cleanly through five transparent mathematical stages grounded in Tumakuru's urban geometry.
        </p>
      </div>

      <div class="path-wrap">
        <svg class="path-svg" viewBox="0 0 430 820" preserveAspectRatio="none" aria-hidden="true">
          <path class="base-path" d="M215 0 C215 95 65 95 65 205 C65 320 365 300 365 415 C365 535 65 520 65 635 C65 735 215 730 215 820"/>
          <path class="scroll-trace" d="M215 0 C215 95 65 95 65 205 C65 320 365 300 365 415 C365 535 65 520 65 635 C65 735 215 730 215 820"/>
          <circle cx="215" cy="10" r="6"/>
          <circle cx="65" cy="205" r="6"/>
          <circle cx="365" cy="415" r="6"/>
          <circle cx="65" cy="635" r="6"/>
          <circle cx="215" cy="808" r="6"/>
        </svg>

        <div class="path-steps">
          <article class="path-step is-active">
            <span class="step-kicker">municipal boundary</span>
            <span class="step-no">01</span>
            <h3>Define the Study Area</h3>
            <p>Load the verified KGIS Tumakuru City Corporation boundary ({area_sqkm_str}) and cached OpenStreetMap street segments.</p>
          </article>
          <article class="path-step">
            <span class="step-kicker">metric tessellation</span>
            <span class="step-no">02</span>
            <h3>Generate the Spatial Grid</h3>
            <p>Clip deterministic {grid_res_label} EPSG:32643 cells ({grid_cells_str} cells) carrying demand and activity indicators.</p>
          </article>
          <article class="path-step">
            <span class="step-kicker">proximity &amp; cosine</span>
            <span class="step-no">03</span>
            <h3>Measure Geographic Accessibility</h3>
            <p>Compute geodesic Haversine, UTM Manhattan, and network distances plus feature-vector Cosine Similarity across cells.</p>
          </article>
          <article class="path-step">
            <span class="step-kicker">unsupervised learning</span>
            <span class="step-no">04</span>
            <h3>Identify Demand Clusters</h3>
            <p>Apply K-Means, DBSCAN, and PAM K-Medoids (Milestone 6) to reveal concentrated high-demand corridors.</p>
          </article>
          <article class="path-step">
            <span class="step-kicker">location-allocation</span>
            <span class="step-no">05</span>
            <h3>Optimize Charging Locations</h3>
            <p>Evaluate {candidates_str} candidate sites via PuLP maximum-coverage optimization (Milestone 8) to maximize accessible EV demand.</p>
          </article>
        </div>
      </div>
    </div>
  </section>

  <!-- SCENE 04: INTERACTIVE CAPABILITY GRID (GEOMETRIC WIREFRAME CARDS) -->
  <section class="risks-section" id="capabilities">
    <div class="wrap">
      <div class="section-head">
        <div>
          <div class="eyebrow">003 / ANALYTICAL COVERAGE</div>
          <h2 class="display" style="margin-top:14px">CORE SYSTEM <span class="script-accent">Coverage</span></h2>
        </div>
        <p class="copy">
          Select any geometric analytical unit to inspect its mathematical role, current implementation status, and project workflow route.
        </p>
      </div>

      <div class="risk-grid">
        <article class="risk-card selected" data-cap="0" tabindex="0" role="button">
          <div class="risk-art">
            <svg viewBox="0 0 160 160" aria-hidden="true">
              <line x1="16" y1="80" x2="144" y2="80"/>
              <line x1="80" y1="16" x2="80" y2="144"/>
              <path d="M24 24 H136 V136 H24 Z" opacity="0.35"/>
              <path d="M32 110 C42 40, 118 40, 128 110"/>
              <line x1="56" y1="80" x2="120" y2="28"/>
              <circle cx="80" cy="80" r="3" fill="#fff"/>
              <circle cx="120" cy="28" r="3" fill="#00e5ff"/>
              <circle cx="32" cy="110" r="3" fill="#fff"/>
            </svg>
            <span class="risk-explore-tag">EXPLORE</span>
          </div>
          <span class="risk-no">01 / GIS FOUNDATION</span>
          <h3>Geographic Intelligence</h3>
          <p>Boundary verification, CRS reprojection &amp; spatial grid clipping.</p>
          <span class="learn">Inspect module ↗</span>
        </article>

        <article class="risk-card" data-cap="1" tabindex="0" role="button">
          <div class="risk-art">
            <svg viewBox="0 0 160 160" aria-hidden="true">
              <line x1="80" y1="16" x2="80" y2="144"/>
              <line x1="16" y1="54" x2="80" y2="54"/>
              <line x1="16" y1="90" x2="144" y2="90"/>
              <line x1="16" y1="116" x2="124" y2="116"/>
              <line x1="80" y1="54" x2="144" y2="124"/>
              <circle cx="80" cy="54" r="3.5" fill="#00e5ff"/>
              <circle cx="80" cy="90" r="3" fill="#fff"/>
            </svg>
            <span class="risk-explore-tag">EXPLORE</span>
          </div>
          <span class="risk-no">02 / SCORING ENGINE</span>
          <h3>EV Demand Analysis</h3>
          <p>Normalized weighted scoring over synthetic zone indicators.</p>
          <span class="learn">Inspect module ↗</span>
        </article>

        <article class="risk-card" data-cap="2" tabindex="0" role="button">
          <div class="risk-art">
            <svg viewBox="0 0 160 160" aria-hidden="true">
              <path d="M20 20 A110 110 0 0 1 130 130"/>
              <line x1="20" y1="80" x2="140" y2="80"/>
              <line x1="20" y1="20" x2="140" y2="140"/>
              <line x1="20" y1="112" x2="72" y2="112"/>
              <circle cx="80" cy="80" r="3.5" fill="#00e5ff"/>
            </svg>
            <span class="risk-explore-tag">EXPLORE</span>
          </div>
          <span class="risk-no">03 / ACCESS &amp; VECTORS</span>
          <h3>Distance &amp; Similarity</h3>
          <p>Haversine, UTM Manhattan &amp; Cosine vector pattern alignment.</p>
          <span class="learn">Inspect module ↗</span>
        </article>

        <article class="risk-card" data-cap="3" tabindex="0" role="button">
          <div class="risk-art">
            <svg viewBox="0 0 160 160" aria-hidden="true">
              <circle cx="80" cy="80" r="40"/>
              <line x1="80" y1="14" x2="80" y2="146"/>
              <line x1="14" y1="80" x2="146" y2="80"/>
              <line x1="24" y1="24" x2="52" y2="52"/>
              <line x1="108" y1="108" x2="144" y2="144"/>
              <circle cx="52" cy="52" r="3.5" fill="#00e5ff"/>
              <circle cx="108" cy="108" r="3.5" fill="#00e5ff"/>
            </svg>
            <span class="risk-explore-tag">EXPLORE</span>
          </div>
          <span class="risk-no">04 / CLUSTERING ML</span>
          <h3>Spatial Clustering</h3>
          <p>K-Means, DBSCAN &amp; PAM K-Medoids demand concentration groups.</p>
          <span class="learn">Inspect module ↗</span>
        </article>

        <article class="risk-card" data-cap="4" tabindex="0" role="button">
          <div class="risk-art">
            <svg viewBox="0 0 160 160" aria-hidden="true">
              <polygon points="80,22 138,130 22,130"/>
              <polygon points="80,52 114,114 46,114"/>
              <path d="M52 46 A38 38 0 0 1 108 46"/>
              <line x1="80" y1="74" x2="80" y2="104"/>
              <circle cx="80" cy="22" r="3" fill="#00e5ff"/>
              <circle cx="46" cy="114" r="3" fill="#fff"/>
              <circle cx="114" cy="114" r="3" fill="#fff"/>
            </svg>
            <span class="risk-explore-tag">EXPLORE</span>
          </div>
          <span class="risk-no">05 / OPTIMIZATION</span>
          <h3>Optimal Placement</h3>
          <p>PuLP maximum-coverage site selection across candidate nodes.</p>
          <span class="learn">Inspect module ↗</span>
        </article>
      </div>

      <div class="risk-detail" id="capDetailPanel" aria-live="polite">
        <div>
          <strong id="capDetailTitle">01 / Geographic Intelligence — Real Tumakuru GIS Layer</strong>
          <p id="capDetailText">Verified KGIS Tumakuru City Corporation boundary, deterministic EPSG:32643 grid, and OpenStreetMap street segments.</p>
        </div>
        <div class="risk-detail-actions">
          <span class="pill" id="capDetailStatus">ACTIVE · MILESTONE 2</span>
          <a class="btn sm primary" id="capDetailLink" href="{map_url}" target="_blank" rel="noopener noreferrer">Open Infrastructure Map ↗</a>
        </div>
      </div>
    </div>
  </section>

  <!-- SCENE 05: INTERACTIVE TUMAKURU CONTROL ROOM + 3D ANALYTICAL DECK -->
  <section class="demo-section" id="tumakuru-map">
    <div class="wrap">
      <div class="section-head">
        <div>
          <div class="eyebrow">04 / REAL GEOGRAPHY + SYNTHETIC EV DATA</div>
          <h2 class="display" style="margin-top:14px">TUMAKURU <span class="script-accent">Control</span> ROOM.</h2>
        </div>
        <p class="copy">
          Interactive map powered by ChargeMap's real Tumakuru GIS boundary, grid cells, and cached OSM roads alongside explicitly labelled SYNTHETIC EV scenarios. Click any cell to measure exact geodesic distance to its nearest synthetic charger.
        </p>
      </div>

      {map_notice}
      <div class="demo-shell">
        <div class="demo-main">
          <div class="demo-top">
            <strong>TUMAKURU URBAN GRID <span class="cyan">/ {grid_res_label}</span></strong>
            <span class="pill"><span class="dot"></span> REAL GIS · SYNTHETIC EV OVERLAY</span>
          </div>
          <div class="map-toggles">
            <label><input type="checkbox" id="toggleBoundary" checked> Study Boundary (KGIS)</label>
            <label><input type="checkbox" id="toggleGrid" checked> Grid &amp; Demand ({grid_cells_str})</label>
            <label><input type="checkbox" id="toggleStations" checked> Stations ({stations_str} SYNTHETIC)</label>
            <label><input type="checkbox" id="toggleCandidates"> Candidates ({candidates_str} SYNTHETIC)</label>
            <label><input type="checkbox" id="toggleRoads"> OSM Roads ({road_str})</label>
          </div>
          <div id="tumakuruMapPreview" class="tumakuru-leaflet" aria-label="Interactive Tumakuru EV infrastructure map"></div>
          <p id="tileOfflineNotice" hidden style="margin:8px 0 0;font:400 10px var(--mono);color:#fbbf24;">
            External dark basemap tiles unavailable; dark coordinate grid &amp; vector GIS layers remain active.
          </p>
        </div>

        <aside class="demo-side">
          <div class="side-stat-grid">
            <div class="side-stat-box"><b>{grid_cells_str}</b><small>Metric Grid Cells</small></div>
            <div class="side-stat-box"><b>{stations_str}</b><small>Synthetic Stations</small></div>
            <div class="side-stat-box"><b>{candidates_str}</b><small>Synthetic Candidates</small></div>
            <div class="side-stat-box"><b>{high_cells_str}</b><small>High-Demand Cells</small></div>
          </div>

          <div class="side-card">
            <span class="mono">CLICKED CELL PROXIMITY INSPECTOR</span>
            <h4>Live Geodesic Telemetry</h4>
            <div id="cellInspectorBox" class="cell-inspector">
              Click any grid cell on the map to inspect demand &amp; Haversine distance.
            </div>
          </div>

          <div class="side-card">
            <span class="mono">ANALYTICAL MODULES STATUS</span>
            <div class="cell-inspector" style="margin-top:6px;">
              <div><strong>CLUSTERING (M6):</strong> Active (K-Means / DBSCAN / PAM)</div>
              <div><strong>COVERAGE % (M7):</strong> Active (Accessibility &amp; Gap Studio)</div>
              <div><strong>PULP OPTIMIZER (M8):</strong> Active (MCLP MILP Studio)</div>
            </div>
          </div>

          <div style="display:grid;gap:10px;margin-top:auto;">
            <a class="btn primary" href="/map3d" target="_blank" rel="noopener noreferrer">Launch 3D EV Intelligence Map ↗</a>
            <a class="btn" href="{map_url}" target="_blank" rel="noopener noreferrer">Launch Classic 2D GIS Map ↗</a>
            <a class="btn" href="{demand_url}" target="_blank" rel="noopener noreferrer">Open EV Demand Analysis ↗</a>
            <a class="btn" href="{dist_sim_url}" target="_blank" rel="noopener noreferrer">Open Distance &amp; Similarity Studio ↗</a>
            <a class="btn" href="{clustering_url}" target="_blank" rel="noopener noreferrer">Open Spatial Clustering Studio ↗</a>
            <a class="btn" href="{coverage_url}" target="_blank" rel="noopener noreferrer">Open Charging Coverage Studio ↗</a>
            <a class="btn" href="{optimal_url}" target="_blank" rel="noopener noreferrer">Open Optimal Location Studio ↗</a>
            <a class="btn primary" href="{integrated_url}" target="_blank" rel="noopener noreferrer">Open Integrated Analysis Workspace ↗</a>
          </div>
        </aside>
      </div>

      <!-- 3D Stacked Analytical Insights Deck (matching reference video stacked card aesthetic) -->
      <div class="deck-grid">
        <div>
          <div class="eyebrow">04B / VERIFIED PROJECT TELEMETRY</div>
          <h2 class="display" style="margin-top:14px;font-size:clamp(42px,5vw,74px);">DATA <span class="script-accent">&amp;</span> METRICS</h2>
          <p class="copy" style="max-width:390px;font:400 12px/1.8 var(--mono);color:var(--ink-soft);margin-top:14px;">
            Real GIS measurements combined with reproducible Milestone 3 synthetic demand calculations — zero fabricated metrics.
          </p>
          <div class="deck-kpi">{area_sqkm_str}</div>
          <span class="mono">VERIFIED TUMAKURU CITY CORPORATION STUDY EXTENT</span>
        </div>

        <div>
          <div class="deck-stage" id="insightDeck">
            <article class="deck-card">
              <div>
                <span class="mono">01 / LIVE GEODESIC HAVERSINE SAMPLE</span>
                <h3>Straight-Line Separation Check</h3>
                <p>{dist_summary}. Computed directly on saved Tumakuru grid coordinates; Milestone 4 adds Manhattan &amp; road-network routing.</p>
              </div>
              <div class="deck-foot"><span>EXACT HAVERSINE MATH</span><span>M2–M4 BRIDGE</span></div>
            </article>
            <article class="deck-card">
              <div>
                <span class="mono">02 / LIVE COSINE SIMILARITY SAMPLE</span>
                <h3>Demand Profile Vector Alignment</h3>
                <p>Cosine Similarity: {sim_summary}. Evaluates 5 synthetic activity dimensions across geographically distant Tumakuru zones.</p>
              </div>
              <div class="deck-foot"><span>VECTOR SPACE CHECK</span><span>M3–M5 BRIDGE</span></div>
            </article>
            <article class="deck-card">
              <div>
                <span class="mono">03 / ZONE DEMAND BREAKDOWN (SYNTHETIC)</span>
                <h3>Urban Activity Distribution</h3>
                <p>{zone_card_text}</p>
              </div>
              <div class="deck-foot"><span>SCENARIO: {html.escape(str(m['scenario_id']))}</span><span>SEED: {m['random_seed']}</span></div>
            </article>
            <article class="deck-card">
              <div>
                <span class="mono">04 / REAL GIS PROVENANCE</span>
                <h3>Boundary &amp; Street Reference</h3>
                <p>{boundary_label} · Storage CRS EPSG:4326 · Metric Grid CRS EPSG:32643 · {road_str} cached OpenStreetMap segments.</p>
              </div>
              <div class="deck-foot"><span>KGIS + OPENSTREETMAP</span><span>MILESTONE 2</span></div>
            </article>
          </div>
          <div class="deck-controls">
            <button class="circle-btn" id="deckPrev" type="button" aria-label="Previous insight card">‹</button>
            <button class="circle-btn" id="deckNext" type="button" aria-label="Next insight card">›</button>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- SCENE 06: CINEMATIC MANIFESTO TRANSITION -->
  <section class="manifesto">
    <div class="manifesto-wash" aria-hidden="true"></div>
    <div class="ticker" aria-hidden="true">
      <div class="ticker-track">
        <span>CHARGEMAP GEOSPATIAL INTELLIGENCE · TUMAKURU PILOT <i>✳</i></span>
        <span>EXPLICIT SYNTHETIC EV PROTOTYPE · REAL MUNICIPAL GIS <i>✳</i></span>
        <span>CHARGEMAP GEOSPATIAL INTELLIGENCE · TUMAKURU PILOT <i>✳</i></span>
        <span>EXPLICIT SYNTHETIC EV PROTOTYPE · REAL MUNICIPAL GIS <i>✳</i></span>
      </div>
    </div>

    <div class="wrap manifesto-core">
      <div class="manifesto-lines">
        <div class="m-line"><span class="m-base">DISTANCE IS NOT</span><span class="m-lit">DISTANCE IS NOT</span></div>
        <div class="m-line"><span class="m-base">JUST A NUMBER.</span><span class="m-lit">JUST A NUMBER.</span></div>
        <div class="m-line"><span class="m-base">IT SHAPES CHARGING</span><span class="m-lit">IT SHAPES CHARGING</span></div>
        <div class="m-line"><span class="m-base">ACCESSIBILITY.</span><span class="m-lit">ACCESSIBILITY.</span></div>
      </div>
      <div class="manifesto-foot">
        <p>
          ChargeMap converts administrative GIS geometry, synthetic urban demand signals, and mathematical proximity
          into transparent charging infrastructure planning insights for Tumakuru.
        </p>
        <span class="mono" style="color:var(--cyan);">CHARGEMAP · TUMAKURU URBAN AREA</span>
      </div>
    </div>

    <div class="ticker" aria-hidden="true">
      <div class="ticker-track">
        <span>FIND THE DEMAND · MEASURE THE DISTANCE · PLACE CHARGERS SMARTER <i>✳</i></span>
        <span>GEODESIC · MANHATTAN · COSINE · K-MEANS · PULP MILP <i>✳</i></span>
        <span>FIND THE DEMAND · MEASURE THE DISTANCE · PLACE CHARGERS SMARTER <i>✳</i></span>
      </div>
    </div>
  </section>

  <!-- SCENE 07: 3D TECHNOLOGY & INTELLIGENCE LAYERS -->
  <section class="system-section" id="architecture">
    <div class="wrap system-grid">
      <div class="system-copy">
        <div class="eyebrow">05 / MODULAR ARCHITECTURE</div>
        <h2 class="display" style="margin-top:14px">INSIDE THE<br>CHARGEMAP <span class="script-accent">Engine</span></h2>
        <p>
          A five-layer modular Python stack separating verified GIS projections, mathematical distance and similarity metrics,
          spatial clustering, coverage gap checks, and PuLP MILP location-allocation.
        </p>
        <a class="btn primary" href="{map_url}" target="_blank" rel="noopener noreferrer">Open Live Application ↗</a>
      </div>

      <div class="system-stack">
        <div class="stack-glow" aria-hidden="true"></div>
        <div class="system-orbit" aria-hidden="true"></div>

        <article class="layer-card">
          <span class="layer-no">01</span>
          <div>
            <h3>Geographic Data</h3>
            <p>GeoPandas, Shapely, PyProj (EPSG:32643), KGIS Boundary, OSM Roads</p>
          </div>
          <span class="layer-tag">Active · M2</span>
        </article>

        <article class="layer-card">
          <span class="layer-no">02</span>
          <div>
            <h3>Distance and Similarity Engine</h3>
            <p>Haversine, UTM Euclidean &amp; Manhattan, OSRM Road Routing, Cosine &amp; Pearson</p>
          </div>
          <span class="layer-tag">Active · M4–M5</span>
        </article>

        <article class="layer-card">
          <span class="layer-no">03</span>
          <div>
            <h3>Demand Clustering</h3>
            <p>Scikit-learn &amp; SciPy: K-Means, DBSCAN, PAM K-Medoids Hotspots</p>
          </div>
          <span class="layer-tag">Active · M6</span>
        </article>

        <article class="layer-card">
          <span class="layer-no">04</span>
          <div>
            <h3>Coverage Analysis</h3>
            <p>Service-radius demand weighting &amp; underserved zone identification</p>
          </div>
          <span class="layer-tag">Active · M7</span>
        </article>

        <article class="layer-card">
          <span class="layer-no">05</span>
          <div>
            <h3>Optimization Engine</h3>
            <p>Maximum-coverage candidate site allocation via PuLP MILP Solver</p>
          </div>
          <span class="layer-tag pending">Pending · M8</span>
        </article>
      </div>
    </div>
  </section>

  <!-- SCENE 08: FINAL CTA -->
  <section class="cta-section">
    <div class="wrap">
      <div class="eyebrow">06 / ENTER THE WORKSPACE</div>
      <h2 class="display" style="margin-top:16px">PLACE CHARGERS <span class="script-accent">Smarter.</span></h2>
      <p>
        Explore Tumakuru's real municipal grid, inspect synthetic EV demand scores, and navigate into the full interactive GIS workspace.
      </p>
      <div style="display:flex;justify-content:center;gap:14px;flex-wrap:wrap;">
        <a class="btn primary" href="{map_url}" target="_blank" rel="noopener noreferrer">Open Infrastructure Map ↗</a>
        <a class="btn" href="{demand_url}" target="_blank" rel="noopener noreferrer">Open EV Demand Analysis ↗</a>
        <a class="btn" href="{dist_sim_url}" target="_blank" rel="noopener noreferrer">Open Distance &amp; Similarity Studio ↗</a>
        <a class="btn" href="{clustering_url}" target="_blank" rel="noopener noreferrer">Open Spatial Clustering Studio ↗</a>
        <a class="btn" href="{coverage_url}" target="_blank" rel="noopener noreferrer">Open Charging Coverage Studio ↗</a>
        <a class="btn" href="{optimal_url}" target="_blank" rel="noopener noreferrer">Open Optimal Location Studio ↗</a>
        <a class="btn primary" href="{integrated_url}" target="_blank" rel="noopener noreferrer">Open Integrated Analysis Workspace ↗</a>
        <a class="btn" href="{data_quality_url}" target="_blank" rel="noopener noreferrer">Open Real-World Data Quality Studio ↗</a>
      </div>
    </div>
  </section>

  <!-- LIVE ANIMATED TELEMETRY STRIP (GENUINE DATA + EXPLICIT PROVENANCE) -->
  <section class="kpi-telemetry-strip" aria-label="Live ChargeMap Project Metrics">
    <div class="wrap kpi-telemetry-grid">
      <div class="kpi-tile">
        <span class="kpi-tag kpi-real">VERIFIED GIS</span>
        <strong class="kpi-num" data-counter-target="{m['area_sqkm'] or 0}" data-counter-decimals="2" data-counter-suffix=" km²">{area_sqkm_str}</strong>
        <span class="kpi-lbl">Tumkur CC Study Area</span>
      </div>
      <div class="kpi-tile">
        <span class="kpi-tag kpi-real">VERIFIED GRID</span>
        <strong class="kpi-num" data-counter-target="{m['grid_cells'] or 0}" data-counter-decimals="0">{grid_cells_str}</strong>
        <span class="kpi-lbl">500 m Metric Analysis Cells</span>
      </div>
      <div class="kpi-tile">
        <span class="kpi-tag kpi-real">BEE OCT 2025</span>
        <strong class="kpi-num" data-counter-target="{real_mun_cnt or 0}" data-counter-decimals="0">{real_mun_str}</strong>
        <span class="kpi-lbl">Verified Municipal EV Sites ({real_dist_cnt or 0} District)</span>
      </div>
      <div class="kpi-tile">
        <span class="kpi-tag kpi-real">OSM ODbL 1.0</span>
        <strong class="kpi-num" data-counter-target="{m['road_segments'] or 0}" data-counter-decimals="0">{road_str}</strong>
        <span class="kpi-lbl">Clipped Street &amp; Arterial Ways</span>
      </div>
      <div class="kpi-tile">
        <span class="kpi-tag kpi-syn">SYNTHETIC DEMO</span>
        <strong class="kpi-num" data-counter-target="{m['synthetic_stations'] or 0}" data-counter-decimals="0">{stations_str}</strong>
        <span class="kpi-lbl">Prototype Stations · {candidates_str} Candidates</span>
      </div>
      <div class="kpi-tile">
        <span class="kpi-tag kpi-real">WORLDPOP 2020</span>
        <strong class="kpi-num" data-counter-target="{worldpop_cnt or 0}" data-counter-decimals="0">{worldpop_str}</strong>
        <span class="kpi-lbl">Area-Weighted Grid Population</span>
      </div>
    </div>
  </section>
</main>

<!-- OPTIONAL GUIDED JUDGE DEMONSTRATION OVERLAY -->
<div class="judge-demo-overlay" id="judgeDemoOverlay" role="dialog" aria-modal="true" aria-labelledby="judgeSceneTitle" hidden>
  <div class="judge-demo-card">
    <div class="judge-demo-head">
      <span class="eyebrow" id="judgeSceneKicker">GUIDED JUDGE DEMO · SCENE 1 OF 8</span>
      <button class="judge-close" id="closeJudgeDemoBtn" type="button" aria-label="Exit Judge Demo">✕ Exit</button>
    </div>
    <h2 id="judgeSceneTitle">The EV Infrastructure Planning Challenge</h2>
    <p id="judgeSceneBody"></p>
    <div class="judge-live-badge" id="judgeLiveMetric"></div>
    <div class="judge-demo-dots" id="judgeDemoDots" aria-label="Scene navigation"></div>
    <div class="judge-demo-actions">
      <button class="btn" id="judgePrevBtn" type="button">← Previous</button>
      <a class="btn primary" id="judgeLaunchLink" href="{map_url}" target="_blank" rel="noopener noreferrer">Open Module ↗</a>
      <button class="btn primary" id="judgeNextBtn" type="button">Next Scene →</button>
    </div>
  </div>
</div>

<footer class="footer">
  <div class="wrap">
    <div class="footer-head">
      <div>
        <div class="brand">
          <span class="brand-mark"><span>⚡</span></span>
          <span>CHARGEMAP<small>EV INFRASTRUCTURE INTELLIGENCE</small></span>
        </div>
        <p>Find the Demand. Measure the Distance. Place Chargers Smarter.</p>
      </div>
      <div class="footer-quick">
        <a href="{map_url}" target="_blank" rel="noopener noreferrer">Infrastructure Map</a>
        <a href="{demand_url}" target="_blank" rel="noopener noreferrer">Demand Analysis</a>
        <a href="{dist_sim_url}" target="_blank" rel="noopener noreferrer">Distance &amp; Similarity</a>
        <a href="{clustering_url}" target="_blank" rel="noopener noreferrer">Spatial Clustering</a>
        <a href="{coverage_url}" target="_blank" rel="noopener noreferrer">Charging Coverage</a>
        <a href="#architecture">System Stack</a>
      </div>
    </div>

    <div class="footer-cols">
      <div>
        <h4>Modules</h4>
        <a href="#home">Overview</a>
        <a href="{map_url}" target="_blank" rel="noopener noreferrer">Tumakuru GIS Map</a>
        <a href="{demand_url}" target="_blank" rel="noopener noreferrer">EV Demand Analysis</a>
        <a href="{dist_sim_url}" target="_blank" rel="noopener noreferrer">Distance &amp; Similarity Studio</a>
        <a href="{clustering_url}" target="_blank" rel="noopener noreferrer">Spatial Clustering Studio</a>
      </div>
      <div>
        <h4>Analytics</h4>
        <a href="#experience">5 Core Capabilities</a>
        <a href="#pipeline">5-Step Pipeline</a>
        <a href="#capabilities">Coverage Diagnostics</a>
        <a href="#architecture">PuLP Optimization (M8)</a>
      </div>
      <div>
        <h4>Methodology</h4>
        <span>CRS: EPSG:4326 / 32643</span>
        <span>Grid: {grid_res_label}</span>
        <span>Distance: Haversine + UTM</span>
        <span>Clustering: K-Means / DBSCAN</span>
      </div>
      <div>
        <h4>Pilot Scope</h4>
        <span>{study_area}</span>
        <span>Area: {area_sqkm_str}</span>
        <span>Roads: {road_str} OSM</span>
        <span>Seed: {m['random_seed']} (SYNTHETIC EV)</span>
      </div>
    </div>

    <div class="footer-bottom">
      <span>© 2026 CHARGEMAP · ACADEMIC GEOSPATIAL PROTOTYPE</span>
      <button class="back-top" id="backToTopBtn" type="button">BACK TO TOP ↑</button>
      <span>PROTOTYPE DISCLAIMER: REAL GIS GEOMETRY + EXPLICITLY LABELLED SYNTHETIC EV DATA</span>
    </div>
  </div>
</footer>
"""
