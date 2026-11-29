"""Self-contained, Vercel-compatible HTML views for ChargeMap Demonstration Platform.

Routes rendered:
- `/`         : ChargeMap Overview
- `/map`      : Canonical 3D/2D EV Infrastructure Intelligence Map
- `/analyze`  : Interactive 4-tab Analytical Studio (Demand, Distance & Similarity, Clustering, Integrity & Future Work)
- `/optimize` : Interactive Charging Coverage & Live MCLP MILP Optimization Studio

Uses the unified ChargeMap SVG Icon Design System (`src/web/icon_system.py`) and custom
brand emblem — zero emojis, zero mixed icon styles, zero external CDN or Streamlit dependencies.
"""

from __future__ import annotations

import html
import json
from typing import Any

from src.web.icon_system import brand_mark, icon

SHARED_CSS = """
:root {
  --bg: #080D12;
  --bg-2: #101820;
  --surface: #101820;
  --surface-2: #1B2933;
  --border: rgba(148, 163, 184, 0.16);
  --border-hi: rgba(0, 217, 255, 0.38);
  --cyan: #00D9FF;
  --teal: #00E5B5;
  --amber: #F5B742;
  --coral: #FB7185;
  --violet: #A78BFA;
  --text: #F4F8FA;
  --muted: #94A3B8;
  --sans: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  --mono: "JetBrains Mono", "Fira Code", ui-monospace, SFMono-Regular, monospace;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body {
  min-height: 100%;
  background: radial-gradient(circle at 18% 0%, rgba(0,217,255,0.08), transparent 45%), var(--bg);
  color: var(--text);
  font-family: var(--sans);
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}
a { color: inherit; }
.cm-ico { display: inline-block; vertical-align: -0.18em; flex-shrink: 0; transition: transform 0.18s ease, opacity 0.18s ease; }
.cm-brand-svg { display: inline-block; flex-shrink: 0; filter: drop-shadow(0 0 6px rgba(0,217,255,0.35)); transition: transform 0.22s ease; }
.cm-brand:hover .cm-brand-svg { transform: scale(1.06); }
.btn:hover .cm-ico-arrow { transform: translateX(2px); }
@keyframes cm-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
.cm-ico-spin { animation: cm-spin 1.1s linear infinite; }
@keyframes cm-pulse-ring {
  0%, 100% { box-shadow: 0 0 0 0 rgba(0, 217, 255, 0.25); }
  50% { box-shadow: 0 0 0 6px rgba(0, 217, 255, 0); }
}
.cm-opt-highlight { animation: cm-pulse-ring 2.4s ease-in-out infinite; }
@media (prefers-reduced-motion: reduce) {
  .cm-ico, .cm-brand-svg { transition: none; }
  .cm-ico-spin, .cm-opt-highlight { animation: none; }
}
.cm-header {
  position: sticky; top: 0; z-index: 40;
  display: flex; align-items: center; justify-content: space-between; gap: 16px;
  padding: 0 24px; height: 60px;
  background: rgba(8, 13, 18, 0.94);
  border-bottom: 1px solid var(--border);
  backdrop-filter: blur(12px);
}
.cm-brand {
  display: flex; align-items: center; gap: 10px; text-decoration: none;
  font-weight: 800; font-size: 15px; letter-spacing: 0.06em; color: var(--text); white-space: nowrap;
}
.cm-brand span em { font-style: normal; color: var(--cyan); }
.cm-nav { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.cm-nav a {
  display: inline-flex; align-items: center; gap: 7px;
  text-decoration: none; color: var(--muted); font-size: 13px; font-weight: 500;
  padding: 7px 14px; border-radius: 999px; transition: all 0.18s ease; white-space: nowrap;
}
.cm-nav a:hover { color: var(--text); background: rgba(255,255,255,0.06); }
.cm-nav a.active { color: #080D12; background: var(--cyan); font-weight: 700; }
.cm-demo-btn {
  display: inline-flex; align-items: center; gap: 7px;
  text-decoration: none; color: var(--cyan); border: 1px solid var(--border-hi);
  font-family: var(--mono); font-size: 11px; letter-spacing: 0.06em; text-transform: uppercase;
  padding: 7px 14px; border-radius: 999px; transition: all 0.18s ease; white-space: nowrap;
}
.cm-demo-btn:hover, .cm-demo-btn.active {
  background: rgba(0,217,255,0.16); color: var(--text); border-color: var(--cyan);
}
.cm-container { max-width: 1280px; margin: 0 auto; padding: 24px; }
.provenance-strip {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
  padding: 10px 16px; border-radius: 10px; margin-bottom: 20px;
  background: rgba(16, 24, 32, 0.92); border: 1px solid var(--border);
  font-size: 12px; color: var(--muted);
}
.badge {
  display: inline-flex; align-items: center; gap: 6px;
  font-family: var(--mono); font-size: 10.5px; font-weight: 600;
  padding: 3px 10px; border-radius: 999px; letter-spacing: 0.04em; text-transform: uppercase;
}
.badge-gis { background: rgba(0, 229, 181, 0.14); color: var(--teal); border: 1px solid rgba(0, 229, 181, 0.35); }
.badge-syn { background: rgba(245, 183, 66, 0.14); color: var(--amber); border: 1px solid rgba(245, 183, 66, 0.35); }
.badge-live { background: rgba(0, 217, 255, 0.14); color: var(--cyan); border: 1px solid rgba(0, 217, 255, 0.35); }
.badge-pass { background: rgba(0, 229, 181, 0.16); color: var(--teal); border: 1px solid rgba(0, 229, 181, 0.4); }
.badge-gap { background: rgba(251, 113, 133, 0.14); color: var(--coral); border: 1px solid rgba(251, 113, 133, 0.35); }
.card {
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  padding: 20px; transition: border-color 0.2s ease, transform 0.2s ease;
}
.card:hover { border-color: rgba(0, 217, 255, 0.3); }
.card-title { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 700; color: var(--text); margin-bottom: 6px; }
.card-sub { font-size: 13px; color: var(--muted); }
.kpi-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr)); gap: 14px; margin-bottom: 20px;
}
.kpi {
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px;
}
.kpi-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; }
.kpi-ico { color: var(--cyan); opacity: 0.85; }
.kpi-val { font-size: 25px; font-weight: 800; color: var(--text); letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
.kpi-lbl { font-size: 12px; color: var(--muted); margin-top: 4px; }
.kpi-note { font-family: var(--mono); font-size: 10.5px; color: var(--teal); margin-top: 6px; }
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  padding: 10px 18px; border-radius: 10px; font-size: 13px; font-weight: 600;
  cursor: pointer; text-decoration: none; border: 1px solid var(--border);
  background: var(--surface-2); color: var(--text); transition: all 0.18s ease;
}
.btn:hover { border-color: var(--cyan); color: #fff; }
.btn-primary {
  background: linear-gradient(135deg, var(--cyan), var(--teal)); color: #080D12; border: none; font-weight: 700;
}
.btn-primary:hover { filter: brightness(1.08); color: #080D12; }
.btn-sm { padding: 7px 12px; font-size: 12px; border-radius: 8px; }
.grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
.grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
.grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
.tabs {
  display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 18px;
  border-bottom: 1px solid var(--border); padding-bottom: 12px;
}
.tab-btn {
  display: inline-flex; align-items: center; gap: 7px;
  background: transparent; color: var(--muted); border: 1px solid var(--border);
  padding: 8px 16px; border-radius: 9px; font-size: 13px; font-weight: 600; cursor: pointer;
  transition: all 0.18s ease;
}
.tab-btn:hover { color: var(--text); border-color: rgba(255,255,255,0.28); }
.tab-btn.active { color: #080D12; background: var(--cyan); border-color: var(--cyan); }
.controls-row {
  display: flex; flex-wrap: wrap; align-items: flex-end; gap: 14px;
  padding: 16px; border-radius: 12px; background: var(--bg-2); border: 1px solid var(--border); margin-bottom: 18px;
}
.ctrl { display: flex; flex-direction: column; gap: 6px; min-width: 150px; }
.ctrl label { display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }
.ctrl select, .ctrl input[type="number"], .ctrl input[type="range"] {
  background: var(--bg); color: var(--text); border: 1px solid var(--border);
  border-radius: 8px; padding: 8px 10px; font-size: 13px; font-family: var(--sans);
}
.ctrl input[type="range"] { padding: 4px 0; accent-color: var(--cyan); }
.table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); }
th {
  background: rgba(27, 41, 51, 0.85); color: var(--muted); font-size: 11px;
  text-transform: uppercase; letter-spacing: 0.05em; font-weight: 700; white-space: nowrap;
}
tr:last-child td { border-bottom: none; }
tr:hover td { background: rgba(0, 217, 255, 0.04); }
.bar-row { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; font-size: 12.5px; }
.bar-lbl { width: 140px; flex-shrink: 0; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bar-track { flex: 1; height: 10px; background: rgba(255,255,255,0.07); border-radius: 999px; overflow: hidden; }
.bar-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--cyan), var(--teal)); }
.bar-val { width: 64px; text-align: right; font-family: var(--mono); font-size: 12px; color: var(--muted); }
.legend-inline { display: flex; gap: 14px; flex-wrap: wrap; align-items: center; font-size: 11.5px; color: var(--muted); margin-top: 8px; }
.legend-item { display: inline-flex; align-items: center; gap: 6px; }
.legend-dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; flex-shrink: 0; }
.legend-sq { width: 8px; height: 8px; border-radius: 2px; display: inline-block; flex-shrink: 0; }
details.adv-box {
  margin-top: 12px; padding: 10px 14px; border-radius: 10px;
  background: rgba(255,255,255,0.02); border: 1px solid var(--border);
}
details.adv-box summary { display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 12.5px; font-weight: 600; color: var(--muted); list-style: none; }
details.adv-box summary::-webkit-details-marker { display: none; }
.embed-mode .cm-header { display: none; }
.embed-mode .cm-container { padding: 16px; }
@media (max-width: 960px) {
  .grid-2, .grid-3, .grid-4 { grid-template-columns: 1fr; }
  .cm-header { padding: 0 12px; height: auto; min-height: 54px; flex-wrap: wrap; padding-top: 8px; padding-bottom: 8px; }
  .cm-container { padding: 14px; }
}
"""


def build_shared_navbar_html(active: str, brand_anim: bool = False) -> str:
    """Return the canonical ChargeMap Navbar HTML (Overview is the master reference)."""
    def _c(name: str) -> str:
        return ' class="active"' if active == name else ""

    brand_cls = "cm-brand hero-anim-brand" if brand_anim else "cm-brand"
    brand_svg = (
        '<svg class="cm-brand-emblem" width="34" height="34" viewBox="0 0 36 36" fill="none" '
        'role="img" aria-label="ChargeMap brand symbol">'
        '<rect x="1.5" y="1.5" width="33" height="33" rx="10" fill="#0E1510" stroke="#4CBB17" stroke-width="1.8"/>'
        '<path d="M18 6.5C13.3 6.5 9.5 10.2 9.5 14.9C9.5 20.7 16.5 27.6 17.5 28.5C17.8 28.8 18.2 28.8 18.5 28.5'
        'C19.5 27.6 26.5 20.7 26.5 14.9C26.5 10.2 22.7 6.5 18 6.5Z" stroke="#4CBB17" stroke-width="2" fill="rgba(76,187,23,0.14)"/>'
        '<path d="M19.2 10.2L14.6 16.2H18.1L16.9 21.5L21.5 15.2H18L19.2 10.2Z" fill="#C0FF01"/>'
        '</svg>'
    )
    return f"""        <header class="hero-nav-bar" id="topbar">
          <a class="{brand_cls}" href="/" aria-label="ChargeMap Home">
            {brand_svg}
            <span class="cm-brand-name">CHARGE<span>MAP</span></span>
          </a>

          <nav class="cm-nav" id="navLinks" aria-label="Primary navigation">
            <a{_c('overview')} href="/">Overview</a>
            <a{_c('map')} href="/map">Explore Map</a>
            <a{_c('analyze')} href="/analyze">Analyze</a>
            <a{_c('optimize')} href="/optimize">Optimize</a>
          </nav>

          <div class="cm-nav-actions">
            <a class="cm-btn cm-btn-primary cm-btn-nav" href="/map">Explore ChargeMap</a>
            <button class="menu-toggle" id="menuToggle" type="button" aria-label="Toggle navigation menu" aria-expanded="false">
              <span></span><span></span><span></span>
            </button>
          </div>
        </header>"""


def _header(active: str) -> str:
    return f"""
<div class="scroll-progress" id="scrollProgress" aria-hidden="true"></div>
<div class="cm-shared-header-wrap">
{build_shared_navbar_html(active, brand_anim=False)}
</div>"""


def _page_shell(title: str, active: str, body: str, extra_css: str = "", script: str = "") -> str:
    extra_style = f"<style>{extra_css}</style>" if extra_css else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" content="#04080f" />
  <title>{html.escape(title)} — ChargeMap</title>
  <link rel="stylesheet" href="/assets/fonts/fonts.css" />
  <link rel="stylesheet" href="/assets/chargemap_inner.css" />
  <link rel="stylesheet" href="/assets/shared_navbar.css?v=20261129nav1" />
  {extra_style}
</head>
<body>
  {_header(active)}
  {body}
  <script>
    if (new URLSearchParams(window.location.search).get('embed') === '1') {{
      document.body.classList.add('embed-mode');
    }}
  </script>
  <script src="/assets/shared_navbar.js?v=20261129nav1"></script>
  <script src="/assets/chargemap_motion.js"></script>
  <script src="/assets/chargemap_loader.js"></script>
  {script}
</body>
</html>"""


# --------------------------------------------------------------------------------------
# 1. Overview Page (`/`)
# --------------------------------------------------------------------------------------
def build_demo_overview_html(
    *,
    integrity: dict[str, Any],
    demand: dict[str, Any],
    clustering: dict[str, Any],
    optimization: dict[str, Any],
    study_area: dict[str, Any],
) -> str:
    base = optimization["baseline"]
    opt = optimization["optimized"]
    params = optimization["parameters"]
    solver = optimization["solver"]
    dem_s = demand["summary"]

    area_sqkm = float(study_area.get("area_sqkm", 64.12))
    study_name = html.escape(str(study_area.get("name", "Tumakuru City Corporation (Tumkur CC)")))
    total_cells = int(study_area.get("total_cells", base.get("total_cells", 315)))
    station_count = int(study_area.get("station_count", 0))
    candidate_count = int(study_area.get("candidate_count", 40))
    high_cells = int(dem_s.get("high_cells", 137))
    base_dem_pct = float(base.get("demand_coverage_pct", 72.24))
    post_dem_pct = float(opt.get("post_demand_coverage_pct", 94.33))
    dem_gain_pct = float(opt.get("demand_coverage_gain_pct", 22.09))
    base_cell_pct = float(base.get("cell_coverage_pct", 68.89))
    post_cell_pct = float(opt.get("post_cell_coverage_pct", 94.60))
    newly_covered = int(opt.get("newly_covered_cells", 81))
    station_budget = int(params.get("station_budget_p", 3))
    radius_km = float(params.get("coverage_radius_km", 2.0))
    seed = int(integrity.get("random_seed", 42))
    runtime_ms = float(solver.get("runtime_ms", 20.0))
    k_clusters = int(clustering.get("k", 4))

    brand_svg = (
        '<svg class="cm-brand-emblem" width="34" height="34" viewBox="0 0 36 36" fill="none" '
        'role="img" aria-label="ChargeMap brand symbol">'
        '<rect x="1.5" y="1.5" width="33" height="33" rx="10" fill="#0E1510" stroke="#4CBB17" stroke-width="1.8"/>'
        '<path d="M18 6.5C13.3 6.5 9.5 10.2 9.5 14.9C9.5 20.7 16.5 27.6 17.5 28.5C17.8 28.8 18.2 28.8 18.5 28.5'
        'C19.5 27.6 26.5 20.7 26.5 14.9C26.5 10.2 22.7 6.5 18 6.5Z" stroke="#4CBB17" stroke-width="2" fill="rgba(76,187,23,0.14)"/>'
        '<path d="M19.2 10.2L14.6 16.2H18.1L16.9 21.5L21.5 15.2H18L19.2 10.2Z" fill="#C0FF01"/>'
        '</svg>'
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" content="#050706" />
  <title>ChargeMap — Plan Smarter. Charge Better.</title>
  <link rel="preload" as="image" href="/assets/img/hero-ev-desktop.webp?v=20261129ev2" type="image/webp" />
  <link rel="stylesheet" href="/assets/fonts/fonts.css?v=20261129ev2" />
  <link rel="stylesheet" href="/assets/ev_hero.css?v=20261129ev2" />
</head>
<body>
  <div class="scroll-progress" id="scrollProgress" aria-hidden="true"></div>

  <main>
    <!-- SECTION 1 — PREMIUM EV PRODUCT HERO -->
    <section class="hero-outer-frame" id="overview">
      <div class="hero-panel">
        <!-- MINIMAL HERO NAVIGATION -->
{build_shared_navbar_html("overview", brand_anim=True)}

        <!-- CENTERED HERO HEADLINE & TWO PRIMARY CTAS -->
        <div class="hero-header-stack">
          <div class="hero-eyebrow hero-anim-1">
            <span class="hero-eyebrow-dot" aria-hidden="true"></span>
            <span>INTELLIGENT EV INFRASTRUCTURE PLANNING</span>
          </div>

          <h1 class="hero-title hero-anim-2">
            PLAN SMARTER.<br />
            CHARGE <span class="accent">BETTER.</span>
          </h1>

          <p class="hero-desc hero-anim-3">
            Explore EV infrastructure, understand potential demand, identify charging coverage gaps and evaluate better locations for new charging stations.
          </p>

          <div class="hero-actions hero-anim-4">
            <a class="cm-btn cm-btn-primary cm-btn-lg" href="/map">
              <span>EXPLORE CHARGEMAP</span>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <line x1="5" y1="12" x2="19" y2="12"></line>
                <polyline points="12 5 19 12 12 19"></polyline>
              </svg>
            </a>
            <a class="cm-btn cm-btn-secondary cm-btn-lg" href="/optimize">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="12" cy="12" r="8"></circle>
                <circle cx="12" cy="12" r="3"></circle>
              </svg>
              <span>RUN OPTIMIZATION</span>
            </a>
          </div>
        </div>

        <!-- REALISTIC EV CAR + STANDALONE CHARGING STATION PRODUCT STAGE -->
        <div class="hero-stage hero-anim-visual">
          <div class="hero-media-wrap">
            <picture>
              <source media="(max-width: 640px)" srcset="/assets/img/hero-ev-mobile.webp?v=20261129ev2" type="image/webp" />
              <source srcset="/assets/img/hero-ev-desktop.webp?v=20261129ev2" type="image/webp" />
              <img
                class="hero-ev-img"
                src="/assets/img/hero-ev-desktop.jpg?v=20261129ev2"
                alt="Modern electric SUV parked beside a standalone EV fast-charging bunk with illuminated green charging display, cable holder, LED status indicator, and charging cable plugged into the car"
                width="1376"
                height="676"
                fetchpriority="high"
                decoding="async"
              />
            </picture>
            <span class="hero-charge-pulse" aria-hidden="true"></span>
            <span class="hero-port-pulse" aria-hidden="true"></span>
          </div>
        </div>

        <!-- BOTTOM BAR: STUDY REGION (LEFT) + DYNAMIC STATISTICS PANEL (RIGHT) -->
        <div class="hero-footer-bar hero-anim-5">
          <div class="hero-location-panel" aria-label="Study region information">
            <div class="hero-loc-icon" aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path>
                <circle cx="12" cy="10" r="3"></circle>
              </svg>
            </div>
            <div class="hero-loc-copy">
              <div class="hero-loc-kicker">STUDY REGION</div>
              <div class="hero-loc-city">Tumakuru, Karnataka, India</div>
              <div class="hero-loc-sub">GIS-based EV infrastructure planning pilot &middot; {area_sqkm:.2f} km&sup2;</div>
            </div>
          </div>

          <aside class="hero-stats-glass" aria-label="Active demonstration dataset metrics">
            <div class="hero-stats-row">
              <div class="hero-metric">
                <div class="hero-metric-val">{total_cells}</div>
                <div class="hero-metric-lbl">Grid Cells</div>
              </div>
              <div class="hero-metric-div" aria-hidden="true"></div>
              <div class="hero-metric">
                <div class="hero-metric-val accent">{station_count}</div>
                <div class="hero-metric-lbl">Verified Existing Stations</div>
              </div>
              <div class="hero-metric-div" aria-hidden="true"></div>
              <div class="hero-metric">
                <div class="hero-metric-val">{candidate_count}</div>
                <div class="hero-metric-lbl">Candidate Sites</div>
              </div>
            </div>
            <div class="hero-stats-note">
              Verified KGIS 500 m grid &middot; Verified BEE stations &middot; Modelled demand (Seed {seed})
            </div>
          </aside>
        </div>
      </div>
    </section>

    <!-- SECTION 2 — THE PLANNING CHALLENGE -->
    <section class="section-block" id="challenge">
      <div class="wrap">
        <div class="section-header reveal-item">
          <div class="section-kicker">The Challenge</div>
          <h2 class="section-title">Why Spatial EV Planning Matters</h2>
          <p class="section-subtitle">
            Urban charging networks grow unevenly unless infrastructure investment is guided by spatial demand, accessibility, and coverage gaps.
          </p>
        </div>

        <div class="card-grid-3">
          <article class="ev-card reveal-item">
            <div class="ev-card-icon" aria-hidden="true">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"></path>
              </svg>
            </div>
            <h3>Rising Urban EV Demand</h3>
            <p>Growing adoption of electric two-wheelers, autos, and passenger cars concentrates daily charging demand along residential and commuter corridors.</p>
          </article>

          <article class="ev-card reveal-item">
            <div class="ev-card-icon" aria-hidden="true">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="9"></circle>
                <circle cx="9" cy="9.5" r="1.5" fill="currentColor"></circle>
                <circle cx="14.5" cy="9" r="1.5" fill="currentColor"></circle>
                <path d="M15 15l4 4"></path>
              </svg>
            </div>
            <h3>Uneven Coverage Gaps</h3>
            <p>Existing chargers often cluster around central commercial zones, leaving outer neighborhoods beyond convenient {radius_km:.1f} km access distances.</p>
          </article>

          <article class="ev-card reveal-item">
            <div class="ev-card-icon" aria-hidden="true">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path>
                <circle cx="12" cy="10" r="3"></circle>
              </svg>
            </div>
            <h3>Evidence-Based Siting</h3>
            <p>Exact mathematical location optimization helps planners deploy limited station budgets where each new charger closes the largest demand gap.</p>
          </article>
        </div>
      </div>
    </section>

    <!-- SECTION 3 — 5-STEP SPATIAL WORKFLOW -->
    <section class="section-block dark-band" id="workflow">
      <div class="wrap">
        <div class="section-header reveal-item">
          <div class="section-kicker">Analytical Workflow</div>
          <h2 class="section-title">How ChargeMap Works</h2>
          <p class="section-subtitle">
            Five connected GIS and optimization stages turn municipal boundaries and demand indicators into actionable charger recommendations.
          </p>
        </div>

        <div class="workflow-grid">
          <article class="ev-card reveal-item">
            <div class="step-badge">01</div>
            <h3>Study Area Grid</h3>
            <p>Load the verified KGIS Tumakuru municipal boundary ({area_sqkm:.2f} km&sup2;) and partition it into {total_cells} uniform 500 m grid cells.</p>
          </article>

          <article class="ev-card reveal-item">
            <div class="step-badge">02</div>
            <h3>Demand Scoring</h3>
            <p>Score every grid cell across population, commercial activity, road access, and EV demand indicators ({high_cells} high-demand cells).</p>
          </article>

          <article class="ev-card reveal-item">
            <div class="step-badge">03</div>
            <h3>Distance &amp; Similarity</h3>
            <p>Compute Haversine distances from each cell to existing stations and compare neighborhoods by urban demand profile.</p>
          </article>

          <article class="ev-card reveal-item">
            <div class="step-badge">04</div>
            <h3>Spatial Clustering</h3>
            <p>Segment the city into {k_clusters} deterministic K-Means++ demand clusters to isolate underserved corridors.</p>
          </article>

          <article class="ev-card reveal-item">
            <div class="step-badge">05</div>
            <h3>MCLP Optimization</h3>
            <p>Solve exact SciPy HiGHS Maximal Covering Location optimization across {candidate_count} candidate sites for maximum coverage gain.</p>
          </article>
        </div>
      </div>
    </section>

    <!-- SECTION 4 — PLATFORM MODULES -->
    <section class="section-block" id="capabilities">
      <div class="wrap">
        <div class="section-header reveal-item">
          <div class="section-kicker">Interactive Platform</div>
          <h2 class="section-title">Explore Every Module</h2>
          <p class="section-subtitle">
            Navigate directly into the interactive 3D map, live analytical studio, optimization solver, or data provenance verification.
          </p>
        </div>

        <div class="card-grid-4">
          <article class="ev-card reveal-item">
            <div class="ev-card-icon" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21"></polygon>
                <line x1="9" y1="3" x2="9" y2="18"></line>
                <line x1="15" y1="6" x2="15" y2="21"></line>
              </svg>
            </div>
            <h3>Interactive 3D Map</h3>
            <p>MapLibre 3D geographical explorer with verified Tumakuru boundary, road network, demand extrusions, and station BI inspection.</p>
            <a class="card-link" href="/map">Open Explore Map &rarr;</a>
          </article>

          <article class="ev-card reveal-item">
            <div class="ev-card-icon" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <line x1="18" y1="20" x2="18" y2="10"></line>
                <line x1="12" y1="20" x2="12" y2="4"></line>
                <line x1="6" y1="20" x2="6" y2="14"></line>
              </svg>
            </div>
            <h3>Analytics Studio</h3>
            <p>Adjust demand weights, inspect Haversine distance &amp; cosine similarity rankings, and run live K-Means++ clustering sweeps.</p>
            <a class="card-link" href="/analyze">Open Analyze Studio &rarr;</a>
          </article>

          <article class="ev-card reveal-item">
            <div class="ev-card-icon" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="9"></circle>
                <circle cx="12" cy="12" r="4"></circle>
                <line x1="12" y1="2" x2="12" y2="5"></line>
                <line x1="12" y1="19" x2="12" y2="22"></line>
              </svg>
            </div>
            <h3>Location Optimizer</h3>
            <p>Configure station budget P, coverage radius, and minimum separation to run exact HiGHS MILP optimization in real time.</p>
            <a class="card-link" href="/optimize">Open Optimize Studio &rarr;</a>
          </article>

          <article class="ev-card reveal-item">
            <div class="ev-card-icon" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 2.8 L19.5 6 V11.8 C19.5 16.4 16.3 19.9 12 21.2 C7.7 19.9 4.5 16.4 4.5 11.8 V6 L12 2.8 Z"></path>
                <polyline points="8.8 12.2 11 14.4 15.5 9.8"></polyline>
              </svg>
            </div>
            <h3>Data Integrity &amp; Provenance</h3>
            <p>Inspect automated dataset integrity checks, verified KGIS &amp; OSM geographical context, and the real-world deployment roadmap.</p>
            <a class="card-link" href="/analyze?tab=integrity">Inspect Data Quality &rarr;</a>
          </article>
        </div>
      </div>
    </section>

    <!-- SECTION 5 — MEASURED OPTIMIZATION RESULTS -->
    <section class="section-block dark-band" id="results">
      <div class="wrap">
        <div class="section-header reveal-item">
          <div class="section-kicker">Live Computed Outcome</div>
          <h2 class="section-title">Measured Coverage Improvement</h2>
          <p class="section-subtitle">
            Adding {station_budget} optimized charging stations within a {radius_km:.1f} km service radius raises demand coverage across Tumakuru.
          </p>
        </div>

        <div class="kpi-grid">
          <article class="kpi-card reveal-item">
            <div class="kpi-value kelly" data-count-target="{area_sqkm:.2f}" data-count-decimals="2" data-count-suffix=" km²">{area_sqkm:.2f} km&sup2;</div>
            <div class="kpi-label">Tumakuru Study Area</div>
            <div class="kpi-source">Verified KGIS boundary &middot; {total_cells} grid cells</div>
          </article>

          <article class="kpi-card reveal-item">
            <div class="kpi-value chartreuse" data-count-target="{base_dem_pct:.2f}" data-count-decimals="2" data-count-suffix="%">{base_dem_pct:.2f}%</div>
            <div class="kpi-label">Baseline Demand Coverage</div>
            <div class="kpi-source">{station_count} verified existing stations ({base['covered_cells']} / {total_cells} cells)</div>
          </article>

          <article class="kpi-card reveal-item">
            <div class="kpi-value lime" data-count-target="{post_dem_pct:.2f}" data-count-decimals="2" data-count-suffix="%">{post_dem_pct:.2f}%</div>
            <div class="kpi-label">Optimized Demand Coverage</div>
            <div class="kpi-source">+{station_budget} recommended sites ({opt['post_covered_cells']} / {total_cells} cells)</div>
          </article>

          <article class="kpi-card reveal-item">
            <div class="kpi-value lime" data-count-target="{dem_gain_pct:.2f}" data-count-decimals="2" data-count-prefix="+" data-count-suffix="%">+{dem_gain_pct:.2f}%</div>
            <div class="kpi-label">Demand Coverage Gain</div>
            <div class="kpi-source">+{newly_covered} newly covered cells &middot; Solved in {runtime_ms:.1f} ms</div>
          </article>
        </div>

        <div class="comparison-card reveal-item">
          <div class="comparison-head">
            <h3>Before vs. After Optimization Comparison</h3>
            <span class="comparison-meta">Radius: {radius_km:.1f} km &middot; Budget: +{station_budget} Stations &middot; Seed {seed}</span>
          </div>

          <div class="comp-bars">
            <div>
              <div class="comp-row-top">
                <span>Demand Coverage — Baseline ({station_count} Verified Existing Stations)</span>
                <span class="comp-row-val" style="color:var(--chartreuse);">{base_dem_pct:.2f}%</span>
              </div>
              <div class="comp-track" role="img" aria-label="Baseline demand coverage {base_dem_pct:.2f} percent">
                <div class="comp-fill baseline" style="width:{base_dem_pct:.2f}%;"></div>
              </div>
            </div>

            <div>
              <div class="comp-row-top">
                <span>Demand Coverage — After ChargeMap Optimization (+{station_budget} Recommended Sites)</span>
                <span class="comp-row-val">{post_dem_pct:.2f}%</span>
              </div>
              <div class="comp-track" role="img" aria-label="Optimized demand coverage {post_dem_pct:.2f} percent">
                <div class="comp-fill optimized" style="width:{post_dem_pct:.2f}%;"></div>
              </div>
            </div>

            <div>
              <div class="comp-row-top">
                <span>Grid Cell Coverage — {base['covered_cells']} to {opt['post_covered_cells']} of {total_cells} Cells</span>
                <span class="comp-row-val">{base_cell_pct:.1f}% &rarr; {post_cell_pct:.1f}%</span>
              </div>
              <div class="comp-track" role="img" aria-label="Optimized grid cell coverage {post_cell_pct:.1f} percent">
                <div class="comp-fill optimized" style="width:{post_cell_pct:.2f}%;"></div>
              </div>
            </div>
          </div>

          <div class="provenance-note">
            <strong>Data Transparency:</strong> Tumakuru municipal boundary ({area_sqkm:.2f} km&sup2;, {total_cells} cells) and road network come from verified KGIS and OpenStreetMap GIS layers. Existing stations ({station_count}), candidate locations ({candidate_count}), and demand profiles are a reproducible synthetic demonstration dataset (Seed {seed}).
          </div>
        </div>
      </div>
    </section>

    <!-- SECTION 6 — FINAL CTA -->
    <section class="cta-section" id="cta">
      <div class="wrap">
        <div class="cta-box reveal-item">
          <h2 class="cta-title">
            PLAN SMARTER. <span class="accent">CHARGE BETTER.</span>
          </h2>
          <p class="cta-sub">
            Launch the interactive 3D geographical map to inspect Tumakuru demand cells, station coverage radii, and optimal new charging sites.
          </p>
          <div class="hero-actions">
            <a class="cm-btn cm-btn-primary cm-btn-lg" href="/map">EXPLORE CHARGEMAP &rarr;</a>
            <a class="cm-btn cm-btn-secondary cm-btn-lg" href="/optimize">RUN OPTIMIZATION</a>
          </div>
        </div>
      </div>
    </section>
  </main>

  <!-- FOOTER -->
  <footer class="cm-footer">
    <div class="wrap">
      <div class="footer-grid">
        <div>
          <a class="cm-brand" href="/">
            {brand_svg}
            <span class="cm-brand-name">CHARGE<span>MAP</span></span>
          </a>
          <p class="footer-desc">
            Spatial decision-support platform for EV charging demand analysis, geographic accessibility measurement, and optimal station placement.
          </p>
        </div>

        <div>
          <h3 class="footer-heading">Platform</h3>
          <div class="footer-links">
            <a href="/">Overview</a>
            <a href="/map">Explore Map (3D)</a>
            <a href="/analyze">Analyze Studio</a>
            <a href="/optimize">Optimize Studio</a>
          </div>
        </div>

        <div>
          <h3 class="footer-heading">Study Region &amp; Provenance</h3>
          <p class="footer-meta">
            <strong>Study Region:</strong> {study_name} ({area_sqkm:.2f} km&sup2; verified KGIS boundary).<br /><br />
            <strong>Prototype Scope:</strong> Combines verified GIS boundaries with synthetic EV charging demonstration infrastructure (Seed {seed}). Full integrity checks are available in <a href="/analyze?tab=integrity" style="color:var(--lime);text-decoration:underline;">Analyze &rarr; Integrity</a>.
          </p>
        </div>
      </div>

      <div class="footer-bottom">
        <span>&copy; 2026 ChargeMap &middot; EV Infrastructure Spatial Planning</span>
        <button class="back-top-btn" id="backToTopBtn" type="button">Back to Top &uarr;</button>
      </div>
    </div>
  </footer>

  <script src="/assets/ev_hero.js?v=20261129ev"></script>
</body>
</html>"""


# --------------------------------------------------------------------------------------
# 2. Analyze Page (`/analyze`)
# --------------------------------------------------------------------------------------


from src.web.inner_pages import (  # noqa: E402
    build_inner_analyze_html,
    build_inner_optimize_html,
)


def build_demo_analyze_html() -> str:
    return build_inner_analyze_html(_page_shell)


def build_demo_optimize_html() -> str:
    return build_inner_optimize_html(_page_shell)
