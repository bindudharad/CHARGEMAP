/* ChargeMap — Lightweight EV Hero Interactions, Mobile Menu & Accessible Reveals */
(function initChargeMapEvHero() {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const menuToggle = document.getElementById("menuToggle");
  const navLinks = document.getElementById("navLinks");
  const progressBar = document.getElementById("scrollProgress");
  const backToTopBtn = document.getElementById("backToTopBtn");

  // 1. Mobile Navigation Drawer
  if (menuToggle && navLinks) {
    menuToggle.addEventListener("click", () => {
      const open = navLinks.classList.toggle("open");
      menuToggle.setAttribute("aria-expanded", String(open));
    });
    navLinks.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        navLinks.classList.remove("open");
        menuToggle.setAttribute("aria-expanded", "false");
      });
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && navLinks.classList.contains("open")) {
        navLinks.classList.remove("open");
        menuToggle.setAttribute("aria-expanded", "false");
        menuToggle.focus();
      }
    });
  }

  // 2. Scroll Progress Bar
  function updateProgress() {
    if (!progressBar) return;
    const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const prog = Math.min(1, Math.max(0, (window.scrollY || 0) / maxScroll));
    progressBar.style.transform = `scaleX(${prog})`;
  }
  window.addEventListener("scroll", updateProgress, { passive: true });
  window.addEventListener("resize", updateProgress, { passive: true });
  updateProgress();

  // 3. Smooth Anchor Navigation & Back to Top
  document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
    anchor.addEventListener("click", (e) => {
      const id = anchor.getAttribute("href");
      if (!id || id === "#") return;
      const target = document.querySelector(id);
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
    });
  });

  if (backToTopBtn) {
    backToTopBtn.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
    });
  }

  // 4. One-Shot Section Reveals (Respects prefers-reduced-motion)
  const revealItems = Array.from(document.querySelectorAll(".reveal-item"));
  if (!reduceMotion && revealItems.length && "IntersectionObserver" in window) {
    document.body.classList.add("anim-ready");
    const vh = window.innerHeight || 900;
    revealItems.forEach((el) => {
      if (el.getBoundingClientRect().top < vh * 0.92) {
        el.classList.add("is-visible");
      } else {
        el.classList.add("is-pending");
      }
    });

    const obs = new IntersectionObserver(
      (entries, observer) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.remove("is-pending");
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -24px 0px" }
    );
    revealItems.forEach((el) => {
      if (el.classList.contains("is-pending")) obs.observe(el);
    });

    // Safety sweep: ensure fast jumps or programmatic scrolls always reveal items cleanly
    window.addEventListener(
      "scroll",
      () => {
        const curVh = window.innerHeight || 900;
        revealItems.forEach((el) => {
          if (el.classList.contains("is-pending") && el.getBoundingClientRect().top < curVh * 1.15) {
            el.classList.remove("is-pending");
            el.classList.add("is-visible");
          }
        });
      },
      { passive: true }
    );
  }

  // 5. Dynamic KPI Counter Animation (Settles on exact live computed figures)
  const counters = Array.from(document.querySelectorAll("[data-count-target]"));
  if (counters.length && !reduceMotion && "IntersectionObserver" in window) {
    const countObs = new IntersectionObserver(
      (entries, observer) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const el = entry.target;
          observer.unobserve(el);
          const target = parseFloat(el.getAttribute("data-count-target") || "0");
          const decimals = parseInt(el.getAttribute("data-count-decimals") || "0", 10);
          const prefix = el.getAttribute("data-count-prefix") || "";
          const suffix = el.getAttribute("data-count-suffix") || "";
          const start = performance.now();
          const duration = 780;

          function tick(now) {
            const t = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - t, 3);
            el.textContent = `${prefix}${(target * eased).toFixed(decimals)}${suffix}`;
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
    counters.forEach((c) => countObs.observe(c));
  }
})();
