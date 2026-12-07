/* Human Archive BD Agent - web app */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "");
const fmt = (n) => (n == null || n === "" ? "—" : Number(n).toLocaleString("en-IN"));
const when = (t) => String(t || "").replace("T", " ").slice(0, 16);
const ICON = {
  mail: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></svg>',
  dm: '<svg viewBox="0 0 24 24"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="m5 12 5 5 9-10"/></svg>',
  globe: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
  pin: '<svg viewBox="0 0 24 24"><path d="M12 21s-7-6.2-7-12a7 7 0 1 1 14 0c0 5.8-7 12-7 12z"/><circle cx="12" cy="9" r="2.5"/></svg>',
  phone: '<svg viewBox="0 0 24 24"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/></svg>',
  src: '<svg viewBox="0 0 24 24"><path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/></svg>',
};
const CHECK_LABELS = {
  source_record: "Source record exists", website_resolves: "Website loads", name_on_website: "Name on website",
  phone_on_website: "Phone on website", maps_listing_live: "Google Maps listing live",
  maps_phone_match: "Maps phone matches", contact_channel: "Has phone or email",
};
const CHECK_SHORT = { source_record: "Source", website_resolves: "Site", name_on_website: "Name", phone_on_website: "Phone",
  maps_listing_live: "Maps", maps_phone_match: "Maps ☎", contact_channel: "Contact" };

const S = {
  meta: null, view: "leads", industry: "", city: "", leads: [], summary: {}, q: "", prio: "", sort: ["rank", 1],
  page: 1, size: 25, open: null, tab: "overview", polling: null, t0: 0, sel: new Set(), audit: [], auditF: "", seen: 0, ask: null,
};
window.S = S; window.esc = esc;  // shared with agent.js
const hue = (s) => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
const mono = (n) => String(n).replace(/[^A-Za-z0-9 ]/g, "").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "•";

/* Hosted demo (window.STATIC): the same app served as static files with the agent's real
   output baked in. Browsing works; searching and sending run on the agent itself. */
const STATIC_MSG = "This is the hosted demo of the agent's real output. Searching and sending run on the agent itself (it needs my API keys and logins) - see the demo video and the GitHub repo.";
async function staticApi(path, opts) {
  if (opts.method && opts.method !== "GET") throw new Error(STATIC_MSG);
  const u = new URL(path, location.href);
  const ep = u.pathname.split("/api/")[1] || "";
  const city = u.searchParams.get("city"), ind = u.searchParams.get("industry");
  const ok = (!city || city === window.STATIC.city) && (!ind || ind === window.STATIC.industry);
  if (ep === "run/status") return { running: false };
  if ((ep === "leads" || ep === "verification") && !ok) return ep === "leads" ? { leads: [], summary: {} } : { rows: [] };
  const file = { meta: "meta", health: "health", runs: "runs", outreach: "outreach", leads: "leads", verification: "verification" }[ep];
  if (!file) throw new Error(STATIC_MSG);
  const r = await fetch(`data/${file}.json`); return r.json();
}
/* Hosted demo: swap the search form for clear actions and show what runs where. */
function staticMode(pill) {
  const C = window.STATIC;
  pill.className = "pill demo"; pill.innerHTML = "<i></i> READ-ONLY DEMO";
  const links = [
    C.video && ["▶ Demo video", C.video, "primary"],
    C.github && ["GitHub code", C.github, ""],
    C.sheet_url && ["Google Sheet", C.sheet_url, ""],
  ].filter(Boolean);
  const a = ([t, h, k]) => `<a class="ghost ${k}" href="${esc(h)}" target="_blank" rel="noopener">${esc(t)}</a>`;
  const form = $("#searchForm");
  form.hidden = true;
  form.insertAdjacentHTML("afterend", `<div class="static-cta">
      <button class="primary" type="button" id="ctaExplore">Explore the 50 leads <span>↓</span></button>
      <button class="ghost" type="button" id="ctaWhy">Why can't I search here?</button>
      ${links.map(a).join("")}
    </div>`);
  $("#ctaExplore").onclick = () => $("#results").scrollIntoView({ behavior: "smooth" });
  $("#ctaWhy").onclick = () => $("#demoInfo").scrollIntoView({ behavior: "smooth", block: "start" });
  $("#demoInfo").hidden = false;
  $("#diLinks").innerHTML = links.map(a).join("");
}
const STATIC_ETA = "Live search needs API keys and runs for about 34 minutes, so it runs on the agent, not on this website.";
async function api(path, opts = {}) {
  if (window.STATIC) return staticApi(path, opts);
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}
const qs = () => `city=${encodeURIComponent(S.city)}&industry=${encodeURIComponent(S.industry)}`;
const body = (o = {}) => ({ city: S.city, industry: S.industry, ...o });
function toast(msg, kind = "ok") {
  const t = document.createElement("div");
  t.className = `toast ${kind}`;
  t.textContent = msg;
  $("#toasts").append(t);
  setTimeout(() => t.remove(), kind === "err" ? 8000 : 4500);
}

/* ================================================================ init */
async function init() {
  S.meta = await api("/api/meta");
  const pill = $("#modePill");
  if (S.meta.live) { pill.className = "pill live"; pill.innerHTML = "<i></i> LIVE SENDING ON"; }
  else pill.innerHTML = `<i></i> TEST MODE · emails → ${esc(S.meta.test_email || "not set")}`;
  if (window.STATIC) staticMode(pill);

  const ind = $("#industry");
  for (const i of S.meta.industries) ind.append(new Option(i.label, i.label));
  ind.value = localStorage.getItem("ha_ind") || S.meta.default_industry;
  if (!ind.value) ind.value = S.meta.default_industry;

  const sel = $("#city");
  for (const m of S.meta.markets) {
    const g = document.createElement("optgroup"); g.label = m.label;
    g.append(new Option(m.cities.length > 1 ? `${m.label} (all ${m.cities.length} cities)` : m.label, m.label));
    if (m.cities.length > 1) for (const c of m.cities) g.append(new Option(c, c));
    sel.append(g);
  }
  const og = document.createElement("optgroup"); og.label = "Elsewhere";
  og.append(new Option("Other city…", "__other")); sel.append(og);
  const last = localStorage.getItem("ha_city");
  if (last && [...sel.options].some((o) => o.value === last)) sel.value = last;

  ind.addEventListener("change", onContext);
  sel.addEventListener("change", onContext);
  $("#cityOther").addEventListener("change", onContext);
  const sync = (v) => { $("#count").value = v; $("#countRange").value = v; $("#countRange").style.setProperty("--p", `${(v - 1) / 49 * 100}%`); eta(); };
  $("#countRange").addEventListener("input", (e) => sync(e.target.value));
  $("#count").addEventListener("input", (e) => sync(Math.max(1, Math.min(50, +e.target.value || 1))));
  sync(10);
  $("#searchForm").addEventListener("submit", startRun);
  $("#stopBtn").addEventListener("click", stopRun);
  $("#q").addEventListener("input", (e) => { S.q = e.target.value.toLowerCase(); S.page = 1; renderTable(); });
  $$("#prioChips .chip").forEach((b) => b.addEventListener("click", () => {
    $$("#prioChips .chip").forEach((x) => x.classList.toggle("on", x === b)); S.prio = b.dataset.p; S.page = 1; renderTable();
  }));
  $("#pageSize").addEventListener("change", (e) => { S.size = +e.target.value; S.page = 1; renderTable(); });
  $$("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
    const k = th.dataset.sort; S.sort = [k, S.sort[0] === k ? -S.sort[1] : (k === "score" || k === "workers" ? -1 : 1)]; renderTable();
  }));
  $("#prev").onclick = () => { S.page--; renderTable(); };
  $("#next").onclick = () => { S.page++; renderTable(); };
  $("#selAll").addEventListener("change", (e) => { pageRows().forEach((l) => e.target.checked ? S.sel.add(l.id) : S.sel.delete(l.id)); renderTable(); });
  $("#bulkClear").onclick = () => { S.sel.clear(); renderTable(); };
  $("#bulkSend").onclick = bulkSend;
  $("#bulkCheck").onclick = bulkCheck;
  $("#gsBtn").onclick = googleSheet;
  $$("#auditChips .chip").forEach((b) => b.addEventListener("click", () => {
    $$("#auditChips .chip").forEach((x) => x.classList.toggle("on", x === b)); S.auditF = b.dataset.a; renderAudit();
  }));
  $("#audit").addEventListener("toggle", (e) => e.target.open && loadAudit());
  $("#dClose").onclick = closeDrawer; $("#scrim").onclick = closeDrawer;
  $("#dPrev").onclick = () => stepDrawer(-1); $("#dNext").onclick = () => stepDrawer(1);
  document.addEventListener("keydown", (e) => {
    if (!S.open || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) { if (e.key === "Escape") closeDrawer(); return; }
    if (e.key === "Escape") closeDrawer();
    if (e.key === "ArrowRight") stepDrawer(1);
    if (e.key === "ArrowLeft") stepDrawer(-1);
  });
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => { S.tab = b.dataset.t; renderDrawer(); }));
  $("#dChecked").addEventListener("change", onChecked);
  $("#followBtn").addEventListener("click", followups);
  $("#deepBtn").addEventListener("click", () => loadSettings(true));
  $$("#nav button").forEach((b) => b.addEventListener("click", () => show(b.dataset.v)));
  $("#jobPill").addEventListener("click", () => { show("leads"); $("#live").scrollIntoView({ behavior: "smooth" }); });

  onContext();
  loadSettings(false);
  refreshOutBadge();
  const st = await api("/api/run/status");
  if (st.running) { adopt(st); showLive(st); poll(); }
  const v = location.hash.slice(1); if (["outreach", "runs", "settings"].includes(v)) show(v);
}

function show(v) {
  S.view = v; location.hash = v === "leads" ? "" : v;
  $$("#nav button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
  $$(".view").forEach((el) => (el.hidden = el.id !== `view-${v}`));
  window.scrollTo({ top: 0 });
  if (v === "outreach") loadOutreach();
  if (v === "runs") loadRuns();
  if (v === "settings") loadSettings(false);
}

function currentCity() { const v = $("#city").value; return v === "__other" ? $("#cityOther").value.trim() : v; }
function onContext() {
  $("#cityOther").hidden = $("#city").value !== "__other";
  S.industry = $("#industry").value;
  $("#industryLbl").textContent = S.industry;
  localStorage.setItem("ha_ind", S.industry);
  const c = currentCity();
  if (c) { localStorage.setItem("ha_city", $("#city").value); loadLeads(c); }
}
function selectContext(industry, city) {
  if (industry) $("#industry").value = industry;
  const sel = $("#city");
  if ([...sel.options].some((o) => o.value === city)) sel.value = city;
  else { sel.value = "__other"; $("#cityOther").value = city; $("#cityOther").hidden = false; }
  S.industry = $("#industry").value; $("#industryLbl").textContent = S.industry;
}
function eta() {
  const n = +$("#count").value;
  const m = S.meta?.markets.find((x) => x.label === $("#city").value);
  const cities = m ? m.cities.length : 1;
  const lo = Math.round(3 * cities + n * 0.4), hi = Math.round(7 * cities + n * 0.8);
  $("#eta").textContent = window.STATIC ? STATIC_ETA : `About ${lo}–${hi} minutes · nothing is sent while searching · checked businesses are cached, so re-runs are fast`;
}

/* ================================================================ leads */
async function loadLeads(city) {
  S.city = city; S.page = 1; S.sel.clear(); S.ask = null; S.audit = []; $("#audit").open = false; eta();
  try {
    const d = await api(`/api/leads?${qs()}`);
    S.leads = d.leads; S.summary = d.summary || {};
    render();
  } catch (e) { toast(e.message, "err"); }
}
async function refresh() {
  const d = await api(`/api/leads?${qs()}`);
  S.leads = d.leads; S.summary = d.summary || {};
  render(false); if (S.open) renderDrawer();
}
function render(animate = true) {
  const has = S.leads.length > 0;
  $("#results").hidden = !has;
  $("#empty").hidden = has || !$("#live").hidden;
  if (!has) return;
  const s = S.summary;
  $("#resTitle").textContent = `${S.leads.length} leads · ${S.city}`;
  $("#resMeta").textContent = `${s.industry || S.industry} · ${(s.cities || []).join(", ")} · updated ${when(s.time)}`;
  const dl = (k) => window.STATIC ? `data/${k}.${k === "report" ? "md" : "csv"}` : `/api/download?${qs()}&kind=${k}`;
  $("#dlSheet").href = dl("sheet"); $("#dlVer").href = dl("verification");
  $("#dlTrk").href = dl("tracker"); $("#dlRep").href = dl("report");
  if (window.STATIC) $$("#dlSheet,#dlVer,#dlTrk,#dlRep").forEach((a) => a.setAttribute("download", ""));
  const rv = S.leads.filter((l) => l.checked).length;
  $("#revTxt").textContent = `${rv}/${S.leads.length}`;
  $("#revBar").style.width = `${(rv / S.leads.length) * 100}%`;
  renderKpis();
  if (animate) { renderInsights(); renderFunnel(); window.AGENT?.countUp($("#kpis")); }
  window.AGENT?.map.load(S.leads);
  renderMix(); renderTable();
}
function renderKpis() {
  const s = S.summary, L = S.leads;
  const named = L.filter((l) => l.contact?.name).length;
  const cost = s.estimated_cost_usd?.total_usd ?? 0;
  const k = [
    ["Places scanned", fmt(s.raw_places), `${fmt(s.candidates)} unique`, "var(--sky)"],
    ["Verified", fmt(s.verified), `${fmt(s.dropped)} dropped`, "var(--mint)"],
    ["Ranked leads", fmt(L.length), `${L.filter((l) => l.priority === "High").length} high priority`, "var(--rec)"],
    ["Decision-makers", fmt(named), "named, with source", "var(--violet)"],
    ["Run time", s.seconds_total ? `${Math.max(1, Math.round(s.seconds_total / 60))}m` : "—",
      s.reused_from_cache ? `${fmt(s.llm_assessed)} new · ${s.reused_from_cache} cached` : `${fmt(s.llm_assessed)} LLM checks`, "var(--amber)"],
    ["Cost", `$${cost.toFixed(2)}`, `$${(s.cost_per_lead_usd ?? 0).toFixed(2)} per lead`, "#e879f9"],
  ];
  $("#kpis").innerHTML = k.map(([a, b, c, col], i) =>
    `<div class="kpi" style="--c:${col};animation-delay:${i * 50}ms"><span>${a}</span><b>${esc(b)}</b><small>${esc(c)}</small></div>`).join("");
}
function renderInsights() {
  const L = S.leads, s = S.summary;
  if (!L.length) return;
  const top = L[0];
  const avgFit = Math.round(L.reduce((a, l) => a + (l.fit || 0), 0) / L.length);
  const ver = L.filter((l) => /^Verified/.test(l.verification)).length;
  const maps = L.filter((l) => /Google Maps/.test(l.verification)).length;
  const named = L.filter((l) => l.contact?.name).length;
  const byCity = L.reduce((m, l) => ((m[l.city] = (m[l.city] || 0) + 1), m), {});
  const bestCity = Object.entries(byCity).sort((a, b) => b[1] - a[1])[0];
  const cats = L.reduce((m, l) => { const k = (l.type || "").split(/ and | & |,/)[0].trim(); m[k] = (m[k] || 0) + 1; return m; }, {});
  const topCat = Object.entries(cats).sort((a, b) => b[1] - a[1])[0];
  const workers = L.reduce((a, l) => a + (+l.workers || 0), 0);
  const chain = L.filter((l) => l.sites > 1).sort((a, b) => b.sites - a.sites)[0];
  const chans = Object.entries(L.reduce((m, l) => ((m[l.channel] = (m[l.channel] || 0) + 1), m), {}));
  const items = [
    ["★", `Best target: ${top.name} (${top.city}) — fit ${top.fit}/100, score ${Math.round(top.score)}.`],
    ["✓", `${ver} of ${L.length} leads independently verified${maps ? `, ${maps} with a live Google Maps listing` : ""}; ${s.dropped ?? 0} unverifiable businesses dropped.`],
    ["◎", `Average fit ${avgFit}/100 · about ${workers.toLocaleString("en-IN")} hands-on workers across the list.`],
    ["⌖", `${bestCity[0]} has the most leads (${bestCity[1]}); most common type: ${topCat[0]} (${topCat[1]}).`],
    ["☺", `${named} leads have a named decision-maker with a source link${named < L.length ? `; ${L.length - named} flagged to ask for the owner` : ""}.`],
    chain ? ["▲", `Largest chain: ${chain.name} with ${chain.sites} sites — one deal covers many workers.`]
      : ["➤", `First channel mix: ${chans.map(([k, v]) => `${k} ${v}`).join(" · ")}.`],
  ];
  $("#insights").innerHTML = items.map(([k, t]) => `<div class="ins"><span class="k">${k}</span><span class="t">${esc(t)}</span></div>`).join("");
  if (window.FX) FX.typewrite($$("#insights .t"));
}
function renderFunnel() {
  const s = S.summary;
  const rows = [
    ["Places found", s.raw_places, "#7cc4ff", "#4c6fff"], ["Unique candidates", s.candidates, "#7cc4ff", "#a78bfa"],
    ["Checked", s.checked, "#a78bfa", "#e879f9"], ["Verified", s.verified, "#5ef2b8", "#2dd4bf"],
    ["Good fit", s.good_fit, "#ffc857", "#ff8a5c"], ["Final ranked", s.final_leads, "#ff8a5c", "#ff5b4a"],
  ];
  const max = Math.max(...rows.map((r) => r[1] || 0), 1);
  $("#funnel").innerHTML = rows.map(([l, v, a, b]) =>
    `<div class="f-row"><span>${l}</span><div class="f-track"><i style="--c1:${a};--c2:${b}" data-w="${Math.max(1.5, Math.sqrt((v || 0) / max) * 100)}"></i></div><b>${fmt(v)}</b></div>`).join("");
  requestAnimationFrame(() => setTimeout(() => $$("#funnel i").forEach((i) => (i.style.width = i.dataset.w + "%")), 30));
}
function renderMix() {
  const L = S.leads, n = L.length;
  const by = (f) => L.reduce((m, l) => ((m[f(l)] = (m[f(l)] || 0) + 1), m), {});
  const p = by((l) => l.priority);
  const cols = { High: "#ff5b4a", Medium: "#ffc857", Low: "#5d6275" };
  let acc = 0;
  const stops = ["High", "Medium", "Low"].map((k) => { const a = acc; acc += (p[k] || 0) / n * 360; return `${cols[k]} ${a}deg ${acc}deg`; }).join(",");
  const ch = Object.entries(by((l) => l.channel)).sort((a, b) => b[1] - a[1]);
  $("#mix").innerHTML = `<div class="donut" data-n="${n}" style="background:conic-gradient(${stops})"></div>
    <div class="legend">${["High", "Medium", "Low"].map((k) => `<div><span><i style="background:${cols[k]}"></i>${k}</span><b>${p[k] || 0}</b></div>`).join("")}
    <hr>${ch.map(([k, v]) => `<div><span class="muted">${esc(k)}</span><b>${v}</b></div>`).join("")}</div>`;
}

/* ---------------- table */
function filtered() {
  const [k, d] = S.sort;
  const pr = { High: 0, Medium: 1, Low: 2 };
  let base = S.leads.filter((l) => !S.ask || S.ask.pred(l));
  if (S.ask?.limit) base = [...base].sort((a, b) => b.score - a.score).slice(0, S.ask.limit);
  return base
    .filter((l) => !S.prio || (S.prio === "unchecked" ? !l.checked : l.priority === S.prio))
    .filter((l) => !S.q || [l.name, l.type, l.city, l.contact?.name, l.channel, l.phone].join(" ").toLowerCase().includes(S.q))
    .sort((a, b) => {
      let x = a[k], y = b[k];
      if (k === "priority") { x = pr[x]; y = pr[y]; }
      return (typeof x === "string" ? x.localeCompare(y) : (x ?? 0) - (y ?? 0)) * d;
    });
}
function pageRows() { const r = filtered(); const st = (S.page - 1) * S.size; return r.slice(st, st + S.size); }
function renderTable() {
  const rows = filtered();
  const pages = Math.max(1, Math.ceil(rows.length / S.size));
  S.page = Math.min(Math.max(1, S.page), pages);
  const start = (S.page - 1) * S.size, view = rows.slice(start, start + S.size);
  const maxScore = Math.max(...S.leads.map((l) => l.score), 1);
  $$("th[data-sort]").forEach((th) => th.className = th.dataset.sort === S.sort[0] ? (S.sort[1] > 0 ? "asc" : "desc") : "");
  $("#rows").innerHTML = view.map((l, i) => {
    const who = l.contact?.name ? `${esc(l.contact.name)}${l.contact.title ? ` <span class="muted">· ${esc(l.contact.title)}</span>` : ""}` : "";
    return `<tr data-id="${esc(l.id)}" class="${S.sel.has(l.id) ? "sel" : ""}" style="animation-delay:${i * 15}ms">
      <td class="cbx"><input type="checkbox" data-cb="${esc(l.id)}" ${S.sel.has(l.id) ? "checked" : ""} aria-label="Select"></td>
      <td class="rank ${l.rank <= 3 ? "rank-top" : ""}">${String(l.rank).padStart(2, "0")}</td>
      <td class="biz"><div class="bizrow"><span class="mono" style="--h:${hue(l.name)}">${esc(mono(l.name))}</span><div><b>${esc(l.name)}</b><small>${esc(l.type)}</small></div></div></td>
      <td>${esc(l.city)}<br><small class="muted">${l.sites} site${l.sites > 1 ? "s" : ""}</small></td>
      <td>~${esc(l.workers)}</td>
      <td><div class="score"><div class="track"><i style="width:${(l.score / maxScore) * 100}%"></i></div><b>${Math.round(l.score)}</b></div></td>
      <td><span class="prio ${esc(l.priority)}">${esc(l.priority)}</span></td>
      <td><div class="who ${who ? "" : "none"}">${who || "Ask for owner"}</div></td>
      <td><span class="chan ${esc(l.channel.split(" ")[0])}" title="${esc(l.channel)}">${esc(l.channel.replace("Email (company inbox)", "Inbox"))}</span></td>
      <td><div class="st">
        <span class="${l.checked ? "on" : ""}" title="${l.checked ? "Checked by you" : "Not reviewed yet"}">${ICON.check}</span>
        <span class="${l.email_status ? "on" : ""}" title="${l.email_status ? "Email: " + esc(l.email_status.status) : "Email not sent"}">${ICON.mail}</span>
        <span class="${l.dm_status?.status === "sent" ? "on" : ""}" title="${l.dm_status ? "DM: " + esc(l.dm_status.status) : "DM not sent"}">${ICON.dm}</span>
      </div></td></tr>`;
  }).join("") || `<tr><td colspan="10" class="muted" style="text-align:center;padding:40px">No leads match.</td></tr>`;
  $$("#rows tr[data-id]").forEach((tr) => tr.addEventListener("click", (e) => { if (!e.target.closest(".cbx")) openDrawer(tr.dataset.id); }));
  $$("#rows input[data-cb]").forEach((cb) => cb.addEventListener("change", () => {
    cb.checked ? S.sel.add(cb.dataset.cb) : S.sel.delete(cb.dataset.cb); cb.closest("tr").classList.toggle("sel", cb.checked); bulkUi();
  }));
  $("#selAll").checked = view.length > 0 && view.every((l) => S.sel.has(l.id));
  $("#pageInfo").innerHTML = (rows.length ? `Showing ${start + 1}–${Math.min(start + S.size, rows.length)} of ${rows.length}` : "") +
    (S.ask ? ` <span class="askchip">✦ ${esc(S.ask.label || "agent filter")}</span>` : "");
  $("#prev").disabled = S.page <= 1; $("#next").disabled = S.page >= pages;
  const nums = [];
  for (let p = 1; p <= pages; p++) if (p === 1 || p === pages || Math.abs(p - S.page) <= 1) nums.push(p); else if (nums.at(-1) !== "…") nums.push("…");
  $("#pageNums").innerHTML = nums.map((p) => p === "…" ? `<span class="muted">…</span>` : `<button class="pnum ${p === S.page ? "on" : ""}" data-p="${p}">${p}</button>`).join("");
  $$("#pageNums .pnum").forEach((b) => b.onclick = () => { S.page = +b.dataset.p; renderTable(); });
  bulkUi();
}
function bulkUi() {
  const n = S.sel.size;
  $("#bulkbar").hidden = n === 0;
  $("#bulkCount").textContent = `${n} selected`;
  const unsent = S.leads.filter((l) => S.sel.has(l.id) && !l.email_status).length;
  $("#bulkNote").textContent = unsent < n ? `${n - unsent} already emailed (skipped)` : `test emails go to ${S.meta.test_email}`;
}
async function bulkSend() {
  const ids = S.leads.filter((l) => S.sel.has(l.id) && !l.email_status && l.messages?.email).map((l) => l.id);
  if (!ids.length) return toast("Nothing to send — the selected leads were already emailed.", "err");
  const b = $("#bulkSend"); b.disabled = true; b.textContent = `Sending ${ids.length}…`;
  try {
    const r = await api("/api/send_bulk", { method: "POST", body: body({ lead_ids: ids }) });
    const ok = r.results.filter((x) => x.ok).length, bad = r.results.filter((x) => !x.ok);
    toast(`${ok} test email${ok === 1 ? "" : "s"} sent to ${S.meta.test_email}${bad.length ? `\n${bad.length} skipped: ${bad[0].error}` : ""}`, bad.length && !ok ? "err" : "ok");
    S.sel.clear(); await refresh(); refreshOutBadge();
  } catch (e) { toast(e.message, "err"); }
  b.disabled = false; b.textContent = "✉ Send test emails";
}
async function bulkCheck() {
  const ids = [...S.sel];
  for (const id of ids) await api("/api/check", { method: "POST", body: body({ lead_id: id, checked: true }) }).catch(() => {});
  toast(`${ids.length} lead${ids.length === 1 ? "" : "s"} marked as reviewed`);
  S.sel.clear(); refresh();
}
async function googleSheet() {
  if (window.STATIC?.sheet_url) return window.open(window.STATIC.sheet_url, "_blank", "noopener");
  const b = $("#gsBtn"); b.disabled = true;
  try { const r = await api("/api/google_sheet", { method: "POST", body: body() }); toast("Google Sheet updated"); window.open(r.url, "_blank", "noopener"); }
  catch (e) { toast(e.message, "err"); }
  b.disabled = false;
}

/* ---------------- verification audit */
async function loadAudit() {
  if (S.audit.length) return renderAudit();
  try { S.audit = (await api(`/api/verification?${qs()}`)).rows; renderAudit(); } catch (e) { toast(e.message, "err"); }
}
function renderAudit() {
  const checks = S.meta.checks;
  const kept = S.audit.filter((r) => r.result === "KEPT").length;
  $("#auditSum").textContent = `${S.audit.length} businesses checked · ${kept} kept · ${S.audit.length - kept} dropped`;
  $("#auditHead").innerHTML = `<tr><th>Business</th><th>City</th>${checks.map((c) => `<th title="${CHECK_LABELS[c]}">${CHECK_SHORT[c]}</th>`).join("")}<th>Result</th><th>Reason / status</th></tr>`;
  const rows = S.audit.filter((r) => !S.auditF || r.result === S.auditF);
  $("#auditRows").innerHTML = rows.map((r) => `<tr>
      <td><b>${esc(r.company)}</b>${r.in_final_list === "Yes" ? ' <span class="tag ok sm">in list</span>' : ""}<br>${safeUrl(r.source_url.split(" ; ")[0]) ? `<a class="srclink" href="${esc(r.source_url.split(" ; ")[0])}" target="_blank" rel="noopener">source ↗</a>` : ""}</td>
      <td>${esc(r.city)}</td>
      ${checks.map((c) => { const v = r[c] || "N/A"; return `<td><i class="pf ${v === "N/A" ? "NA" : v}">${v === "N/A" ? "–" : v === "PASS" ? "✓" : "✕"}</i></td>`; }).join("")}
      <td><span class="tag ${r.result === "KEPT" ? "ok" : "warn"}">${esc(r.result)}</span></td>
      <td class="muted small">${esc(r.status)}${r.notes ? ` · ${esc(r.notes)}` : ""}</td></tr>`).join("") ||
    `<tr><td colspan="12" class="muted" style="text-align:center;padding:30px">Nothing here.</td></tr>`;
}

/* ================================================================ drawer */
const lead = () => S.leads.find((l) => l.id === S.open);
function openDrawer(id) {
  S.open = id; S.tab = S.tab || "overview";
  $("#scrim").hidden = false;
  $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false");
  renderDrawer();
}
function closeDrawer() {
  S.open = null; $("#scrim").hidden = true;
  $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true");
}
function stepDrawer(d) {
  const list = filtered(); const i = list.findIndex((l) => l.id === S.open);
  const n = list[i + d]; if (n) { S.open = n.id; renderDrawer(); }
}
function linkBtn(url, icon, label) { const u = safeUrl(url); return u ? `<a class="ghost sm" href="${esc(u)}" target="_blank" rel="noopener">${icon}${label}</a>` : ""; }

function renderDrawer() {
  const l = lead(); if (!l) return;
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.t === S.tab));
  const list = filtered(); const i = list.findIndex((x) => x.id === l.id);
  $("#dPrev").disabled = i <= 0; $("#dNext").disabled = i >= list.length - 1;
  const verified = l.verification.startsWith("Verified");
  $("#dChips").innerHTML = `<span class="prio ${esc(l.priority)}">${esc(l.priority)}</span>
    <span class="tag">#${l.rank}</span><span class="tag ${verified ? "ok" : "warn"}">${esc(l.verification)}</span>`;
  $("#dName").textContent = l.name;
  $("#dType").textContent = `${l.type} · ${l.city}${l.address ? " · " + l.address : ""}`;
  $("#dChecked").checked = l.checked;
  $("#dEdited").textContent = l.edited ? `Edited by hand: ${l.edited}` : "Not edited";
  const b = $("#dBody");
  if (S.tab === "overview") {
    const bd = Object.entries(l.breakdown || {}); const mx = Math.max(...bd.map((x) => x[1]), 1);
    b.innerHTML = `
      <div class="sec links">${linkBtn(l.website, ICON.globe, "Website")}${linkBtn(l.maps, ICON.pin, "Google Maps")}${linkBtn((l.source_url || "").split(" ; ")[0], ICON.src, "Source")}
        ${l.phone ? `<span class="ghost sm">${ICON.phone}${esc(l.phone)}</span>` : ""}</div>
      <div class="sec facts">
        <div class="fact"><span>Score</span><b>${Math.round(l.score)}</b><small>fit ${l.fit}/100</small></div>
        <div class="fact"><span>Workers</span><b>~${esc(l.workers)}</b><small>${l.sites} site${l.sites > 1 ? "s" : ""}${l.branch_cities.length > 1 ? " · " + esc(l.branch_cities.join(", ")) : ""}</small></div>
        <div class="fact"><span>Decides</span><b style="text-transform:capitalize">${esc(l.decision || "—")}</b><small>${esc(l.channel)}</small></div>
      </div>
      <div class="sec reason"><h4>AI reasoning · why this company</h4><p>${esc(l.why)}</p></div>
      <div class="sec"><h4>Hands-on work we could record</h4><ul class="tasks">${l.tasks.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>
      <div class="sec"><h4>How workers were estimated</h4><p class="muted">${esc(l.workers_basis)}</p></div>
      <div class="sec"><h4>Score breakdown</h4><div class="bd">${bd.map(([k, v]) =>
        `<div class="bd-row"><span>${esc(k.replace(/_/g, " "))}</span><div class="track"><i style="width:${(v / mx) * 100}%"></i></div><b>${v}</b></div>`).join("")}</div></div>`;
  } else if (S.tab === "verify") {
    b.innerHTML = `
      <div class="sec"><h4>Checks</h4><div class="checks">${(S.meta.checks || []).map((k) => {
        const v = l.checks[k] || "N/A"; return `<div class="check"><i class="${v === "N/A" ? "NA" : v}">${v}</i>${CHECK_LABELS[k] || k}</div>`; }).join("")}</div></div>
      <div class="sec"><h4>Result</h4><p>${esc(l.verification)} · confidence <b>${esc(l.confidence)}</b></p></div>
      ${l.notes ? `<div class="sec"><h4>Flags</h4><p class="muted">${esc(l.notes)}</p></div>` : ""}
      <div class="sec"><h4>Source</h4><p class="muted">${esc(l.source)}</p><div class="links" style="margin-top:8px">${(l.source_url || "").split(" ; ").map((u) => linkBtn(u, ICON.src, esc(u.replace(/^https?:\/\//, "").slice(0, 48)))).join("")}</div></div>`;
  } else if (S.tab === "contact") {
    b.innerHTML = person(l.contact, "Decision-maker") + (l.backup ? person(l.backup, "Backup contact") : `<p class="muted">No backup contact found.</p>`)
      + (l.emails.length ? `<div class="sec"><h4>Emails on the website</h4><p>${l.emails.map(esc).join(", ")}</p></div>` : "");
  } else {
    const m = l.messages || {};
    b.innerHTML = `
      <div class="form sec">
        <label>Subject</label><input id="fSub" value="${esc(m.subject)}">
        <label>Email <span class="count" id="cEmail"></span></label><textarea id="fEmail" rows="8">${esc(m.email)}</textarea>
        <label>LinkedIn DM <span class="count" id="cDm"></span></label><textarea id="fDm" rows="6" maxlength="600">${esc(m.linkedin)}</textarea>
        <div class="actions">
          <button class="ghost" id="bSave">Save edits</button>
          <button class="primary" id="bMail" ${l.email_status ? "disabled" : ""}>${ICON.mail}<span>Send test email</span></button>
          <button class="primary violet" id="bDm" ${l.dm_status?.status === "sent" ? "disabled" : ""}>${ICON.dm}<span>Send test DM</span></button>
        </div>
        <p class="muted small" style="margin-top:10px">Test email → ${esc(S.meta.test_email)} · test DM → your TEST_LINKEDIN_URL (opens Chrome; you click Send).
          Intended recipient: ${esc(l.contact?.email || "no email on file")}${l.contact?.linkedin ? " / LinkedIn" : ""}.</p>
        ${l.email_status ? `<div class="sent-note">✓ Email ${esc(l.email_status.status)}${l.email_status.test ? " (test)" : ""} → ${esc(l.email_status.to)} · ${l.email_status.touches} touch(es) · last ${esc(when(l.email_status.last))}</div>` : ""}
        ${l.dm_status ? `<div class="sent-note">✓ LinkedIn DM ${esc(l.dm_status.status)}${l.dm_status.test ? " (test)" : ""} · ${esc(when(l.dm_status.time))}</div>` : ""}
        ${m.followup_1 ? `<div class="sec" style="margin-top:20px"><h4>Follow-ups (day ${esc(S.meta.followup_days.replace(",", " and "))})</h4><p class="muted">1 · ${esc(m.followup_1)}</p><p class="muted" style="margin-top:8px">2 · ${esc(m.followup_2)}</p></div>` : ""}
      </div>`;
    const cnt = () => { $("#cEmail").textContent = `${$("#fEmail").value.split("\n").filter(Boolean).length} lines`; $("#cDm").textContent = `${$("#fDm").value.length}/600`; };
    $("#fEmail").oninput = cnt; $("#fDm").oninput = cnt; cnt();
    $("#bSave").onclick = saveDraft;
    $("#bMail").onclick = (e) => send("email", e.currentTarget);
    $("#bDm").onclick = (e) => send("dm", e.currentTarget);
  }
}
function person(p, label) {
  if (!p) return "";
  const name = p.name || "Name not found";
  const ini = (p.name || "?").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const src = safeUrl((p.source_url || "").split(" ; ")[0]);
  return `<div class="sec"><h4>${label}</h4><div class="person">
    <div class="row1"><div class="avatar">${esc(ini)}</div><div><b>${esc(name)}</b><span class="muted">${esc(p.title || (p.name ? "" : "Ask for the owner / manager"))}</span></div>
    ${p.confidence ? `<span class="tag ${p.confidence === "High" ? "ok" : p.confidence === "Low" ? "warn" : ""}" style="margin-left:auto">${esc(p.confidence)} confidence</span>` : ""}</div>
    <div class="meta">
      ${p.email ? `<span>${ICON.mail} ${esc(p.email)}${p.email_note ? ` <span class="muted">(${esc(p.email_note)})</span>` : ""}</span>` : ""}
      ${p.phone ? `<span>${ICON.phone} ${esc(p.phone)}</span>` : ""}
      ${safeUrl(p.linkedin) ? `<span>${ICON.dm} <a href="${esc(p.linkedin)}" target="_blank" rel="noopener" style="color:var(--sky)">LinkedIn profile</a></span>` : ""}
      ${p.note ? `<span class="muted">${esc(p.note)}</span>` : ""}
      ${p.source ? `<span class="src">Source: ${esc(p.source)}${src ? ` · <a href="${esc(src)}" target="_blank" rel="noopener">${esc(src.replace(/^https?:\/\//, "").slice(0, 60))}</a>` : ""}</span>` : ""}
    </div></div></div>`;
}
async function saveDraft() {
  const l = lead();
  try {
    const r = await api("/api/draft", { method: "POST", body: body({ lead_id: l.id, subject: $("#fSub").value, email: $("#fEmail").value, linkedin: $("#fDm").value }) });
    toast(r.changed.length ? `Saved: ${r.changed.join(", ")} · marked “edited by hand”` : "No changes");
    await refresh();
  } catch (e) { toast(e.message, "err"); }
}
async function send(kind, btn) {
  const l = lead();
  if ($("#fSub") && (l.messages.subject !== $("#fSub").value || l.messages.email !== $("#fEmail").value || l.messages.linkedin !== $("#fDm").value)) await saveDraft();
  const label = btn.innerHTML;
  btn.disabled = true; btn.innerHTML = `<span class="spin"></span><span>${kind === "dm" ? "Opening LinkedIn…" : "Sending…"}</span>`;
  try {
    const r = await api(kind === "dm" ? "/api/send_dm" : "/api/send_email", { method: "POST", body: body({ lead_id: l.id }) });
    toast(kind === "dm" ? `LinkedIn DM: ${r.status} → ${r.to}` : `Test email sent to ${r.to}`, r.status && r.status !== "sent" ? "err" : "ok");
    await refresh(); refreshOutBadge();
  } catch (e) { toast(e.message, "err"); btn.disabled = false; btn.innerHTML = label; }
}
async function onChecked(e) {
  const l = lead();
  try { await api("/api/check", { method: "POST", body: body({ lead_id: l.id, checked: e.target.checked }) }); await refresh(); toast(e.target.checked ? "Marked as checked by you" : "Unchecked"); }
  catch (err) { toast(err.message, "err"); }
}

/* ================================================================ runs (jobs) */
async function startRun(e) {
  e.preventDefault();
  const city = currentCity(); if (!city) return toast("Choose a city first", "err");
  try {
    await api("/api/run", { method: "POST", body: { city, count: +$("#count").value, industry: S.industry } });
    S.city = city;
    showLive({ city, count: +$("#count").value, industry: S.industry });
    poll();
  } catch (err) { toast(err.message, "err"); }
}
async function stopRun() {
  try { await api("/api/run/cancel", { method: "POST" }); $("#stopBtn").disabled = true; $("#stopBtn").textContent = "Stopping…"; toast("Stopping after the current business — everything checked so far is cached."); }
  catch (e) { toast(e.message, "err"); }
}
function adopt(st) { selectContext(st.industry, st.city); S.city = st.city; }
function showLive(st) {
  S.t0 = st.started ? new Date(st.started).getTime() : Date.now(); S.seen = 0;
  $("#live").hidden = false; $("#empty").hidden = true;
  $("#findBtn").disabled = true; $("#findBtn span").textContent = "Agent working…";
  $("#stopBtn").disabled = false; $("#stopBtn").textContent = "■ Stop";
  $("#liveTitle").textContent = `Finding ${st.count} ${st.industry || S.industry} leads in ${st.city}`;
  $("#liveFeed").innerHTML = ""; $("#liveLog").textContent = "";
  $("#jobPill").hidden = false; $("#jobPillTxt").textContent = `Agent running · ${st.city}`;
  $("#live").scrollIntoView({ behavior: "smooth", block: "start" });
}
function poll() {
  clearInterval(S.polling);
  S.polling = setInterval(async () => {
    const st = await api("/api/run/status").catch(() => null); if (!st) return;
    const sec = Math.floor((Date.now() - S.t0) / 1000);
    $("#liveTimer").textContent = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
    const p = st.partial || {};
    const stage = st.cancelling ? "stopping" : p.stage || "starting";
    if (window.FX) FX.setStage(stage, st.running);
    $("#liveStage").textContent = `· ${stage}${p.target ? ` · ${p.done}/${p.target} good leads` : ""}`;
    const m = /drafting (\d+)\/(\d+)/.exec(stage);
    const pct = /discover/.test(stage) ? 6 : m ? 85 + 14 * (m[1] / m[2]) : 10 + 75 * Math.min(1, (p.done || 0) / (p.target || 1));
    $("#liveBar").style.width = `${Math.min(99, pct)}%`;
    $("#jobPillTxt").textContent = `Agent ${stage.split(" ")[0]} · ${st.city}`;
    const log = $("#liveLog"); const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 30;
    log.textContent = st.log; if (atEnd) log.scrollTop = log.scrollHeight;
    const rows = p.rows || [];
    if (rows.length > S.seen) {
      rows.slice(S.seen).forEach((r) => {
        const d = document.createElement("div"); d.className = "feed-item";
        const c = r.fit >= 60 ? "var(--mint)" : r.fit >= 30 ? "var(--amber)" : "var(--dim)";
        d.innerHTML = `<b>${esc(r.company)}</b><span class="fit" style="color:${c}">${r.fit}</span><small>${esc(r.city)} · ${esc(r.type)}</small>`;
        $("#liveFeed").prepend(d);
      });
      S.seen = rows.length;
    }
    if (!st.running) {
      clearInterval(S.polling);
      if (window.FX) FX.setStage("done", false);
      $("#findBtn").disabled = false; $("#findBtn span").textContent = "Find leads";
      $("#jobPill").hidden = true; $("#liveBar").style.width = "100%";
      if (st.error) {
        const stopped = /Stopped by user/.test(st.error);
        toast(stopped ? "Search stopped. Re-run to continue from the cache." : `Search stopped: ${st.error}`, stopped ? "ok" : "err");
        $("#liveTitle").textContent = stopped ? "Stopped by you" : "Stopped with an error";
        return;
      }
      toast(`Done — ${st.count} leads ready for ${st.city}`);
      setTimeout(() => { $("#live").hidden = true; }, 1200);
      selectContext(st.industry, st.city); await loadLeads(st.city);
      $("#results").scrollIntoView({ behavior: "smooth" });
    }
  }, 1500);
}

/* ================================================================ outreach view */
async function refreshOutBadge() {
  try {
    const o = await api("/api/outreach");
    const active = o.emails.filter((e) => e.status === "active").length;
    $("#navOut").hidden = !active; $("#navOut").textContent = active;
    return o;
  } catch { return null; }
}
async function loadOutreach() {
  const o = await refreshOutBadge(); if (!o) return;
  const replied = o.emails.filter((e) => /replied/.test(e.status)).length;
  const bounced = o.emails.filter((e) => /bounced/.test(e.status)).length;
  const active = o.emails.filter((e) => e.status === "active").length;
  const k = [
    ["Emails today", `${o.emails_today}/${o.email_cap}`, "daily cap protects your sender reputation", "var(--rec)", o.emails_today / o.email_cap],
    ["LinkedIn DMs today", `${o.dms_today}/${o.dm_cap}`, "random 60–180 s gaps", "var(--violet)", o.dms_today / o.dm_cap],
    ["Active threads", active, `follow-ups on day ${o.followup_days.join(" and ")}`, "var(--amber)", null],
    ["Replies · bounces", `${replied} · ${bounced}`, "threads stop automatically", "var(--mint)", null],
  ];
  $("#outKpis").innerHTML = k.map(([a, b, c, col, frac]) => `<div class="kpi" style="--c:${col}"><span>${a}</span><b>${esc(b)}</b><small>${esc(c)}</small>
    ${frac != null ? `<div class="mini"><i style="width:${Math.min(100, frac * 100)}%"></i></div>` : ""}</div>`).join("");
  $("#fuNote").textContent = o.emails.length ? `${o.emails.length} thread${o.emails.length === 1 ? "" : "s"} · test sends are tagged [TEST → intended recipient]` : "";
  const stCls = (s) => /replied/.test(s) ? "ok" : /bounced/.test(s) ? "warn" : /finished/.test(s) ? "" : "live";
  $("#outRows").innerHTML = o.emails.map((e) => `<tr>
      <td><b>${esc(e.name)}</b><br><small class="muted">${esc((e.run || "").replace("__", " · "))}</small></td>
      <td>${esc(e.to)}${e.test ? ' <span class="tag sm">test</span>' : ""}</td>
      <td class="muted">${esc(e.intended || "no email on file")}</td>
      <td><div class="touches">${[1, 2, 3].map((i) => `<i class="${i <= e.touches ? "on" : ""}"></i>`).join("")}</div></td>
      <td><span class="tag ${stCls(e.status)}">${esc(e.status)}</span></td>
      <td class="muted">${esc(when(e.last))}</td>
      <td>${e.next ? esc(when(e.next)) : '<span class="muted">—</span>'}</td></tr>`).join("") ||
    `<tr><td colspan="7" class="empty-row">No emails yet. Open a lead → Outreach → <b>Send test email</b>, or select several leads and use bulk send.</td></tr>`;
  $("#dmRows").innerHTML = o.dms.map((d) => `<tr><td><b>${esc(d.name)}</b></td><td class="muted">${esc(d.to)}${d.test ? ' <span class="tag sm">test</span>' : ""}</td>
      <td class="muted">${esc(d.intended_to || "—")}</td><td><span class="tag ${d.status === "sent" ? "ok" : "warn"}">${esc(d.status)}</span></td><td class="muted">${esc(when(d.time))}</td></tr>`).join("") ||
    `<tr><td colspan="5" class="empty-row">No LinkedIn DMs yet. Open a lead → Outreach → <b>Send test DM</b>.</td></tr>`;
}
async function followups() {
  const b = $("#followBtn"); b.disabled = true; const t = b.textContent; b.textContent = "Checking Gmail…";
  try {
    const r = await api("/api/followups", { method: "POST" });
    toast(r.actions.length ? r.actions.map((a) => `${a.name}: ${a.what}`).join("\n") : "No active email threads yet.");
    loadOutreach(); if (S.city) refresh();
  } catch (e) { toast(e.message, "err"); }
  b.disabled = false; b.textContent = t;
}

/* ================================================================ runs view */
async function loadRuns() {
  const r = await api("/api/runs");
  $("#runGrid").innerHTML = r.runs.map((x, i) => `
    <button class="run-card" data-i="${i}" style="animation-delay:${i * 50}ms">
      <div class="rc-top"><span class="tag">${esc(x.industry)}</span><span class="muted small">${esc(when(x.time))}</span></div>
      <h3>${esc(x.city)}</h3>
      <div class="rc-stats">
        <div><b>${fmt(x.leads)}</b><span>leads</span></div><div><b>${fmt(x.verified)}</b><span>verified</span></div>
        <div><b>${fmt(x.raw)}</b><span>places</span></div><div><b>${x.checked}/${fmt(x.leads)}</b><span>reviewed</span></div>
      </div>
      <div class="rc-foot"><span>${x.seconds ? Math.max(1, Math.round(x.seconds / 60)) + " min" : "—"} · $${(x.cost || 0).toFixed(3)}${x.reused ? ` · ${x.reused} cached` : ""}</span><span class="open">Open →</span></div>
    </button>`).join("") || `<div class="card empty"><h3>No runs yet</h3><p class="muted">Start one from the Leads tab.</p></div>`;
  $$("#runGrid .run-card").forEach((c) => c.addEventListener("click", () => {
    const x = r.runs[+c.dataset.i]; selectContext(x.industry, x.city); show("leads"); loadLeads(x.city);
  }));
  $("#histRows").innerHTML = r.history.map((h) => `<tr><td class="muted">${esc(when(h.time))}</td><td>${esc(h.industry)}</td><td>${esc(h.location)}</td>
      <td>${fmt(h.requested)}</td><td><b>${fmt(h.final_leads)}</b></td><td>${fmt(h.verified)}</td><td>${fmt(h.dropped)}</td><td>${fmt(h.errors)}</td>
      <td>${h.seconds_total ? (h.seconds_total / 60).toFixed(1) + " min" : "—"}</td><td>$${Number(h.cost_usd || 0).toFixed(4)}</td></tr>`).join("");
}

/* ================================================================ settings view */
async function loadSettings(deep) {
  const btn = $("#deepBtn"); if (deep) { btn.disabled = true; btn.textContent = "Testing…"; }
  try {
    const h = await api(`/api/health${deep ? "?deep=true" : ""}`);
    const reqOk = h.items.filter((i) => i.required).every((i) => i.ok);
    $("#navHealth").className = `ndot ${reqOk ? "ok" : "bad"}`;
    $("#conn").innerHTML = h.items.map((i) => `<div class="conn-row">
        <span class="cdot ${i.ok ? "ok" : i.required ? "bad" : "off"}"></span>
        <div><b>${esc(i.name)}</b>${i.required ? ' <span class="tag sm">required</span>' : ""}<small>${esc(i.unlocks)}</small></div>
        <span class="cstate ${i.ok ? "ok" : ""}">${i.ok ? "Connected" : "Not set"}${i.detail ? `<small>${esc(i.detail)}</small>` : ""}</span></div>`).join("");
    const s = h.safety;
    $("#safety").innerHTML = [
      ["Sending mode", s.mode, s.mode === "Test mode" ? "ok" : "warn"],
      ["Test emails go to", s.test_email || "not set", ""],
      ["Emails today", `${s.emails_today} / ${s.daily_email_cap}`, ""],
      ["LinkedIn DMs today", `${s.dms_today} / ${s.linkedin_cap}`, ""],
      ["LinkedIn send", s.linkedin_auto_send ? "automatic" : "you click Send", "ok"],
      ["Follow-ups after", `${s.followup_days.replace(",", " and ")} days`, ""],
      ["Verification policy", s.verify_policy, ""],
      ["Pause between LLM calls", `${s.llm_pause} s`, ""],
    ].map(([a, b, c]) => `<div class="kv"><span>${a}</span><b class="${c}">${esc(b)}</b></div>`).join("");
    if (deep) toast(reqOk ? "Connections tested — required services OK" : "Some required services failed — see Settings", reqOk ? "ok" : "err");
  } catch (e) { toast(e.message, "err"); }
  if (deep) { btn.disabled = false; btn.textContent = "⟳ Test connections"; }
}

init().catch((e) => toast(`Couldn't start: ${e.message}`, "err"));
