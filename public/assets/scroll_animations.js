/* ChargeMap — Presentation-Safe Animations, Navigation & Projector Mode */
(function initChargeMapOverview() {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const topbar = document.getElementById("topbar");
  const menuToggle = document.getElementById("menuToggle");
  const navLinks = document.getElementById("navLinks");
  const progressBar = document.getElementById("scrollProgress");
  const backToTopBtn = document.getElementById("backToTopBtn");
  const presToggleBtn = document.getElementById("presToggleBtn");

  // 1. Presentation View Toggle (Projector-ready mode)
  function applyPresentationView(enabled) {
    document.body.classList.toggle("presentation-view", enabled);
    if (presToggleBtn) {
      presToggleBtn.setAttribute("aria-pressed", String(enabled));
      const label = presToggleBtn.querySelector(".pres-text");
      if (label) label.textContent = enabled ? "Exit Presentation View" : "Presentation View";
    }
    try {
      window.localStorage.setItem("chargemap_presentation_view", enabled ? "1" : "0");
    } catch (_e) {}
    if (typeof window.__CHARGEMAP_INVALIDATE_MAP__ === "function") {
      setTimeout(window.__CHARGEMAP_INVALIDATE_MAP__, 180);
    }
  }

  const urlParams = new URLSearchParams(window.location.search);
  let initialPres = urlParams.get("presentation") === "1";
  if (!initialPres) {
    try {
      initialPres = window.localStorage.getItem("chargemap_presentation_view") === "1";
    } catch (_e) {}
  }
  applyPresentationView(initialPres);

  if (presToggleBtn) {
    presToggleBtn.addEventListener("click", () => {
      applyPresentationView(!document.body.classList.contains("presentation-view"));
    });
  }

  // 2. Mobile Navigation Drawer
  if (menuToggle && navLinks) {
    menuToggle.addEventListener("click", () => {
      const open = navLinks.classList.toggle("open");
      menuToggle.setAttribute("aria-expanded", String(open));
    });
    navLinks.querySelectorAll("a").forEach((a) => {
      a.addEventListener("click", () => {
        navLinks.classList.remove("open");
        menuToggle.setAttribute("aria-expanded", "false");
      });
    });
  }

  // 3. Smooth Anchor Navigation respecting Sticky Header
  document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
    anchor.addEventListener("click", (e) => {
      const id = anchor.getAttribute("href");
      if (!id || id === "#") return;
      const target = document.querySelector(id);
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      if (history.replaceState) history.replaceState(null, "", id);
    });
  });

  if (backToTopBtn) {
    backToTopBtn.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
    });
  }

  // 4. Scroll Progress Bar, Sticky Header State & Hero 3D Parallax
  const navTargets = [
    { id: "overview", link: navLinks ? navLinks.querySelector('a[href="#overview"]') : null },
    { id: "workflow", link: navLinks ? navLinks.querySelector('a[href="#workflow"]') : null },
    { id: "explore-map", link: navLinks ? navLinks.querySelector('a[href="#explore-map"]') : null },
    { id: "results", link: navLinks ? navLinks.querySelector('a[href="#results"]') : null },
  ].filter((item) => item.link && document.getElementById(item.id));

  function updateScrollState() {
    const y = window.scrollY || 0;
    const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const prog = Math.min(1, Math.max(0, y / maxScroll));

    if (progressBar) progressBar.style.transform = `scaleX(${prog})`;
    if (topbar) topbar.classList.toggle("scrolled", y > 24);

    if (typeof window.__CHARGEMAP_HERO_SCROLL__ === "function") {
      const heroProg = Math.min(1, y / Math.max(400, window.innerHeight));
      window.__CHARGEMAP_HERO_SCROLL__(heroProg);
    }

    // Deterministic active nav highlighting based on scroll offset
    const offset = (topbar ? topbar.offsetHeight : 80) + 120;
    let activeId = navTargets.length ? navTargets[0].id : "overview";
    for (const item of navTargets) {
      const el = document.getElementById(item.id);
      if (el && el.getBoundingClientRect().top <= offset) {
        activeId = item.id;
      }
    }
    if (prog > 0.94 && navTargets.length) {
      activeId = navTargets[navTargets.length - 1].id;
    }
    navTargets.forEach((item) => {
      item.link.classList.toggle("active", item.id === activeId);
    });
  }

  window.addEventListener("scroll", updateScrollState, { passive: true });
  window.addEventListener("resize", updateScrollState, { passive: true });
  updateScrollState();

  // 5. Safe, One-Shot Entrance Reveals (Always Reach Full Opacity = 1)
  const revealItems = Array.from(document.querySelectorAll(".reveal-item"));
  if (!reduceMotion && revealItems.length && "IntersectionObserver" in window) {
    document.body.classList.add("anim-ready");
    const vh = window.innerHeight || 900;

    revealItems.forEach((el) => {
      const rect = el.getBoundingClientRect();
      if (rect.top < vh * 0.92) {
        el.classList.add("is-visible");
      } else {
        el.classList.add("is-pending");
      }
    });

    const revealObserver = new IntersectionObserver(
      (entries, obs) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.remove("is-pending");
            entry.target.classList.add("is-visible");
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.05, rootMargin: "0px 0px -30px 0px" }
    );

    revealItems.forEach((el) => {
      if (el.classList.contains("is-pending")) {
        revealObserver.observe(el);
      }
    });

    // Safety sweep: any element already scrolled above or into view becomes visible immediately
    window.addEventListener(
      "scroll",
      () => {
        const curVh = window.innerHeight || 900;
        revealItems.forEach((el) => {
          if (el.classList.contains("is-pending") && el.getBoundingClientRect().top < curVh * 1.05) {
            el.classList.remove("is-pending");
            el.classList.add("is-visible");
          }
        });
      },
      { passive: true }
    );
  }

  // 6. Animated SVG Workflow Connector Path
  const wfPath = document.querySelector(".workflow-path-active");
  if (wfPath && !reduceMotion && typeof wfPath.getTotalLength === "function") {
    try {
      const len = wfPath.getTotalLength();
      wfPath.style.strokeDasharray = String(len);
      wfPath.style.strokeDashoffset = String(len);
      const wfObserver = new IntersectionObserver(
        (entries, obs) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              wfPath.style.transition = "stroke-dashoffset 1.2s cubic-bezier(0.22, 1, 0.36, 1)";
              wfPath.style.strokeDashoffset = "0";
              obs.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.15 }
      );
      wfObserver.observe(wfPath);
    } catch (_e) {}
  }

  // 7. KPI Counter Animation (Settles cleanly on exact live computed values)
  const counters = Array.from(document.querySelectorAll("[data-count-target]"));
  if (counters.length && !reduceMotion && "IntersectionObserver" in window) {
    const countObserver = new IntersectionObserver(
      (entries, obs) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const el = entry.target;
          obs.unobserve(el);
          const target = parseFloat(el.getAttribute("data-count-target") || "0");
          const decimals = parseInt(el.getAttribute("data-count-decimals") || "0", 10);
          const prefix = el.getAttribute("data-count-prefix") || "";
          const suffix = el.getAttribute("data-count-suffix") || "";
          const start = performance.now();
          const duration = 850;

          function tick(now) {
            const t = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - t, 3);
            const val = target * eased;
            el.textContent = `${prefix}${val.toFixed(decimals)}${suffix}`;
            if (t < 1) {
              requestAnimationFrame(tick);
            } else {
              el.textContent = `${prefix}${target.toFixed(decimals)}${suffix}`;
            }
          }
          requestAnimationFrame(tick);
        });
      },
      { threshold: 0.2 }
    );
    counters.forEach((c) => countObserver.observe(c));
  }
})();
