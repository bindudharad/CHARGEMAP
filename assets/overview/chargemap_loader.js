/* ==========================================================================
   ChargeMapAnalysisLoader — Cinematic Geospatial Analysis Loading Engine
   Palette: Kelly Green (#4CBB17 ~50%) · Lime Green (#C0FF01 ~35%) ·
            Chartreuse (#D0CF4E ~12%) · Forest Green (#228B22 ~3%)
   Surfaces: Solid refined neutral charcoal (#0D110E / #141916 / #1B221D)
   Rules:
     - Truthful execution state machine (ZERO fabricated percentages)
     - Unique Run ID per execution (stale runs cannot overwrite active UI)
     - Operation-specific geospatial Canvas visuals (demand, similarity,
       clustering, coverage, optimization, integrated)
     - Genuine AbortController cancellation + Error/Retry state
     - Full prefers-reduced-motion support + clean rAF teardown
   ========================================================================== */

(function initChargeMapAnalysisLoader() {
  "use strict";

  const PALETTE = {
    bg: "#0D110E",
    surface: "#141916",
    kelly: "#4CBB17",
    lime: "#C0FF01",
    chartreuse: "#D0CF4E",
    forest: "#228B22",
    coral: "#E06C75",
    ink: "#F3F6F3",
    muted: "#94A298",
  };

  const OP_META = {
    demand: {
      heading: "ANALYSING EV DEMAND",
      subtitle: "Evaluating geographical indicators and calculating weighted demand across Tumakuru's 315 grid cells.",
      completeTitle: "DEMAND ANALYSIS COMPLETE",
      stages: ["VALIDATING DATA", "PREPARING GEOMETRIES", "RUNNING ANALYSIS", "EVALUATING RESULTS"],
    },
    similarity: {
      heading: "CALCULATING SPATIAL RELATIONSHIPS",
      subtitle: "Computing Haversine distances and comparing standardized feature vectors across grid cells.",
      completeTitle: "SPATIAL RELATIONSHIPS COMPUTED",
      stages: ["VALIDATING DATA", "PREPARING GEOMETRIES", "RUNNING ANALYSIS", "EVALUATING RESULTS"],
    },
    clustering: {
      heading: "DISCOVERING SPATIAL PATTERNS",
      subtitle: "Grouping geographical observations and computing Silhouette, Davies-Bouldin & Calinski-Harabasz metrics.",
      completeTitle: "CLUSTERS IDENTIFIED",
      stages: ["VALIDATING DATA", "PREPARING GEOMETRIES", "RUNNING ANALYSIS", "EVALUATING RESULTS"],
    },
    coverage: {
      heading: "ANALYSING CHARGING COVERAGE",
      subtitle: "Evaluating geographical accessibility within the service radius and identifying underserved gaps.",
      completeTitle: "COVERAGE ANALYSIS COMPLETE",
      stages: ["VALIDATING DATA", "PREPARING GEOMETRIES", "RUNNING ANALYSIS", "EVALUATING RESULTS"],
    },
    optimization: {
      heading: "OPTIMIZING CHARGING LOCATIONS",
      subtitle: "Solving the Maximal Covering Location Problem (HiGHS MILP) to maximize covered demand within budget.",
      completeTitle: "OPTIMIZATION RESULT READY",
      stages: ["VALIDATING DATA", "PREPARING GEOMETRIES", "RUNNING ANALYSIS", "EVALUATING RESULTS"],
    },
    integrated: {
      heading: "RUNNING INTEGRATED WORKFLOW",
      subtitle: "Executing sequential validation, spatial analytics, coverage evaluation, and location optimization.",
      completeTitle: "INTEGRATED ANALYSIS COMPLETE",
      stages: ["VALIDATING DATA", "PREPARING GEOMETRIES", "RUNNING ANALYSIS", "EVALUATING RESULTS"],
    },
  };

  let overlayEl = null;
  let canvasEl = null;
  let ctx = null;
  let rafId = null;
  let activeRunId = null;
  let activeController = null;
  let lastRunConfig = null;
  let animStartTs = 0;

  const isReducedMotion = () =>
    Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  function generateRunId(op) {
    const tag = String(op || "RUN").slice(0, 4).toUpperCase();
    const rand = Math.random().toString(36).slice(2, 6).toUpperCase();
    return `CM-${tag}-${Date.now().toString().slice(-5)}-${rand}`;
  }

  function ensureOverlay() {
    if (overlayEl) return overlayEl;
    const div = document.createElement("div");
    div.id = "cmAnalysisLoader";
    div.className = "cm-loader-overlay";
    div.setAttribute("role", "dialog");
    div.setAttribute("aria-modal", "true");
    div.setAttribute("aria-labelledby", "cmLoaderHeading");
    div.hidden = true;
    div.innerHTML = `
      <div class="cm-loader-card">
        <div class="cm-loader-top">
          <div class="cm-loader-brand">
            <svg width="24" height="24" viewBox="0 0 32 32" fill="none" aria-hidden="true">
              <path d="M16 2.5 L27.5 9 V23 L16 29.5 L4.5 23 V9 L16 2.5 Z" fill="#0D110E" stroke="#4CBB17" stroke-width="1.9" stroke-linejoin="round"/>
              <circle cx="16" cy="16" r="9.2" stroke="#D0CF4E" stroke-width="1" stroke-dasharray="2.6 2.4" opacity="0.65"/>
              <path d="M17.6 8.2 L11.4 16.8 H15.8 L14.4 23.8 L20.6 15.2 H16.2 Z" fill="#C0FF01"/>
            </svg>
            <span>CHARGEMAP <em>INTELLIGENCE ENGINE</em></span>
          </div>
          <span class="cm-loader-runid" id="cmLoaderRunId">RUN ID</span>
        </div>

        <div class="cm-loader-stage-visual">
          <canvas id="cmLoaderCanvas" width="640" height="240" aria-hidden="true"></canvas>
          <div class="cm-loader-status-chip" id="cmLoaderStatusChip">RUNNING ANALYSIS</div>
        </div>

        <div class="cm-loader-copy">
          <h2 class="cm-loader-heading" id="cmLoaderHeading">ANALYSING SPATIAL DATA</h2>
          <p class="cm-loader-sub" id="cmLoaderSub"></p>
        </div>

        <div class="cm-loader-stages" id="cmLoaderStages" aria-live="polite"></div>

        <div class="cm-loader-indeterminate" id="cmLoaderBarWrap">
          <div class="cm-loader-indeterminate-bar" id="cmLoaderBar"></div>
        </div>

        <div class="cm-loader-error" id="cmLoaderError" hidden role="alert"></div>

        <div class="cm-loader-footer">
          <span class="cm-loader-meta" id="cmLoaderMeta">Connecting to live analytical engine…</span>
          <div class="cm-loader-actions">
            <button type="button" class="cm-btn cm-btn-sm" id="cmLoaderCancelBtn">Cancel</button>
            <button type="button" class="cm-btn cm-btn-sm cm-btn-primary" id="cmLoaderRetryBtn" hidden>Retry Analysis</button>
            <button type="button" class="cm-btn cm-btn-sm" id="cmLoaderCloseBtn" hidden>Close</button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(div);
    overlayEl = div;
    canvasEl = div.querySelector("#cmLoaderCanvas");
    ctx = canvasEl.getContext("2d");

    div.querySelector("#cmLoaderCancelBtn").addEventListener("click", () => {
      if (activeController) {
        activeController.abort();
      }
    });
    div.querySelector("#cmLoaderCloseBtn").addEventListener("click", () => hide());
    div.querySelector("#cmLoaderRetryBtn").addEventListener("click", () => {
      if (lastRunConfig) run(lastRunConfig);
    });
    return overlayEl;
  }

  function renderStages(stages, activeIdx, finalState) {
    const wrap = overlayEl.querySelector("#cmLoaderStages");
    wrap.innerHTML = stages
      .map((st, idx) => {
        let cls = "cm-stage-pill";
        if (finalState === "COMPLETED" || idx < activeIdx) cls += " done";
        else if (idx === activeIdx && finalState === "RUNNING") cls += " active";
        else if (idx === activeIdx && (finalState === "FAILED" || finalState === "CANCELLED")) cls += " error";
        return `<span class="${cls}">${st}</span>`;
      })
      .join("");
  }

  // Operation-specific geospatial Canvas renderer (Kelly #4CBB17 + Lime #C0FF01 + Chartreuse #D0CF4E + Forest #228B22)
  function drawFrame(op, elapsedMs, finalState) {
    if (!ctx || !canvasEl) return;
    const W = canvasEl.width;
    const H = canvasEl.height;
    const t = isReducedMotion() ? 0.5 : elapsedMs / 1000;

    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = PALETTE.bg;
    ctx.fillRect(0, 0, W, H);

    // Subtle analytical grid backdrop (24x9 cells)
    const cols = 20, rows = 8;
    const cw = W / cols, ch = H / rows;

    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const x = c * cw, y = r * ch;
        ctx.strokeStyle = "rgba(243, 246, 243, 0.06)";
        ctx.lineWidth = 1;
        ctx.strokeRect(x + 2, y + 2, cw - 4, ch - 4);

        if (op === "demand") {
          const scanX = ((t * 0.45) % 1.2) * W - cw;
          const dist = Math.abs(x - scanX);
          if (dist < cw * 2.2) {
            const intensity = 1 - dist / (cw * 2.2);
            const seed = ((r * 17 + c * 31) % 10) / 10;
            ctx.fillStyle =
              seed > 0.72
                ? `rgba(192, 255, 1, ${(0.45 * intensity).toFixed(2)})`
                : seed > 0.35
                ? `rgba(76, 187, 23, ${(0.42 * intensity).toFixed(2)})`
                : `rgba(208, 207, 78, ${(0.30 * intensity).toFixed(2)})`;
            ctx.fillRect(x + 3, y + 3, cw - 6, ch - 6);
          }
        }
      }
    }

    if (op === "demand") {
      // Moving Kelly/Lime scanning band
      const scanX = ((t * 0.45) % 1.2) * W;
      ctx.strokeStyle = PALETTE.lime;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(scanX, 0);
      ctx.lineTo(scanX, H);
      ctx.stroke();
    } else if (op === "similarity") {
      // Spatial connection graph between reference node and peer nodes
      const nodes = [
        [W * 0.5, H * 0.5, true],
        [W * 0.22, H * 0.28, false],
        [W * 0.78, H * 0.26, false],
        [W * 0.3, H * 0.76, false],
        [W * 0.74, H * 0.74, false],
        [W * 0.16, H * 0.56, false],
        [W * 0.85, H * 0.52, false],
      ];
      const ref = nodes[0];
      nodes.slice(1).forEach(([nx, ny], idx) => {
        const phase = (t * 0.9 + idx * 0.22) % 1;
        ctx.strokeStyle = idx % 2 === 0 ? PALETTE.kelly : PALETTE.chartreuse;
        ctx.lineWidth = 1.6;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.moveTo(ref[0], ref[1]);
        ctx.lineTo(nx, ny);
        ctx.stroke();
        ctx.setLineDash([]);
        // Moving pulse dot along vector
        const px = ref[0] + (nx - ref[0]) * phase;
        const py = ref[1] + (ny - ref[1]) * phase;
        ctx.fillStyle = PALETTE.lime;
        ctx.beginPath();
        ctx.arc(px, py, 3.2, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = PALETTE.kelly;
        ctx.beginPath();
        ctx.arc(nx, ny, 5, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.fillStyle = PALETTE.lime;
      ctx.beginPath();
      ctx.arc(ref[0], ref[1], 7.5, 0, Math.PI * 2);
      ctx.fill();
    } else if (op === "clustering") {
      // Emerging spatial cluster rings & grouped points
      const centers = [
        [W * 0.28, H * 0.38, PALETTE.kelly],
        [W * 0.70, H * 0.36, PALETTE.lime],
        [W * 0.36, H * 0.72, PALETTE.chartreuse],
        [W * 0.66, H * 0.70, PALETTE.forest],
      ];
      const pull = 0.5 + 0.35 * Math.sin(t * 2.0);
      centers.forEach(([cx, cy, col], ci) => {
        ctx.strokeStyle = col;
        ctx.lineWidth = 1.6;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.arc(cx, cy, 34 + 6 * Math.sin(t * 2 + ci), 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
        for (let p = 0; p < 7; p++) {
          const ang = (p / 7) * Math.PI * 2 + ci * 0.7 + t * 0.35;
          const rad = (14 + (p % 3) * 11) * (1.25 - pull * 0.35);
          ctx.fillStyle = col;
          ctx.beginPath();
          ctx.arc(cx + Math.cos(ang) * rad, cy + Math.sin(ang) * rad, 3.5, 0, Math.PI * 2);
          ctx.fill();
        }
      });
    } else if (op === "coverage") {
      // Station anchors radiating coverage rings
      const anchors = [
        [W * 0.32, H * 0.48],
        [W * 0.54, H * 0.42],
        [W * 0.68, H * 0.62],
      ];
      anchors.forEach(([ax, ay], idx) => {
        const rad = 18 + ((t * 48 + idx * 24) % 72);
        const alpha = Math.max(0.08, 1 - rad / 92);
        ctx.strokeStyle = `rgba(76, 187, 23, ${alpha.toFixed(2)})`;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(ax, ay, rad, 0, Math.PI * 2);
        ctx.stroke();
        ctx.fillStyle = PALETTE.lime;
        ctx.beginPath();
        ctx.arc(ax, ay, 5.5, 0, Math.PI * 2);
        ctx.fill();
      });
    } else {
      // Optimization & Integrated: Existing stations (Kelly) + Candidate network (Chartreuse) + Solver highlight (Lime on complete)
      const existing = [[W * 0.42, H * 0.48], [W * 0.52, H * 0.52], [W * 0.47, H * 0.38]];
      const cands = [
        [W * 0.22, H * 0.32], [W * 0.78, H * 0.30], [W * 0.24, H * 0.72],
        [W * 0.76, H * 0.74], [W * 0.50, H * 0.80], [W * 0.64, H * 0.22],
      ];
      const activeCand = Math.floor(t * 2.8) % cands.length;
      cands.forEach(([cx, cy], idx) => {
        const isEval = finalState === "COMPLETED" ? idx < 3 : idx === activeCand;
        ctx.strokeStyle = isEval ? PALETTE.lime : "rgba(208, 207, 78, 0.35)";
        ctx.lineWidth = isEval ? 2 : 1.1;
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.arc(cx, cy, isEval ? 36 : 20, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = isEval ? PALETTE.lime : PALETTE.chartreuse;
        ctx.beginPath();
        ctx.arc(cx, cy, isEval ? 6.5 : 4.2, 0, Math.PI * 2);
        ctx.fill();
      });
      existing.forEach(([ex, ey]) => {
        ctx.fillStyle = PALETTE.kelly;
        ctx.beginPath();
        ctx.arc(ex, ey, 6, 0, Math.PI * 2);
        ctx.fill();
      });
    }

    if (finalState === "FAILED" || finalState === "CANCELLED") {
      ctx.fillStyle = "rgba(224, 108, 117, 0.14)";
      ctx.fillRect(0, 0, W, H);
    }
  }

  function startLoop(op, runId, getState) {
    stopLoop();
    animStartTs = performance.now();
    function tick(now) {
      if (activeRunId !== runId || !overlayEl || overlayEl.hidden) {
        stopLoop();
        return;
      }
      drawFrame(op, now - animStartTs, getState());
      if (!isReducedMotion() && getState() === "RUNNING") {
        rafId = requestAnimationFrame(tick);
      }
    }
    if (isReducedMotion()) {
      drawFrame(op, 500, getState());
    } else {
      rafId = requestAnimationFrame(tick);
    }
  }

  function stopLoop() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function hide() {
    stopLoop();
    if (overlayEl) overlayEl.hidden = true;
    document.body.style.overflow = "";
  }

  /**
   * Execute a genuine analytical operation behind the cinematic ChargeMapAnalysisLoader.
   * @param {Object} cfg
   * @param {string} cfg.operation - 'demand' | 'similarity' | 'clustering' | 'coverage' | 'optimization' | 'integrated'
   * @param {Function} cfg.runFn - async ({ signal, runId, setStage }) => result
   * @param {Function} [cfg.onSuccess] - (result, meta) => void
   * @param {number} [cfg.minDisplayMs=480] - minimum brief visual transition so the user sees stage confirmation
   */
  async function run(cfg) {
    const op = OP_META[cfg.operation] ? cfg.operation : "optimization";
    const meta = OP_META[op];
    lastRunConfig = cfg;

    // Cancel any previous in-flight execution cleanly
    if (activeController) {
      try { activeController.abort(); } catch (_e) {}
    }
    const controller = new AbortController();
    activeController = controller;
    const runId = generateRunId(op);
    activeRunId = runId;

    const el = ensureOverlay();
    const headingEl = el.querySelector("#cmLoaderHeading");
    const subEl = el.querySelector("#cmLoaderSub");
    const chipEl = el.querySelector("#cmLoaderStatusChip");
    const runIdEl = el.querySelector("#cmLoaderRunId");
    const metaEl = el.querySelector("#cmLoaderMeta");
    const errEl = el.querySelector("#cmLoaderError");
    const barWrap = el.querySelector("#cmLoaderBarWrap");
    const cancelBtn = el.querySelector("#cmLoaderCancelBtn");
    const retryBtn = el.querySelector("#cmLoaderRetryBtn");
    const closeBtn = el.querySelector("#cmLoaderCloseBtn");

    let curState = "RUNNING";
    let stageIdx = 0;

    headingEl.textContent = meta.heading;
    subEl.textContent = cfg.subtitle || meta.subtitle;
    runIdEl.textContent = runId;
    chipEl.textContent = "VALIDATING DATA";
    chipEl.className = "cm-loader-status-chip running";
    errEl.hidden = true;
    barWrap.hidden = false;
    cancelBtn.hidden = false;
    retryBtn.hidden = true;
    closeBtn.hidden = true;
    metaEl.textContent = "Executing live computation on Tumakuru dataset…";
    renderStages(meta.stages, 0, "RUNNING");

    el.hidden = false;
    document.body.style.overflow = "hidden";
    startLoop(op, runId, () => curState);

    const setStage = (idx, label) => {
      if (activeRunId !== runId) return;
      stageIdx = idx;
      chipEl.textContent = label || meta.stages[Math.min(idx, meta.stages.length - 1)];
      renderStages(meta.stages, stageIdx, "RUNNING");
    };

    const startedAt = performance.now();
    try {
      setStage(1, "PREPARING GEOMETRIES");
      setStage(2, "RUNNING ANALYSIS");
      const result = await cfg.runFn({ signal: controller.signal, runId, setStage });
      if (activeRunId !== runId) return null;

      setStage(3, "EVALUATING RESULTS");
      const elapsed = Math.round(performance.now() - startedAt);
      const minMs = isReducedMotion() ? 0 : (cfg.minDisplayMs != null ? cfg.minDisplayMs : 460);
      if (elapsed < minMs) {
        await new Promise((res) => setTimeout(res, minMs - elapsed));
      }
      if (activeRunId !== runId || controller.signal.aborted) return null;

      curState = "COMPLETED";
      stopLoop();
      drawFrame(op, performance.now() - animStartTs, "COMPLETED");
      chipEl.textContent = "COMPLETED";
      chipEl.className = "cm-loader-status-chip completed";
      headingEl.textContent = meta.completeTitle;
      metaEl.textContent = `Completed live in ${Math.max(1, elapsed)} ms · Run ${runId}`;
      barWrap.hidden = true;
      cancelBtn.hidden = true;
      renderStages(meta.stages, meta.stages.length, "COMPLETED");

      if (typeof cfg.onSuccess === "function") {
        cfg.onSuccess(result, { runId, elapsedMs: elapsed });
      }
      await new Promise((res) => setTimeout(res, isReducedMotion() ? 80 : 340));
      if (activeRunId === runId) hide();
      return result;
    } catch (err) {
      if (activeRunId !== runId) return null;
      const isAbort = err && err.name === "AbortError";
      curState = isAbort ? "CANCELLED" : "FAILED";
      stopLoop();
      drawFrame(op, performance.now() - animStartTs, curState);
      chipEl.textContent = curState;
      chipEl.className = "cm-loader-status-chip error";
      headingEl.textContent = isAbort ? "ANALYSIS CANCELLED" : "ANALYSIS FAILED";
      errEl.hidden = false;
      errEl.textContent = isAbort
        ? "Execution was cancelled before completion. No stale results were applied."
        : `Backend error: ${err && err.message ? err.message : "Unable to complete analysis."}`;
      metaEl.textContent = `Run ${runId} · ${curState}`;
      barWrap.hidden = true;
      cancelBtn.hidden = true;
      retryBtn.hidden = false;
      closeBtn.hidden = false;
      renderStages(meta.stages, stageIdx, curState);
      return null;
    }
  }

  window.ChargeMapAnalysisLoader = { run, hide };
})();
