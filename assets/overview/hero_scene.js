/* ChargeMap Hero — Futuristic Dark-Cyan 3D Smart-City EV Network (Three.js + 2D Fallback) */
(function initChargeMapHeroScene() {
  const canvas = document.getElementById("hero3d");
  if (!canvas) return;

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let isVisible = true;
  let scrollProgress = 0;
  let rafId = null;

  const visObserver = new IntersectionObserver(
    (entries) => {
      isVisible = entries.some((e) => e.isIntersecting);
    },
    { threshold: 0.02 }
  );
  visObserver.observe(canvas);

  window.__CHARGEMAP_HERO_SCROLL__ = function setHeroScroll(p) {
    scrollProgress = Math.max(0, Math.min(1, Number(p) || 0));
  };

  function start2DFallback() {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    canvas.dataset.rendererMode = "2d-fallback";

    let w = 0;
    let h = 0;
    let t = 0;
    let mx = 0;
    let my = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.7);

    const particles = Array.from({ length: 180 }, () => ({
      x: Math.random(),
      y: Math.random(),
      r: 0.5 + Math.random() * 1.4,
      a: 0.14 + Math.random() * 0.45,
      phase: Math.random() * 6.28,
    }));

    const buildings = [];
    for (let gx = -6; gx <= 6; gx++) {
      for (let gz = -4; gz <= 3; gz++) {
        if (Math.abs(gx) < 2 && gz > -2) continue;
        if ((Math.abs(gx * 7 + gz * 11) % 3) !== 0) {
          buildings.push({
            x: gx * 0.76,
            z: gz * 0.72 - 1.1,
            w: 0.36,
            d: 0.36,
            h: 0.35 + ((Math.abs(gx * 3 + gz * 5) % 6) * 0.3),
          });
        }
      }
    }

    function resize() {
      w = canvas.clientWidth || window.innerWidth || 1280;
      h = canvas.clientHeight || window.innerHeight || 760;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function onPointer(e) {
      if (reduceMotion) return;
      mx = (e.clientX / window.innerWidth - 0.5) * 0.28;
      my = (e.clientY / window.innerHeight - 0.5) * 0.14;
    }

    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", onPointer, { passive: true });

    function project(x, y, z) {
      const ry = mx + Math.sin(t * 0.14) * 0.04;
      const rx = my + scrollProgress * 0.12;
      const xx = x * Math.cos(ry) + z * Math.sin(ry);
      const zz = -x * Math.sin(ry) + z * Math.cos(ry);
      const yy = y * Math.cos(rx) - zz * Math.sin(rx);
      const depth = y * Math.sin(rx) + zz * Math.cos(rx);
      const zoom = 470 + scrollProgress * 180;
      const k = zoom / (depth + 13 - scrollProgress * 3.5);
      return [w * 0.64 + xx * k, h * 0.54 - yy * k];
    }

    function seg(a, b, color, width) {
      ctx.beginPath();
      ctx.moveTo(a[0], a[1]);
      ctx.lineTo(b[0], b[1]);
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.stroke();
    }

    function drawFrame() {
      if (isVisible && !document.hidden) {
        if (!reduceMotion) t += 0.011;
        ctx.clearRect(0, 0, w, h);

        particles.forEach((p) => {
          const alpha = p.a * (0.65 + 0.35 * Math.sin(t * 1.4 + p.phase));
          ctx.fillStyle = `rgba(0, 229, 255, ${alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2);
          ctx.fill();
        });

        const ground = -2.4;
        for (let i = -7; i <= 7; i++) {
          seg(project(i * 0.72, ground, -4.6), project(i * 0.72, ground, 2.9), "rgba(0,229,255,0.08)", 0.75);
        }
        for (let j = -5; j <= 3; j++) {
          seg(project(-5.0, ground, j * 0.72), project(5.0, ground, j * 0.72), "rgba(0,229,255,0.08)", 0.75);
        }

        buildings.forEach((b) => {
          const hw = b.w / 2;
          const hd = b.d / 2;
          const y0 = ground;
          const y1 = ground + b.h;
          const p = [
            project(b.x - hw, y0, b.z - hd),
            project(b.x + hw, y0, b.z - hd),
            project(b.x + hw, y0, b.z + hd),
            project(b.x - hw, y0, b.z + hd),
            project(b.x - hw, y1, b.z - hd),
            project(b.x + hw, y1, b.z - hd),
            project(b.x + hw, y1, b.z + hd),
            project(b.x - hw, y1, b.z + hd),
          ];
          ctx.beginPath();
          ctx.moveTo(p[4][0], p[4][1]);
          ctx.lineTo(p[5][0], p[5][1]);
          ctx.lineTo(p[6][0], p[6][1]);
          ctx.lineTo(p[7][0], p[7][1]);
          ctx.closePath();
          ctx.fillStyle = "rgba(0, 229, 255, 0.08)";
          ctx.fill();
          [[4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]].forEach(([a, bx]) =>
            seg(p[a], p[bx], "rgba(0, 229, 255, 0.25)", 0.7)
          );
        });

        const hub = [w * 0.64, h * 0.48];
        const nodes = [
          [w * 0.41, h * 0.34, "#00e5ff"],
          [w * 0.88, h * 0.31, "#14b8a6"],
          [w * 0.85, h * 0.72, "#00e5ff"],
          [w * 0.43, h * 0.70, "#14b8a6"],
          [w * 0.65, h * 0.21, "#00e5ff"],
        ];

        nodes.forEach(([nx, ny, col], i) => {
          ctx.beginPath();
          ctx.moveTo(hub[0], hub[1]);
          ctx.quadraticCurveTo((hub[0] + nx) * 0.5, Math.min(hub[1], ny) - 28, nx, ny);
          ctx.strokeStyle = i % 2 ? "rgba(20, 184, 166, 0.52)" : "rgba(0, 229, 255, 0.52)";
          ctx.lineWidth = 1.4;
          ctx.stroke();

          ctx.fillStyle = col;
          ctx.shadowBlur = 14;
          ctx.shadowColor = col;
          ctx.beginPath();
          ctx.arc(nx, ny, 4.2, 0, Math.PI * 2);
          ctx.fill();
          ctx.shadowBlur = 0;
        });

        ctx.save();
        ctx.translate(hub[0], hub[1]);
        for (let r = 0; r < 3; r++) {
          ctx.beginPath();
          ctx.ellipse(0, 0, 60 + r * 28, 22 + r * 11, Math.sin(t * 0.25 + r) * 0.14, 0, Math.PI * 2);
          ctx.strokeStyle = "rgba(0, 229, 255, 0.26)";
          ctx.lineWidth = 1.2;
          ctx.stroke();
        }
        ctx.restore();

        const grad = ctx.createRadialGradient(hub[0], hub[1], 2, hub[0], hub[1], 46);
        grad.addColorStop(0, "rgba(0, 229, 255, 0.9)");
        grad.addColorStop(0.35, "rgba(0, 229, 255, 0.26)");
        grad.addColorStop(1, "rgba(0, 229, 255, 0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(hub[0], hub[1], 46, 0, Math.PI * 2);
        ctx.fill();
      }
      if (!reduceMotion) {
        rafId = requestAnimationFrame(drawFrame);
      }
    }

    drawFrame();
    window.addEventListener(
      "beforeunload",
      () => {
        if (rafId) cancelAnimationFrame(rafId);
        window.removeEventListener("resize", resize);
        window.removeEventListener("pointermove", onPointer);
        visObserver.disconnect();
      },
      { once: true }
    );
  }

  function startThreeScene() {
    if (!window.THREE) {
      start2DFallback();
      return;
    }
    try {
      const THREE = window.THREE;
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
      camera.position.set(-1.35, 1.85, 13.6);

      const renderer = new THREE.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: true,
        powerPreference: "high-performance",
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.7));
      renderer.setClearColor(0x000000, 0);
      canvas.dataset.rendererMode = "webgl-threejs";

      scene.add(new THREE.AmbientLight(0x88e8ff, 0.55));
      const keyLight = new THREE.PointLight(0x00e5ff, 2.4, 28);
      keyLight.position.set(2.5, 5.5, 6);
      scene.add(keyLight);
      const fillLight = new THREE.PointLight(0x14b8a6, 1.6, 26);
      fillLight.position.set(-5.5, -1.5, 4);
      scene.add(fillLight);

      const world = new THREE.Group();
      world.position.set(1.85, -0.15, 0);
      scene.add(world);

      const floor = new THREE.GridHelper(24, 40, 0x00e5ff, 0x0c2430);
      floor.position.y = -3.15;
      floor.material.transparent = true;
      floor.material.opacity = 0.24;
      world.add(floor);

      // Conceptual dark obsidian smart-city blocks with cyan wireframe edges
      const city = new THREE.Group();
      world.add(city);
      const boxGeo = new THREE.BoxGeometry(0.46, 1, 0.46);
      const blockMat = new THREE.MeshStandardMaterial({
        color: 0x071219,
        metalness: 0.65,
        roughness: 0.35,
        transparent: true,
        opacity: 0.86,
      });
      const accentBlockMat = new THREE.MeshStandardMaterial({
        color: 0x0b222e,
        emissive: 0x003344,
        emissiveIntensity: 0.4,
        metalness: 0.7,
        roughness: 0.3,
      });
      const edgeMat = new THREE.LineBasicMaterial({
        color: 0x00e5ff,
        transparent: true,
        opacity: 0.26,
      });
      const edgesGeo = new THREE.EdgesGeometry(boxGeo);

      for (let x = -8; x <= 8; x++) {
        for (let z = -5; z <= 3; z++) {
          if (Math.abs(x) < 2 && z > -2) continue;
          if ((Math.abs(x * 5 + z * 3) % 4) !== 0) {
            const h = 0.28 + ((Math.abs(x * 7 + z * 11) % 8) * 0.25);
            const mat = Math.abs(x + z) % 6 === 0 ? accentBlockMat : blockMat;
            const mesh = new THREE.Mesh(boxGeo, mat);
            mesh.scale.y = h;
            mesh.position.set(x * 0.64, -3.15 + h * 0.5, z * 0.72 - 1.1);
            city.add(mesh);

            if ((Math.abs(x + z) % 2) === 0) {
              const wire = new THREE.LineSegments(edgesGeo, edgeMat);
              wire.scale.copy(mesh.scale);
              wire.position.copy(mesh.position);
              city.add(wire);
            }
          }
        }
      }

      // Central EV Charging Intelligence Hub
      const core = new THREE.Group();
      core.position.set(0, 0.25, 0.25);
      world.add(core);

      const orb = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.92, 3),
        new THREE.MeshPhysicalMaterial({
          color: 0x00e5ff,
          emissive: 0x006680,
          emissiveIntensity: 0.75,
          metalness: 0.55,
          roughness: 0.16,
          clearcoat: 1,
        })
      );
      core.add(orb);

      const coreWire = new THREE.Mesh(
        new THREE.IcosahedronGeometry(1.16, 1),
        new THREE.MeshBasicMaterial({
          color: 0x00e5ff,
          wireframe: true,
          transparent: true,
          opacity: 0.34,
        })
      );
      core.add(coreWire);

      // Vertical hub energy spire
      const spire = new THREE.Mesh(
        new THREE.CylinderGeometry(0.015, 0.05, 5.2, 8),
        new THREE.MeshBasicMaterial({ color: 0x00e5ff, transparent: true, opacity: 0.28 })
      );
      spire.position.y = -0.7;
      core.add(spire);

      const rings = [];
      [
        [1.95, 0.024, 0.48, 0.1, 0x00e5ff],
        [2.52, 0.016, -0.58, 0.26, 0x14b8a6],
        [3.08, 0.012, 0.18, -0.44, 0x38bdf8],
      ].forEach(([rad, tube, rx, ry, col]) => {
        const ring = new THREE.Mesh(
          new THREE.TorusGeometry(rad, tube, 10, 140),
          new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.58 })
        );
        ring.rotation.set(Math.PI / 2 + rx, ry, 0);
        core.add(ring);
        rings.push(ring);
      });

      // Charging nodes + curved cyan tubes + travelling route signal pulses
      const beacons = [];
      const routePulses = [];
      const nodeCoords = [
        new THREE.Vector3(-4.5, 1.45, -0.6),
        new THREE.Vector3(4.6, 1.75, -0.9),
        new THREE.Vector3(3.6, -1.05, 1.2),
        new THREE.Vector3(-3.7, -1.25, 1.3),
        new THREE.Vector3(0.3, 2.95, -1.8),
        new THREE.Vector3(-2.1, 2.25, -2.4),
        new THREE.Vector3(2.4, -0.2, -2.2),
      ];
      nodeCoords.forEach((p, idx) => {
        const colorHex = idx % 2 === 0 ? 0x00e5ff : 0x14b8a6;
        const curve = new THREE.QuadraticBezierCurve3(
          new THREE.Vector3(0, 0.25, 0.25),
          new THREE.Vector3(p.x * 0.45, p.y + 0.78, p.z),
          p
        );
        const tube = new THREE.Mesh(
          new THREE.TubeGeometry(curve, 44, 0.014, 6, false),
          new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.72 })
        );
        world.add(tube);

        const nodeMesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.12, 16, 16),
          new THREE.MeshBasicMaterial({ color: colorHex })
        );
        nodeMesh.position.copy(p);
        world.add(nodeMesh);

        const halo = new THREE.Mesh(
          new THREE.SphereGeometry(0.28, 16, 16),
          new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.18 })
        );
        halo.position.copy(p);
        world.add(halo);
        beacons.push({ nodeMesh, halo, baseY: p.y, idx });

        const pulse = new THREE.Mesh(
          new THREE.SphereGeometry(0.065, 10, 10),
          new THREE.MeshBasicMaterial({ color: 0xffffff })
        );
        world.add(pulse);
        routePulses.push({ curve, pulse, speed: 0.28 + idx * 0.04, offset: idx * 0.17 });
      });

      // Swirling cyan particle constellation (matching atmospheric depth in reference video)
      const particleCount = 720;
      const positions = new Float32Array(particleCount * 3);
      for (let i = 0; i < particleCount; i++) {
        const angle = (i / particleCount) * Math.PI * 14;
        const radius = 1.6 + Math.random() * 6.8;
        positions[i * 3] = Math.cos(angle) * radius + (Math.random() - 0.5) * 2.2;
        positions[i * 3 + 1] = (Math.random() - 0.5) * 7.2;
        positions[i * 3 + 2] = Math.sin(angle) * radius * 0.75 - 0.8;
      }
      const pGeo = new THREE.BufferGeometry();
      pGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
      const particles = new THREE.Points(
        pGeo,
        new THREE.PointsMaterial({
          color: 0x00e5ff,
          size: 0.042,
          transparent: true,
          opacity: 0.56,
          sizeAttenuation: true,
        })
      );
      world.add(particles);

      let targetX = 0;
      let targetY = 0;
      function onPointer(e) {
        if (reduceMotion) return;
        targetX = (e.clientX / window.innerWidth - 0.5) * 0.55;
        targetY = (e.clientY / window.innerHeight - 0.5) * 0.28;
      }
      window.addEventListener("pointermove", onPointer, { passive: true });

      function resize() {
        const w = canvas.clientWidth || window.innerWidth || 1280;
        const h = canvas.clientHeight || window.innerHeight || 760;
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
      }
      resize();
      window.addEventListener("resize", resize);

      const clock = new THREE.Clock();
      function animate() {
        if (isVisible && !document.hidden) {
          const t = clock.getElapsedTime();
          // Drive camera depth directly with Scene 01 scroll scrub
          camera.position.z = 13.6 - scrollProgress * 6.4;
          camera.position.y = 1.85 - scrollProgress * 0.75;
          camera.position.x = -1.35 + scrollProgress * 1.15;

          if (!reduceMotion) {
            core.rotation.y = t * 0.18;
            core.rotation.x = Math.sin(t * 0.28) * 0.08;
            orb.scale.setScalar(1 + Math.sin(t * 1.5) * 0.025);
            rings.forEach((r, i) => {
              r.rotation.z = t * (i % 2 ? 0.14 : -0.1);
            });
            world.rotation.y += (targetX - world.rotation.y) * 0.025;
            world.rotation.x += (targetY + scrollProgress * 0.14 - world.rotation.x) * 0.025;
            particles.rotation.y = t * 0.024;
            beacons.forEach(({ nodeMesh, halo, baseY, idx }) => {
              halo.scale.setScalar(1 + Math.sin(t * 2.2 + idx) * 0.2);
              nodeMesh.position.y = baseY + Math.sin(t * 1.4 + idx) * 0.07;
            });
            routePulses.forEach(({ curve, pulse, speed, offset }) => {
              const u = (t * speed + offset) % 1;
              curve.getPointAt(u, pulse.position);
            });
          }
          renderer.render(scene, camera);
        }
        if (!reduceMotion) {
          rafId = requestAnimationFrame(animate);
        }
      }
      animate();

      window.addEventListener(
        "beforeunload",
        () => {
          if (rafId) cancelAnimationFrame(rafId);
          window.removeEventListener("resize", resize);
          window.removeEventListener("pointermove", onPointer);
          visObserver.disconnect();
          renderer.dispose();
        },
        { once: true }
      );
    } catch (_err) {
      start2DFallback();
    }
  }

  startThreeScene();
})();
