/* ChargeMap — Shared Inner-Page Motion & Interaction Engine (Derived from Overview) */
(function initChargeMapInnerMotion() {
  "use strict";

  const reduceMotion =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const topbar = document.getElementById("topbar");
  const progressBar = document.getElementById("scrollProgress");
  const menuToggle = document.getElementById("menuToggle");
  const navLinks = document.getElementById("navLinks");

  // 1. Mobile Navigation Drawer (defer to shared_navbar.js if already bound)
  if (menuToggle && navLinks && menuToggle.dataset.cmNavBound !== "1") {
    menuToggle.dataset.cmNavBound = "1";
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

  // 2. Scroll Progress & Sticky Glass Header State
  function updateScroll() {
    const y = window.scrollY || 0;
    const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const prog = Math.min(1, Math.max(0, y / maxScroll));
    if (progressBar) progressBar.style.transform = `scaleX(${prog})`;
    if (topbar) topbar.classList.toggle("scrolled", y > 18);
  }
  window.addEventListener("scroll", updateScroll, { passive: true });
  window.addEventListener("resize", updateScroll, { passive: true });
  updateScroll();

  // 3. Safe One-Shot Entrance Reveals (Never Traps Content Invisible)
  const revealItems = Array.from(document.querySelectorAll(".reveal-item"));
  if (!reduceMotion && revealItems.length && "IntersectionObserver" in window) {
    document.body.classList.add("anim-ready");
    const vh = window.innerHeight || 900;
    revealItems.forEach((el) => {
      if (el.getBoundingClientRect().top < vh * 0.94) {
        el.classList.add("is-visible");
      } else {
        el.classList.add("is-pending");
      }
    });

    const io = new IntersectionObserver(
      (entries, obs) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.remove("is-pending");
            entry.target.classList.add("is-visible");
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.05, rootMargin: "0px 0px -20px 0px" }
    );
    revealItems.forEach((el) => {
      if (el.classList.contains("is-pending")) io.observe(el);
    });
    window.addEventListener(
      "scroll",
      () => {
        const curVh = window.innerHeight || 900;
        revealItems.forEach((el) => {
          if (el.classList.contains("is-pending") && el.getBoundingClientRect().top < curVh * 1.08) {
            el.classList.remove("is-pending");
            el.classList.add("is-visible");
          }
        });
      },
      { passive: true }
    );
  }

  // 4. Reusable Smooth Numeric Transition for Live KPI Updates
  function animateValue(el, target, opts) {
    if (!el) return;
    const cfg = opts || {};
    const decimals = cfg.decimals != null ? cfg.decimals : 0;
    const prefix = cfg.prefix || "";
    const suffix = cfg.suffix || "";
    const endVal = Number(target);
    if (!Number.isFinite(endVal)) {
      el.textContent = `${prefix}${target}${suffix}`;
      return;
    }
    if (reduceMotion) {
      el.textContent = `${prefix}${endVal.toFixed(decimals)}${suffix}`;
      return;
    }
    const startVal = Number(el.dataset.lastNum || 0);
    el.dataset.lastNum = String(endVal);
    const start = performance.now();
    const duration = cfg.duration || 460;
    function tick(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      const cur = startVal + (endVal - startVal) * eased;
      el.textContent = `${prefix}${cur.toFixed(decimals)}${suffix}`;
      if (t < 1) {
        requestAnimationFrame(tick);
      } else {
        el.textContent = `${prefix}${endVal.toFixed(decimals)}${suffix}`;
      }
    }
    requestAnimationFrame(tick);
  }

  window.ChargeMapMotion = { animateValue };
})();
