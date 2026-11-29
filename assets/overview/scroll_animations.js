/* ChargeMap Scroll Choreography (GSAP + ScrollTrigger + Lenis) */
(function initChargeMapScroll() {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const topbar = document.getElementById("topbar");
  const menuToggle = document.getElementById("menuToggle");
  const navLinks = document.getElementById("navLinks");
  const progressBar = document.getElementById("scrollProgress");
  const scrubLabel = document.getElementById("storyScrubLabel");
  const cursorGlow = document.getElementById("cursorGlow");
  const backToTopBtn = document.getElementById("backToTopBtn");

  // Subtle pointer-follow cyan halo
  if (cursorGlow && !reduceMotion) {
    window.addEventListener(
      "pointermove",
      (e) => {
        cursorGlow.style.left = `${e.clientX}px`;
        cursorGlow.style.top = `${e.clientY}px`;
      },
      { passive: true }
    );
  }

  // Mobile menu toggle
  if (menuToggle && navLinks) {
    menuToggle.addEventListener("click", () => {
      const open = navLinks.classList.toggle("open");
      menuToggle.setAttribute("aria-expanded", String(open));
    });
    navLinks.querySelectorAll("a").forEach((a) =>
      a.addEventListener("click", () => {
        navLinks.classList.remove("open");
        menuToggle.setAttribute("aria-expanded", "false");
      })
    );
  }

  // Active nav highlighting across sections
  const sectionIds = ["home", "experience", "pipeline", "capabilities", "tumakuru-map", "architecture"];
  const secObserver = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting && navLinks) {
          const id = entry.target.id;
          navLinks.querySelectorAll("a").forEach((a) => {
            a.classList.toggle("active", a.getAttribute("href") === `#${id}`);
          });
        }
      });
    },
    { rootMargin: "-30% 0px -55% 0px" }
  );
  sectionIds.forEach((id) => {
    const el = document.getElementById(id);
    if (el) secObserver.observe(el);
  });

  function updateNativeProgress() {
    const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
    const prog = maxScroll > 0 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0;
    if (progressBar) progressBar.style.transform = `scaleX(${prog})`;
    if (topbar) topbar.classList.toggle("scrolled", window.scrollY > 30);
    if (scrubLabel) scrubLabel.textContent = prog > 0.96 ? "BACK TO TOP" : "SCROLL TO EXPLORE";
  }

  if (reduceMotion || !window.gsap || !window.ScrollTrigger) {
    window.addEventListener("scroll", updateNativeProgress, { passive: true });
    updateNativeProgress();
    if (backToTopBtn) {
      backToTopBtn.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "auto" }));
    }
    return;
  }

  const gsap = window.gsap;
  const ScrollTrigger = window.ScrollTrigger;
  gsap.registerPlugin(ScrollTrigger);
  document.body.classList.add("story-motion");
  ScrollTrigger.config({ ignoreMobileResize: true, autoRefreshEvents: "visibilitychange,DOMContentLoaded,load,resize" });

  // Managed Lenis reference (created/destroyed cleanly inside gsap.matchMedia)
  let lenis = null;

  // Smooth anchor scrolling & Back-to-top
  document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
    anchor.addEventListener("click", (e) => {
      const targetId = anchor.getAttribute("href");
      if (!targetId || targetId === "#") return;
      const targetEl = document.querySelector(targetId);
      if (!targetEl) return;
      e.preventDefault();
      if (lenis) lenis.scrollTo(targetEl, { offset: -20 });
      else targetEl.scrollIntoView({ behavior: "smooth" });
    });
  });

  if (backToTopBtn) {
    backToTopBtn.addEventListener("click", () => {
      if (lenis) lenis.scrollTo(0);
      else window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  if (scrubLabel) {
    scrubLabel.style.opacity = window.scrollY > 40 ? "0.78" : "0";
  }

  // Global scroll progress & topbar state
  let scrollTimer = null;
  ScrollTrigger.create({
    start: 0,
    end: () => ScrollTrigger.maxScroll(window),
    onUpdate: (self) => {
      if (progressBar) progressBar.style.transform = `scaleX(${self.progress})`;
      if (topbar) topbar.classList.toggle("scrolled", self.scroll() > 30);
      if (scrubLabel) {
        scrubLabel.style.opacity = self.progress > 0.04 ? "0.78" : "0";
        scrubLabel.textContent = self.progress > 0.96 ? "BACK TO TOP" : "SCROLL TO EXPLORE";
      }
      document.body.classList.add("is-scrolling");
      clearTimeout(scrollTimer);
      scrollTimer = setTimeout(() => document.body.classList.remove("is-scrolling"), 180);
    },
  });

  // Responsive GSAP matchMedia: automatically kills & reverts desktop pinned widths on resize to mobile
  const mm = gsap.matchMedia();

  mm.add("(min-width: 900px) and (prefers-reduced-motion: no-preference)", () => {
    let lenisTicker = null;
    if (window.Lenis) {
      try {
        lenis = new window.Lenis({
          duration: 1.15,
          smoothWheel: true,
          wheelMultiplier: 0.88,
          lerp: 0.085,
        });
        lenis.on("scroll", ScrollTrigger.update);
        lenisTicker = (time) => {
          if (lenis) lenis.raf(time * 1000);
        };
        gsap.ticker.add(lenisTicker);
        gsap.ticker.lagSmoothing(0);
      } catch (_e) {
        lenis = null;
      }
    }
    // SCENE 01 — Pinned Hero Transformation (Copy recedes, 3D city camera zooms forward)
    const hero = document.querySelector(".hero");
    const heroCopy = document.querySelector(".hero-copy");
    const heroGrid = document.querySelector(".hero-grid");
    if (hero && heroCopy) {
      const heroTl = gsap.timeline({
        scrollTrigger: {
          trigger: hero,
          start: "top top",
          end: () => `+=${window.innerHeight * 1.1}`,
          pin: true,
          scrub: 1.15,
          anticipatePin: 1,
          invalidateOnRefresh: true,
          onUpdate: (self) => {
            if (typeof window.__CHARGEMAP_HERO_SCROLL__ === "function") {
              window.__CHARGEMAP_HERO_SCROLL__(self.progress);
            }
          },
        },
      });
      heroTl
        .to(heroCopy, { yPercent: -32, scale: 0.84, autoAlpha: 0, ease: "none" }, 0)
        .to(heroGrid, { scale: 1.18, y: 120, autoAlpha: 0.25, ease: "none" }, 0)
        .to(document.querySelectorAll(".hud"), { y: -55, autoAlpha: 0, stagger: 0.04, ease: "none" }, 0.08)
        .to(document.querySelectorAll(".hero-coord, .scroll-cue"), { autoAlpha: 0, ease: "none" }, 0.05);
    }

    // SCENE 02 — Pinned 3D Perspective Capability Gallery
    const gallery = document.querySelector(".gallery-section");
    const track = document.getElementById("galleryTrack");
    const galleryCards = [...document.querySelectorAll(".gallery-card")];
    if (gallery && track && galleryCards.length) {
      const galleryTl = gsap.timeline({
        scrollTrigger: {
          trigger: gallery,
          start: "top top",
          end: () => `+=${window.innerHeight * 1.75}`,
          pin: true,
          scrub: 1.1,
          anticipatePin: 1,
          invalidateOnRefresh: true,
          onUpdate: (self) => {
            if (typeof window.__setChargeMapGalleryProgress === "function") {
              window.__setChargeMapGalleryProgress(self.progress);
            }
          },
        },
      });
      galleryTl
        .fromTo(".gallery-head", { y: 40, autoAlpha: 0.4 }, { y: 0, autoAlpha: 1, ease: "none", duration: 0.2 }, 0)
        .fromTo(track, { scale: 0.9, rotationX: 7 }, { scale: 1.03, rotationX: 0, ease: "none", duration: 1 }, 0);
    }

    // SCENE 03 — Pinned Connected Analysis Journey (SVG Stroke Draw + Sequential Beats)
    const pathSection = document.getElementById("pipeline");
    const pathWrap = document.querySelector(".path-wrap");
    const pathTrace = document.querySelector(".path-svg .scroll-trace");
    const pathSteps = [...document.querySelectorAll(".path-step")];
    const pathNodes = [...document.querySelectorAll(".path-svg circle")];
    if (pathSection && pathWrap && pathTrace && pathSteps.length) {
      let pathLen = 1;
      try {
        pathLen = pathTrace.getTotalLength() || 1;
      } catch (_e) {}
      gsap.set(pathTrace, { strokeDasharray: pathLen, strokeDashoffset: pathLen });

      const pathTl = gsap.timeline({
        scrollTrigger: {
          trigger: pathSection,
          start: "top top",
          end: () => `+=${window.innerHeight * 2.0}`,
          pin: true,
          scrub: 1.1,
          anticipatePin: 1,
          invalidateOnRefresh: true,
          onUpdate: (self) => {
            const p = self.progress;
            const activeIdx = Math.min(pathSteps.length - 1, Math.floor(p * pathSteps.length));
            pathSteps.forEach((step, idx) => {
              step.classList.toggle("is-active", idx === activeIdx);
              step.classList.toggle("is-dim", idx < activeIdx);
            });
            pathNodes.forEach((node, idx) => {
              node.classList.toggle("lit", p >= (idx / Math.max(1, pathNodes.length - 1)) * 0.88);
            });
          },
        },
      });

      pathTl
        .to(pathTrace, { strokeDashoffset: 0, ease: "none", duration: 0.85 }, 0)
        .fromTo(
          pathSteps,
          {
            y: 65,
            x: (i) => (i === 4 ? 0 : i % 2 ? 75 : -75),
            rotationY: (i) => (i === 4 ? 0 : i % 2 ? -10 : 10),
            autoAlpha: 0,
            filter: "blur(5px)",
          },
          {
            y: 0,
            x: 0,
            rotationY: 0,
            autoAlpha: 1,
            filter: "blur(0px)",
            stagger: 0.09,
            ease: "power2.out",
            duration: 0.25,
          },
          0.02
        );
    }

    // SCENE 04 — Pinned Geometric Capability Grid
    const risks = document.getElementById("capabilities");
    const riskCards = [...document.querySelectorAll(".risk-card")];
    const riskDetail = document.querySelector(".risk-detail");
    if (risks && riskCards.length) {
      const riskTl = gsap.timeline({
        scrollTrigger: {
          trigger: risks,
          start: "top top",
          end: () => `+=${window.innerHeight * 1.25}`,
          pin: true,
          scrub: 0.95,
          anticipatePin: 1,
          invalidateOnRefresh: true,
        },
      });
      riskTl
        .fromTo(".risks-section .section-head", { y: 35, autoAlpha: 0.45 }, { y: 0, autoAlpha: 1, ease: "none", duration: 0.2 }, 0)
        .fromTo(
          riskCards,
          { y: 75, z: -180, rotationY: (i) => (i % 2 ? 14 : -14), scale: 0.84, autoAlpha: 0 },
          { y: 0, z: 0, rotationY: 0, scale: 1, autoAlpha: 1, stagger: 0.06, ease: "power2.out", duration: 0.28 },
          0.05
        )
        .fromTo(riskDetail, { y: 28, autoAlpha: 0 }, { y: 0, autoAlpha: 1, ease: "power2.out", duration: 0.2 }, 0.36);
    }

    // SCENE 05 — Tumakuru Map Control Room Depth Entry (settles flat for crisp GIS interaction)
    const demoShell = document.querySelector(".demo-shell");
    if (demoShell) {
      gsap.fromTo(
        demoShell,
        { y: 70, scale: 0.91, rotationX: 7, autoAlpha: 0.45, transformPerspective: 1200 },
        {
          y: 0,
          scale: 1,
          rotationX: 0,
          autoAlpha: 1,
          ease: "power2.out",
          scrollTrigger: {
            trigger: "#tumakuru-map",
            start: "top 78%",
            end: "top 25%",
            scrub: 0.9,
          },
        }
      );
    }

    // SCENE 06 — Pinned Cinematic Manifesto Wash + Horizontal Electric Cyan Reveal
    const manifesto = document.querySelector(".manifesto");
    const wash = document.querySelector(".manifesto-wash");
    const litLines = [...document.querySelectorAll(".m-lit")];
    const mFoot = document.querySelector(".manifesto-foot");
    if (manifesto && wash && litLines.length) {
      gsap.set(wash, { scale: 0.02 });
      gsap.set(litLines, { clipPath: "inset(0 100% 0 0)" });
      const manTl = gsap.timeline({
        scrollTrigger: {
          trigger: manifesto,
          start: "top top",
          end: () => `+=${window.innerHeight * 1.65}`,
          pin: true,
          scrub: 1.1,
          anticipatePin: 1,
          invalidateOnRefresh: true,
        },
      });
      manTl
        .to(wash, { scale: 1.35, ease: "none", duration: 0.55 }, 0)
        .to(litLines, { clipPath: "inset(0 0% 0 0)", stagger: 0.16, ease: "none", duration: 0.35 }, 0.18)
        .fromTo(mFoot, { y: 40, autoAlpha: 0 }, { y: 0, autoAlpha: 1, ease: "power2.out", duration: 0.25 }, 0.72);
    }

    // SCENE 07 — Pinned 3D Technology & Intelligence Stack Assembly
    const systemSection = document.getElementById("architecture");
    const layerCards = [...document.querySelectorAll(".layer-card")];
    const orbit = document.querySelector(".system-orbit");
    if (systemSection && layerCards.length) {
      const sysTl = gsap.timeline({
        scrollTrigger: {
          trigger: systemSection,
          start: "top top",
          end: () => `+=${window.innerHeight * 1.25}`,
          pin: true,
          scrub: 0.95,
          anticipatePin: 1,
          invalidateOnRefresh: true,
        },
      });
      sysTl
        .fromTo(".system-copy", { x: -55, autoAlpha: 0 }, { x: 0, autoAlpha: 1, ease: "power2.out", duration: 0.25 }, 0)
        .fromTo(
          layerCards,
          {
            z: -220,
            x: (i) => (i % 2 ? 65 : -65),
            rotationX: 14,
            rotationY: (i) => (i % 2 ? -10 : 10),
            autoAlpha: 0,
            transformPerspective: 1200,
          },
          {
            z: 0,
            x: (i) => (i % 2 ? 10 : -10),
            rotationX: 0,
            rotationY: 0,
            autoAlpha: 1,
            stagger: 0.06,
            ease: "power2.out",
            duration: 0.26,
          },
          0.06
        )
        .to(orbit, { rotation: 28, scale: 1.08, ease: "none", duration: 0.85 }, 0);
    }

    // Cleanup when leaving desktop viewport: destroy Lenis & revert pinned inline styles cleanly
    return () => {
      if (lenisTicker) gsap.ticker.remove(lenisTicker);
      if (lenis) {
        try {
          lenis.destroy();
        } catch (_e) {}
        lenis = null;
      }
    };
  });

  mm.add("(max-width: 899px) and (prefers-reduced-motion: no-preference)", () => {
    // Mobile: retain smooth native scrolling with lightweight once-only reveals
    gsap.utils.toArray(".path-step, .risk-card, .demo-shell, .layer-card, .deck-grid").forEach((el) => {
      gsap.fromTo(
        el,
        { y: 28, autoAlpha: 0 },
        {
          y: 0,
          autoAlpha: 1,
          duration: 0.65,
          ease: "power2.out",
          scrollTrigger: { trigger: el, start: "top 90%", once: true },
        }
      );
    });
  });

  // Debounced resize refresh to prevent stale pin widths across desktop width changes
  let resizeTimer = null;
  window.addEventListener(
    "resize",
    () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        ScrollTrigger.refresh(true);
      }, 160);
    },
    { passive: true }
  );

  window.addEventListener("load", () => ScrollTrigger.refresh(), { once: true });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => ScrollTrigger.refresh()).catch(() => {});
  }
})();

/* Viewport-Triggered Animated KPI Counters & Optional 8-Scene Guided Judge Demo */
(function initChargeMapTelemetryAndJudgeDemo() {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const counterEls = document.querySelectorAll("[data-counter-target]");

  function formatNum(val, decimals, suffix) {
    const numStr = decimals > 0
      ? Number(val).toFixed(decimals)
      : Math.round(Number(val)).toLocaleString("en-US");
    return `${numStr}${suffix || ""}`;
  }

  if (counterEls.length > 0 && !reduceMotion && "IntersectionObserver" in window) {
    const cObs = new IntersectionObserver(
      (entries, obs) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const el = entry.target;
          obs.unobserve(el);
          const target = parseFloat(el.getAttribute("data-counter-target") || "0");
          const decimals = parseInt(el.getAttribute("data-counter-decimals") || "0", 10);
          const suffix = el.getAttribute("data-counter-suffix") || "";
          if (!Number.isFinite(target) || target <= 0) return;
          const dur = 900;
          const start = performance.now();
          function tick(now) {
            const t = Math.min(1, (now - start) / dur);
            const eased = 1 - Math.pow(1 - t, 3);
            el.textContent = formatNum(target * eased, decimals, suffix);
            if (t < 1) requestAnimationFrame(tick);
            else el.textContent = formatNum(target, decimals, suffix);
          }
          requestAnimationFrame(tick);
        });
      },
      { threshold: 0.25 }
    );
    counterEls.forEach((el) => cObs.observe(el));
  }

  const openBtn = document.getElementById("openJudgeDemoBtn");
  const overlay = document.getElementById("judgeDemoOverlay");
  const closeBtn = document.getElementById("closeJudgeDemoBtn");
  const prevBtn = document.getElementById("judgePrevBtn");
  const nextBtn = document.getElementById("judgeNextBtn");
  const kickerEl = document.getElementById("judgeSceneKicker");
  const titleEl = document.getElementById("judgeSceneTitle");
  const bodyEl = document.getElementById("judgeSceneBody");
  const metricEl = document.getElementById("judgeLiveMetric");
  const linkEl = document.getElementById("judgeLaunchLink");
  const dotsEl = document.getElementById("judgeDemoDots");

  if (!openBtn || !overlay) return;

  const data = window.__CHARGEMAP_DATA__ || {};
  const m = data.metrics || {};
  const routes = data.routes || {};

  const scenes = [
    {
      kicker: "SCENE 1 OF 8 · THE PROBLEM",
      title: "Strategic EV Infrastructure Planning",
      body: "Ad-hoc charger placement leaves high-demand urban corridors underserved. ChargeMap unifies official municipal GIS geometry, road networks, gridded population, and mathematical optimization.",
      metric: `PILOT: ${m.study_area_name || "Tumkur City Corporation"} (${m.area_sqkm || 64.12} km²)`,
      url: routes.infrastructure_map || "/workspace/Infrastructure_Map",
      cta: "Open Infrastructure Map ↗",
    },
    {
      kicker: "SCENE 2 OF 8 · THE STUDY AREA",
      title: "Verified Tumakuru GIS & 500m Metric Grid",
      body: "Built on verified KGIS municipal boundaries projected in EPSG:32643 (UTM Zone 43N) and clipped into uniform 500m cells with cached OpenStreetMap road geometry.",
      metric: `VERIFIED GRID: ${m.grid_cells || 315} CELLS · ${m.road_segments || 5417} OSM ROAD SEGMENTS`,
      url: routes.infrastructure_map || "/workspace/Infrastructure_Map",
      cta: "Inspect Spatial Grid ↗",
    },
    {
      kicker: "SCENE 3 OF 8 · DEMAND & REAL PROVENANCE",
      title: "Verified Real Data vs Modelled Proxies vs Synthetic",
      body: "Integrates BEE Oct 2025 charging sites and WorldPop 2020 population while strictly separating synthetic prototype layers and marking unavailable telemetry (kWh, VAHAN KA-06, BESCOM feeder headroom) honestly.",
      metric: `REAL BEE SITES: ${m.real_municipal_sites ?? 18} IN TUMKUR CC (${m.real_district_sites ?? 66} DISTRICT) · WORLDPOP 2020: ${(m.worldpop_2020_total || 163925).toLocaleString("en-US")}`,
      url: routes.data_quality || "/workspace/Data_Quality_And_Sources",
      cta: "Open Data Quality Studio ↗",
    },
    {
      kicker: "SCENE 4 OF 8 · SPATIAL INTELLIGENCE",
      title: "Distance & Demand-Profile Similarity",
      body: "Compares Haversine, UTM Euclidean, Manhattan, and road-network distances alongside Cosine Similarity and Pearson Correlation to identify comparable charging zones.",
      metric: "METHODS: HAVERSINE · UTM EUCLIDEAN · MANHATTAN · COSINE · PEARSON",
      url: routes.distance_similarity || "/workspace/Distance_Similarity_Analysis",
      cta: "Open Distance & Similarity Studio ↗",
    },
    {
      kicker: "SCENE 5 OF 8 · FINDING PATTERNS",
      title: "Spatial & Demand-Profile Clustering",
      body: "Groups concentrated demand zones using K-Means, DBSCAN (with explicit noise isolation), and K-Medoids, validated with Silhouette, Davies-Bouldin, and Elbow diagnostics.",
      metric: "ALGORITHMS: K-MEANS · DBSCAN · K-MEDOIDS · SILHOUETTE VALIDATION",
      url: routes.spatial_clustering || "/workspace/Spatial_Clustering",
      cta: "Open Spatial Clustering Studio ↗",
    },
    {
      kicker: "SCENE 6 OF 8 · MEASURING COVERAGE",
      title: "Charging Coverage & Gap Assessment",
      body: "Evaluates count coverage, demand-weighted coverage, distance bands, and underserved zones across both verified BEE stations and synthetic baseline scenarios.",
      metric: "SUPPORTS VERIFIED REAL BEE MODE & SYNTHETIC PROTOTYPE MODE",
      url: routes.charging_coverage || "/workspace/Charging_Coverage_Analysis",
      cta: "Open Charging Coverage Studio ↗",
    },
    {
      kicker: "SCENE 7 OF 8 · MATHEMATICAL OPTIMIZATION",
      title: "PuLP MILP Maximum Coverage Location Problem",
      body: "Solves the exact MCLP optimization problem under station budgets, spacing rules, and budget sensitivity curves — proving optimality and revealing incremental station impact.",
      metric: `PROTOTYPE CANDIDATE POOL: ${m.candidate_sites || 40} ROAD-SNAPPED SITES · SOLVER: PULP + HIGHS MILP (EXACT)`,
      url: routes.optimal_location || "/workspace/Optimal_Charging_Location",
      cta: "Open Optimal Location Studio ↗",
    },
    {
      kicker: "SCENE 8 OF 8 · FINAL OUTCOME",
      title: "End-to-End Integrated Planning Workflow",
      body: "Links every analytical stage into a reproducible pipeline with baseline-vs-optimized comparisons, validation checks, and downloadable CSV, GeoJSON, Markdown, and PDF reports.",
      metric: "ALL 9 ANALYTICAL MODULES & 3D INTELLIGENCE MAP LIVE",
      url: routes.integrated_analysis || "/workspace/Integrated_Analysis",
      cta: "Open Integrated Workspace ↗",
    },
  ];

  let activeIdx = 0;

  function renderScene(i) {
    activeIdx = Math.max(0, Math.min(scenes.length - 1, i));
    const s = scenes[activeIdx];
    if (kickerEl) kickerEl.textContent = s.kicker;
    if (titleEl) titleEl.textContent = s.title;
    if (bodyEl) bodyEl.textContent = s.body;
    if (metricEl) metricEl.textContent = s.metric;
    if (linkEl) {
      linkEl.href = s.url;
      linkEl.textContent = s.cta;
    }
    if (prevBtn) prevBtn.disabled = activeIdx === 0;
    if (nextBtn) nextBtn.textContent = activeIdx === scenes.length - 1 ? "Finish Demo ✓" : "Next Scene →";
    if (dotsEl) {
      dotsEl.innerHTML = scenes
        .map(
          (_sc, idx) =>
            `<button type="button" class="judge-dot${idx === activeIdx ? " active" : ""}" aria-label="Jump to scene ${idx + 1}" data-dot-idx="${idx}"></button>`
        )
        .join("");
      dotsEl.querySelectorAll("[data-dot-idx]").forEach((dot) => {
        dot.addEventListener("click", () => renderScene(parseInt(dot.getAttribute("data-dot-idx") || "0", 10)));
      });
    }
  }

  function openDemo() {
    renderScene(0);
    overlay.hidden = false;
    document.body.style.overflow = "hidden";
    if (closeBtn) closeBtn.focus();
  }
  function closeDemo() {
    overlay.hidden = true;
    document.body.style.overflow = "";
    openBtn.focus();
  }

  openBtn.addEventListener("click", openDemo);
  if (closeBtn) closeBtn.addEventListener("click", closeDemo);
  overlay.addEventListener("click", (e) => {
    if (e.target === overlay) closeDemo();
  });
  if (prevBtn) prevBtn.addEventListener("click", () => renderScene(activeIdx - 1));
  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      if (activeIdx >= scenes.length - 1) closeDemo();
      else renderScene(activeIdx + 1);
    });
  }
  window.addEventListener("keydown", (e) => {
    if (overlay.hidden) return;
    if (e.key === "Escape") closeDemo();
    else if (e.key === "ArrowRight") renderScene(activeIdx + 1);
    else if (e.key === "ArrowLeft") renderScene(activeIdx - 1);
  });
})();
