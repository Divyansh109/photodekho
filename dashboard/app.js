/* Claude Photo Organizer dashboard. Plain JS, no build step.
   States: setup (choose folders) -> running (live sort) -> done (results, replay).
   ?demo   the fake camera roll in demo/      ?d=20  replay length in seconds      ?auto  replay by itself */
const params = new URLSearchParams(location.search);
const DEMO = params.has("demo");
const BASE = DEMO ? "demo/" : "data/";
const REPLAY_MS = (+params.get("d") || 12) * 1000;
const TOKENS_PER_FILE = 980;
const $ = id => document.getElementById(id);
const fmt = n => Math.round(n).toLocaleString("en-US");
const size = b => b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : Math.round(b / 1e6) + " MB";
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const roughly = s => s < 50 ? "under a minute" : s < 90 ? "about a minute" : `about ${Math.round(s / 60)} min`;
const tilde = p => (p || "").replace(/^\/Users\/[^/]+/, "~");
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k.startsWith("aria-")) e.setAttribute(k, String(v));
    else if (v !== false && v != null) e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
};

/* lucide icons, inlined */
const ICONS = {
  images: '<rect width="18" height="18" x="3" y="3" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  pencil: '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/>',
  folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
  left: '<path d="m15 18-6-6 6-6"/>', right: '<path d="m9 18 6-6-6-6"/>', down: '<path d="m6 9 6 6 6-6"/>',
  reveal: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  arrow: '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
  user: '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
};
const svg = n => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[n]}</svg>`;
const icon = n => { const s = el("span", { "data-icon": n }); s.innerHTML = svg(n); return s; };
const paintIcons = (root = document) => root.querySelectorAll("[data-icon]").forEach(e => { if (!e.firstChild) e.innerHTML = svg(e.dataset.icon); });
function toast(t) { const e = $("toast"); e.textContent = t; e.classList.add("on"); clearTimeout(e.t); e.t = setTimeout(() => e.classList.remove("on"), 3200); }

/* ---------- theme: one sun / moon button ---------- */
function setTheme(t) {
  try { localStorage.setItem("theme", t); } catch (e) {}
  document.documentElement.dataset.theme = t;
  $("theme").innerHTML = svg(t === "dark" ? "sun" : "moon");
  $("theme").setAttribute("aria-label", t === "dark" ? "Switch to light mode" : "Switch to dark mode");
}
let theme = "light";
try { theme = localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"); } catch (e) {}
setTheme(theme === "system" ? "light" : theme);
$("theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");

/* ---------- state ---------- */
let S = {};                                 // server state
let mode = "loading";                       // setup | running | done
let viewMode = "folders";                   // folders | people
let cats = [], catBy = {}, items = [], byId = {}, dupeIds = new Set(), dupeInfo = {}, labels = {}, facesData = null;
let dupeCompare = false;
const labelerName = () => {
  const active = S.label_backend || pick.labeler;
  if (active === "ollama") return "Ollama";
  if (active === "clip") return "Local CLIP";
  if (active === "jev") return "Jev";
  if (active === "claude") return "Claude";
  return S.agy_cli ? "Antigravity" : "Claude";
};
const pick = { source: null, sources: [], sourcesDone: false, dest: null, peek: null, advanced: false, labeler: "claude", sample: false, typing: null };
let tiles = [], run = "idle", order = [], released = 0, landed = 0, t0 = 0;
const queue = [], flown = new Set();
const stats = { photos: 0, videos: 0, dupes: 0, saved: 0 };

async function api(path, body) {
  if (DEMO) { toast("This is the demo. Run ./start.sh to sort your own photos."); throw new Error("demo"); }
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" });
  const j = await r.json();
  if (j && j.error) { toast(j.error); throw new Error(j.error); }
  return j;
}
const getJSON = f => fetch(BASE + f, { cache: "no-store" }).then(r => r.ok ? r.json() : null).catch(() => null);

function setCats(c) {
  cats = c || [];
  catBy = Object.fromEntries(cats.map(x => [x.key, x]));
  catBy._dupes = { key: "_dupes", label: "Duplicates", emoji: "🗂️", kind: "review" };
  $("k-ftotal").textContent = cats.length;
}
async function loadLibrary(withLabels) {
  const [inv, lab, dupes, src, faces] = await Promise.all(["inventory.json", "labels.json", "dupes.json", "source.json", "faces.json"].map(getJSON));
  dupeIds = new Set();
  dupeInfo = {};
  for (const g of (dupes || [])) {
    for (const did of (g.dupes || [])) {
      dupeIds.add(did);
      dupeInfo[did] = { keepId: g.keep, type: g.type || "exact" };
    }
  }
  labels = withLabels && lab ? lab : {};
  facesData = faces || null;
  items = (inv || []).map(r => ({ ...r, cat: labels[r.id], dupe: dupeIds.has(r.id),
    mini: `${BASE}mini/${r.id}.jpg`, src: `${BASE}thumbs/${r.id}.jpg` }));
  byId = Object.fromEntries(items.map(it => [it.id, it]));
  return { inv, lab, src, faces };
}
function miniImg(it) {  // small copy for the animation; falls back to the bigger preview for older scans
  const img = el("img", { src: it.mini, alt: "" });
  img.onerror = () => { img.onerror = null; img.src = it.src; };
  return img;
}

/* ---------- header ---------- */
function setPill(kind, text) {
  $("pill").querySelector(".dot").className = "dot" + (kind ? " " + kind : "");
  $("pilltext").textContent = text + (DEMO ? " · demo" : "");
}
function setHeader() {
  const src = mode === "setup" ? pick.source : S.source;
  $("source").textContent = src ? tilde(src) + (S.limit && mode !== "setup" ? ` · sample of ${fmt(S.limit)}` : "") : "";
  $("total").hidden = !items.length || mode === "setup";
  $("total").textContent = fmt(items.length);
  $("btnOpen").hidden = !(mode === "done" && S.sorted);
  $("btnNew").hidden = mode !== "done";
  $("btnFaces").hidden = !(mode === "done" && items.length && !DEMO);
  $("viewSeg").hidden = !(mode === "done" && !DEMO);
  const pCount = facesData && facesData.people ? facesData.people.length : (S.faces_count || 0);
  $("peopleBadge").textContent = fmt(pCount);
  $("peopleBadge").hidden = !pCount;
  $("go").querySelector("span").textContent = mode === "done" ? `Replay sort` : `Sort with ${labelerName()}`;
  const connDot = $("connDot"), connLabel = $("connLabel");
  if (connDot && connLabel) {
    const names = { agy: "Antigravity", claude: "Claude", ollama: "Ollama", clip: "Local CLIP" };
    const b = S.label_backend;
    const ready = b === "agy" ? !!S.agy_cli
      : b === "claude" ? !!S.claude_raw_cli
      : b === "ollama" ? (!!S.ollama_ok && !!(S.ollama_models && S.ollama_models.length))
      : b === "clip" ? !!S.clip_ok
      : false;
    connDot.className = "conn-dot" + (ready ? " ok" : " warn");
    connLabel.textContent = b && names[b] ? (ready ? names[b] : `${names[b]} (setup)`) : "Connect AI";
  }
  $("k-checked-s").textContent = items.length && mode !== "setup" ? size(items.reduce((s, r) => s + r.bytes, 0)) + " in total" : "photos & videos";
  document.body.dataset.mode = mode;
  applyView();
}
function applyView() {
  const showPeople = mode === "done" && viewMode === "people";
  document.querySelector(".board").hidden = showPeople;
  $("peopleView").hidden = !showPeople;
  $("sphere").style.display = showPeople ? "none" : "";
  $("tabFolders").setAttribute("aria-pressed", !showPeople);
  $("tabPeople").setAttribute("aria-pressed", showPeople);
  renderPeopleStrip(!showPeople && mode === "done" && !DEMO);
  if (showPeople) renderPeopleBoard();
}
function renderPeopleStrip(visible) {
  const bar = $("peopleStrip");
  if (!bar) return;
  if (!visible || !facesData || !facesData.people || !facesData.people.length) {
    bar.hidden = true;
    bar.replaceChildren();
    return;
  }
  bar.hidden = false;
  const top = facesData.people.slice(0, 10);
  const stamp = Date.now();
  bar.replaceChildren(
    el("span", { class: "ps-label" }, `By person · ${fmt(facesData.people.length)}`),
    el("div", { class: "ps-list" }, top.map(p => el("button", {
      class: "ps-chip",
      onclick: () => openPerson(p, false),
      title: `Open ${p.label} (${fmt(p.photo_count)} photos)`,
    },
      p.samples && p.samples[0] ? el("img", { src: `${BASE}${p.samples[0]}?${stamp}`, alt: p.label }) : null,
      el("span", {}, p.label),
      el("em", {}, fmt(p.photo_count))))),
    el("button", { class: "mx-btn small ps-all", onclick: () => { viewMode = "people"; applyView(); } }, `View all ${fmt(facesData.people.length)}`));
}

/* ---------- folder cards ---------- */
function card(c) {
  const wide = c.key === "_dupes";
  const delBtn = !DEMO && S.sorted ? el("button", {
    class: "card-del",
    title: wide ? "Delete all duplicate copies" : `Delete all copies in ${c.label}`,
    "aria-label": wide ? "Delete all duplicate copies" : `Delete ${c.label} folder copies`,
    onclick: e => { e.stopPropagation(); confirmAndDeleteFolder(c, wide ? "dupes" : "category"); },
  }, icon("trash")) : null;
  const e = el("div", {
    class: "card" + (wide ? " wide review" : ""),
    role: "button",
    tabindex: "0",
    onclick: () => mode === "setup" ? null : openFolder(c),
    onkeydown: ev => { if ((ev.key === "Enter" || ev.key === " ") && mode !== "setup") { ev.preventDefault(); openFolder(c); } },
  },
    el("div", { class: "ch" }, el("span", {}, c.emoji || "📁"), el("span", { class: "name" }, c.label), el("span", { class: "mx-count" }, "0"), delBtn),
    el("div", { class: "grid" }, Array.from({ length: wide ? 24 : 12 }, () => el("div", { class: "slot" }))));
  Object.assign(c, { el: e, badge: e.querySelector(".mx-count"), slots: [...e.querySelectorAll(".slot")], queued: 0, landed: [] });
  return e;
}
function buildCards() {
  $("photos").replaceChildren(...cats.filter(c => c.kind === "photo").map(card));
  $("videos").replaceChildren(...cats.filter(c => c.kind === "video").map(card), card(catBy._dupes));
  Object.assign(stats, { photos: 0, videos: 0, dupes: 0, saved: 0 });
  released = landed = 0;
  flown.clear();
}
const targetOf = it => it.dupe ? catBy._dupes : (catBy[it.cat] || catBy._dupes);

/* ---------- sphere ---------- */
let rot = 0;
function buildSphere(srcs) {  // srcs: [{img element factory}] , at most 320 tiles
  $("sphere").replaceChildren();
  tiles = [];
  const T = Math.min(srcs.length, 320), golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < T; i++) {
    const y = 1 - (i / Math.max(1, T - 1)) * 2, r = Math.sqrt(1 - y * y), th = golden * i;
    const img = srcs[i]();
    $("sphere").append(img);
    tiles.push({ el: img, x: Math.cos(th) * r, y, z: Math.sin(th) * r, left: 0, sx: 0, sy: 0, s: 1, alive: true });
  }
}
function sphereFromItems() {
  order = shuffle(items.map((_, i) => i));
  buildSphere(order.map(i => () => miniImg(items[i])));
  order.forEach((idx, k) => { if (tiles.length) { tiles[k % tiles.length].left++; items[idx].tile = tiles[k % tiles.length]; } });
}
function geom() {
  const r = $("stage").getBoundingClientRect();
  const lift = mode === "running" ? 0.42 : 0.5;
  return { cx: r.left + r.width / 2, cy: r.top + r.height * lift, R: Math.min(r.width, r.height) * (mode === "running" ? 0.32 : 0.36) };
}
function drawSphere(dt) {
  if (!tiles.length) return;
  rot += dt * 0.00035;
  const tilt = Math.sin(performance.now() / 4000) * 0.35;
  const { cx, cy, R } = geom();
  const ca = Math.cos(rot), sa = Math.sin(rot), cb = Math.cos(tilt), sb = Math.sin(tilt);
  for (const t of tiles) {
    if (!t.alive) continue;
    const x = t.x * ca + t.z * sa; let z = -t.x * sa + t.z * ca;
    const y = t.y * cb - z * sb; z = t.y * sb + z * cb;
    const depth = (z + 1) / 2;
    t.s = 0.45 + depth * 0.75; t.sx = cx + x * R; t.sy = cy + y * R;
    t.el.style.transform = `translate3d(${(t.sx - 14).toFixed(1)}px,${(t.sy - 14).toFixed(1)}px,0) scale(${t.s.toFixed(3)})`;
    t.el.style.opacity = (0.2 + depth * 0.8).toFixed(2);
    t.el.style.zIndex = Math.round(depth * 100);
  }
}

/* ---------- flying into folders ---------- */
function release(it) {
  if (flown.has(it.id)) return;
  flown.add(it.id);
  released++;
  const c = targetOf(it);
  const to = c.slots[c.queued++ % c.slots.length].getBoundingClientRect();
  const t = it.tile || { sx: geom().cx, sy: geom().cy, s: 1, left: 1, el: null };
  const s = 28 * (t.s || 1), img = miniImg(it);
  img.style.width = img.style.height = s + "px";
  $("fly").append(img);
  if (t.el && --t.left <= 0) { t.alive = false; t.el.style.opacity = 0; }
  const mx = (t.sx + to.left) / 2 + (Math.random() - .5) * 120, my = (t.sy + to.top) / 2 - 60 - Math.random() * 80;
  const a = img.animate([
    { transform: `translate3d(${t.sx - s / 2}px,${t.sy - s / 2}px,0) scale(1)` },
    { transform: `translate3d(${mx - s / 2}px,${my - s / 2}px,0) scale(1.2) rotate(${(Math.random() - .5) * 50}deg)`, offset: .45 },
    { transform: `translate3d(${to.left}px,${to.top}px,0) scale(${to.width / s})` },
  ], { duration: 650 + Math.random() * 400, easing: "cubic-bezier(.55,0,.25,1)" });
  a.onfinish = () => { img.remove(); land(it, c, true); };
}
function land(it, c, live) {
  c.landed.push(it);
  if (live) {
    const recent = c.landed.slice(-c.slots.length).reverse();
    c.slots.forEach((s, i) => { const w = recent[i]; if (w && s.dataset.id !== String(w.id)) { s.dataset.id = w.id; s.replaceChildren(miniImg(w)); } });
    c.badge.classList.remove("pop"); void c.badge.offsetWidth; c.badge.classList.add("pop");
    c.el.classList.add("hit"); clearTimeout(c.hitT); c.hitT = setTimeout(() => c.el.classList.remove("hit"), 260);
  }
  c.badge.textContent = fmt(c.landed.length); c.badge.classList.add("on");
  if (it.dupe) { stats.dupes++; stats.saved += it.bytes; } else if (it.kind === "video") stats.videos++; else stats.photos++;
  landed++;
  if (live && run === "replay" && landed === items.length) celebrate();
  if (live && run === "live" && finishing && landed >= items.length) celebrate();
}
function fillStatic() {  // results without animation
  buildCards();
  tiles.forEach(t => { t.alive = false; t.el.style.opacity = 0; });
  items.forEach(it => { flown.add(it.id); released++; land(it, targetOf(it), false); });
  cats.concat(catBy._dupes).forEach(c => {
    const recent = c.landed.slice(-c.slots.length).reverse();
    c.slots.forEach((s, i) => s.replaceChildren(...(recent[i] ? [miniImg(recent[i])] : [])));
  });
}
function showDone(celebrateNow) {
  document.body.classList.add("is-done");
  $("bigF").textContent = `${cats.length} folders`;
  $("chipD").textContent = `🗂️ ${fmt(stats.dupes)} duplicates`;
  $("chipS").textContent = `💾 ${size(stats.saved)} freed`;
  const pCount = facesData && facesData.people ? facesData.people.length : (S.faces_count || 0);
  if (pCount) {
    $("chipP").hidden = false;
    $("chipP").textContent = `👤 ${fmt(pCount)} people`;
    $("chipP").onclick = () => { viewMode = "people"; applyView(); };
  } else {
    $("chipP").hidden = true;
  }
  renderPeopleStrip(mode === "done" && viewMode !== "people" && !DEMO);
  if (celebrateNow) { countUp($("bigN"), items.length, 900); confetti(); } else $("bigN").textContent = fmt(items.length);
  setPill("live", "Sorted");
}
function celebrate() { run = "idle"; finishing = false; mode = "done"; setHeader(); renderPanel(); showDone(true); }

/* ---------- replay (after sorting, for recording) ---------- */
function replay() {
  document.body.classList.remove("is-done");
  buildCards(); sphereFromItems();
  run = "replay"; t0 = performance.now(); released = 0;
  setPill("busy", `${labelerName()} is looking at every photo & video`);
}

/* ---------- KPIs and the frame loop ---------- */
const ease = x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
function updateStats() {
  const scanning = mode === "running" && S.job && (S.job.phase === "scan" || S.job.phase === "gphotos_stream");
  $("k-checked").textContent = fmt(scanning ? S.job.done : Math.max(released, mode === "running" ? S.files || 0 : 0));
  $("k-photos").textContent = fmt(stats.photos);
  $("k-videos").textContent = fmt(stats.videos);
  $("k-folders").textContent = cats.filter(c => c.landed && c.landed.length).length;
  $("k-dupes").textContent = fmt(stats.dupes);
  $("k-saved").textContent = size(stats.saved);
  $("pcount").textContent = fmt(stats.photos);
  $("vcount").textContent = fmt(stats.videos);
  $("bar").style.width = (mode === "running" ? overallProgress() * 100 : items.length ? landed / items.length * 100 : 0) + "%";
}
let last = performance.now();
function tick(now) {
  const dt = now - last; last = now;
  drawSphere(dt);
  if (run === "replay") {
    const want = Math.min(items.length, Math.floor(items.length * ease(Math.min(1, (now - t0) / REPLAY_MS))));
    while (released < want) release(items[order[released]]);
  }
  if (run === "live" && queue.length) {  // labels arrive in batches: spread them out so it flows
    const n = Math.max(1, Math.ceil(queue.length / 45));
    for (let i = 0; i < n && queue.length; i++) release(queue.shift());
  }
  updateStats();
  if (mode === "running") paintTimer();
  requestAnimationFrame(tick);
}
function countUp(e, to, ms) {
  const s = performance.now();
  (function f(n) { const p = Math.min(1, (n - s) / ms); e.textContent = fmt(to * ease(p)); if (p < 1) requestAnimationFrame(f); })(s);
}
function confetti() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const cv = $("confetti"), ctx = cv.getContext("2d"), dpr = devicePixelRatio || 1;
  cv.width = innerWidth * dpr; cv.height = innerHeight * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const css = getComputedStyle(document.documentElement);
  const cols = ["--brand-solid", "--green", "--accent", "--faint", "--ink"].map(v => css.getPropertyValue(v).trim());
  const { cx, cy } = geom(), s = performance.now();
  const ps = Array.from({ length: 200 }, () => ({ x: cx, y: cy - 40, vx: (Math.random() - .5) * 14, vy: -Math.random() * 13 - 3,
    w: 5 + Math.random() * 5, h: 3 + Math.random() * 4, r: Math.random() * 6, vr: (Math.random() - .5) * .3, c: cols[Math.floor(Math.random() * cols.length)] }));
  (function f(n) {
    ctx.clearRect(0, 0, innerWidth, innerHeight);
    const a = Math.max(0, 1 - (n - s) / 3200);
    ps.forEach(p => { p.vy += .32; p.vx *= .985; p.x += p.vx; p.y += p.vy; p.r += p.vr;
      ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r); ctx.globalAlpha = a; ctx.fillStyle = p.c; ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h); ctx.restore(); });
    if (a > 0) requestAnimationFrame(f);
  })(s);
}

/* ---------- time estimate ----------
   Measured on a 2020 MacBook with 1,136 files (10.7 GB): scan 125 s, duplicates 6 s,
   Claude labels about 12 s per 90 files with 4 at a time, building folders 20 s. */
function phaseEstimates(files, bytes, scan = true) {
  const batches = Math.ceil(Math.ceil(files / 30) / 3);
  return {
    gphotos_auth: 10,
    gphotos_pick: 15,
    gphotos_stream: 4 + files * 0.25,
    scan: scan ? 4 + files * 0.025 + bytes / 1e9 * 9 : 0,
    dupes: 2 + Math.pow(files / 1000, 2) * 4,
    label: 12 + files * 0.012 + Math.ceil(batches / 4) * 14,
    apply: 2 + files * 0.018,
  };
}
const NAMES = {
  gphotos_auth: "Signing in to Google Photos",
  gphotos_pick: "Waiting for Google Photos selection",
  gphotos_stream: "Streaming & scanning Google Photos",
  scan: "Looking at every file",
  dupes: "Finding duplicates",
  get label() { return `${labelerName()} is sorting your photos`; },
  apply: "Building your folders",
  faces: "Grouping photos by face",
};
function overallProgress() {
  const j = S.job || {}; if (!j.phases || !j.phases.length) return 0;
  const est = runEstimates(), total = j.phases.reduce((s, p) => s + est[p], 0) || 1;
  let done = 0;
  for (const p of j.phases) {
    if (p === j.phase) { done += est[p] * (j.total ? j.done / j.total : 0); break; }
    done += est[p];
  }
  return j.phase === "done" ? 1 : Math.min(1, done / total);
}
let runInfo = { files: 0, bytes: 0 };
function runEstimates() { return phaseEstimates(runInfo.files, runInfo.bytes, (S.job.phases || []).includes("scan")); }
function remaining() {
  const j = S.job, est = runEstimates();
  let left = 0, seen = false;
  for (const p of j.phases) {
    if (p === j.phase) {
      seen = true;
      const spent = (j.now - j.phase_started), frac = j.total ? j.done / j.total : 0;
      const guess = frac > 0.15 ? spent / frac - spent : est[p] - spent;
      left += Math.max(2, guess);
    } else if (seen) left += est[p];
  }
  return left;
}

/* ---------- the center panel: setup, running, done ---------- */
function renderPanel() {
  const panel = $("panel");
  panel.className = "panel is-" + mode;
  if (mode === "setup") return panel.replaceChildren(setupCard());
  if (mode === "running") return panel.replaceChildren(runCard());
  panel.replaceChildren();
}

function setupCard() {
  const box = el("div", { class: "setup mx-rise" });
  const canPick = S.can_pick || S.platform === "darwin";
  const pathBox = (key, placeholder) => {
    const input = el("input", { class: "field", placeholder, value: pick[key] || "" });
    const use = el("button", { class: "mx-btn small solid", onclick: () => choose(key, input.value.trim()) }, "Use");
    input.onkeydown = e => { if (e.key === "Enter") use.click(); };
    setTimeout(() => input.focus(), 30);
    return el("div", { class: "typed" }, input, use);
  };
  const typeLink = key => el("button", { class: "linkish", onclick: () => { pick.typing = key; renderPanel(); } }, "or type a path");

  // 1. photos (supports selecting 1 or multiple folders at the same time)
  if (!pick.sourcesDone) {
    box.append(el("div", { class: "q" }, el("span", { class: "n" }, "1"), el("div", {},
      el("h2", {}, "Choose your photos"),
      el("p", {}, "Add one or multiple folders to sort them together into one dashboard. Originals are never moved or deleted."))));

    if (pick.sources.length) {
      box.append(el("div", { class: "src-queue" }, pick.sources.map((p, idx) =>
        el("div", { class: "src-item", title: p },
          icon("folder"),
          el("span", { class: "path" }, tilde(p)),
          el("button", { class: "rm", "aria-label": `Remove ${p}`, onclick: () => removeSource(idx) }, icon("x"))))));
    }

    const input = el("input", {
      class: "field",
      placeholder: pick.sources.length ? "Add another folder path…" : "Paste a folder path (or Browse)",
      "aria-label": "Folder path",
    });
    const addTyped = () => {
      const list = input.value.split(/[\r\n;]+/).map(s => s.trim().replace(/^["']|["']$/g, "")).filter(Boolean);
      if (!list.length) return toast("Enter or browse for a folder path first.");
      input.value = "";
      addSources(list);
    };
    input.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); addTyped(); } };

    const btnRow = el("div", { class: "src-add-row" });
    if (canPick) {
      btnRow.append(el("button", {
        class: "mx-btn small" + (pick.sources.length ? "" : " solid"),
        onclick: () => pickFolder("source"),
      }, icon("plus"), pick.sources.length ? "Add folder" : "Browse folder"));
    }
    btnRow.append(el("button", {
      class: "mx-btn small gp-btn",
      onclick: () => openGooglePhotosModal(),
    }, icon("images"), S.gphotos?.connected ? "Google Photos ●" : "Google Photos"));
    btnRow.append(input, el("button", { class: "mx-btn small", onclick: addTyped }, "Add"));
    box.append(btnRow);

    if (pick.sources.length) {
      const pk = pick.peek;
      box.append(el("div", { class: "src-summary" },
        el("p", { class: "meta" }, pk
          ? `${fmt(pick.sources.length)} ${pick.sources.length === 1 ? "folder" : "folders"} · ${fmt(pk.photos)} photos · ${fmt(pk.videos)} videos · ${size(pk.bytes)}`
          : "Counting files…"),
        el("button", {
          class: "mx-btn solid small",
          disabled: !pk || (!pk.photos && !pk.videos),
          onclick: () => { pick.sourcesDone = true; renderPanel(); setHeader(); },
        }, "Continue", icon("right"))));
    } else if (S.source) {
      const last = S.sources && S.sources.length ? S.sources : [S.source];
      box.append(el("button", { class: "linkish recent", onclick: () => addSources(last) },
        `Last time: ${tilde(S.source)}`));
    }
    return box;
  }

  const pk = pick.peek;
  const shownSources = pick.sources.length ? pick.sources : [pick.source];
  box.append(el("div", { class: "q done" }, el("span", { class: "n" }, icon("check")), el("div", {},
    el("h3", {}, shownSources.length > 1 ? `Photos (${shownSources.length} folders combined)` : "Photos"),
    el("div", { class: "src-list" }, shownSources.map(p => el("div", { class: "picked", title: p }, icon("folder"), el("span", {}, tilde(p))))),
    pk ? el("p", { class: "meta" }, `${fmt(pk.photos)} photos · ${fmt(pk.videos)} videos · ${size(pk.bytes)}`) : el("p", { class: "meta" }, "Counting…")),
    el("button", { class: "linkish", onclick: () => { pick.sourcesDone = false; pick.dest = null; renderPanel(); } }, "Edit")));

  // 2. where to save
  if (!pick.dest) {
    box.append(el("div", { class: "q" }, el("span", { class: "n" }, "2"), el("div", {},
      el("h2", {}, "Where should the sorted copies go?"),
      el("p", {}, "Your originals stay where they are. On a Mac the copies take no extra space."))));
    const sug = (pk && pk.suggested_dest) || pick.source + " (sorted)";
    if (canPick && pick.typing !== "dest") box.append(el("div", { class: "acts col" },
      el("button", { class: "mx-btn solid big-btn", onclick: () => choose("dest", sug) }, icon("check"), "Use default folder"),
      el("p", { class: "meta mono", title: sug }, tilde(sug)),
      el("div", { class: "row" }, el("button", { class: "mx-btn small", onclick: () => pickFolder("dest") }, icon("folder"), "Choose another folder"), typeLink("dest"))));
    else box.append(pathBox("dest", sug), el("button", { class: "linkish", onclick: () => choose("dest", sug) }, `Use ${tilde(sug)}`));
    return box;
  }
  box.append(el("div", { class: "q done" }, el("span", { class: "n" }, icon("check")), el("div", {},
    el("h3", {}, "Sorted copies go to"), el("div", { class: "picked", title: pick.dest }, icon("folder"), el("span", {}, tilde(pick.dest)))),
    el("button", { class: "linkish", onclick: () => { pick.dest = null; pick.typing = null; renderPanel(); } }, "Change")));

  // 3. start
  const files = pk ? (pick.sample ? Math.min(200, pk.photos + pk.videos) : pk.photos + pk.videos) : 0;
  const bytes = pk ? pk.bytes * (files / Math.max(1, pk.photos + pk.videos)) : 0;
  const est = phaseEstimates(files, bytes, true), total = Object.values(est).reduce((a, b) => a + b, 0);
  box.append(el("div", { class: "start" },
    el("button", { class: "mx-btn solid big-btn wide", onclick: startSorting }, icon("play"), "Start sorting"),
    el("p", { class: "meta" }, icon("clock"), pk ? ` Usually ${roughly(total)} for ${fmt(files)} files` : " Counting files…")));

  // advanced
  box.append(el("button", { class: "adv-toggle", "aria-expanded": pick.advanced, onclick: () => { pick.advanced = !pick.advanced; renderPanel(); } },
    "Advanced", icon("down")));
  if (pick.advanced) box.append(advancedBox(files));
  return box;
}

function advancedBox(files) {
  const chips = kind => cats.filter(c => c.kind === kind).map(c => el("span", { class: "fchip" }, `${c.emoji || "📁"} ${c.label}`,
    el("button", { "aria-label": `Remove ${c.label}`, onclick: () => saveCats(cats.filter(x => x !== c)) }, icon("x"))));
  const adder = kind => {
    const box = el("span", { class: "fchip add" });
    box.append(el("button", { "aria-label": `Add a ${kind} folder`, onclick: () => {
      const name = el("input", { placeholder: "Folder name", "aria-label": "Folder name" });
      const rule = el("input", { placeholder: "What goes in it", "aria-label": "What goes in it" });
      const add = () => {
        const label = name.value.trim(); if (!label) return name.focus();
        let key = label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 24) || "folder", i = 2;
        while (catBy[key]) key = key.replace(/-\d+$/, "") + "-" + i++;
        const at = cats.map(c => c.kind).lastIndexOf(kind);  // keep the catch-all folder last
        const next = cats.slice(); next.splice(Math.max(0, at), 0, { key, kind, label, emoji: kind === "photo" ? "📁" : "🎬", rule: rule.value.trim() || label });
        saveCats(next);
      };
      [name, rule].forEach(i => i.onkeydown = e => { if (e.key === "Enter") add(); if (e.key === "Escape") renderPanel(); });
      box.replaceWith(el("span", { class: "newf" }, name, rule, el("button", { class: "mx-btn small solid", onclick: add }, "Add")));
      name.focus();
    } }, icon("plus")));
    return box;
  };
  const lab = (k, title, text, extra) => el("label", { class: "opt" + (pick.labeler === k ? " on" : "") },
    el("input", { type: "radio", name: "labeler", checked: pick.labeler === k, onchange: () => { pick.labeler = k; renderPanel(); } }),
    el("span", {}, el("b", {}, title, extra || ""), el("small", {}, text)));
  return el("div", { class: "adv" },
    el("h4", {}, "Photo folders"), el("div", { class: "fchips" }, chips("photo"), adder("photo")),
    el("h4", {}, "Video folders"), el("div", { class: "fchips" }, chips("video"), adder("video")),
    el("p", { class: "meta" }, "The last folder of each kind catches everything that fits nowhere else."),
    el("h4", {}, "Who looks at the photos"),
    lab("claude", labelerName(), S.agy_cli ? "Uses your signed-in Antigravity account. No Claude login or API key needed." : "Uses your Claude plan. No key needed."),
    lab("jev", "Jev by TypeSafe ", S.jev_key ? `Fast image model, billed per file: about ${fmt(files * TOKENS_PER_FILE)} tokens.` : "Needs JEV_KEY=your-key in a .env file in this folder.",
      el("span", { class: "paid" }, "PAID")),
    el("label", { class: "check-row" }, el("input", { type: "checkbox", checked: pick.sample, onchange: e => { pick.sample = e.target.checked; renderPanel(); } }), "Try 200 random files first"));
}

async function saveCats(next) {
  try { S = await api("/api/categories", { categories: next.map(({ key, kind, label, emoji, rule }) => ({ key, kind, label, emoji, rule })) }); }
  catch (e) { return; }
  setCats(S.categories); buildCards(); renderPanel();
}

async function pickFolder(key) {
  const prompt = key === "source" ? "Choose a folder with your photos (you can add more after)" : "Choose where to save the sorted folders";
  try {
    const r = await api("/api/pick", { prompt });
    if (r.path) {
      if (key === "source") await addSources([r.path]);
      else await choose(key, r.path);
    }
  } catch (e) {}
}
async function addSources(paths) {
  const incoming = (Array.isArray(paths) ? paths : [paths])
    .map(s => String(s || "").trim().replace(/^["']|["']$/g, "")).filter(Boolean);
  if (!incoming.length) return;
  const merged = pick.sources.slice();
  for (const p of incoming) {
    if (!merged.some(x => x.toLowerCase() === p.toLowerCase())) merged.push(p);
  }
  await refreshSourcesPeek(merged);
}
async function removeSource(idx) {
  const next = pick.sources.filter((_, i) => i !== idx);
  if (!next.length) {
    pick.sources = []; pick.source = null; pick.peek = null; pick.dest = null; pick.sourcesDone = false;
    resetStageForSetup(); renderPanel(); setHeader();
    return;
  }
  await refreshSourcesPeek(next);
}
async function refreshSourcesPeek(list) {
  const prevSources = pick.sources.slice();
  const prevPeek = pick.peek;
  pick.sources = list;
  pick.source = list[0];
  pick.peek = null;
  pick.dest = null;
  renderPanel(); setHeader();
  try {
    const pk = await api("/api/peek", { sources: list });
    pick.peek = pk;
    pick.sources = pk.sources || list;
    pick.source = pk.source;
    if (pk.previews && pk.previews.length) buildSphere(pk.previews.map(u => () => el("img", { src: u, alt: "" })));
  } catch (e) {
    pick.sources = prevSources;
    pick.source = prevSources[0] || null;
    pick.peek = prevPeek;
    if (!prevSources.length) resetStageForSetup();
  }
  renderPanel(); setHeader();
}
async function choose(key, pathOrList) {
  if (key === "source") {
    const list = (Array.isArray(pathOrList) ? pathOrList : String(pathOrList || "").split(/[\r\n;]+/))
      .map(s => s.trim().replace(/^["']|["']$/g, "")).filter(Boolean);
    if (!list.length) return toast("Pick at least one folder first.");
    await refreshSourcesPeek(list);
    if (pick.peek && (pick.peek.photos || pick.peek.videos)) pick.sourcesDone = true;
  } else {
    if (!pathOrList) return toast("Pick a folder first.");
    pick[key] = pathOrList; pick.typing = null;
  }
  renderPanel(); setHeader();
}

function resetStageForSetup() {
  $("sphere").replaceChildren(); tiles = [];
  $("fly").replaceChildren();
  document.body.classList.remove("is-done");
  run = "idle";
  buildCards();
}

/* Top-bar button: asks for whatever is missing, then starts. After sorting it replays. */
function sortWithClaude() {
  if (mode === "running") return;
  if (mode === "done") return replay();
  if (!pick.sourcesDone) {
    if (pick.sources.length) { pick.sourcesDone = true; renderPanel(); return; }
    return (S.can_pick || S.platform === "darwin") ? pickFolder("source") : (pick.typing = "source", renderPanel());
  }
  if (!pick.dest) return (S.can_pick || S.platform === "darwin") ? pickFolder("dest") : (pick.typing = "dest", renderPanel());
  startSorting();
}

async function startSorting() {
  if (!pick.source || !pick.dest) return sortWithClaude();
  const files = pick.peek ? pick.peek.photos + pick.peek.videos : 0;
  if (pick.labeler === "jev") {
    if (!S.jev_key) return toast("Add JEV_KEY=your-key to a .env file in this folder to use Jev.");
    if (!await confirmPaid(Math.min(files, pick.sample ? 200 : files))) return;
  }
  if (pick.labeler === "claude" && S.claude_cli === false) return toast("Neither Antigravity CLI (`agy`) nor Claude Code (`claude`) is installed.");
  try {
    S = await api("/api/sort", { source: pick.source, sources: pick.sources, dest: pick.dest, labeler: pick.labeler, limit: pick.sample ? 200 : 0 });
  } catch (e) { return; }
  runInfo = { files: pick.sample ? Math.min(200, files) : files, bytes: pick.peek ? pick.peek.bytes * (pick.sample ? Math.min(1, 200 / Math.max(1, files)) : 1) : 0 };
  beginRunning();
}

/* ---------- running: poll the server and animate as labels arrive ---------- */
let monitor, lastLabelsAt = 0, libraryLoaded = false, dupesMarked = false, finishing = false;
function beginRunning() {
  mode = "running"; run = "live"; libraryLoaded = false; dupesMarked = false; finishing = false;
  queue.length = 0;
  document.body.classList.remove("is-done");
  $("fly").replaceChildren();
  setHeader(); renderPanel(); buildCards();
  clearInterval(monitor);
  monitor = setInterval(pollRun, 900);
  pollRun();
}
async function pollRun() {
  let s;
  try { s = await fetch("/api/state", { cache: "no-store" }).then(r => r.json()); } catch (e) { return; }
  S = s;
  const j = S.job;
  if (!runInfo.files) runInfo = { files: S.files || 0, bytes: S.bytes || 0 };
  setPill("busy", NAMES[j.phase] || "Working");
  // after the scan (or Google Photos auth/pick/stream), swap the preview sphere for the real library
  if (!libraryLoaded && j.phase && !["scan", "gphotos_auth", "gphotos_pick", "gphotos_stream"].includes(j.phase)) {
    libraryLoaded = true;
    await loadLibrary(false);
    runInfo = { files: items.length, bytes: items.reduce((s, r) => s + r.bytes, 0) };
    buildCards(); sphereFromItems(); setHeader();
  }
  if (libraryLoaded && !dupesMarked && ["label", "apply", "done"].includes(j.phase)) {
    dupesMarked = true;
    const d = await getJSON("dupes.json");
    dupeIds = new Set((d || []).flatMap(g => g.dupes));
    items.forEach(it => it.dupe = dupeIds.has(it.id));
  }
  if (libraryLoaded && ["label", "apply", "done"].includes(j.phase) && performance.now() - lastLabelsAt > 1200) {
    lastLabelsAt = performance.now();
    const live = await fetch("/api/labels", { cache: "no-store" }).then(r => r.json()).catch(() => ({}));
    for (const [id, key] of Object.entries(live)) {
      const it = byId[id];
      if (it && !flown.has(it.id) && !queue.includes(it)) { it.cat = key; queue.push(it); }
    }
  }
  renderPanel();
  if (!j.running) {
    clearInterval(monitor);
    if (j.code !== 0) { setPill(null, "Stopped"); toast("Sorting stopped. See the details in the panel."); return; }
    // final labels (with any hand moves), then let the rest fly in
    const final = await getJSON("labels.json") || {};
    items.forEach(it => { if (final[it.id]) it.cat = final[it.id]; if (!flown.has(it.id) && !queue.includes(it)) queue.push(it); });
    finishing = true;
    if (landed >= items.length) celebrate();
  }
}
function runCard() {
  const j = S.job || {};
  const failed = !j.running && j.code && j.code !== 0;
  const steps = (j.phases || []).map(p => {
    const idx = j.phases.indexOf(p), cur = j.phases.indexOf(j.phase);
    const state = j.phase === "done" || idx < cur ? "ok" : p === j.phase ? (failed ? "bad" : "now") : "";
    return el("li", { class: state }, state === "ok" ? icon("check") : el("i", {}), { gphotos_auth: "Sign in", gphotos_pick: "Pick", gphotos_stream: "Stream", scan: "Scan", dupes: "Duplicates", label: "Label", apply: "Folders" }[p]);
  });
  const pct = j.total ? Math.round(j.done / j.total * 100) : 0;
  return el("div", { class: "run" },
    el("div", { class: "run-h" }, el("b", {}, failed ? "Something went wrong" : NAMES[j.phase] || "Getting ready"),
      el("span", { class: "num", id: "timer" }, "")),
    el("div", { class: "pbar" }, el("i", { style: `width:${failed ? 100 : pct}%` })),
    el("ol", { class: "phases" }, steps),
    failed ? el("pre", { class: "log" }, (j.log || []).slice(-8).join("\n")) : null,
    failed ? el("button", { class: "mx-btn small solid", onclick: startSorting }, "Try again") : null);
}
function paintTimer() {
  const t = $("timer"); if (!t || !S.job || !S.job.started) return;
  const now = Date.now() / 1000;
  const elapsed = S.job.running ? now - S.job.started : S.job.now - S.job.started;
  const left = S.job.running ? remaining() - (now - S.job.now) : 0;
  t.textContent = `${mmss(Math.max(0, elapsed))} · ${S.job.running ? (left > 5 ? roughly(left) + " left" : "almost done") : "done"}`;
}

/* ---------- dialogs: edit folders, browse a folder, view a photo, paid confirm ---------- */
function closeAll() { $("overlay").replaceChildren(); document.removeEventListener("keydown", lbKeys); }
function overlay(...nodes) { closeAll(); $("overlay").append(...nodes); paintIcons($("overlay")); }
addEventListener("keydown", e => { if (e.key === "Escape" && !document.querySelector(".lightbox")) closeAll(); });

function confirmPaid(n) {
  return new Promise(res => {
    const done = v => { closeAll(); res(v); };
    overlay(el("div", { class: "fb-scrim", onclick: e => e.target === e.currentTarget && done(false) },
      el("div", { class: "fb-dialog pc", role: "dialog" },
        el("div", { class: "fb-head" }, el("h2", {}, "Label with Jev"), el("button", { class: "mx-icon", onclick: () => done(false), "aria-label": "Close" }, icon("x"))),
        el("div", { class: "pc-list" }, el("div", { class: "pc-choice" },
          el("div", {}, el("b", {}, `${fmt(n)} files, about ${fmt(n * TOKENS_PER_FILE)} tokens`),
            el("p", {}, "Sends a small 280px preview of each file to TypeSafe's Jev model, never the original. Check the per-token price on console.typesafe.ai.")),
          el("button", { class: "mx-btn solid", onclick: () => done(true) }, "Spend tokens"))),
        el("p", { class: "pc-note" }, "Already-labelled files are skipped, so you can stop and resume."))));
  });
}

function openFolders() {
  const draft = cats.map(c => ({ ...c }));
  const list = el("div", { class: "folder-list" });
  const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 24) || "folder";
  function row(c) {
    const seg = el("div", { class: "mx-seg" }, ["photo", "video"].map(k => el("button", { "aria-pressed": c.kind === k, onclick: () => { c.kind = k; render(); } }, k === "photo" ? "Photos" : "Videos")));
    return el("div", { class: "folder-row" },
      el("input", { class: "emoji", value: c.emoji || "📁", "aria-label": "Emoji", oninput: e => c.emoji = e.target.value }),
      el("input", { value: c.label, placeholder: "Folder name", "aria-label": "Folder name", oninput: e => c.label = e.target.value }),
      el("input", { class: "rule", value: c.rule || "", placeholder: "What goes in here, in plain words", "aria-label": "Rule", oninput: e => c.rule = e.target.value }),
      seg,
      el("button", { class: "mx-icon", "aria-label": `Delete ${c.label}`, onclick: () => { draft.splice(draft.indexOf(c), 1); render(); } }, icon("trash")));
  }
  function render() {
    list.replaceChildren(el("h4", {}, "Photo folders"), ...draft.filter(c => c.kind === "photo").map(row),
      el("h4", {}, "Video folders"), ...draft.filter(c => c.kind === "video").map(row));
    paintIcons(list);
  }
  const add = kind => () => { draft.push({ key: "", kind, label: "", emoji: kind === "photo" ? "📁" : "🎬", rule: "" }); render(); };
  async function saveIt() {
    for (const c of draft) {
      if (!c.label.trim()) return toast("Every folder needs a name.");
      c.label = c.label.trim(); c.rule = (c.rule || "").trim() || c.label;
      if (!c.key) { let k = slug(c.label), i = 2; while (draft.some(d => d !== c && d.key === k)) k = slug(c.label) + "-" + i++; c.key = k; }
    }
    await saveCats(draft);
    closeAll();
    if (mode === "done") toast("Saved. Press New sort and sort again so files can use the new folders.");
  }
  render();
  overlay(el("div", { class: "fb-scrim", onclick: e => e.target === e.currentTarget && closeAll() },
    el("div", { class: "fb-dialog", role: "dialog", "aria-label": "Edit folders" },
      el("div", { class: "fb-head" }, el("h2", {}, "Folders"), el("button", { class: "mx-icon", onclick: closeAll, "aria-label": "Close" }, icon("x"))),
      el("div", { class: "fb-rows" }, list,
        el("p", { class: "note" }, "The rule is what Claude reads, so describe each folder the way you'd explain it to a friend.")),
      el("div", { class: "fb-foot" },
        el("button", { class: "mx-btn", onclick: add("photo") }, icon("plus"), "Photo folder"),
        el("button", { class: "mx-btn", onclick: add("video") }, icon("plus"), "Video folder"),
        el("span", { class: "spacer" }),
        el("button", { class: "mx-btn ghost", onclick: closeAll }, "Cancel"),
        el("button", { class: "mx-btn solid", onclick: saveIt }, "Save folders")))));
}

function confirmDelete(title, message, confirmLabel = "Delete copies") {
  return new Promise(res => {
    const scrim = el("div", { class: "fb-scrim", style: "z-index:9999", onclick: e => { if (e.target === scrim) done(false); } });
    const done = v => { scrim.remove(); res(v); };
    scrim.append(el("div", { class: "fb-dialog pc", role: "dialog", "aria-label": title },
      el("div", { class: "fb-head" }, el("h2", {}, title), el("button", { class: "mx-icon", onclick: () => done(false), "aria-label": "Close" }, icon("x"))),
      el("div", { class: "pc-list" }, el("div", { class: "pc-choice" },
        el("div", {}, el("b", {}, "Deletes sorted copies only"),
          el("p", {}, message)),
        el("button", { class: "mx-btn danger-solid", onclick: () => done(true) }, icon("trash"), confirmLabel))),
      el("p", { class: "pc-note" }, "Your original photos in the source folder are never deleted or modified.")));
    $("overlay").append(scrim);
    paintIcons(scrim);
  });
}

async function confirmAndDeleteFolder(c, kind, reopen = false) {
  const isDupes = kind === "dupes";
  const folderName = isDupes ? "_Review/duplicates" : c.label.replace(/&/g, "and").replace(/\//g, "-");
  const all = items.filter(i => isDupes ? i.dupe : !i.dupe && i.cat === c.key);
  const msg = isDupes
    ? `Remove all ${fmt(all.length)} duplicate copies inside _Review/duplicates (${size(all.reduce((s, r) => s + r.bytes, 0))})?`
    : `Remove the "${folderName}" folder and its ${fmt(all.length)} sorted copies inside your output folder?`;
  if (!await confirmDelete(isDupes ? "Delete all duplicates?" : `Delete "${c.label}" copies?`, msg, isDupes ? "Delete duplicates" : "Delete folder")) return;
  try {
    const res = await api("/api/delete", { mode: "folder", kind, folder: folderName, key: c.key });
    S = res.state || S;
    await loadLibrary(true);
    fillStatic(); showDone(false); setHeader();
    if (reopen) closeAll();
    toast(`Deleted ${fmt(res.deleted_files)} copied ${res.deleted_files === 1 ? "file" : "files"} (${size(res.freed_bytes)} freed). Originals untouched.`);
  } catch (e) {}
}

async function confirmAndDeletePhoto(it, kind, folderName, list, afterFn) {
  const msg = kind === "person"
    ? `Remove "${it.name}" from By Person/${folderName}?`
    : `Remove the sorted copy of "${it.name}" from ${kind === "dupes" ? "_Review/duplicates" : folderName}?`;
  if (!await confirmDelete(`Delete "${it.name}" copy?`, msg, "Delete copy")) return false;
  try {
    const res = await api("/api/delete", { mode: "photo", id: it.id, kind, folder: folderName });
    S = res.state || S;
    await loadLibrary(true);
    fillStatic(); showDone(false); setHeader();
    toast(`Deleted copy of ${it.name}. Original untouched.`);
    if (afterFn) afterFn();
    return true;
  } catch (e) { return false; }
}

async function confirmAndDeletePhotos(ids, kind, folderName, afterFn) {
  const list = ids.map(id => byId[id]).filter(Boolean);
  if (!list.length) return false;
  const totalBytes = list.reduce((s, r) => s + (r.bytes || 0), 0);
  const label = kind === "dupes" ? "duplicate copies" : (kind === "person" ? `copies from By Person/${folderName}` : `sorted copies from ${folderName}`);
  if (!await confirmDelete(`Delete ${fmt(list.length)} selected ${list.length === 1 ? "photo" : "photos"}?`,
    `Remove ${fmt(list.length)} ${label} (${size(totalBytes)})?`, `Delete ${fmt(list.length)} selected`)) return false;
  try {
    const res = await api("/api/delete", { mode: "photos", ids: list.map(r => r.id), kind, folder: folderName });
    S = res.state || S;
    await loadLibrary(true);
    fillStatic(); showDone(false); setHeader();
    toast(`Deleted ${fmt(res.deleted_files)} copied ${res.deleted_files === 1 ? "file" : "files"} (${size(res.freed_bytes)} freed). Originals untouched.`);
    if (afterFn) afterFn();
    return true;
  } catch (e) { return false; }
}

function openFolder(c, selState = null) {
  if (c.key === "face-recognition" && facesData && facesData.people && facesData.people.length) {
    viewMode = "people";
    applyView();
    return;
  }
  const isDupes = c.key === "_dupes";
  const folderName = isDupes ? "_Review/duplicates" : c.label.replace(/&/g, "and").replace(/\//g, "-");
  const all = items.filter(i => isDupes ? i.dupe : !i.dupe && i.cat === c.key);
  const sel = selState || { on: false, ids: new Set() };
  const toggleId = id => { if (sel.ids.has(id)) sel.ids.delete(id); else sel.ids.add(id); openFolder(c, sel); };
  const rerender = () => openFolder(c, sel);

  let bodyNode;
  if (isDupes && dupeCompare && all.length) {
    const listEl = el("div", { class: "dup-list" });
    all.forEach((it, k) => {
      const info = dupeInfo[it.id] || {};
      const kept = byId[info.keepId];
      const dType = info.type || "exact";
      const keptFolder = kept && catBy[kept.cat] ? catBy[kept.cat].label : "Kept";
      const picked = sel.ids.has(it.id);
      const side = (obj, role) => {
        if (!obj) return el("div", { class: "dup-side" }, el("span", { class: "mx-sub" }, "Kept copy not in library"));
        const isKeep = role === "keep";
        return el("div", { class: "dup-side" },
          !isKeep && sel.on ? el("input", {
            type: "checkbox",
            class: "dup-sel-cb",
            checked: picked,
            "aria-label": `Select duplicate #${obj.id} ${obj.name}`,
            onchange: () => toggleId(obj.id),
          }) : null,
          el("button", {
            class: "dup-thumb",
            onclick: () => !isKeep && sel.on ? toggleId(obj.id) : lightbox(all, k, { kind: "dupes", folder: folderName, compare: true, reopenFolder: rerender }),
            title: `View #${obj.id} ${obj.name}`,
          }, el("img", { src: obj.src, alt: obj.name, loading: "lazy" })),
          el("div", { class: "dup-meta" },
            el("div", { class: "dup-title" },
              el("span", { class: "dup-badge " + (isKeep ? "keep" : dType) }, isKeep ? "Original kept" : `Duplicate · ${dType}`),
              el("span", {}, `#${obj.id}`)),
            el("div", { class: "dup-file", title: obj.name }, `${obj.name} · ${size(obj.bytes)}${obj.w && obj.h ? ` · ${obj.w}×${obj.h}` : ""}`),
            el("div", { class: "dup-path", title: obj.path }, isKeep ? `Folder: ${keptFolder} — ${obj.path}` : obj.path),
            el("div", { class: "dup-acts" },
              !DEMO ? el("button", { class: "mx-btn small", onclick: () => api("/api/open", { id: obj.id }) }, icon("reveal"), "Open location") : null,
              !isKeep && !DEMO && S.sorted && !sel.on ? el("button", {
                class: "mx-btn small danger",
                onclick: () => confirmAndDeletePhoto(obj, "dupes", folderName, all, rerender),
              }, icon("trash"), "Delete duplicate") : null)));
      };
      listEl.append(el("div", { class: "dup-row" + (picked ? " is-picked" : "") }, side(kept, "keep"), side(it, "dupe")));
    });
    paintIcons(listEl);
    bodyNode = listEl;
  } else {
    const grid = el("div", { class: "browse" });
    let shown = 0;
    const more = () => {
      grid.querySelector(".more")?.remove();
      const from = shown;
      all.slice(from, from + 120).forEach((it, k) => {
        const info = isDupes ? dupeInfo[it.id] : null;
        const picked = sel.ids.has(it.id);
        const tile = el("div", { class: "tile" + (picked ? " is-picked" : "") },
          el("button", { onclick: () => sel.on ? toggleId(it.id) : lightbox(all, from + k, { kind: isDupes ? "dupes" : "category", folder: folderName, compare: isDupes && dupeCompare, reopenFolder: rerender }), "aria-label": it.name },
            el("img", { src: it.src, alt: "", loading: "lazy" }),
            info ? el("span", { class: "tile-tag" }, `#${it.id} · ${info.type}`) : null,
            it.kind === "video" ? el("span", { class: "vid" }, "▶ " + (it.duration ? Math.round(it.duration) + "s" : "video")) : null),
          sel.on ? el("button", {
            class: "sel-check" + (picked ? " on" : ""),
            "aria-label": `${picked ? "Deselect" : "Select"} ${it.name}`,
            onclick: e => { e.stopPropagation(); toggleId(it.id); },
          }, picked ? "✓" : "") : (!DEMO && S.sorted ? el("button", {
            class: "del-tile",
            title: `Delete ${isDupes ? "duplicate " : ""}copy of ${it.name}`,
            "aria-label": `Delete copy of ${it.name}`,
            onclick: e => { e.stopPropagation(); confirmAndDeletePhoto(it, isDupes ? "dupes" : "category", folderName, all, rerender); },
          }, icon("trash")) : null));
        grid.append(tile);
      });
      paintIcons(grid);
      shown += 120;
      if (shown < all.length) grid.append(el("button", { class: "mx-btn more", onclick: more }, `Show ${fmt(Math.min(120, all.length - shown))} more`));
    };
    more();
    bodyNode = all.length ? grid : el("p", { class: "mx-empty", style: "padding:22px" }, "Nothing in this folder yet.");
  }

  const compareBtn = isDupes && all.length ? el("button", {
    class: "mx-btn small" + (dupeCompare ? " solid" : ""),
    "aria-pressed": dupeCompare,
    onclick: () => { dupeCompare = !dupeCompare; rerender(); },
  }, icon("images"), dupeCompare ? "Showing original" : "Show original") : null;

  const selectBtn = !DEMO && S.sorted && all.length ? el("button", {
    class: "mx-btn small" + (sel.on ? " solid" : ""),
    "aria-pressed": sel.on,
    onclick: () => { sel.on = !sel.on; if (!sel.on) sel.ids.clear(); rerender(); },
  }, sel.on ? "Done selecting" : "Select") : null;

  const selAllBtn = sel.on && all.length ? el("button", {
    class: "mx-btn small ghost",
    onclick: () => {
      if (sel.ids.size === all.length) sel.ids.clear();
      else all.forEach(i => sel.ids.add(i.id));
      rerender();
    },
  }, sel.ids.size === all.length ? "Clear all" : "Select all") : null;

  const delSelBtn = sel.on && sel.ids.size ? el("button", {
    class: "mx-btn small danger-solid",
    onclick: () => confirmAndDeletePhotos([...sel.ids], isDupes ? "dupes" : "category", folderName, () => {
      sel.ids.clear();
      sel.on = false;
      rerender();
    }),
  }, icon("trash"), `Delete selected (${fmt(sel.ids.size)})`) : null;

  overlay(el("div", { class: "fb-scrim", onclick: e => e.target === e.currentTarget && closeAll() },
    el("div", { class: "fb-dialog wide", role: "dialog", "aria-label": c.label },
      el("div", { class: "fb-head" }, el("h2", {}, c.emoji || "📁", ` ${c.label}`, el("span", { class: "mx-count" }, sel.on && sel.ids.size ? `${fmt(sel.ids.size)}/${fmt(all.length)}` : fmt(all.length))),
        el("div", { class: "acts" },
          compareBtn,
          selectBtn,
          selAllBtn,
          delSelBtn,
          !sel.on && S.sorted && !DEMO && all.length ? el("button", { class: "mx-btn small danger", onclick: () => confirmAndDeleteFolder(c, isDupes ? "dupes" : "category", true) }, icon("trash"), isDupes ? "Delete all duplicates" : "Delete folder") : null,
          !sel.on && S.sorted && !DEMO ? el("button", { class: "mx-btn small", onclick: () => api("/api/open", { folder: folderName }) }, icon("folder"), S.platform === "darwin" ? "Open in Finder" : "Open folder") : null,
          el("button", { class: "mx-icon", onclick: closeAll, "aria-label": "Close" }, icon("x")))),
      bodyNode)));
}

/* ---------- face recognition ("By person") view ---------- */
let faceMonitor = null;
async function runFaceGrouping() {
  if (S.job && S.job.running) return toast("Wait for the current task to finish.");
  viewMode = "people";
  applyView();
  try {
    S = await api("/api/run", { step: "faces" });
  } catch (e) { return; }
  clearInterval(faceMonitor);
  faceMonitor = setInterval(pollFaces, 900);
  pollFaces();
}
async function pollFaces() {
  let s;
  try { s = await fetch("/api/state", { cache: "no-store" }).then(r => r.json()); } catch (e) { return; }
  S = s;
  const j = S.job || {};
  if (j.running && j.step === "faces") {
    setPill("busy", `Grouping faces ${j.total ? `${j.done}/${j.total}` : ""}`);
    renderPeopleBoard();
    return;
  }
  clearInterval(faceMonitor);
  if (j.code !== 0 && j.step === "faces") {
    setPill(null, "Stopped");
    toast("Face grouping stopped. Check the details in By person.");
    renderPeopleBoard();
    return;
  }
  facesData = await getJSON("faces.json");
  setHeader();
  showDone(false);
  renderPeopleBoard();
  toast(`Grouped into ${facesData ? facesData.people.length : 0} people folders.`);
}
function renderPeopleBoard() {
  const root = $("peopleView");
  const j = S.job || {};
  if (j.running && j.step === "faces") {
    const pct = j.total ? Math.round((j.done / j.total) * 100) : 0;
    root.replaceChildren(el("div", { class: "people-empty" },
      el("b", {}, "Scanning photos for faces locally…"),
      el("p", {}, `${fmt(j.done || 0)} of ${fmt(j.total || items.filter(i => i.kind === "photo").length)} photos checked using YuNet + SFace. Originals are never modified.`),
      el("div", { class: "pbar people-progress" }, el("i", { style: `width:${pct}%` }))));
    return;
  }
  if (!facesData || (!facesData.people?.length && !facesData.other_photo_ids?.length && !facesData.no_face_ids?.length)) {
    const failed = !j.running && j.step === "faces" && j.code && j.code !== 0;
    root.replaceChildren(el("div", { class: "people-empty" },
      el("b", {}, failed ? "Face grouping failed" : "No face groups yet"),
      el("p", {}, failed ? (j.log || []).slice(-6).join("\n") : "Run local face recognition (YuNet + SFace) to copy your photos into By Person folders. Your original folder stays untouched."),
      el("button", { class: "mx-btn solid", onclick: runFaceGrouping }, icon("user"), failed ? "Try again" : "Group by face")));
    paintIcons(root);
    return;
  }
  const stamp = Date.now();
  const head = el("div", { class: "people-head" },
    el("b", {}, `${fmt(facesData.people.length)} people detected`),
    el("span", { class: "mx-sub" }, `${fmt(facesData.total_faces)} faces across ${fmt(facesData.total_photos)} photos · local YuNet + SFace · originals untouched`),
    el("span", { class: "spacer" }),
    el("button", { class: "mx-btn small", onclick: () => api("/api/open", { folder: "By Person/people_guide.jpg" }).catch(() => toast("Could not open people guide.")) }, icon("images"), "People guide"),
    el("button", { class: "mx-btn small", onclick: () => api("/api/open", { folder: "By Person" }).catch(() => {}) }, icon("folder"), "Open By Person"),
    el("button", { class: "mx-btn small", onclick: runFaceGrouping }, icon("user"), "Re-run"));

  const personCard = (p, isSystem = false) => {
    const pids = p.photo_ids || [];
    const sample = p.samples && p.samples[0] ? `${BASE}${p.samples[0]}?${stamp}` : null;
    const strip = pids.slice(0, 4).map(id => byId[id]).filter(Boolean);
    const renameBtn = isSystem ? null : el("button", {
      class: "person-rename",
      title: `Rename ${p.label}`,
      "aria-label": `Rename ${p.label}`,
      onclick: e => { e.stopPropagation(); renamePerson(p); },
    }, icon("pencil"));
    const delBtn = el("button", {
      class: "person-rename",
      title: `Delete folder "${p.label}" copies`,
      "aria-label": `Delete ${p.label}`,
      onclick: e => { e.stopPropagation(); deletePersonFolder(p, false); },
    }, icon("trash"));
    return el("div", {
      class: "person-card" + (isSystem ? " system" : ""),
      role: "button",
      tabindex: "0",
      onclick: () => openPerson(p, isSystem),
      onkeydown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openPerson(p, isSystem); } },
    },
      el("div", { class: "person-top" },
        sample ? el("img", { class: "person-avatar", src: sample, alt: p.label, loading: "lazy" })
               : el("div", { class: "person-avatar placeholder" }, p.label === "_No face detected" ? "🖼️" : "👥"),
        el("div", { class: "person-meta" },
          el("div", { class: "person-name" }, el("span", {}, p.label)),
          el("div", { class: "person-sub" }, `${fmt(pids.length)} ${pids.length === 1 ? "photo" : "photos"}${p.face_count ? ` · ${fmt(p.face_count)} faces` : ""}`)),
        renameBtn, delBtn),
      strip.length ? el("div", { class: "person-strip" }, strip.map(it => el("img", { src: it.src, alt: "", loading: "lazy" }))) : null);
  };

  const cards = facesData.people.map(p => personCard(p, false));
  if (facesData.other_photo_ids?.length) {
    cards.push(personCard({ label: "_Other faces", photo_ids: facesData.other_photo_ids, samples: [] }, true));
  }
  if (facesData.no_face_ids?.length) {
    cards.push(personCard({ label: "_No face detected", photo_ids: facesData.no_face_ids, samples: [] }, true));
  }
  root.replaceChildren(head, el("div", { class: "people-grid" }, cards));
  paintIcons(root);
}
async function deletePersonFolder(p, closeModal = false) {
  const count = (p.photo_ids || []).length;
  if (!await confirmDelete(`Delete "${p.label}" copies?`, `Remove the By Person/${p.label} folder and its ${fmt(count)} copied photos?`, "Delete folder")) return;
  try {
    const res = await api("/api/delete", { mode: "folder", kind: "person", folder: p.label });
    S = res.state || S;
    facesData = await getJSON("faces.json");
    if (closeModal) closeAll();
    setHeader();
    showDone(false);
    renderPeopleBoard();
    toast(`Deleted ${fmt(res.deleted_files)} copied ${res.deleted_files === 1 ? "file" : "files"} from By Person/${p.label}. Originals untouched.`);
  } catch (e) {}
}
function openPerson(p, isSystem, selState = null) {
  const all = (p.photo_ids || []).map(id => byId[id]).filter(Boolean);
  const sel = selState || { on: false, ids: new Set() };
  const toggleId = id => { if (sel.ids.has(id)) sel.ids.delete(id); else sel.ids.add(id); openPerson(p, isSystem, sel); };
  const grid = el("div", { class: "browse" });
  const reopen = () => {
    const fresh = p.label === "_Other faces"
      ? { label: p.label, photo_ids: facesData?.other_photo_ids || [] }
      : p.label === "_No face detected"
        ? { label: p.label, photo_ids: facesData?.no_face_ids || [] }
        : facesData?.people?.find(x => x.label === p.label);
    if (fresh && (fresh.photo_ids || []).length) openPerson(fresh, isSystem, sel);
    else closeAll();
    renderPeopleBoard();
  };
  all.forEach((it, k) => {
    const picked = sel.ids.has(it.id);
    const tile = el("div", { class: "tile" + (picked ? " is-picked" : "") },
      el("button", { onclick: () => sel.on ? toggleId(it.id) : lightbox(all, k, { kind: "person", folder: p.label, reopenFolder: reopen }), "aria-label": it.name },
        el("img", { src: it.src, alt: "", loading: "lazy" })),
      sel.on ? el("button", {
        class: "sel-check" + (picked ? " on" : ""),
        "aria-label": `${picked ? "Deselect" : "Select"} ${it.name}`,
        onclick: e => { e.stopPropagation(); toggleId(it.id); },
      }, picked ? "✓" : "") : (!DEMO && S.sorted ? el("button", {
        class: "del-tile",
        title: `Remove ${it.name} from ${p.label}`,
        "aria-label": `Delete copy of ${it.name}`,
        onclick: e => { e.stopPropagation(); confirmAndDeletePhoto(it, "person", p.label, all, reopen); },
      }, icon("trash")) : null));
    grid.append(tile);
  });
  paintIcons(grid);
  const selectBtn = !DEMO && S.sorted && all.length ? el("button", {
    class: "mx-btn small" + (sel.on ? " solid" : ""),
    "aria-pressed": sel.on,
    onclick: () => { sel.on = !sel.on; if (!sel.on) sel.ids.clear(); openPerson(p, isSystem, sel); },
  }, sel.on ? "Done selecting" : "Select") : null;
  const selAllBtn = sel.on && all.length ? el("button", {
    class: "mx-btn small ghost",
    onclick: () => {
      if (sel.ids.size === all.length) sel.ids.clear();
      else all.forEach(i => sel.ids.add(i.id));
      openPerson(p, isSystem, sel);
    },
  }, sel.ids.size === all.length ? "Clear all" : "Select all") : null;
  const delSelBtn = sel.on && sel.ids.size ? el("button", {
    class: "mx-btn small danger-solid",
    onclick: () => confirmAndDeletePhotos([...sel.ids], "person", p.label, () => {
      sel.ids.clear(); sel.on = false; reopen();
    }),
  }, icon("trash"), `Delete selected (${fmt(sel.ids.size)})`) : null;
  overlay(el("div", { class: "fb-scrim", onclick: e => e.target === e.currentTarget && closeAll() },
    el("div", { class: "fb-dialog wide", role: "dialog", "aria-label": p.label },
      el("div", { class: "fb-head" },
        el("h2", {}, isSystem ? "📁" : "👤", ` ${p.label}`, el("span", { class: "mx-count" }, sel.on && sel.ids.size ? `${fmt(sel.ids.size)}/${fmt(all.length)}` : fmt(all.length))),
        el("div", { class: "acts" },
          selectBtn,
          selAllBtn,
          delSelBtn,
          !sel.on && !isSystem ? el("button", { class: "mx-btn small", onclick: () => renamePerson(p, true) }, icon("pencil"), "Rename") : null,
          !sel.on && S.sorted ? el("button", { class: "mx-btn small danger", onclick: () => deletePersonFolder(p, true) }, icon("trash"), "Delete folder") : null,
          !sel.on && S.sorted ? el("button", { class: "mx-btn small", onclick: () => api("/api/open", { folder: `By Person/${p.label}` }) }, icon("folder"), S.platform === "darwin" ? "Open in Finder" : "Open folder") : null,
          el("button", { class: "mx-icon", onclick: closeAll, "aria-label": "Close" }, icon("x")))),
      all.length ? grid : el("p", { class: "mx-empty", style: "padding:22px" }, "No photos in this group."))));
}
async function renamePerson(p, reopen = false) {
  const next = prompt(`Rename folder "${p.label}" inside By Person/:`, p.label);
  if (next == null) return;
  const trimmed = next.trim();
  if (!trimmed || trimmed === p.label) return;
  try {
    S = await api("/api/rename-person", { old_label: p.label, new_label: trimmed });
  } catch (e) { return; }
  facesData = await getJSON("faces.json");
  const updated = facesData?.people?.find(x => x.label === trimmed) || { ...p, label: trimmed };
  setHeader();
  renderPeopleBoard();
  if (reopen) openPerson(updated, false);
  toast(`Renamed to "${trimmed}".`);
}

let lbKeys = () => {};
function lightbox(list, i, ctx = null) {
  const it = list[i];
  const full = DEMO ? it.src : `/api/file/${it.id}`;
  const dInfo = it.dupe ? dupeInfo[it.id] : null;
  const kept = dInfo ? byId[dInfo.keepId] : null;
  const comparing = !!(kept && ctx && ctx.compare);
  const mediaEl = obj => obj.kind === "video" && !DEMO
    ? el("video", { src: `/api/file/${obj.id}`, controls: true, autoplay: obj === it, playsinline: true, poster: obj.src })
    : el("img", { src: DEMO ? obj.src : `/api/file/${obj.id}`, alt: obj.name });

  const mediaWrap = comparing
    ? el("div", { class: "media compare" },
        el("div", { class: "lb-pane" },
          el("div", { class: "lb-cap" }, el("span", { class: "dup-badge keep" }, "Original kept"), el("b", {}, `#${kept.id} ${kept.name}`), el("span", { class: "path", title: kept.path }, kept.path)),
          mediaEl(kept)),
        el("div", { class: "lb-pane" },
          el("div", { class: "lb-cap" }, el("span", { class: "dup-badge " + (dInfo.type || "exact") }, `Duplicate · ${dInfo.type || "exact"}`), el("b", {}, `#${it.id} ${it.name}`), el("span", { class: "path", title: it.path }, it.path)),
          mediaEl(it)))
    : el("div", { class: "media" }, mediaEl(it));

  const move = el("select", { class: "mx-select", "aria-label": "Move to folder", onchange: async e => {
    const key = e.target.value;
    try { await api("/api/move", { id: it.id, key }); } catch (err) { return; }
    it.cat = key; it.dupe = false; dupeIds.delete(it.id);
    toast(`Moved to ${catBy[key].label}. It moves on disk the next time you sort.`);
    fillStatic(); showDone(false);
  } }, cats.filter(c => c.kind === it.kind).map(c => el("option", { value: c.key, selected: c.key === it.cat }, `${c.emoji || ""} ${c.label}`)));

  const compareBtn = kept ? el("button", {
    class: "mx-btn small" + (comparing ? " solid" : ""),
    "aria-pressed": comparing,
    onclick: () => lightbox(list, i, { ...(ctx || {}), compare: !comparing }),
  }, icon("images"), comparing ? "Hide original" : "Show original") : null;

  const delPhotoBtn = !DEMO && S.sorted && ctx ? el("button", {
    class: "mx-btn small danger",
    onclick: () => confirmAndDeletePhoto(it, ctx.kind, ctx.folder, list, () => {
      box.remove();
      document.removeEventListener("keydown", lbKeys);
      if (ctx.reopenFolder) ctx.reopenFolder();
    }),
  }, icon("trash"), ctx.kind === "dupes" ? "Delete duplicate only" : "Delete copy") : null;

  const infoText = kept
    ? `#${it.id} · ${size(it.bytes)} · kept is #${kept.id} (${kept.name}) · ${i + 1} of ${fmt(list.length)}`
    : `#${it.id} · ${size(it.bytes)}${it.taken ? " · " + new Date(it.taken * 1000).toLocaleDateString() : ""} · ${i + 1} of ${fmt(list.length)}`;

  const box = el("div", { class: "lightbox", role: "dialog", "aria-label": it.name },
    mediaWrap,
    el("div", { class: "bar" },
      el("b", {}, it.name), el("small", { title: it.path }, infoText),
      el("span", { class: "spacer" }),
      compareBtn,
      el("small", {}, "Move to"), move,
      delPhotoBtn,
      DEMO ? null : el("button", { class: "mx-btn small", onclick: () => api("/api/open", { id: it.id }) }, icon("reveal"), kept ? "Open file location" : "Show original")),
    el("button", { class: "nav prev", "aria-label": "Previous", onclick: () => i > 0 && lightbox(list, i - 1, ctx) }, icon("left")),
    el("button", { class: "nav next", "aria-label": "Next", onclick: () => i < list.length - 1 && lightbox(list, i + 1, ctx) }, icon("right")),
    el("button", { class: "mx-icon close", "aria-label": "Close", onclick: () => { box.remove(); document.removeEventListener("keydown", lbKeys); } }, icon("x")));
  document.querySelector(".lightbox")?.remove();
  document.removeEventListener("keydown", lbKeys);
  lbKeys = e => {
    if (e.key === "ArrowLeft" && i > 0) lightbox(list, i - 1, ctx);
    if (e.key === "ArrowRight" && i < list.length - 1) lightbox(list, i + 1, ctx);
    if (e.key === "Escape") { box.remove(); document.removeEventListener("keydown", lbKeys); }
  };
  document.addEventListener("keydown", lbKeys);
  $("overlay").append(box);
  paintIcons(box);
}

function shuffle(a) { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }

/* ---------- start ---------- */
function newSort() {
  mode = "setup";
  pick.source = pick.peek = pick.dest = null; pick.sources = []; pick.sourcesDone = false; pick.typing = null;
  resetStageForSetup(); setHeader(); renderPanel();
  setPill(null, "Choose your photos");
}
async function init() {
  paintIcons();
  if (DEMO) {
    const c = await getJSON("categories.json"); setCats(c);
    await loadLibrary(true);
    S = { source: "~/Pictures/Camera roll (demo)", platform: "demo" };
  } else {
    try { S = await api("/api/state"); } catch (e) { S = {}; }
    setCats(S.categories);
  }
  buildCards();
  if (!DEMO && S.job && S.job.running && S.job.step === "sort") {
    pick.source = S.source;
    runInfo = { files: S.files, bytes: S.bytes };
    beginRunning();
  } else if (!DEMO && S.job && S.job.running && S.job.step === "faces") {
    await loadLibrary(true);
    mode = "done"; viewMode = "people"; pick.source = S.source;
    fillStatic(); showDone(false); setHeader();
    clearInterval(faceMonitor);
    faceMonitor = setInterval(pollFaces, 900);
    pollFaces();
  } else if (DEMO || (S.steps && S.steps.apply)) {
    if (!DEMO) await loadLibrary(true);
    mode = "done"; sphereFromItems(); fillStatic(); showDone(false);
    pick.source = S.source;
  } else {
    mode = "setup"; setPill(null, "Choose your photos");
  }
  setHeader(); renderPanel();
  requestAnimationFrame(tick);
  const qSources = params.get("sources") || params.get("source");
  if (!DEMO && qSources && mode !== "running") {  // ?sources=...&dest=... fills one or more folders in, ready to press Start
    if (mode === "done") newSort();
    await choose("source", qSources);
    if (pick.source) await choose("dest", params.get("dest") || (pick.peek && pick.peek.suggested_dest) || pick.source + " (sorted)");
  }
  if (params.has("auto") && mode === "done") setTimeout(replay, 1200);
}
function openConnectModal(initialTab = null) {
  const cfg = S.config || {};
  let tab = initialTab || (["ollama", "clip"].includes(S.label_backend) ? "opensource" : (S.label_backend === "claude" ? "claude" : "agy"));
  let osMode = (cfg.provider === "ollama") ? "ollama" : "clip";
  const form = {
    agy_model: cfg.agy_model || "gemini-4-hydrogen-low",
    claude_model: cfg.claude_model || "sonnet",
    workers: cfg.workers || 4,
    ollama_host: cfg.ollama_host || "http://127.0.0.1:11434",
    ollama_model: cfg.ollama_model || (S.ollama_models && S.ollama_models[0]) || "llava",
    clip_model: cfg.clip_model || "openai/clip-vit-base-patch32",
    run_analysis: !!(S.steps && S.steps.scan),
    force_relabel: false,
  };
  let connTimer = null;

  const dialog = el("div", { class: "fb-dialog", role: "dialog", "aria-label": "Connect AI", style: "width:min(680px,100%)" });
  const scrim = el("div", { class: "fb-scrim", onclick: e => { if (e.target === scrim) close(); } }, dialog);
  const close = () => { clearInterval(connTimer); scrim.remove(); };

  const submitConnect = async () => {
    const provider = tab === "opensource" ? osMode : tab;
    try {
      const res = await api("/api/connect", { provider, ...form });
      S = res.state || S;
      pick.labeler = provider;
      setHeader();
      if (!res.started_job) {
        toast(`Connected to ${provider === "agy" ? "Antigravity" : provider === "claude" ? "Claude" : provider === "ollama" ? "Ollama" : "Offline CLIP"}.`);
        close();
        return;
      }
      render();
      clearInterval(connTimer);
      connTimer = setInterval(async () => {
        try { S = await fetch("/api/state", { cache: "no-store" }).then(r => r.json()); } catch (e) { return; }
        render();
        if (!S.job || !S.job.running) {
          clearInterval(connTimer);
          setHeader();
          if (S.job && S.job.code === 0) {
            await loadLibrary(true);
            fillStatic(); showDone(false); setHeader();
            toast("Setup & background analysis complete!");
          }
        }
      }, 900);
    } catch (e) {}
  };

  const render = () => {
    const j = S.job || {};
    const busy = j.running && j.step === "connect";
    const cards = el("div", { class: "conn-grid" },
      el("button", { class: "conn-card" + (tab === "agy" ? " on" : ""), onclick: () => { tab = "agy"; render(); } },
        el("b", {}, "Antigravity"),
        el("small", {}, "Uses your signed-in Antigravity CLI (agy). No API key needed."),
        el("span", { class: "conn-status" + (S.agy_cli ? " ok" : "") }, S.agy_cli ? "● Installed" : "○ Not detected")),
      el("button", { class: "conn-card" + (tab === "claude" ? " on" : ""), onclick: () => { tab = "claude"; render(); } },
        el("b", {}, "Claude"),
        el("small", {}, "Uses Claude Code CLI (claude). Sign in with your Claude plan."),
        el("span", { class: "conn-status" + (S.claude_raw_cli ? " ok" : "") }, S.claude_raw_cli ? "● Installed" : "○ Not detected")),
      el("button", { class: "conn-card" + (tab === "opensource" ? " on" : ""), onclick: () => { tab = "opensource"; render(); } },
        el("b", {}, "Open Source"),
        el("small", {}, "100% local Ollama or offline CLIP. Zero login, zero API keys."),
        el("span", { class: "conn-status" + ((S.ollama_ok || S.clip_ok) ? " ok" : "") },
          S.ollama_ok ? "● Ollama ready" : S.clip_ok ? "● CLIP ready" : "○ Setup available")));

    const fields = el("div", { class: "conn-form" });
    if (tab === "agy") {
      const sel = el("select", { class: "field", onchange: e => form.agy_model = e.target.value },
        ["gemini-4-hydrogen-low", "gemini-4-hydrogen-medium", "gemini-helium-medium", "gemini-helium-high"].map(m =>
          el("option", { value: m, selected: form.agy_model === m }, m)));
      const wrk = el("input", { class: "field", type: "number", min: "1", max: "8", value: String(form.workers), oninput: e => form.workers = +e.target.value || 4 });
      fields.append(el("div", { class: "two" },
        el("label", { class: "row-lbl" }, "Antigravity model", sel),
        el("label", { class: "row-lbl" }, "Parallel batches", wrk)),
        el("p", { class: "note" }, "Uses your signed-in Antigravity account automatically without modifying global settings."));
    } else if (tab === "claude") {
      const sel = el("select", { class: "field", onchange: e => form.claude_model = e.target.value },
        ["sonnet", "haiku", "opus"].map(m => el("option", { value: m, selected: form.claude_model === m }, m)));
      const wrk = el("input", { class: "field", type: "number", min: "1", max: "8", value: String(form.workers), oninput: e => form.workers = +e.target.value || 4 });
      fields.append(el("div", { class: "two" },
        el("label", { class: "row-lbl" }, "Claude model", sel),
        el("label", { class: "row-lbl" }, "Parallel batches", wrk)),
        el("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" },
          el("button", { class: "mx-btn small", onclick: () => api("/api/claude-login", {}).then(() => toast("Opened terminal. Type /login to sign in to Claude.")).catch(() => {}) }, "Open Claude login"),
          el("button", { class: "mx-btn small", onclick: async () => { S = await fetch("/api/state", { cache: "no-store" }).then(r => r.json()); render(); toast("Status refreshed."); } }, "Recheck"),
          el("span", { class: "note", style: "margin:0" }, "Run /login in the terminal once if prompted.")));
    } else {
      fields.append(el("div", { class: "mx-seg conn-subtabs" },
        el("button", { "aria-pressed": osMode === "clip", onclick: () => { osMode = "clip"; render(); } }, "Offline CLIP (Fast)"),
        el("button", { "aria-pressed": osMode === "ollama", onclick: () => { osMode = "ollama"; render(); } }, "Ollama (Vision LLM)")));
      if (osMode === "ollama") {
        const host = el("input", { class: "field", value: form.ollama_host, placeholder: "http://127.0.0.1:11434", oninput: e => form.ollama_host = e.target.value });
        const model = el("input", { class: "field", value: form.ollama_model, placeholder: "llava", oninput: e => form.ollama_model = e.target.value });
        fields.append(el("div", { class: "two" },
          el("label", { class: "row-lbl" }, "Ollama server URL", host),
          el("label", { class: "row-lbl" }, "Vision model name", model)),
          el("p", { class: "note" }, S.ollama_ok
            ? (S.ollama_models?.length ? `Installed models: ${S.ollama_models.join(", ")}. Tip: moondream is much faster than llava (7B) on 4 GB GPUs.` : "Ollama is running. Clicking Setup will pull this model in the background.")
            : S.ollama_cli
              ? "Ollama is installed. Clicking the button below starts Ollama and pulls this model in the background."
              : "Not installed yet — clicking the button below installs Ollama, starts it, and pulls this model automatically in the background (uses winget / official installer)."));
      } else {
        const modelSel = el("select", { class: "field", onchange: e => form.clip_model = e.target.value },
          [
            ["openai/clip-vit-base-patch32", "clip-vit-base-patch32 (Fast · ~600 MB · Recommended)"],
            ["openai/clip-vit-large-patch14", "clip-vit-large-patch14 (Higher accuracy · ~1.7 GB)"],
          ].map(([val, lbl]) => el("option", { value: val, selected: form.clip_model === val }, lbl)));
        fields.append(el("label", { class: "row-lbl" }, "Offline CLIP model (open-source, zero login)", modelSel),
          el("p", { class: "note" }, S.clip_ok
            ? "Ready! Offline CLIP runs ~100× faster than llava (~1–2 min for 1,600 photos) with zero login or API key."
            : "Clicking Install CLIP & run installs PyTorch + Transformers in the background (~1–2 min), downloads the model once, and sorts offline ~100× faster than llava."));
      }
    }

    if (S.steps && S.steps.scan) {
      fields.append(el("div", { class: "conn-checks" },
        el("label", {}, el("input", { type: "checkbox", checked: form.run_analysis, onchange: e => form.run_analysis = e.target.checked }),
          `Run analysis in background on current ${fmt(S.files || 0)} files right after setup`),
        el("label", {}, el("input", { type: "checkbox", checked: form.force_relabel, onchange: e => form.force_relabel = e.target.checked }),
          "Re-label all files from scratch (clear previous cached labels)")));
    }

    const logBox = (j.step === "connect" && j.log && j.log.length)
      ? el("pre", { class: "conn-log" }, j.log.slice(-14).join("\n"))
      : null;
    const progressBar = busy
      ? el("div", { class: "pbar", style: "margin:0 22px 10px" }, el("i", { style: `width:${j.total ? Math.round(j.done / j.total * 100) : 25}%` }))
      : null;

    const needOllamaInstall = tab === "opensource" && osMode === "ollama" && !S.ollama_ok && !S.ollama_cli;
    const needClipInstall = tab === "opensource" && osMode === "clip" && !S.clip_ok;
    const btnText = busy
      ? `Running (${j.phase || "setup"})…`
      : needOllamaInstall
        ? (form.run_analysis && S.steps && S.steps.scan ? "Install Ollama & run" : "Install Ollama")
        : needClipInstall
          ? (form.run_analysis && S.steps && S.steps.scan ? "Install CLIP & run" : "Install CLIP")
          : form.run_analysis && S.steps && S.steps.scan
            ? "Setup & run analysis"
            : "Save & connect";

    dialog.replaceChildren(...[
      el("div", { class: "fb-head" }, el("h2", {}, "Connect AI Provider"), el("button", { class: "mx-icon", onclick: close, "aria-label": "Close" }, icon("x"))),
      cards,
      fields,
      progressBar,
      logBox,
      el("div", { class: "fb-foot" },
        el("span", { class: "note", style: "margin:0" }, busy ? "Running in background — you can close this window anytime." : "Saved locally in work/config.json (never committed)."),
        el("span", { class: "spacer" }),
        el("button", { class: "mx-btn ghost", onclick: close }, "Close"),
        el("button", { class: "mx-btn solid", disabled: busy, onclick: submitConnect }, btnText)),
    ].filter(Boolean));
    paintIcons(dialog);
  };

  render();
  overlay(scrim);
}

function openGooglePhotosModal() {
  let gp = S.gphotos || {};
  let showAdv = false;
  let authTab = gp.mode === "local" ? "local" : "relay";
  const form = { relay_url: gp.relay_url || "", client_id: "", client_secret: "", credentials_json: "", dest: "", full_res: false };
  const dialog = el("div", { class: "fb-dialog", role: "dialog", "aria-label": "Google Photos", style: "width:min(540px,100%)" });
  const scrim = el("div", { class: "fb-scrim", onclick: e => { if (e.target === scrim) close(); } }, dialog);
  const close = () => scrim.remove();

  const startAutoPipeline = async () => {
    try {
      if (showAdv) {
        const cfgPayload = authTab === "relay"
          ? { mode: "relay", relay_url: form.relay_url.trim(), save_only: true }
          : { mode: "local", client_id: form.client_id, client_secret: form.client_secret, credentials_json: form.credentials_json, save_only: true };
        if (authTab === "relay" && form.relay_url.trim()) await api("/api/gphotos/setup", cfgPayload);
        if (authTab === "local" && (form.client_id || form.credentials_json)) await api("/api/gphotos/setup", cfgPayload);
      }
      const res = await api("/api/gphotos/start", { dest: form.dest.trim(), full_res: form.full_res });
      S = res.state || S;
      close();
      beginRunning();
      toast(gp.connected
        ? "Select your photos in Google Photos — everything else runs automatically!"
        : "Sign in & select your photos — downloading, scanning, and sorting run automatically!");
    } catch (e) {}
  };

  const doDisconnect = async () => {
    try {
      gp = await api("/api/gphotos/disconnect", {});
      S.gphotos = gp;
      render();
      toast("Disconnected from Google Photos.");
    } catch (e) {}
  };

  const render = () => {
    const body = el("div", { class: "conn-form" });
    body.append(...[
      el("div", { class: "gp-status-line" },
        el("span", { class: "conn-dot " + (gp.connected ? "ok" : "warn") }),
        el("b", {}, gp.connected ? "Google Photos connected" : "One-click Google Photos sorting")),
      el("p", { class: "note", style: "margin:0" }, gp.connected
        ? "Click below to pick your photos/albums. Downloading (6 parallel threads), scanning, duplicate detection, and AI sorting run automatically in the background."
        : "Click once below — the backend automatically signs you in, opens Google Photos to pick your photos/albums, streams & scans concurrently, checks duplicates, labels everything, and builds your sorted folders."),
      el("label", { class: "row-lbl" }, "Output folder for sorted copies (optional)",
        el("input", { class: "field", value: form.dest, placeholder: "~/Pictures/Google Photos (sorted)", oninput: e => form.dest = e.target.value })),
      el("div", { class: "conn-checks" },
        el("label", {}, el("input", { type: "checkbox", checked: !form.full_res, onchange: e => form.full_res = !e.target.checked }),
          "Fast preview mode (recommended — 50× faster, skips 100+ MB video downloads)")),
      gp.total ? el("div", { class: "gp-metrics" },
        el("span", { class: "gp-pill" }, "Last run: ", el("b", {}, `${fmt(gp.downloaded)}/${fmt(gp.total)}`), " downloaded"),
        el("span", { class: "gp-pill" }, el("b", {}, `${fmt(gp.processed)}/${fmt(gp.total)}`), " scanned")) : null,
      el("button", { class: "adv-toggle", style: "margin:4px auto 0", "aria-expanded": showAdv, onclick: () => { showAdv = !showAdv; render(); } },
        "Advanced (custom relay / own OAuth app)", icon("down")),
      showAdv ? el("div", { style: "display:flex;flex-direction:column;gap:8px;padding-top:6px;border-top:1px solid var(--hair)" },
        el("div", { class: "mx-seg conn-subtabs" },
          el("button", { "aria-pressed": authTab === "relay", onclick: () => { authTab = "relay"; render(); } }, "Cloudflare Relay"),
          el("button", { "aria-pressed": authTab === "local", onclick: () => { authTab = "local"; render(); } }, "Own OAuth App")),
        authTab === "relay"
          ? el("label", { class: "row-lbl" }, "Worker Relay URL",
              el("input", { class: "field", value: form.relay_url, placeholder: "https://claude-photo-organizer-oauth-relay.div-dixit192.workers.dev", oninput: e => form.relay_url = e.target.value }))
          : el("div", { style: "display:flex;flex-direction:column;gap:8px" },
              el("div", { class: "two" },
                el("label", { class: "row-lbl" }, "OAuth Client ID", el("input", { class: "field", value: form.client_id, placeholder: gp.client_id_hint || "123456.apps.googleusercontent.com", oninput: e => form.client_id = e.target.value })),
                el("label", { class: "row-lbl" }, "OAuth Client Secret", el("input", { class: "field", type: "password", value: form.client_secret, placeholder: "GOCSPX-…", oninput: e => form.client_secret = e.target.value }))),
              el("label", { class: "row-lbl" }, "Or paste credentials.json", el("textarea", { class: "gp-textarea", value: form.credentials_json, placeholder: '{"installed":{"client_id":"...","client_secret":"..."}}', oninput: e => form.credentials_json = e.target.value })))) : null,
    ].filter(Boolean));

    dialog.replaceChildren(
      el("div", { class: "fb-head" }, el("h2", {}, icon("images"), " Google Photos"), el("button", { class: "mx-icon", onclick: close, "aria-label": "Close" }, icon("x"))),
      body,
      el("div", { class: "fb-foot" }, ...[
        gp.connected ? el("button", { class: "mx-btn small ghost", onclick: doDisconnect }, "Disconnect") : null,
        el("span", { class: "spacer" }),
        el("button", { class: "mx-btn ghost", onclick: close }, "Close"),
        el("button", { class: "mx-btn solid", onclick: startAutoPipeline }, icon("images"), gp.connected ? "Pick photos & sort" : "Continue with Google Photos"),
      ].filter(Boolean)));
    paintIcons(dialog);
  };

  render();
  overlay(scrim);
}

$("go").onclick = sortWithClaude;
$("btnConnect").onclick = () => openConnectModal();
$("btnNew").onclick = newSort;
$("btnFaces").onclick = runFaceGrouping;
$("tabFolders").onclick = () => { viewMode = "folders"; applyView(); };
$("tabPeople").onclick = () => { viewMode = "people"; applyView(); };
$("btnFolders").onclick = openFolders;
$("btnOpen").onclick = () => api("/api/open", {}).catch(() => {});
addEventListener("keydown", e => {
  if (e.target.matches("input, textarea, select") || $("overlay").children.length) return;
  if (e.code === "Space" && mode === "done") { e.preventDefault(); replay(); }
});
init();
