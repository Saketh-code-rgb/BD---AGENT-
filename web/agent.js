/* Human Archive BD Agent - "Ask the agent", lead map, number motion.
   Runs entirely in the browser on the leads already loaded (no extra API cost). */
(() => {
  const CITY = {
    delhi: ["delhi", "new delhi"], gurugram: ["gurugram", "gurgaon", "ggn"], noida: ["noida"],
    faridabad: ["faridabad"], ghaziabad: ["ghaziabad"], hyderabad: ["hyderabad", "secunderabad"],
  };
  const CITY_LABEL = { delhi: "Delhi", gurugram: "Gurugram", noida: "Noida", faridabad: "Faridabad", ghaziabad: "Ghaziabad", hyderabad: "Hyderabad" };
  const CENTRES = { Delhi: [28.6139, 77.209], Gurugram: [28.4595, 77.0266], Noida: [28.5355, 77.391],
    Faridabad: [28.4089, 77.3178], Ghaziabad: [28.6692, 77.4538], Hyderabad: [17.385, 78.4867], Secunderabad: [17.4399, 78.4983] };
  const TYPES = [
    [/leather|bag|shoe|cobbler|footwear/, /leather|shoe|bag|footwear/, "leather & shoe repair"],
    [/mobile|phone|smartphone|iphone/, /mobile|phone/, "mobile repair"],
    [/laptop|computer|pc\b|macbook/, /laptop|computer/, "laptop & computer repair"],
    [/electronic|tv\b|television/, /electronic|tv/, "electronics repair"],
    [/appliance|fridge|washing|ac\b|air ?condition/, /appliance|ac |air|refrigerat|washing/, "appliance & AC repair"],
    [/bicycle|cycle/, /bicycle|cycle/, "bicycle repair"],
    [/\bcar\b|auto|garage/, /\bcar\b|auto/, "car service"],
    [/bike|two.?wheeler|motorcycle|scooter/, /bike|two.?wheeler|motorcycle|scooter/, "two-wheeler service"],
    [/laundry|dry.?clean|clean/, /laundry|dry.?clean/, "laundry & dry cleaning"],
    [/watch|clock/, /watch|clock/, "watch repair"],
    [/drone/, /drone/, "drone repair"],
    [/medical|hospital|equipment/, /medical|equipment/, "medical equipment repair"],
  ];
  const SUGGEST = [
    "Top 10 by score", "High priority with a named owner", "Leather & shoe repair", "Chains with 2+ sites in Gurugram",
    "Reachable on LinkedIn", "Who still needs an owner name?", "Most workers", "Summarise this list",
  ];

  const has = (t, words) => words.some((w) => new RegExp(`\\b${w}\\b`).test(t));

  function parse(raw) {
    const t = ` ${raw.toLowerCase().replace(/[“”"?!.]/g, " ")} `;
    const f = [], desc = [];
    let sort = null, limit = null, mode = "filter";
    if (/^\s*(clear|reset|show all|all leads|everything)\s*$/.test(t)) return { clear: true };
    if (/summar|overview|tell me about|explain|insight/.test(t)) mode = "summary";
    if (/how many|count|number of/.test(t)) mode = "count";

    const cities = Object.keys(CITY).filter((k) => has(t, CITY[k]) && !(k === "delhi" && /delhi ncr/.test(t) && !/\bin delhi\b|delhi only|only delhi/.test(t)));
    if (cities.length) { f.push((l) => cities.some((k) => CITY[k].includes(String(l.city).toLowerCase()))); desc.push(`in ${cities.map((k) => CITY_LABEL[k]).join(" or ")}`); }

    const pr = ["high", "medium", "low"].filter((p) => new RegExp(`\\b${p}\\b`).test(t));
    if (pr.length) { f.push((l) => pr.includes(String(l.priority).toLowerCase())); desc.push(`${pr.join("/")} priority`); }

    if (/(no|without|missing|need[s]?|lack)\b.{0,20}\b(owner|contact|name|decision)|ask for (the )?owner|unnamed/.test(t)) {
      f.push((l) => !l.contact?.name); desc.push("no named contact yet");
    } else if (/named|owner|founder|decision.?maker|contact name|with (a )?contact|person/.test(t)) {
      f.push((l) => !!l.contact?.name); desc.push("with a named decision-maker");
    }

    const ch = [["linkedin", /linkedin/], ["whatsapp", /whatsapp/], ["email", /\be-?mail\b(?!ed)/], ["phone", /\bphone\b|\bcall\b/]]
      .filter(([, r]) => r.test(t));
    if (ch.length && !/\bphone repair|mobile phone/.test(t)) {
      const keys = ch.map((c) => c[0]);
      f.push((l) => keys.some((k) => String(l.channel).toLowerCase().includes(k) || (k === "linkedin" && l.contact?.linkedin)));
      desc.push(`reachable by ${keys.join(" or ")}`);
    }

    const ty = TYPES.filter(([q]) => q.test(t));
    if (ty.length) { f.push((l) => ty.some(([, m]) => m.test(String(l.type).toLowerCase() + " " + String(l.name).toLowerCase()))); desc.push(ty.map((x) => x[2]).join(" or ")); }

    if (/chain|branch|multi|sites|outlets|locations/.test(t)) {
      const m = /(\d+)\s*\+?\s*(sites|branches|outlets|locations)/.exec(t); const n = m ? +m[1] : 2;
      f.push((l) => (l.sites || 1) >= n); desc.push(`${n}+ sites`);
    }
    if (/not (yet )?reviewed|to review|unchecked|unreviewed/.test(t)) { f.push((l) => !l.checked); desc.push("not reviewed by you"); }
    else if (/\breviewed|checked by me/.test(t)) { f.push((l) => l.checked); desc.push("reviewed by you"); }
    if (/not (yet )?(e-?mailed|sent|contacted)|unsent/.test(t)) { f.push((l) => !l.email_status); desc.push("not emailed yet"); }
    else if (/\be-?mailed|already sent|contacted/.test(t)) { f.push((l) => !!l.email_status); desc.push("already emailed"); }
    if (/google maps|on maps|maps listing/.test(t)) { f.push((l) => /Google Maps/.test(l.verification)); desc.push("verified on Google Maps"); }
    if (/website/.test(t) && !/no website|without/.test(t)) { f.push((l) => !!l.website); desc.push("with a website"); }

    let m;
    if ((m = /(?:more than|over|above|at least|>=?)\s*(\d+)\s*workers?|(\d+)\s*\+\s*workers?/.exec(t))) { const n = +(m[1] || m[2]); f.push((l) => (+l.workers || 0) >= n); desc.push(`${n}+ workers`); }
    if ((m = /fit\s*(?:score)?\s*(?:over|above|>=?|at least)\s*(\d+)/.exec(t))) { const n = +m[1]; f.push((l) => (l.fit || 0) >= n); desc.push(`fit ≥ ${n}`); }
    if ((m = /score\s*(?:over|above|>=?|at least)\s*(\d+)/.exec(t))) { const n = +m[1]; f.push((l) => (l.score || 0) >= n); desc.push(`score ≥ ${n}`); }

    if (/most workers|biggest|largest|most staff|by workers/.test(t)) { sort = ["workers", -1]; desc.push("sorted by workers"); }
    else if (/best|top|highest|strongest|by score|rank/.test(t)) sort = ["score", -1];
    if ((m = /\b(?:top|best|first|show|give me)\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:best|top|leads)\b/.exec(t))) { limit = +(m[1] || m[2]); if (!sort) sort = ["score", -1]; }
    if (/most workers|biggest|largest/.test(t) && !limit) limit = 10;

    return { f, desc, sort, limit, mode, raw };
  }

  function summary(L) {
    const by = (fn) => Object.entries(L.reduce((m, l) => ((m[fn(l)] = (m[fn(l)] || 0) + 1), m), {})).sort((a, b) => b[1] - a[1]);
    const named = L.filter((l) => l.contact?.name).length;
    const w = L.reduce((a, l) => a + (+l.workers || 0), 0);
    const top = [...L].sort((a, b) => b.score - a.score).slice(0, 3).map((l) => l.name).join(", ");
    return `${L.length} leads across ${by((l) => l.city).map(([c, n]) => `${c} ${n}`).join(", ")}. ` +
      `${L.filter((l) => l.priority === "High").length} are high priority; ${named} have a named decision-maker; about ${w.toLocaleString("en-IN")} hands-on workers in total. ` +
      `Strongest: ${top}. Best first channel: ${by((l) => l.channel)[0]?.[0] || "—"}.`;
  }

  let typing = 0;
  function say(text) {
    const el = document.getElementById("askText"); const id = ++typing;
    const t0 = performance.now();
    const step = () => { if (id !== typing) return; const i = Math.ceil((performance.now() - t0) / 6); el.textContent = text.slice(0, i); if (i < text.length) setTimeout(step, 16); };
    step();
  }

  const API = {
    query(raw) {
      const S = window.S; if (!raw.trim()) return;
      const card = document.getElementById("askCard");
      card.classList.add("thinking"); say("Thinking…");
      setTimeout(() => {
        card.classList.remove("thinking");
        const q = parse(raw);
        if (q.clear) { S.ask = null; window.renderTable(); LeadMap.draw(); say("Showing all leads again."); actions(0); return; }
        if (q.mode === "summary" && !q.f.length) { say(summary(S.leads)); actions(0); return; }
        if (!q.f.length && !q.sort && !q.limit) {
          // free text: fall back to a name / type / contact search
          const s = raw.toLowerCase();
          q.f.push((l) => [l.name, l.type, l.city, l.contact?.name, l.why, (l.tasks || []).join(" ")].join(" ").toLowerCase().includes(s));
          q.desc.push(`matching “${raw}”`);
        }
        S.ask = { pred: (l) => q.f.every((fn) => fn(l)), limit: q.limit, label: q.desc.join(" · ") || (q.limit ? `top ${q.limit}` : "") };
        if (q.sort) S.sort = q.sort;
        S.page = 1; window.renderTable(); LeadMap.draw();
        const rows = window.filtered();
        if (!rows.length) { say(`No leads are ${q.desc.join(", ")}. Try a broader question.`); actions(0); return; }
        const lead = rows[0];
        const head = q.mode === "count" ? `${rows.length} lead${rows.length === 1 ? "" : "s"}` : `Found ${rows.length} lead${rows.length === 1 ? "" : "s"}`;
        const extra = q.mode === "summary" ? ` ${summary(rows)}` :
          ` Top match: ${lead.name} (${lead.city}, score ${Math.round(lead.score)}${lead.contact?.name ? `, contact ${lead.contact.name}` : ""}).`;
        say(`${head}${q.desc.length ? ` — ${q.desc.join(", ")}` : ""}.${extra}`);
        actions(rows.length);
        document.querySelector(".table-card").scrollIntoView({ behavior: "smooth", block: "start" });
      }, 450);
    },
    init() {
      const sugs = document.getElementById("askSugs");
      sugs.innerHTML = SUGGEST.map((s) => `<button type="button" class="sug">${s}</button>`).join("");
      sugs.addEventListener("click", (e) => { const b = e.target.closest(".sug"); if (!b) return; document.getElementById("ask").value = b.textContent; API.query(b.textContent); });
      document.getElementById("askForm").addEventListener("submit", (e) => { e.preventDefault(); API.query(document.getElementById("ask").value); });
      const focus = () => {
        if (window.S.view !== "leads") window.show("leads");
        const c = document.getElementById("askCard"); if (c.closest("#results")?.hidden) return;
        c.scrollIntoView({ behavior: "smooth", block: "center" }); setTimeout(() => document.getElementById("ask").focus(), 350);
      };
      document.getElementById("askBtn").addEventListener("click", focus);
      document.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); focus(); } });
    },
  };

  function actions(n) {
    const box = document.getElementById("askReply");
    box.querySelector(".ask-acts")?.remove();
    if (!window.S.ask) return;
    const d = document.createElement("span"); d.className = "ask-acts";
    d.innerHTML = `${n ? `<button type="button" class="chip" data-a="sel">Select these ${n}</button>` : ""}<button type="button" class="chip" data-a="clr">✕ Clear</button>`;
    d.addEventListener("click", (e) => {
      const a = e.target.dataset.a;
      if (a === "sel") { window.filtered().forEach((l) => window.S.sel.add(l.id)); window.renderTable(); }
      if (a === "clr") { window.S.ask = null; document.getElementById("ask").value = ""; window.renderTable(); LeadMap.draw(); say("Showing all leads again."); d.remove(); }
    });
    box.append(d);
  }

  /* ============================================================ lead map */
  const LeadMap = {
    pts: [], hover: null, t0: 0, raf: 0, visible: false, sweep: 0,
    setup() {
      this.cv = document.getElementById("leadMap"); this.ctx = this.cv.getContext("2d"); this.tip = document.getElementById("mapTip");
      new IntersectionObserver(([e]) => { this.visible = e.isIntersecting; if (this.visible) this.loop(); }).observe(this.cv);
      new ResizeObserver(() => this.layout()).observe(this.cv);
      this.cv.addEventListener("mousemove", (e) => this.onMove(e));
      this.cv.addEventListener("mouseleave", () => { this.hover = null; this.tip.hidden = true; });
      this.cv.addEventListener("click", () => this.hover && window.openDrawer(this.hover.l.id));
    },
    load(leads) {
      const L = leads.filter((l) => l.lat && l.lon);
      document.getElementById("mapCard").hidden = L.length < 2;
      if (L.length < 2) return;
      this.leads = L; this.t0 = performance.now();
      const lats = L.map((l) => l.lat), lons = L.map((l) => l.lon);
      const pad = 0.04;
      this.b = { la0: Math.min(...lats) - pad, la1: Math.max(...lats) + pad, lo0: Math.min(...lons) - pad, lo1: Math.max(...lons) + pad };
      this.maxS = Math.max(...L.map((l) => l.score), 1);
      this.layout();
      const n = L.length;
      document.getElementById("mapSub").textContent = `${n} leads plotted from their verified locations · hover to inspect · click to open`;
    },
    layout() {
      if (!this.leads) return;
      const r = this.cv.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
      this.w = r.width; this.h = r.height; this.cv.width = r.width * dpr; this.cv.height = r.height * dpr;
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const { la0, la1, lo0, lo1 } = this.b, k = Math.cos(((la0 + la1) / 2) * Math.PI / 180);
      const sx = (this.w - 60) / ((lo1 - lo0) * k), sy = (this.h - 60) / (la1 - la0), s = Math.min(sx, sy);
      const ox = (this.w - (lo1 - lo0) * k * s) / 2, oy = (this.h - (la1 - la0) * s) / 2;
      this.proj = (la, lo) => [ox + (lo - lo0) * k * s, oy + (la1 - la) * s];
      this.pts = this.leads.map((l, i) => { const [x, y] = this.proj(l.lat, l.lon); return { l, x, y, i, r: 3 + (l.score / this.maxS) * 6 }; });
      this.cx = this.w / 2; this.cy = this.h / 2;
      // links: each lead to its 2 nearest neighbours
      const links = new Set(); this.links = [];
      for (const p of this.pts) {
        this.pts.filter((q) => q !== p).map((q) => [q, (q.x - p.x) ** 2 + (q.y - p.y) ** 2]).sort((a, b) => a[1] - b[1]).slice(0, 2)
          .forEach(([q]) => { const key = [p.i, q.i].sort().join("-"); if (!links.has(key)) { links.add(key); this.links.push([p, q, Math.random()]); } });
      }
      this.cities = Object.entries(CENTRES).map(([n, [la, lo]]) => [n, ...this.proj(la, lo)])
        .filter(([, x, y]) => x > 20 && x < this.w - 20 && y > 20 && y < this.h - 20);
      this.draw();
    },
    match(l) { const S = window.S; return (!S.ask || S.ask.pred(l)) && (!S.prio || (S.prio === "unchecked" ? !l.checked : l.priority === S.prio)); },
    loop() {
      cancelAnimationFrame(this.raf);
      const tick = () => { if (!this.visible || document.hidden) return; this.draw(); this.raf = requestAnimationFrame(tick); };
      this.raf = requestAnimationFrame(tick);
    },
    draw() {
      const c = this.ctx; if (!c || !this.pts.length) return;
      const now = performance.now(), age = (now - this.t0) / 1000, w = this.w, h = this.h;
      c.clearRect(0, 0, w, h);
      // dotted backdrop
      c.fillStyle = "rgba(255,255,255,.05)";
      for (let x = 12; x < w; x += 22) for (let y = 12; y < h; y += 22) c.fillRect(x, y, 1.2, 1.2);
      // radar sweep
      this.sweep = (now / 4200) % 1; const ang = this.sweep * Math.PI * 2, R = Math.hypot(w, h) / 2;
      const g = c.createConicGradient ? c.createConicGradient(ang - 0.9, this.cx, this.cy) : null;
      if (g) {
        g.addColorStop(0, "rgba(124,196,255,0)"); g.addColorStop(0.14, "rgba(124,196,255,.10)"); g.addColorStop(0.145, "rgba(124,196,255,0)");
        c.fillStyle = g; c.beginPath(); c.arc(this.cx, this.cy, R, 0, Math.PI * 2); c.fill();
      }
      c.strokeStyle = "rgba(124,196,255,.07)"; c.lineWidth = 1;
      for (const rr of [0.18, 0.36, 0.54]) { c.beginPath(); c.arc(this.cx, this.cy, R * rr * 1.4, 0, Math.PI * 2); c.stroke(); }
      // city labels
      c.font = "600 11px Inter, Segoe UI, sans-serif"; c.textAlign = "center";
      for (const [n, x, y] of this.cities) {
        c.fillStyle = "rgba(255,255,255,.05)"; c.beginPath(); c.arc(x, y, 34, 0, Math.PI * 2); c.fill();
        c.fillStyle = "rgba(220,225,240,.5)"; c.fillText(n.toUpperCase(), x, y - 42);
      }
      // links with travelling pulses
      for (const [p, q, ph] of this.links) {
        const on = this.match(p.l) && this.match(q.l);
        const a = Math.min(1, age * 1.5);
        c.strokeStyle = on ? `rgba(167,139,250,${0.16 * a})` : "rgba(255,255,255,.025)";
        c.beginPath(); c.moveTo(p.x, p.y); c.lineTo(q.x, q.y); c.stroke();
        if (on) {
          const t = (now / 2600 + ph) % 1, x = p.x + (q.x - p.x) * t, y = p.y + (q.y - p.y) * t;
          c.fillStyle = "rgba(124,196,255,.8)"; c.beginPath(); c.arc(x, y, 1.3, 0, Math.PI * 2); c.fill();
        }
      }
      // leads
      const labels = [];
      const col = { High: [255, 91, 74], Medium: [255, 200, 87], Low: [138, 143, 163] };
      for (const p of this.pts) {
        const appear = Math.min(1, Math.max(0, age * 2.2 - p.i * 0.03)); if (!appear) continue;
        const on = this.match(p.l), [r, g2, b] = col[p.l.priority] || col.Low;
        let pa = Math.atan2(p.y - this.cy, p.x - this.cx); if (pa < 0) pa += Math.PI * 2;
        let d = ang - pa; if (d < 0) d += Math.PI * 2;
        const lit = on && d < 0.5 ? 1 - d / 0.5 : 0;
        const rad = p.r * (0.4 + 0.6 * easeOut(appear)) * (this.hover === p ? 1.5 : 1);
        c.globalAlpha = on ? 1 : 0.14;
        const glow = c.createRadialGradient(p.x, p.y, 0, p.x, p.y, rad * (3.2 + lit * 2));
        glow.addColorStop(0, `rgba(${r},${g2},${b},${0.45 + lit * 0.4})`); glow.addColorStop(1, `rgba(${r},${g2},${b},0)`);
        c.fillStyle = glow; c.beginPath(); c.arc(p.x, p.y, rad * (3.2 + lit * 2), 0, Math.PI * 2); c.fill();
        c.fillStyle = `rgb(${r},${g2},${b})`; c.beginPath(); c.arc(p.x, p.y, rad, 0, Math.PI * 2); c.fill();
        c.fillStyle = "rgba(255,255,255,.85)"; c.beginPath(); c.arc(p.x - rad * 0.3, p.y - rad * 0.3, rad * 0.32, 0, Math.PI * 2); c.fill();
        if (p.l.rank <= 3 && on) {
          const k = (now / 1600 + p.i * 0.2) % 1;
          c.strokeStyle = `rgba(${r},${g2},${b},${1 - k})`; c.lineWidth = 1.5;
          c.beginPath(); c.arc(p.x, p.y, rad + 4 + k * 16, 0, Math.PI * 2); c.stroke();
          labels.push([p, rad]);
        }
        c.globalAlpha = 1;
      }
      // top-3 labels on dark pills, drawn last so nothing covers them
      c.font = "700 11px Inter, Segoe UI, sans-serif"; c.textAlign = "left";
      for (const [p, rad] of labels) {
        const txt = `#${p.l.rank} ${p.l.name}`, tw = c.measureText(txt).width;
        let x = p.x + rad + 10; if (x + tw + 14 > w) x = p.x - rad - 10 - tw - 14;
        const y = p.y - 10;
        c.fillStyle = "rgba(10,11,18,.85)"; c.strokeStyle = "rgba(255,255,255,.18)"; c.lineWidth = 1;
        c.beginPath(); c.roundRect ? c.roundRect(x, y, tw + 14, 20, 10) : c.rect(x, y, tw + 14, 20); c.fill(); c.stroke();
        c.fillStyle = "#fff"; c.fillText(txt, x + 7, y + 14);
      }
    },
    onMove(e) {
      const r = this.cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      let best = null, bd = 18 ** 2;
      for (const p of this.pts) { const d = (p.x - x) ** 2 + (p.y - y) ** 2; if (d < bd) { bd = d; best = p; } }
      this.hover = best; this.cv.style.cursor = best ? "pointer" : "default";
      if (!best) { this.tip.hidden = true; return; }
      const l = best.l, esc = window.esc;
      this.tip.innerHTML = `<b>#${l.rank} ${esc(l.name)}</b><span>${esc(l.type)}</span>
        <div><span class="prio ${esc(l.priority)}">${esc(l.priority)}</span> <em>score ${Math.round(l.score)}</em> <em>~${esc(l.workers)} workers</em></div>
        <small>${l.contact?.name ? `☺ ${esc(l.contact.name)}` : "Ask for owner"} · ${esc(l.city)}</small>`;
      this.tip.hidden = false;
      const tx = Math.min(best.x + 16, this.w - 250), ty = best.y + 14 > this.h - 110 ? best.y - 110 : best.y + 14;
      this.tip.style.transform = `translate(${tx}px, ${ty}px)`;
    },
  };
  const easeOut = (t) => 1 - (1 - t) ** 3;

  /* ============================================================ number motion */
  function countUp(root) {
    root.querySelectorAll("b").forEach((b) => {
      const m = /^([^\d]*)([\d,.]+)(.*)$/.exec(b.textContent.trim()); if (!m) return;
      const [, pre, num, post] = m, val = parseFloat(num.replace(/,/g, "")), dec = (num.split(".")[1] || "").length;
      if (!isFinite(val)) return;
      const t0 = performance.now(), dur = 1100;
      const step = (t) => {
        const k = easeOut(Math.min(1, (t - t0) / dur)), v = val * k;
        b.textContent = pre + (dec ? v.toFixed(dec) : Math.round(v).toLocaleString("en-IN")) + post;
        if (k < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  }

  window.AGENT = { ...API, map: LeadMap, countUp, parse };
  API.init(); LeadMap.setup();  // script sits at the end of <body>, so the DOM is ready
})();
