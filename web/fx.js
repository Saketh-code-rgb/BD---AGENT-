/* Visual effects: neural-network background, typing line, agent pipeline. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- neural network canvas ---------- */
  const cv = document.getElementById("neural");
  const ctx = cv.getContext("2d");
  let W, H, DPR, nodes = [], mouse = { x: -9999, y: -9999 }, pulses = [];
  function resize() {
    DPR = Math.min(2, devicePixelRatio || 1);
    W = cv.width = innerWidth * DPR; H = cv.height = innerHeight * DPR;
    cv.style.width = innerWidth + "px"; cv.style.height = innerHeight + "px";
    const n = Math.round(Math.min(110, (innerWidth * innerHeight) / 14000));
    nodes = Array.from({ length: n }, () => ({
      x: Math.random() * W, y: Math.random() * H,
      vx: (Math.random() - 0.5) * 0.25 * DPR, vy: (Math.random() - 0.5) * 0.25 * DPR,
      r: (Math.random() * 1.4 + 0.6) * DPR, hue: Math.random() < 0.22 ? 8 : Math.random() < 0.5 ? 220 : 265,
    }));
  }
  addEventListener("resize", resize);
  addEventListener("mousemove", (e) => { mouse.x = e.clientX * DPR; mouse.y = e.clientY * DPR; });
  addEventListener("mouseleave", () => { mouse.x = mouse.y = -9999; });
  resize();
  const LINK = () => 130 * DPR;
  let boost = 0; // brighter while the agent is working
  function frame() {
    ctx.clearRect(0, 0, W, H);
    const L = LINK(), L2 = L * L;
    for (const p of nodes) {
      p.x += p.vx; p.y += p.vy;
      if (p.x < 0 || p.x > W) p.vx *= -1;
      if (p.y < 0 || p.y > H) p.vy *= -1;
      const dx = p.x - mouse.x, dy = p.y - mouse.y, d2 = dx * dx + dy * dy;
      if (d2 < 22000 * DPR * DPR) { p.x += dx * 0.006; p.y += dy * 0.006; }
    }
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j], dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
        if (d2 < L2) {
          const o = (1 - d2 / L2) * (0.16 + boost * 0.12);
          ctx.strokeStyle = `hsla(${a.hue === 8 ? 12 : 228},90%,70%,${o})`;
          ctx.lineWidth = DPR * 0.7;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
          if (!reduce && Math.random() < 0.0009 * (1 + boost * 4)) pulses.push({ a, b, t: 0 });
        }
      }
      const md = Math.hypot(a.x - mouse.x, a.y - mouse.y);
      if (md < L * 1.3) {
        ctx.strokeStyle = `rgba(255,120,90,${(1 - md / (L * 1.3)) * 0.35})`;
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(mouse.x, mouse.y); ctx.stroke();
      }
    }
    for (const p of nodes) {
      ctx.fillStyle = `hsla(${p.hue},95%,72%,${0.55 + boost * 0.3})`;
      ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 7); ctx.fill();
    }
    pulses = pulses.filter((q) => (q.t += 0.025) < 1);
    for (const q of pulses) {
      const x = q.a.x + (q.b.x - q.a.x) * q.t, y = q.a.y + (q.b.y - q.a.y) * q.t;
      const g = ctx.createRadialGradient(x, y, 0, x, y, 6 * DPR);
      g.addColorStop(0, "rgba(255,190,140,.95)"); g.addColorStop(1, "rgba(255,91,74,0)");
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, 6 * DPR, 0, 7); ctx.fill();
    }
    if (!reduce) requestAnimationFrame(frame);
  }
  frame();

  /* ---------- typing line ---------- */
  const lines = [
    "Scanning OpenStreetMap + Google Maps for repair workshops…",
    "Verifying each business: website, Maps listing, phone match…",
    "Reading websites to estimate hands-on workers…",
    "Finding decision-makers — every name with a source URL…",
    "Scoring fit on the rubric and ranking High / Medium / Low…",
    "Drafting a 5-line email and LinkedIn DM per lead…",
  ];
  const el = document.getElementById("typeLine");
  let li = 0, ci = 0, del = false;
  function type() {
    const s = lines[li];
    el.textContent = s.slice(0, ci);
    if (!del && ci++ >= s.length) { del = true; return setTimeout(type, 1600); }
    if (del && ci-- <= 0) { del = false; li = (li + 1) % lines.length; }
    setTimeout(type, del ? 14 : 34);
  }
  if (el) reduce ? (el.textContent = lines[0]) : type();

  /* ---------- pipeline ---------- */
  const STAGES = ["discover", "verify", "enrich", "contacts", "rank", "write", "send"];
  function setStage(stage, running) {
    boost = running ? 1 : 0;
    document.body.classList.toggle("agent-running", !!running);
    const s = String(stage || "");
    let idx = -1;
    if (/discover/.test(s)) idx = 0;
    else if (/assess/.test(s)) idx = 1 + (Math.floor(Date.now() / 2200) % 3); // verify/enrich/contacts cycle
    else if (/draft/.test(s)) idx = 5;
    else if (/done/.test(s)) idx = 7;
    document.querySelectorAll(".pnode").forEach((n, i) => {
      n.classList.toggle("active", running && i === idx);
      n.classList.toggle("done", running ? i < idx : idx === 7);
    });
  }

  /* ---------- typewriter for insights ---------- */
  function typewrite(nodeList) {
    nodeList.forEach((n, k) => {
      const full = n.dataset.text || n.textContent;
      n.dataset.text = full;
      if (reduce) { n.textContent = full; return; }
      n.textContent = "";
      let i = 0;
      setTimeout(function step() {
        n.textContent = full.slice(0, ++i);
        if (i < full.length) setTimeout(step, 12);
      }, 250 + k * 380);
    });
  }

  /* ---------- neural sphere (hero) ---------- */
  const sc = document.getElementById("sphere");
  if (sc) {
    const sx = sc.getContext("2d");
    const N = 900, pts = [], ring = [], arcs = [];
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = i * 2.399963;
      pts.push([Math.cos(th) * r, y, Math.sin(th) * r, Math.random()]);
    }
    for (let i = 0; i < 140; i++) ring.push([Math.random() * Math.PI * 2, 1.32 + Math.random() * 0.22, Math.random()]);
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    while (arcs.length < 22) {
      const a = pts[(Math.random() * N) | 0], b = pts[(Math.random() * N) | 0], d = Math.acos(Math.max(-1, Math.min(1, dot(a, b))));
      if (d > 0.5 && d < 1.5) arcs.push([a, b, d, Math.random(), Math.random() < 0.4 ? [255, 138, 92] : [167, 139, 250]]);
    }
    let SW = 0, SD = 1, rot = 0, tx = 0, ty = 0, mx = 0, my = 0;
    const size = () => { SD = Math.min(2, devicePixelRatio || 1); const r = sc.getBoundingClientRect(); SW = r.width; sc.width = r.width * SD; sc.height = r.height * SD; };
    size(); addEventListener("resize", size);
    addEventListener("mousemove", (e) => { mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5; });
    const slerp = (a, b, d, t) => {
      const s = Math.sin(d), k1 = Math.sin((1 - t) * d) / s, k2 = Math.sin(t * d) / s, lift = 1 + 0.22 * Math.sin(Math.PI * t);
      return [(a[0] * k1 + b[0] * k2) * lift, (a[1] * k1 + b[1] * k2) * lift, (a[2] * k1 + b[2] * k2) * lift];
    };
    let visible = true;
    new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) requestAnimationFrame(draw); }).observe(sc);
    function draw(now) {
      if (!visible || document.hidden) return;
      const w = sc.width, h = sc.height, R = w * 0.33, cx = w / 2, cy = h / 2;
      sx.clearRect(0, 0, w, h);
      rot += 0.0026 * (1 + boost * 2.5);
      tx += ((0.42 + my * 0.5) - tx) * 0.04; ty += (rot + mx * 0.8 - ty) * 0.08;
      const cY = Math.cos(ty), sY = Math.sin(ty), cX = Math.cos(tx), sX = Math.sin(tx);
      const P = (v) => {
        const x1 = v[0] * cY + v[2] * sY, z1 = -v[0] * sY + v[2] * cY;
        const y2 = v[1] * cX - z1 * sX, z2 = v[1] * sX + z1 * cX;
        const f = 1 / (1.9 - z2 * 0.45);
        return [cx + x1 * R * f * 1.5, cy + y2 * R * f * 1.5, z2];
      };
      // points
      for (const v of pts) {
        const [x, y, z] = P(v), lit = (z + 1) / 2;
        const tw = 0.6 + 0.4 * Math.sin(now / 700 + v[3] * 40);
        const a = (0.12 + lit * lit * 0.95) * tw;
        const warm = Math.max(0, z);
        sx.fillStyle = `rgba(${170 + warm * 85 | 0},${140 + warm * 20 | 0},${250 - warm * 120 | 0},${a})`;
        const s = (0.8 + lit * 1.7) * SD;
        sx.fillRect(x - s / 2, y - s / 2, s, s);
      }
      // arcs with travelling light
      for (const [a, b, d, ph, col] of arcs) {
        const mid = P(slerp(a, b, d, 0.5)); if (mid[2] < -0.35) continue;
        const al = 0.12 + Math.max(0, mid[2]) * 0.4;
        sx.strokeStyle = `rgba(${col[0]},${col[1]},${col[2]},${al})`; sx.lineWidth = 0.8 * SD;
        sx.beginPath();
        for (let t = 0; t <= 1.001; t += 0.05) { const q = P(slerp(a, b, d, t)); t ? sx.lineTo(q[0], q[1]) : sx.moveTo(q[0], q[1]); }
        sx.stroke();
        const t = (now / 2400 + ph) % 1, q = P(slerp(a, b, d, t));
        const g = sx.createRadialGradient(q[0], q[1], 0, q[0], q[1], 5 * SD);
        g.addColorStop(0, `rgba(255,230,210,${0.4 + al * 2})`); g.addColorStop(1, `rgba(${col[0]},${col[1]},${col[2]},0)`);
        sx.fillStyle = g; sx.beginPath(); sx.arc(q[0], q[1], 5 * SD, 0, 7); sx.fill();
      }
      // tilted particle ring
      for (const [ang, rad, ph] of ring) {
        const a2 = ang + now / 9000 * (1 + boost * 2) + ph * 0.2;
        const v = [Math.cos(a2) * rad, Math.sin(a2) * rad * 0.06, Math.sin(a2) * rad];
        const x1 = v[0] * Math.cos(0.3) - v[1] * Math.sin(0.3), y1 = v[0] * Math.sin(0.3) + v[1] * Math.cos(0.3);
        const z = v[2], f = 1 / (1.9 - z * 0.45 * 0.6);
        const x = cx + x1 * R * f * 1.5, y = cy + (y1 * Math.cos(1.25) - z * Math.sin(1.25) * 0.28) * R * f * 1.5 + R * 0.02;
        const lit = (z / rad + 1) / 2;
        sx.fillStyle = `rgba(255,${150 + lit * 60 | 0},${110 + lit * 60 | 0},${0.12 + lit * 0.55})`;
        const s = (0.6 + lit * 1.4) * SD; sx.fillRect(x - s / 2, y - s / 2, s, s);
      }
      requestAnimationFrame(draw);
    }
    requestAnimationFrame(draw);
  }

  /* ---------- dim-light spotlight + card light that follows the cursor ---------- */
  const root = document.documentElement;
  let rafSpot = 0, lx = innerWidth / 2, ly = innerHeight * 0.3;
  addEventListener("pointermove", (e) => {
    lx = e.clientX; ly = e.clientY;
    if (!rafSpot) rafSpot = requestAnimationFrame(() => { rafSpot = 0; root.style.setProperty("--mx", lx + "px"); root.style.setProperty("--my", ly + "px"); });
    const card = e.target.closest?.(".card, .kpi, .run-card, .pipeline, .search");
    if (card) { const r = card.getBoundingClientRect(); card.style.setProperty("--x", e.clientX - r.left + "px"); card.style.setProperty("--y", e.clientY - r.top + "px"); }
  }, { passive: true });

  window.FX = { setStage, typewrite, STAGES };
})();
