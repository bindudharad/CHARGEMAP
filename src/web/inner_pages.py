"""Master-Overview-aligned inner pages for ChargeMap (/analyze, /optimize).

Inherits 100% of the Master Overview design system:
- Locally bundled fonts: Barlow Condensed (display), DM Sans (body), DM Mono (telemetry)
- Exact palette & glassmorphism: assets/overview/chargemap_inner.css
- Shared motion & KPI animation engine: assets/overview/chargemap_motion.js
- Unified SVG Icon System: src/web/icon_system.py
"""

from __future__ import annotations

import json
from typing import Callable

from src.web.icon_system import icon


# --------------------------------------------------------------------------------------
# 1. Analyze Page (`/analyze`)
# --------------------------------------------------------------------------------------
def build_inner_analyze_html(page_shell: Callable[..., str]) -> str:
    body = f"""
<main class="cm-container">
  <section class="page-hero reveal-item">
    <div class="page-hero-inner">
      <div>
        <div class="section-kicker">02 · Spatial Analytical Studio</div>
        <h1 class="page-title">ANALYZE EV <span class="accent">DEMAND, DISTANCE &amp; CLUSTERS</span></h1>
        <p class="page-subtitle">
          Explore where EV charging demand concentrates across Tumakuru's 315 grid cells, measure Haversine station distances &amp; feature similarity, and group corridors using deterministic K-Means++ clustering.
        </p>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;">
        <a class="cm-btn cm-btn-primary" href="/map?view=demand">{icon('nav-map', 16)}<span>View Demand on Main Map</span>{icon('ui-arrow-right', 15, 'cm-ico-arrow')}</a>
      </div>
    </div>
    <div class="provenance-strip">
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
        <span class="badge badge-gis">{icon('status-verified', 13)} Verified GIS: Tumakuru KGIS + OSM Roads</span>
        <span class="badge badge-syn">{icon('status-synthetic', 13)} 18 Verified BEE Stations + Modelled Demand (Seed 42 · 315 Cells · 40 Candidates)</span>
        <span class="badge badge-live">{icon('ev-capacity', 13)} Live Python Calculations (NumPy)</span>
      </div>
    </div>
  </section>

  <div class="tabs reveal-item" role="tablist" aria-label="Analytical modules">
    <button class="tab-btn active" data-tab="demand" type="button" role="tab" aria-selected="true">{icon('geo-demand', 15)}<span>1. EV Demand Analysis</span></button>
    <button class="tab-btn" data-tab="similarity" type="button" role="tab" aria-selected="false">{icon('geo-distance', 15)}<span>2. Distance &amp; Similarity</span></button>
    <button class="tab-btn" data-tab="clustering" type="button" role="tab" aria-selected="false">{icon('geo-cluster', 15)}<span>3. Spatial Clustering</span></button>
    <button class="tab-btn" data-tab="integrity" type="button" role="tab" aria-selected="false">{icon('status-verified', 15)}<span>4. Data Integrity &amp; Future Work</span></button>
  </div>

  <!-- TAB 1: DEMAND -->
  <section id="tab-demand" class="tab-pane">
    <div class="controls-deck reveal-item">
      <div class="controls-row">
        <div class="ctrl">
          <label for="demZone">{icon('geo-grid-cell', 13)} Zone Type</label>
          <select id="demZone"><option value="All">All Zones</option></select>
        </div>
        <div class="ctrl">
          <label for="demCat">{icon('geo-demand', 13)} Demand Tier</label>
          <select id="demCat">
            <option value="All">All Tiers</option>
            <option value="High">High (&ge; 65)</option>
            <option value="Medium">Medium (35–65)</option>
            <option value="Low">Low (&lt; 35)</option>
          </select>
        </div>
        <button class="cm-btn cm-btn-sm cm-btn-primary" id="btnRunDemand" type="button">{icon('opt-execute', 14)}<span>Run Demand Analysis</span></button>
        <button class="cm-btn cm-btn-sm" id="btnResetDemand" type="button">{icon('ui-reset', 14)}<span>Reset Default</span></button>
        <button class="cm-btn cm-btn-sm" id="btnExportDemand" type="button">{icon('ui-download', 14)}<span>Export CSV</span></button>
      </div>
      <details class="adv-box">
        <summary>{icon('nav-settings', 14)}<span>Advanced Demand Weight Controls (Normalized Live)</span></summary>
        <div class="controls-row" style="margin-top:12px;">
          <div class="ctrl">
            <label>{icon('ev-capacity', 12)} EV Proxy: <strong id="wEvVal" style="color:var(--cyan);">0.40</strong></label>
            <input id="wEv" type="range" min="0" max="1" step="0.05" value="0.40" />
          </div>
          <div class="ctrl">
            <label>{icon('geo-population', 12)} Population: <strong id="wPopVal" style="color:var(--cyan);">0.30</strong></label>
            <input id="wPop" type="range" min="0" max="1" step="0.05" value="0.30" />
          </div>
          <div class="ctrl">
            <label>{icon('geo-grid-cell', 12)} Commercial: <strong id="wComVal" style="color:var(--cyan);">0.20</strong></label>
            <input id="wCom" type="range" min="0" max="1" step="0.05" value="0.20" />
          </div>
          <div class="ctrl">
            <label>{icon('geo-roads', 12)} Road Access: <strong id="wRdVal" style="color:var(--cyan);">0.10</strong></label>
            <input id="wRd" type="range" min="0" max="1" step="0.05" value="0.10" />
          </div>
        </div>
      </details>
    </div>

    <div class="kpi-grid reveal-item" id="demandKpis"></div>

    <div class="grid-2 reveal-item" style="margin-bottom:20px;">
      <div class="cm-card">
        <div class="card-title">{icon('geo-demand', 17)} Geographical EV Demand Heatmap (Tumakuru 500 m Grid)</div>
        <div class="card-sub">Hover any cell to inspect its synthetic demand priority score (0–100) and urban zone classification.</div>
        <div id="demandMapSvg"></div>
      </div>
      <div class="cm-card">
        <div class="card-title">{icon('nav-analyze', 17)} Mean Demand by Zone &amp; Score Distribution</div>
        <div class="card-sub">Zonal average priority score (top) and 10-bin score histogram across filtered cells (bottom).</div>
        <div id="demandZoneBars" style="margin-bottom:16px;"></div>
        <div style="border-top:1px solid var(--border);padding-top:14px;" id="demandHistBars"></div>
      </div>
    </div>

    <div class="cm-card reveal-item">
      <div class="card-title">{icon('geo-grid-cell', 17)} Top Priority Synthetic Demand Cells</div>
      <div class="card-sub">Highest-scoring grid cells ranked live by the active composite demand formula.</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Cell ID</th><th>Zone</th><th>Demand Score</th><th>Tier</th><th>EV Proxy</th><th>Pop Proxy</th><th>Commercial</th><th>Road Access</th></tr></thead>
          <tbody id="demandTableBody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 2: DISTANCE & SIMILARITY -->
  <section id="tab-similarity" class="tab-pane" hidden>
    <div class="controls-deck">
      <div class="controls-row">
        <div class="ctrl" style="min-width:260px;">
          <label for="simCell">{icon('geo-grid-cell', 13)} Reference Grid Cell (315 Cells)</label>
          <select id="simCell"></select>
        </div>
        <div class="ctrl">
          <label for="simMetric">{icon('geo-distance', 13)} Similarity Metric (Z-Score)</label>
          <select id="simMetric">
            <option value="cosine">Cosine Similarity</option>
            <option value="pearson">Pearson Correlation</option>
            <option value="euclidean">Euclidean Similarity</option>
            <option value="manhattan">Manhattan Similarity</option>
          </select>
        </div>
        <div class="ctrl">
          <label for="simTopN">{icon('geo-nearby', 13)} Top Matches</label>
          <select id="simTopN">
            <option value="5">Top 5</option>
            <option value="8" selected>Top 8</option>
            <option value="10">Top 10</option>
          </select>
        </div>
        <button class="cm-btn cm-btn-sm cm-btn-primary" id="btnRunSimilarity" type="button">{icon('opt-execute', 14)}<span>Run Distance &amp; Similarity</span></button>
        <a class="cm-btn cm-btn-sm" id="btnViewCellMainMap" href="/map?view=infrastructure">{icon('nav-map', 14)}<span>View Cell on Main Map</span>{icon('ui-arrow-right', 13, 'cm-ico-arrow')}</a>
      </div>
    </div>

    <div class="kpi-grid" id="simKpis"></div>

    <div class="cm-card" style="margin-bottom:20px;">
      <div class="card-title">{icon('geo-distance', 17)} Similarity &amp; Station Proximity Visual Comparison</div>
      <div class="card-sub">Comparing feature similarity scores of top matching cells alongside Haversine distance to the nearest synthetic stations.</div>
      <div class="grid-2" style="margin-top:12px;">
        <div id="simScoreBars"></div>
        <div id="simDistBars"></div>
      </div>
    </div>

    <div class="grid-2">
      <div class="cm-card">
        <div class="card-title">{icon('ev-station-existing', 17)} Nearest Synthetic Charging Stations (Haversine km)</div>
        <div class="table-wrap" style="margin-top:10px;">
          <table>
            <thead><tr><th>Station ID</th><th>Name</th><th>Type / kW</th><th>Distance</th><th>2 km Status</th></tr></thead>
            <tbody id="simStationsBody"></tbody>
          </table>
        </div>
      </div>
      <div class="cm-card">
        <div class="card-title">{icon('geo-nearby', 17)} Most Similar Grid Cells (7 Standardized Features)</div>
        <div class="table-wrap" style="margin-top:10px;">
          <table>
            <thead><tr><th>Cell ID</th><th>Zone</th><th>Demand</th><th>Similarity</th><th>Geo Dist</th></tr></thead>
            <tbody id="simCellsBody"></tbody>
          </table>
        </div>
      </div>
    </div>
  </section>

  <!-- TAB 3: SPATIAL CLUSTERING -->
  <section id="tab-clustering" class="tab-pane" hidden>
    <div class="controls-deck">
      <div class="controls-row">
        <div class="ctrl">
          <label for="clustAlgo">{icon('geo-cluster', 13)} Algorithm</label>
          <select id="clustAlgo">
            <option value="kmeans" selected>K-Means++</option>
            <option value="kmedoids">K-Medoids / PAM</option>
            <option value="dbscan">DBSCAN (Density)</option>
          </select>
        </div>
        <div class="ctrl" id="clustKGroup">
          <label for="clustK">{icon('geo-cluster', 13)} Clusters (k): <strong id="clustKVal" style="color:var(--cyan);">4</strong></label>
          <input id="clustK" type="range" min="2" max="8" step="1" value="4" />
          <small id="clustKNote" style="display:none;font-size:11px;color:var(--muted);line-height:1.3;">DBSCAN determines cluster count from eps and min_samples (k is not used).</small>
        </div>
        <div class="ctrl">
          <label for="clustMode">{icon('nav-settings', 13)} Feature Mode</label>
          <select id="clustMode">
            <option value="combined" selected>Combined (Spatial + Demand)</option>
            <option value="spatial">Spatial Coordinates Only</option>
            <option value="demand">Demand Features Only</option>
          </select>
        </div>
        <button class="cm-btn cm-btn-sm cm-btn-primary" id="btnRunClustering" type="button">{icon('opt-execute', 14)}<span>Run Clustering</span></button>
        <button class="cm-btn cm-btn-sm" id="btnExportClusters" type="button">{icon('ui-download', 14)}<span>Export Cluster CSV</span></button>
        <a class="cm-btn cm-btn-sm" id="btnViewClusters3D" href="/map?view=clusters&k=4&cmode=combined&calgo=kmeans">{icon('nav-map', 14)}<span>View Clusters on Main Map</span>{icon('ui-arrow-right', 13, 'cm-ico-arrow')}</a>
      </div>
    </div>

    <div class="kpi-grid" id="clustKpis"></div>

    <div class="grid-2" style="margin-bottom:20px;">
      <div class="cm-card">
        <div class="card-title">{icon('geo-cluster', 17)} Spatial Cluster Map (Tumakuru 315 Cells · Seed 42)</div>
        <div class="card-sub">Consistent cluster colour palette synchronized with the 3D Intelligence Map.</div>
        <div id="clustSvgWrap"></div>
      </div>
      <div class="cm-card">
        <div class="card-title">{icon('nav-analyze', 17)} Live Elbow (Inertia) &amp; Silhouette Evaluation (k = 2..6)</div>
        <div class="card-sub">Genuine K-Means++ sweep comparing within-cluster inertia against silhouette separation to guide k selection.</div>
        <div id="clustSweepSvg"></div>
      </div>
    </div>

    <div class="cm-card">
      <div class="card-title">{icon('geo-grid-cell', 17)} Cluster Profiles</div>
      <div class="table-wrap" style="margin-top:10px;">
        <table>
          <thead><tr><th>Cluster</th><th>Cells</th><th>Share</th><th>Mean Demand</th><th>Dominant Zone</th><th>Tier</th></tr></thead>
          <tbody id="clustTableBody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TAB 4: INTEGRITY & FUTURE WORK -->
  <section id="tab-integrity" class="tab-pane" hidden>
    <div class="kpi-grid" id="integrityKpis"></div>
    <div class="cm-card" style="margin-bottom:20px;">
      <div class="card-title">{icon('status-verified', 17)} Automated Dataset Integrity &amp; Reproducibility Verification</div>
      <div class="card-sub">Live automated checks validating Tumakuru geographical alignment, seed reproducibility, and synthetic provenance tagging.</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Check</th><th>Category</th><th>Status</th><th>Verified Evidence</th></tr></thead>
          <tbody id="integrityTableBody"></tbody>
        </table>
      </div>
    </div>
    <div class="cm-card">
      <div class="card-title">{icon('status-info', 17)} Future Work — Real-World Deployment Roadmap</div>
      <p class="card-sub">
        Real-world data acquisition, electrical capacity studies, land availability, and construction-cost validation are documented here as structured Future Work while this prototype operates on a self-contained, reproducible demonstration dataset.
      </p>
      <div class="grid-2" id="futureWorkGrid"></div>
    </div>
  </section>
</main>
"""

    script = """
<script>
(function() {
  const COLORS = ['#4CBB17', '#C0FF01', '#D0CF4E', '#7ED957', '#95B84B', '#228B22', '#A8E05F', '#6B8E23'];
  let lastDemandData = null;
  let lastClusterData = null;
  let lastSweepMode = null;
  let simLoaded = false;
  let clustLoaded = false;
  let integrityLoaded = false;

  const esc = (v) => String(v == null ? '' : v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');

  function downloadCsv(filename, rows) {
    if (!rows || !rows.length) return;
    const keys = Object.keys(rows[0]);
    const lines = [keys.join(',')].concat(rows.map(r => keys.map(k => JSON.stringify(r[k] == null ? '' : r[k])).join(',')));
    const blob = new Blob([lines.join('\\n')], { type: 'text/csv;charset=utf-8;' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
  }

  function activateTab(name) {
    document.querySelectorAll('.tab-btn').forEach(b => {
      const on = b.dataset.tab === name;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', String(on));
    });
    document.querySelectorAll('.tab-pane').forEach(p => { p.hidden = p.id !== 'tab-' + name; });
    if (name === 'similarity' && !simLoaded) loadSimilarity();
    if (name === 'clustering' && !clustLoaded) loadClustering();
    if (name === 'integrity' && !integrityLoaded) loadIntegrity();
  }
  document.querySelectorAll('.tab-btn').forEach(b => b.addEventListener('click', () => activateTab(b.dataset.tab)));

  // ---- TAB 1: DEMAND ----
  async function loadDemand() {
    const zone = document.getElementById('demZone').value;
    const cat = document.getElementById('demCat').value;
    const wEv = document.getElementById('wEv').value;
    const wPop = document.getElementById('wPop').value;
    const wCom = document.getElementById('wCom').value;
    const wRd = document.getElementById('wRd').value;
    document.getElementById('wEvVal').textContent = Number(wEv).toFixed(2);
    document.getElementById('wPopVal').textContent = Number(wPop).toFixed(2);
    document.getElementById('wComVal').textContent = Number(wCom).toFixed(2);
    document.getElementById('wRdVal').textContent = Number(wRd).toFixed(2);

    const qs = new URLSearchParams({ zone, category: cat, w_ev: wEv, w_pop: wPop, w_com: wCom, w_rd: wRd });
    const res = await fetch('/api/analyze/demand?' + qs.toString());
    const data = await res.json();
    lastDemandData = data;

    const zSel = document.getElementById('demZone');
    if (zSel.options.length <= 1 && data.available_zones) {
      data.available_zones.forEach(z => {
        const o = document.createElement('option');
        o.value = z; o.textContent = z;
        zSel.appendChild(o);
      });
    }

    const s = data.summary;
    document.getElementById('demandKpis').innerHTML = `
      <div class="kpi"><div class="kpi-val">${s.total_cells}</div><div class="kpi-lbl">Filtered Grid Cells</div><div class="kpi-note">OF ${data.all_cells_count} SYNTHETIC CELLS</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--cyan);">${s.mean_demand}</div><div class="kpi-lbl">Mean Demand Score</div><div class="kpi-note">MEDIAN ${s.median_demand} · MAX ${s.max_demand}</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--coral);">${s.high_cells}</div><div class="kpi-lbl">High Demand Cells (&ge; 65)</div><div class="kpi-note">PRIORITY CHARGING CORRIDORS</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--teal-bright);">${s.medium_cells} / ${s.low_cells}</div><div class="kpi-lbl">Medium / Low Demand Cells</div><div class="kpi-note">WEIGHTS NORMALIZED LIVE</div></div>
    `;

    // Render Geographical EV Demand Heatmap SVG
    const pts = data.map_points || [];
    const [minLon, minLat, maxLon, maxLat] = data.bounds || [77.05, 13.28, 77.17, 13.40];
    const W = 540, H = 340, pad = 20;
    const sx = (lon) => pad + ((lon - minLon) / Math.max(1e-6, maxLon - minLon)) * (W - 2 * pad);
    const sy = (lat) => H - pad - ((lat - minLat) / Math.max(1e-6, maxLat - minLat)) * (H - 2 * pad);
    const scoreColor = (sc) => sc >= 75 ? '#C0FF01' : (sc >= 65 ? '#4CBB17' : (sc >= 45 ? '#D0CF4E' : '#228B22'));
    const dots = pts.map(p =>
      `<rect x="${(sx(p.lon)-5.5).toFixed(1)}" y="${(sy(p.lat)-5.5).toFixed(1)}" width="11" height="11" rx="2.5" fill="${scoreColor(p.score)}" fill-opacity="${(0.38 + 0.58*(p.score/100)).toFixed(2)}"><title>${esc(p.cell_id)} · ${esc(p.zone)} · Demand ${p.score} (${esc(p.cat)})</title></rect>`
    ).join('');
    document.getElementById('demandMapSvg').innerHTML = `
      <svg class="svg-stage" viewBox="0 0 ${W} ${H}">${dots}</svg>
      <div class="legend-inline">
        <span class="legend-item"><span class="legend-sq" style="background:#C0FF01;"></span>Peak (&ge; 75)</span>
        <span class="legend-item"><span class="legend-sq" style="background:#4CBB17;"></span>High (65–74)</span>
        <span class="legend-item"><span class="legend-sq" style="background:#D0CF4E;"></span>Medium (45–64)</span>
        <span class="legend-item"><span class="legend-sq" style="background:#228B22;"></span>Moderate/Low (&lt; 45)</span>
      </div>`;

    document.getElementById('demandZoneBars').innerHTML = data.zone_summary.map(z => `
      <div class="bar-row">
        <span class="bar-lbl">${esc(z.zone_type)} (${z.cells})</span>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, z.mean_demand)}%;"></div></div>
        <span class="bar-val">${z.mean_demand}</span>
      </div>`).join('');

    const maxH = Math.max(1, ...data.histogram.map(h => h.count));
    document.getElementById('demandHistBars').innerHTML = data.histogram.map(h => `
      <div class="bar-row">
        <span class="bar-lbl">Score ${esc(h.range)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${(100 * h.count / maxH).toFixed(1)}%;background:var(--chartreuse);"></div></div>
        <span class="bar-val">${h.count}</span>
      </div>`).join('');

    document.getElementById('demandTableBody').innerHTML = data.top_cells.slice(0, 20).map(r => `
      <tr>
        <td style="font-family:var(--mono);">${esc(r.cell_id)}</td>
        <td>${esc(r.zone_type)}</td>
        <td><strong>${r.demand_score}</strong></td>
        <td><span class="badge ${r.demand_category==='High'?'badge-gap':(r.demand_category==='Medium'?'badge-syn':'badge-gis')}">${esc(r.demand_category)}</span></td>
        <td>${r.ev_demand_proxy}</td>
        <td>${r.population_proxy}</td>
        <td>${r.commercial_activity}</td>
        <td>${r.road_accessibility}</td>
      </tr>`).join('');
  }

  ['demZone','demCat','wEv','wPop','wCom','wRd'].forEach(id => {
    document.getElementById(id).addEventListener('change', () => loadDemand());
  });
  document.getElementById('btnRunDemand').addEventListener('click', () => {
    if (window.ChargeMapAnalysisLoader) {
      window.ChargeMapAnalysisLoader.run({
        operation: 'demand',
        runFn: async ({ signal }) => {
          const qs = new URLSearchParams({
            zone: document.getElementById('demZone').value,
            category: document.getElementById('demCat').value,
            w_ev: document.getElementById('wEv').value,
            w_pop: document.getElementById('wPop').value,
            w_com: document.getElementById('wCom').value,
            w_rd: document.getElementById('wRd').value,
          });
          const res = await fetch('/api/analyze/demand?' + qs.toString(), { signal });
          if (!res.ok) throw new Error('HTTP ' + res.status);
          return await res.json();
        },
        onSuccess: () => loadDemand(),
      });
    } else {
      loadDemand();
    }
  });
  document.getElementById('btnResetDemand').addEventListener('click', () => {
    document.getElementById('demZone').value = 'All';
    document.getElementById('demCat').value = 'All';
    document.getElementById('wEv').value = 0.40;
    document.getElementById('wPop').value = 0.30;
    document.getElementById('wCom').value = 0.20;
    document.getElementById('wRd').value = 0.10;
    loadDemand();
  });
  document.getElementById('btnExportDemand').addEventListener('click', () => {
    if (lastDemandData) downloadCsv('chargemap_synthetic_demand_top50.csv', lastDemandData.top_cells);
  });

  // ---- TAB 2: DISTANCE & SIMILARITY ----
  async function loadSimilarity() {
    simLoaded = true;
    const cellSel = document.getElementById('simCell');
    const qs = new URLSearchParams({
      cell_id: cellSel.value || '',
      metric: document.getElementById('simMetric').value,
      top_n: document.getElementById('simTopN').value,
    });
    const res = await fetch('/api/analyze/distance-similarity?' + qs.toString());
    const data = await res.json();

    if (cellSel.options.length === 0 && data.cell_options) {
      data.cell_options.forEach(o => {
        const opt = document.createElement('option');
        opt.value = o.cell_id;
        opt.textContent = `${o.cell_id} · ${o.zone_type} (Demand ${o.demand_score})`;
        cellSel.appendChild(opt);
      });
      cellSel.value = data.reference_cell.cell_id;
    }

    const ref = data.reference_cell;
    const cellMapBtn = document.getElementById('btnViewCellMainMap');
    if (cellMapBtn && ref && ref.cell_id) {
      cellMapBtn.href = `/map?view=infrastructure&cell=${encodeURIComponent(ref.cell_id)}`;
    }
    const nearest = data.nearest_stations[0];
    const topSim = data.similar_cells[0];
    document.getElementById('simKpis').innerHTML = `
      <div class="kpi"><div class="kpi-val" style="font-size:24px;font-family:var(--mono);color:var(--cyan);">${esc(ref.cell_id)}</div><div class="kpi-lbl">Reference Cell · ${esc(ref.zone_type)}</div><div class="kpi-note">SYNTHETIC DEMAND ${ref.demand_score} (${ref.demand_category})</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--teal-bright);">${nearest ? nearest.distance_km + ' km' : 'N/A'}</div><div class="kpi-lbl">Nearest Synthetic Station</div><div class="kpi-note">${nearest ? esc(nearest.station_id) : ''} (HAVERSINE)</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--violet);">${topSim ? topSim.similarity_score : 'N/A'}</div><div class="kpi-lbl">Top Feature Similarity (${esc(data.metric)})</div><div class="kpi-note">MATCH: ${topSim ? esc(topSim.cell_id) : ''}</div></div>
      <div class="kpi"><div class="kpi-val">${data.features_used.length}</div><div class="kpi-lbl">Standardized Features</div><div class="kpi-note">Z-SCORE FEATURE VECTOR</div></div>
    `;

    document.getElementById('simScoreBars').innerHTML =
      '<div style="font-family:var(--mono);font-size:11px;color:var(--cyan);text-transform:uppercase;margin-bottom:8px;">Top Similar Grid Cells (Score)</div>' +
      data.similar_cells.slice(0, 6).map(c => `
        <div class="bar-row">
          <span class="bar-lbl" style="font-family:var(--mono);font-size:12px;">${esc(c.cell_id)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.max(4, Math.min(100, c.similarity_score * 100)).toFixed(1)}%;background:var(--chartreuse);"></div></div>
          <span class="bar-val">${c.similarity_score}</span>
        </div>`).join('');

    const maxD = Math.max(0.5, ...data.nearest_stations.slice(0, 6).map(s => s.distance_km));
    document.getElementById('simDistBars').innerHTML =
      '<div style="font-family:var(--mono);font-size:11px;color:var(--teal-bright);text-transform:uppercase;margin-bottom:8px;">Nearest Synthetic Stations (km)</div>' +
      data.nearest_stations.slice(0, 6).map(s => `
        <div class="bar-row">
          <span class="bar-lbl" style="font-family:var(--mono);font-size:12px;">${esc(s.station_id)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${(100 * s.distance_km / maxD).toFixed(1)}%;background:${s.within_2km ? 'var(--kelly)' : 'var(--coral)'};"></div></div>
          <span class="bar-val">${s.distance_km} km</span>
        </div>`).join('');

    document.getElementById('simStationsBody').innerHTML = data.nearest_stations.map(s => `
      <tr>
        <td style="font-family:var(--mono);">${esc(s.station_id)}</td>
        <td>${esc(s.station_name)}</td>
        <td>${esc(s.charger_type)} · ${s.power_kw} kW</td>
        <td><strong>${s.distance_km} km</strong></td>
        <td><span class="badge ${s.within_2km ? 'badge-pass' : 'badge-gap'}">${s.within_2km ? 'Within 2 km' : 'Beyond 2 km'}</span></td>
      </tr>`).join('');

    document.getElementById('simCellsBody').innerHTML = data.similar_cells.map(c => `
      <tr>
        <td style="font-family:var(--mono);">${esc(c.cell_id)}</td>
        <td>${esc(c.zone_type)}</td>
        <td>${c.demand_score}</td>
        <td><strong>${c.similarity_score}</strong></td>
        <td>${c.geo_distance_km} km</td>
      </tr>`).join('');
  }
  ['simCell','simMetric','simTopN'].forEach(id => document.getElementById(id).addEventListener('change', () => loadSimilarity()));
  document.getElementById('btnRunSimilarity').addEventListener('click', () => {
    if (window.ChargeMapAnalysisLoader) {
      window.ChargeMapAnalysisLoader.run({
        operation: 'similarity',
        runFn: async ({ signal }) => {
          const qs = new URLSearchParams({
            cell_id: document.getElementById('simCell').value || '',
            metric: document.getElementById('simMetric').value,
            top_n: document.getElementById('simTopN').value,
          });
          const res = await fetch('/api/analyze/distance-similarity?' + qs.toString(), { signal });
          if (!res.ok) throw new Error('HTTP ' + res.status);
          return await res.json();
        },
        onSuccess: () => loadSimilarity(),
      });
    } else {
      loadSimilarity();
    }
  });

  // ---- TAB 3: CLUSTERING + LIVE ELBOW & SILHOUETTE SWEEP ----
  async function loadClusteringSweep(mode, activeK) {
    if (lastSweepMode === mode && window.__CLUST_SWEEP_CACHE__) {
      renderSweepChart(window.__CLUST_SWEEP_CACHE__, activeK);
      return;
    }
    const res = await fetch(`/api/analyze/clustering-sweep?mode=${mode}`);
    const data = await res.json();
    lastSweepMode = mode;
    window.__CLUST_SWEEP_CACHE__ = data.points || [];
    renderSweepChart(window.__CLUST_SWEEP_CACHE__, activeK);
  }

  function renderSweepChart(points, activeK) {
    if (!points.length) return;
    const W = 520, H = 310, padL = 46, padR = 46, padT = 26, padB = 38;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxI = Math.max(...points.map(p => p.inertia));
    const minI = Math.min(...points.map(p => p.inertia)) * 0.85;
    const maxS = Math.max(0.5, ...points.map(p => p.silhouette)) * 1.1;
    const px = (i) => padL + (i / Math.max(1, points.length - 1)) * plotW;
    const pyI = (val) => padT + (1 - (val - minI) / Math.max(1e-6, maxI - minI)) * plotH;
    const pyS = (val) => padT + (1 - val / Math.max(1e-6, maxS)) * plotH;

    const lineI = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${px(i).toFixed(1)} ${pyI(p.inertia).toFixed(1)}`).join(' ');
    const lineS = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${px(i).toFixed(1)} ${pyS(p.silhouette).toFixed(1)}`).join(' ');
    const dotsI = points.map((p, i) =>
      `<circle cx="${px(i).toFixed(1)}" cy="${pyI(p.inertia).toFixed(1)}" r="${p.k == activeK ? 6.5 : 4}" fill="#4CBB17" stroke="#0D110E" stroke-width="1.5"><title>k=${p.k} · Inertia ${p.inertia}</title></circle>`
    ).join('');
    const dotsS = points.map((p, i) =>
      `<circle cx="${px(i).toFixed(1)}" cy="${pyS(p.silhouette).toFixed(1)}" r="${p.k == activeK ? 6.5 : 4}" fill="#C0FF01" stroke="#0D110E" stroke-width="1.5"><title>k=${p.k} · Silhouette ${p.silhouette}</title></circle>`
    ).join('');
    const labels = points.map((p, i) =>
      `<text x="${px(i).toFixed(1)}" y="${H - 12}" text-anchor="middle" fill="${p.k == activeK ? '#182019' : '#687468'}" font-family="DM Mono, monospace" font-size="11">k=${p.k}</text>`
    ).join('');

    document.getElementById('clustSweepSvg').innerHTML = `
      <svg class="svg-stage" viewBox="0 0 ${W} ${H}">
        <line x1="${padL}" y1="${H - padB}" x2="${W - padR}" y2="${H - padB}" stroke="#E1E9DD"/>
        <path d="${lineI}" fill="none" stroke="#4CBB17" stroke-width="2.4"/>
        <path d="${lineS}" fill="none" stroke="#C0FF01" stroke-width="2.4" stroke-dasharray="5 3"/>
        ${dotsI}${dotsS}${labels}
      </svg>
      <div class="legend-inline">
        <span class="legend-item"><span class="legend-dot" style="background:#4CBB17;"></span>Inertia (Elbow — Lower = Tighter)</span>
        <span class="legend-item"><span class="legend-dot" style="background:#C0FF01;"></span>Silhouette Score (Higher = Better Separation)</span>
      </div>`;
  }

  function syncClusterAlgoControls() {
    const algo = document.getElementById('clustAlgo').value;
    const kInput = document.getElementById('clustK');
    const kVal = document.getElementById('clustKVal');
    const kNote = document.getElementById('clustKNote');
    const isDbscan = algo === 'dbscan';
    kInput.disabled = isDbscan;
    kInput.style.opacity = isDbscan ? '0.45' : '1';
    kVal.textContent = isDbscan ? 'Auto' : kInput.value;
    if (kNote) kNote.style.display = isDbscan ? 'block' : 'none';
  }

  async function loadClustering() {
    clustLoaded = true;
    syncClusterAlgoControls();
    const k = Number(document.getElementById('clustK').value);
    const mode = document.getElementById('clustMode').value;
    const algo = document.getElementById('clustAlgo').value;
    const queryUrl = algo === 'dbscan'
      ? `/api/analyze/clustering?mode=${mode}&algo=${algo}`
      : `/api/analyze/clustering?k=${k}&mode=${mode}&algo=${algo}`;
    document.getElementById('btnViewClusters3D').href = algo === 'dbscan'
      ? `/map?view=clusters&cmode=${mode}&calgo=${algo}`
      : `/map?view=clusters&k=${k}&cmode=${mode}&calgo=${algo}`;

    const res = await fetch(queryUrl);
    const data = await res.json();
    lastClusterData = data;
    loadClusteringSweep(mode, k);

    document.getElementById('clustKpis').innerHTML = `
      <div class="kpi"><div class="kpi-val" style="color:var(--cyan);">${data.k}</div><div class="kpi-lbl">Active Clusters</div><div class="kpi-note">${esc(data.algorithm)}</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--teal-bright);">${data.silhouette_score}</div><div class="kpi-lbl">Silhouette Score</div><div class="kpi-note">DBI: ${data.davies_bouldin_index != null ? data.davies_bouldin_index : 'N/A'} (LOWER = BETTER)</div></div>
      <div class="kpi"><div class="kpi-val">${data.calinski_harabasz_index != null ? data.calinski_harabasz_index : 'N/A'}</div><div class="kpi-lbl">Calinski-Harabasz Index</div><div class="kpi-note">INERTIA ${data.inertia} · SEED ${data.random_seed}</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--amber);">${data.noise_points > 0 ? data.noise_points : data.assignments.length}</div><div class="kpi-lbl">${data.noise_points > 0 ? 'DBSCAN Noise Points' : 'Clustered Grid Cells'}</div><div class="kpi-note">MODE: ${esc(data.mode).toUpperCase()}</div></div>
    `;

    document.getElementById('clustTableBody').innerHTML = data.summary.map(r => `
      <tr>
        <td><span class="legend-dot" style="background:${COLORS[r.cluster_id % COLORS.length]};margin-right:8px;"></span><strong>${esc(r.cluster_label)}</strong></td>
        <td>${r.cell_count}</td>
        <td>${r.pct_of_cells}%</td>
        <td><strong>${r.mean_demand}</strong></td>
        <td>${esc(r.dominant_zone_type)}</td>
        <td><span class="badge ${r.relative_demand_tier.startsWith('High')?'badge-gap':(r.relative_demand_tier.startsWith('Medium')?'badge-syn':'badge-gis')}">${esc(r.relative_demand_tier)}</span></td>
      </tr>`).join('');

    const pts = data.assignments;
    const lons = pts.map(p => p.longitude);
    const lats = pts.map(p => p.latitude);
    const minLon = Math.min(...lons), maxLon = Math.max(...lons);
    const minLat = Math.min(...lats), maxLat = Math.max(...lats);
    const W = 520, H = 310, pad = 20;
    const sx = (lon) => pad + ((lon - minLon) / Math.max(1e-6, maxLon - minLon)) * (W - 2 * pad);
    const sy = (lat) => H - pad - ((lat - minLat) / Math.max(1e-6, maxLat - minLat)) * (H - 2 * pad);

    const circles = pts.map(p =>
      `<circle cx="${sx(p.longitude).toFixed(1)}" cy="${sy(p.latitude).toFixed(1)}" r="4.5" fill="${COLORS[p.cluster_id % COLORS.length]}" fill-opacity="0.84"><title>${esc(p.cell_id)} · ${esc(p.cluster_label)} · Demand ${p.demand_score}</title></circle>`
    ).join('');
    const stns = (data.stations || []).map(s =>
      `<rect x="${(sx(s.longitude)-3.5).toFixed(1)}" y="${(sy(s.latitude)-3.5).toFixed(1)}" width="7" height="7" fill="#182019" stroke="#FFFFFF" stroke-width="1.5"><title>${esc(s.station_id)} (SYNTHETIC)</title></rect>`
    ).join('');
    document.getElementById('clustSvgWrap').innerHTML = `
      <svg class="svg-stage" viewBox="0 0 ${W} ${H}">${circles}${stns}</svg>
      <div class="legend-inline">
        <span class="legend-item"><span class="legend-dot" style="background:var(--cyan);"></span>315 Synthetic Grid Cells by K-Means Cluster</span>
        <span class="legend-item"><span class="legend-sq" style="background:#f8fafc;border:1px solid #04080f;"></span>12 Synthetic Charging Stations</span>
      </div>`;
  }
  ['clustK','clustMode','clustAlgo'].forEach(id => document.getElementById(id).addEventListener('change', () => loadClustering()));
  document.getElementById('btnRunClustering').addEventListener('click', () => {
    if (window.ChargeMapAnalysisLoader) {
      window.ChargeMapAnalysisLoader.run({
        operation: 'clustering',
        runFn: async ({ signal }) => {
          const k = Number(document.getElementById('clustK').value);
          const mode = document.getElementById('clustMode').value;
          const algo = document.getElementById('clustAlgo').value;
          const url = algo === 'dbscan'
            ? `/api/analyze/clustering?mode=${mode}&algo=${algo}`
            : `/api/analyze/clustering?k=${k}&mode=${mode}&algo=${algo}`;
          const res = await fetch(url, { signal });
          if (!res.ok) throw new Error('HTTP ' + res.status);
          return await res.json();
        },
        onSuccess: () => loadClustering(),
      });
    } else {
      loadClustering();
    }
  });
  document.getElementById('btnExportClusters').addEventListener('click', () => {
    if (lastClusterData) downloadCsv('chargemap_cluster_summary.csv', lastClusterData.summary);
  });

  // ---- TAB 4: INTEGRITY & FUTURE WORK ----
  async function loadIntegrity() {
    integrityLoaded = true;
    const res = await fetch('/api/integrity');
    const data = await res.json();
    document.getElementById('integrityKpis').innerHTML = `
      <div class="kpi"><div class="kpi-val" style="color:var(--teal-bright);">${esc(data.overall_status)}</div><div class="kpi-lbl">Overall Dataset Integrity</div><div class="kpi-note">${data.checks_passed}/${data.checks_total} CHECKS PASSED</div></div>
      <div class="kpi"><div class="kpi-val" title="${esc(data.scenario_id)}" style="font-size:clamp(11.5px, 1.05vw, 13.5px);line-height:1.35;font-family:var(--mono);color:var(--cyan);overflow-wrap:anywhere;word-break:normal;">${esc(data.scenario_id)}</div><div class="kpi-lbl">Reproducible Scenario ID</div><div class="kpi-note">FIXED RANDOM SEED = ${data.random_seed}</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--amber);">${data.future_work.length}</div><div class="kpi-lbl">Documented Future Work Pillars</div><div class="kpi-note">REAL-WORLD EXTENSION SCOPE</div></div>
      <div class="kpi"><div class="kpi-val" style="color:var(--cyan);">100%</div><div class="kpi-lbl">Provenance Separation</div><div class="kpi-note">VERIFIED GIS VS SYNTHETIC DEMO</div></div>
    `;
    document.getElementById('integrityTableBody').innerHTML = data.checks.map(c => `
      <tr>
        <td><strong>${esc(c.name)}</strong></td>
        <td>${esc(c.category)}</td>
        <td><span class="badge ${c.passed ? 'badge-pass' : 'badge-gap'}">${esc(c.status)}</span></td>
        <td style="color:var(--ink-body);">${esc(c.detail)}</td>
      </tr>`).join('');
    document.getElementById('futureWorkGrid').innerHTML = data.future_work.map(fw => `
      <div style="padding:18px;border-radius:12px;background:#F5F7F2;border:1px solid #E1E9DD;">
        <div style="font-family:var(--mono);font-size:11.5px;color:#228B22;font-weight:600;margin-bottom:6px;">${esc(fw.id)} · ${esc(fw.agency)}</div>
        <div style="font-family:var(--sans);font-weight:700;font-size:17px;margin-bottom:6px;color:#182019;">${esc(fw.title)}</div>
        <div style="font-size:14px;color:#687468;">${esc(fw.description)}</div>
      </div>`).join('');
  }

  const reqTab = new URLSearchParams(window.location.search).get('tab');
  loadDemand();
  if (reqTab && ['demand','similarity','clustering','integrity'].includes(reqTab)) {
    activateTab(reqTab);
  }
})();
</script>
"""
    return page_shell("Analyze", "analyze", body, script=script)


# --------------------------------------------------------------------------------------
# 2. Optimize Page (`/optimize`) — 5-Section Analytical Story
# --------------------------------------------------------------------------------------
def build_inner_optimize_html(page_shell: Callable[..., str]) -> str:
    body = f"""
<main class="cm-container">
  <section class="page-hero reveal-item">
    <div class="page-hero-inner">
      <div>
        <div class="section-kicker">03 · Location Optimization Studio</div>
        <h1 class="page-title">OPTIMIZE CHARGING <span class="accent">COVERAGE &amp; SITES</span></h1>
        <p class="page-subtitle">
          Diagnose Tumakuru's baseline coverage gaps, configure your new station budget and service radius, and execute exact SciPy HiGHS MILP (Maximal Covering Location Problem) optimization live.
        </p>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;">
        <a class="cm-btn cm-btn-primary " id="btnViewOpt3D" href="/map?view=optimization&p=3&radius=2">{icon('nav-map', 16)}<span>View Optimization on Main Map</span>{icon('ui-arrow-right', 15, 'cm-ico-arrow')}</a>
        <button class="cm-btn" id="btnExportOptCsv" type="button">{icon('ui-download', 15)}<span>Export CSV</span></button>
      </div>
    </div>
    <div class="provenance-strip">
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
        <span class="badge badge-syn">{icon('status-synthetic', 13)} 18 Verified Existing · 40 Modelled Candidates · 315 Cells (Seed 42)</span>
        <span class="badge badge-live">{icon('opt-result', 13)} Exact SciPy HiGHS MILP (MCLP)</span>
      </div>
      <span id="optSolverBadge" style="font-family:var(--mono);font-size:11.5px;color:var(--teal-bright);display:inline-flex;align-items:center;gap:6px;">{icon('status-loading', 13, 'cm-ico-spin')} Solving…</span>
    </div>
  </section>

  <!-- SECTION A–C: CONFIGURATION & LIVE EXECUTION -->
  <section class="story-band reveal-item">
    <div class="story-step-tag">{icon('opt-budget', 13)} Step 1 · Configure Budget, Service Radius &amp; Constraints</div>
    <div class="controls-deck" style="margin-bottom:0;">
      <div class="controls-row">
        <div class="ctrl">
          <label for="optP">{icon('opt-budget', 13)} New Stations Budget (P): <strong id="optPVal" style="color:var(--cyan);">3</strong></label>
          <input id="optP" type="range" min="1" max="10" step="1" value="3" />
        </div>
        <div class="ctrl">
          <label for="optRadius">{icon('geo-coverage', 13)} Coverage Radius (km): <strong id="optRVal" style="color:var(--cyan);">2.00 km</strong></label>
          <input id="optRadius" type="range" min="0.5" max="4.0" step="0.25" value="2.0" />
        </div>
        <button class="cm-btn cm-btn-primary" id="btnRunOpt" type="button">{icon('opt-execute', 15)}<span id="btnRunOptTxt">Run Optimization</span></button>
        <button class="cm-btn" id="btnResetOpt" type="button">{icon('ui-reset', 14)}<span>Reset Default</span></button>
      </div>
      <details class="adv-box">
        <summary>{icon('nav-settings', 14)}<span>Advanced Spatial Constraints (Optional)</span></summary>
        <div class="controls-row" style="margin-top:12px;">
          <div class="ctrl">
            <label for="optMinSep">{icon('geo-distance', 13)} Minimum Separation Between New Sites: <strong id="optSepVal" style="color:var(--amber);">0.00 km</strong></label>
            <input id="optMinSep" type="range" min="0" max="3.0" step="0.25" value="0" />
          </div>
          <span style="font-size:12.5px;color:var(--ink-soft);">Enforces pairwise MILP constraint x<sub>j</sub> + x<sub>k</sub> &le; 1 whenever Haversine d(j, k) &lt; min_separation.</span>
        </div>
      </details>
    </div>
  </section>

  <!-- SECTION D & E: LIVE RESULTS REVEAL -->
  <section class="story-band reveal-item">
    <div class="story-step-tag">{icon('opt-result', 13)} Step 2 · Baseline vs Optimized Coverage Outcome</div>
    <div class="kpi-grid" id="optKpis"></div>

    <div class="grid-2" style="margin-bottom:20px;">
      <div class="cm-card">
        <div class="card-title">{icon('opt-max-coverage', 17)} Before vs After Optimization (Coverage %)</div>
        <div class="card-sub">Direct comparison of existing synthetic station coverage against post-optimization coverage.</div>
        <div id="optComparisonBars" style="margin-top:10px;"></div>
        <div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--border);font-size:12.5px;color:var(--ink-soft);">
          Note: Selected sites are mathematically optimal on the synthetic demonstration dataset. Real-world land &amp; BESCOM electrical feasibility are documented in <a href="/analyze?tab=integrity" style="color:var(--cyan);text-decoration:underline;">Future Work</a>.
        </div>
      </div>
      <div class="cm-card">
        <div class="card-title">{icon('geo-coverage', 17)} Spatial Coverage Gain Map (315 Cells)</div>
        <div class="card-sub">Gold rings mark live HiGHS-selected optimal candidates closing underserved corridors.</div>
        <div id="optSpatialSvg"></div>
      </div>
    </div>

    <div class="grid-2">
      <div class="cm-card">
        <div class="card-title">{icon('opt-selected', 17)} Optimizer-Selected Synthetic Candidate Sites</div>
        <div class="card-sub">Ranked by unique marginal demand contribution (removal loss).</div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Candidate ID</th><th>Site Type</th><th>Unique +Cells</th><th>Unique +Demand</th><th>Standalone</th><th>Coordinates</th></tr></thead>
            <tbody id="optSelectedBody"></tbody>
          </table>
        </div>
      </div>
      <div class="cm-card">
        <div class="card-title">{icon('geo-underserved', 17)} Top Baseline Underserved Cells</div>
        <div class="card-sub">Highest-demand gaps outside the baseline service radius and their post-optimization status.</div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Cell ID</th><th>Zone</th><th>Demand</th><th>Nearest Station</th><th>Post-Opt Status</th></tr></thead>
            <tbody id="optUnderservedBody"></tbody>
          </table>
        </div>
      </div>
    </div>
  </section>
</main>
"""

    script = """
<script>
(function() {
  let lastOpt = null;
  let isSolving = false;
  const esc = (v) => String(v == null ? '' : v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');

  function syncLabels() {
    document.getElementById('optPVal').textContent = document.getElementById('optP').value;
    document.getElementById('optRVal').textContent = Number(document.getElementById('optRadius').value).toFixed(2) + ' km';
    document.getElementById('optSepVal').textContent = Number(document.getElementById('optMinSep').value).toFixed(2) + ' km';
  }

  async function runOptimization() {
    if (isSolving) return;
    isSolving = true;
    syncLabels();
    const runBtn = document.getElementById('btnRunOpt');
    const runTxt = document.getElementById('btnRunOptTxt');
    runBtn.disabled = true;
    runTxt.textContent = 'Solving…';

    const p = document.getElementById('optP').value;
    const r = document.getElementById('optRadius').value;
    const sep = document.getElementById('optMinSep').value;
    document.getElementById('optSolverBadge').textContent = 'Solving HiGHS MILP…';
    document.getElementById('btnViewOpt3D').href = `/map?view=optimization&p=${p}&radius=${r}&min_sep=${sep}`;

    try {
      const res = await fetch(`/api/optimize?p=${p}&radius=${r}&min_sep=${sep}`);
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      lastOpt = data;

      const b = data.baseline;
      const o = data.optimized;
      const sv = data.solver;
      document.getElementById('optSolverBadge').textContent = `${sv.engine} · ${sv.status} · ${sv.runtime_ms} ms`;

      document.getElementById('optKpis').innerHTML = `
        <div class="kpi"><div class="kpi-val" id="kpiBaseCov">${b.demand_coverage_pct}%</div><div class="kpi-lbl">Baseline Demand Coverage</div><div class="kpi-note">${b.covered_cells}/${b.total_cells} CELLS COVERED · ${b.uncovered_cells} GAPS</div></div>
        <div class="kpi"><div class="kpi-val" id="kpiPostCov" style="color:var(--cyan);">${o.post_demand_coverage_pct}%</div><div class="kpi-lbl">Optimized Demand Coverage</div><div class="kpi-note">${o.post_covered_cells}/${b.total_cells} CELLS (${o.post_cell_coverage_pct}%)</div></div>
        <div class="kpi"><div class="kpi-val" id="kpiGainCov" style="color:var(--teal-bright);">+${o.demand_coverage_gain_pct}%</div><div class="kpi-lbl">Demand Coverage Gain</div><div class="kpi-note">+${o.newly_covered_cells} NEWLY COVERED CELLS</div></div>
        <div class="kpi"><div class="kpi-val" style="color:var(--amber);">${sv.status}</div><div class="kpi-lbl">HiGHS MILP Status</div><div class="kpi-note">${o.selected_count} SITES · ${sv.runtime_ms} ms</div></div>
      `;

      if (window.ChargeMapMotion) {
        window.ChargeMapMotion.animateValue(document.getElementById('kpiPostCov'), o.post_demand_coverage_pct, { decimals: 2, suffix: '%' });
        window.ChargeMapMotion.animateValue(document.getElementById('kpiGainCov'), o.demand_coverage_gain_pct, { decimals: 2, prefix: '+', suffix: '%' });
      }

      document.getElementById('optComparisonBars').innerHTML = `
        <div class="bar-row"><span class="bar-lbl">Baseline Demand</span><div class="bar-track"><div class="bar-fill" style="width:${b.demand_coverage_pct}%;background:#B8C4B8;"></div></div><span class="bar-val">${b.demand_coverage_pct}%</span></div>
        <div class="bar-row"><span class="bar-lbl">Optimized Demand</span><div class="bar-track"><div class="bar-fill" style="width:${o.post_demand_coverage_pct}%;background:var(--kelly);"></div></div><span class="bar-val">${o.post_demand_coverage_pct}%</span></div>
        <div class="bar-row"><span class="bar-lbl">Baseline Cells</span><div class="bar-track"><div class="bar-fill" style="width:${b.cell_coverage_pct}%;background:#B8C4B8;"></div></div><span class="bar-val">${b.cell_coverage_pct}%</span></div>
        <div class="bar-row"><span class="bar-lbl">Optimized Cells</span><div class="bar-track"><div class="bar-fill" style="width:${o.post_cell_coverage_pct}%;background:var(--lime);"></div></div><span class="bar-val">${o.post_cell_coverage_pct}%</span></div>
      `;

      const sp = data.spatial_preview;
      const [minLon, minLat, maxLon, maxLat] = sp.bounds;
      const W = 520, H = 300, pad = 18;
      const sx = (lon) => pad + ((lon - minLon) / Math.max(1e-6, maxLon - minLon)) * (W - 2 * pad);
      const sy = (lat) => H - pad - ((lat - minLat) / Math.max(1e-6, maxLat - minLat)) * (H - 2 * pad);
      const colMap = { baseline: '#4CBB17', newly_covered: '#C0FF01', uncovered: '#E06C75' };
      const dots = sp.cells.map(c =>
        `<circle cx="${sx(c.lon).toFixed(1)}" cy="${sy(c.lat).toFixed(1)}" r="4" fill="${colMap[c.status]}" fill-opacity="0.78"><title>${esc(c.cell_id)} · ${esc(c.status)} · Demand ${c.demand}</title></circle>`
      ).join('');
      const stns = sp.stations.map(s =>
        `<rect x="${(sx(s.lon)-3).toFixed(1)}" y="${(sy(s.lat)-3).toFixed(1)}" width="6" height="6" fill="#182019" stroke="#FFFFFF" stroke-width="1.2"><title>${esc(s.id)}</title></rect>`
      ).join('');
      const sels = sp.selected.map(s =>
        `<circle cx="${sx(s.lon).toFixed(1)}" cy="${sy(s.lat).toFixed(1)}" r="11" fill="none" stroke="#182019" stroke-width="1.5" stroke-dasharray="3 2"></circle>` +
        `<circle cx="${sx(s.lon).toFixed(1)}" cy="${sy(s.lat).toFixed(1)}" r="6.5" fill="#C0FF01" stroke="#0D110E" stroke-width="1.8"><title>OPTIMAL: ${esc(s.id)}</title></circle>`
      ).join('');
      document.getElementById('optSpatialSvg').innerHTML = `
        <svg class="svg-stage" viewBox="0 0 ${W} ${H}">${dots}${stns}${sels}</svg>
        <div class="legend-inline">
          <span class="legend-item"><span class="legend-dot" style="background:#4CBB17;"></span>Baseline Covered (Kelly)</span>
          <span class="legend-item"><span class="legend-dot" style="background:#C0FF01;"></span>Newly Covered &amp; Optimal Sites (Lime)</span>
          <span class="legend-item"><span class="legend-dot" style="background:#E06C75;"></span>Remaining Uncovered</span>
        </div>`;

      document.getElementById('optSelectedBody').innerHTML = data.selected_candidates.length
        ? data.selected_candidates.map(c => `
          <tr>
            <td style="font-family:var(--mono);color:#182019;font-weight:700;">${esc(c.candidate_id)}</td>
            <td>${esc(c.site_type)}</td>
            <td>+${c.marginal_removal_loss_cells}</td>
            <td>+${c.marginal_removal_loss_weight}</td>
            <td>${c.standalone_newly_coverable_cells}</td>
            <td style="font-family:var(--mono);font-size:11.5px;">${c.latitude}, ${c.longitude}</td>
          </tr>`).join('')
        : '<tr><td colspan="6" style="color:var(--ink-soft);">All grid cells are already covered at this radius.</td></tr>';

      document.getElementById('optUnderservedBody').innerHTML = data.underserved_cells.length
        ? data.underserved_cells.slice(0, 12).map(u => `
          <tr>
            <td style="font-family:var(--mono);">${esc(u.cell_id)}</td>
            <td>${esc(u.zone_type)}</td>
            <td><strong>${u.demand_score}</strong></td>
            <td>${esc(u.nearest_station_id)} (${u.nearest_distance_km} km)</td>
            <td>${u.covered_after_optimization
              ? '<span class="badge badge-pass">Covered by ' + esc(u.newly_covered_by) + '</span>'
              : '<span class="badge badge-gap">Still Uncovered</span>'}</td>
          </tr>`).join('')
        : '<tr><td colspan="5" style="color:var(--teal-bright);">Zero baseline underserved cells at this radius.</td></tr>';
    } catch (err) {
      document.getElementById('optSolverBadge').textContent = 'Solver error: ' + err.message;
    } finally {
      isSolving = false;
      runBtn.disabled = false;
      runTxt.textContent = 'Run Optimization';
    }
  }

  ['optP','optRadius','optMinSep'].forEach(id => {
    document.getElementById(id).addEventListener('input', syncLabels);
    document.getElementById(id).addEventListener('change', () => runOptimization());
  });
  document.getElementById('btnRunOpt').addEventListener('click', () => {
    if (window.ChargeMapAnalysisLoader) {
      const p = document.getElementById('optP').value;
      const r = document.getElementById('optRadius').value;
      const sep = document.getElementById('optMinSep').value;
      window.ChargeMapAnalysisLoader.run({
        operation: 'optimization',
        runFn: async ({ signal }) => {
          const res = await fetch(`/api/optimize?p=${p}&radius=${r}&min_sep=${sep}`, { signal });
          if (!res.ok) {
            const errJson = await res.json().catch(() => ({}));
            throw new Error(errJson.error || ('HTTP ' + res.status));
          }
          return await res.json();
        },
        onSuccess: () => runOptimization(),
      });
    } else {
      runOptimization();
    }
  });
  document.getElementById('btnResetOpt').addEventListener('click', () => {
    document.getElementById('optP').value = 3;
    document.getElementById('optRadius').value = 2.0;
    document.getElementById('optMinSep').value = 0;
    runOptimization();
  });
  document.getElementById('btnExportOptCsv').addEventListener('click', () => {
    if (!lastOpt || !lastOpt.selected_candidates.length) return;
    const rows = lastOpt.selected_candidates.map(c => ({
      candidate_id: c.candidate_id,
      site_type: c.site_type,
      latitude: c.latitude,
      longitude: c.longitude,
      unique_new_cells: c.marginal_removal_loss_cells,
      unique_new_demand: c.marginal_removal_loss_weight,
      standalone_cells: c.standalone_newly_coverable_cells,
      data_origin: c.data_origin,
    }));
    const keys = Object.keys(rows[0]);
    const lines = [keys.join(',')].concat(rows.map(r => keys.map(k => JSON.stringify(r[k])).join(',')));
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([lines.join('\\n')], { type: 'text/csv;charset=utf-8;' }));
    a.download = 'chargemap_optimal_candidate_sites.csv';
    a.click();
  });

  runOptimization();
})();
</script>
"""
    return page_shell("Optimize", "optimize", body, script=script)
