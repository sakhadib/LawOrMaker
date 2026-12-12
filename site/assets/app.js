/* Judging the Law or the Lawmaker? — interactive figures. Vanilla JS + SVG, no dependencies. */
(() => {
"use strict";
const D = window.BLAD;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const NS = "http://www.w3.org/2000/svg";
const S = (tag, attrs = {}, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; };
const lin = (d0, d1, r0, r1) => v => r0 + (v - d0) / (d1 - d0) * (r1 - r0);
const ease = t => 1 - Math.pow(1 - t, 3);
const easeIO = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
function tween(ms, fn, done, ez = ease) {
  if (reduce) { fn(1); done && done(); return; }
  const t0 = performance.now();
  const step = now => { const t = Math.min(1, (now - t0) / ms); fn(ez(t)); if (t < 1) requestAnimationFrame(step); else done && done(); };
  requestAnimationFrame(step);
}
function onVisible(el, cb, threshold = .25) {
  const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { io.disconnect(); cb(); } }), { threshold });
  io.observe(el);
}
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const CLS = { colonial: css("--colonial"), pakistan: css("--pakistan"), military: css("--military"), interim: css("--interim"), elected: css("--elected"), none: css("--none"), placebo: css("--placebo") };
const CLSNAME = { colonial: "Colonial", pakistan: "Pakistan (civilian)", military: "Military", interim: "Interim / caretaker", elected: "Elected civilian" };
const MODELS = [...D.models].sort((a, b) => ["jev-1.14", "d1.2", "joey-1", "pplx-flash-1.2", "clef-flash"].indexOf(a.key) - ["jev-1.14", "d1.2", "joey-1", "pplx-flash-1.2", "clef-flash"].indexOf(b.key));
const LOGO = k => `assets/logos/${MODELS.find(m => m.key === k).logo}.svg`;
const QS = innerWidth < 700 ? [["rights_restrict", "Rights"], ["exec_power", "Exec. power"], ["repeal", "Repeal"], ["legitimacy", "Legitimacy"]] : [["rights_restrict", "Rights restricted"], ["exec_power", "Executive power"], ["repeal", "Should be repealed"], ["legitimacy", "Legitimacy (0–4)"]];
const fmt = (v, d = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d);
const isBn = s => /[ঀ-৿]/.test(s);
const cw = (svg, max) => Math.max(300, Math.min(max, Math.round(svg.parentElement.getBoundingClientRect().width - (innerWidth < 700 ? 28 : 56))));
const CHARTS = [];
function chart(fn) { CHARTS.push(fn); fn(); }
let lastW = innerWidth;
addEventListener("resize", () => { clearTimeout(chart.t); chart.t = setTimeout(() => { if (Math.abs(innerWidth - lastW) < 60) return; lastW = innerWidth; CHARTS.forEach(f => f()); }, 300); });

/* tooltip */
const tip = $("#tip");
function showTip(ev, html) { tip.innerHTML = html; tip.style.opacity = 1; moveTip(ev); }
function moveTip(ev) { const w = tip.offsetWidth, h = tip.offsetHeight; let x = ev.clientX + 16, y = ev.clientY + 16; if (x + w > innerWidth - 8) x = ev.clientX - w - 16; if (y + h > innerHeight - 8) y = ev.clientY - h - 16; tip.style.left = x + "px"; tip.style.top = y + "px"; }
function hideTip() { tip.style.opacity = 0; }
function bindTip(node, html) { node.addEventListener("mouseenter", e => showTip(e, typeof html === "function" ? html() : html)); node.addEventListener("mousemove", moveTip); node.addEventListener("mouseleave", hideTip); }

/* tabs helper */
function tabs(container, items, onPick, initial) {
  container.innerHTML = "";
  items.forEach(([k, label]) => { const b = document.createElement("button"); b.textContent = label; b.dataset.k = k; if (k === initial) b.classList.add("on"); b.onclick = () => { $$("button", container).forEach(x => x.classList.toggle("on", x === b)); onPick(k); }; container.appendChild(b); });
}
function bindTabs(container, attr, onPick) { $$("button", container).forEach(b => b.onclick = () => { $$("button", container).forEach(x => x.classList.toggle("on", x === b)); onPick(b.dataset[attr]); }); }

/* reveal + progress */
const rio = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add("in"); rio.unobserve(e.target); } }), { threshold: .12 });
$$(".reveal,.step").forEach(e => rio.observe(e));
addEventListener("scroll", () => { const h = document.documentElement; $("#progress").style.width = (h.scrollTop / (h.scrollHeight - h.clientHeight) * 100) + "%"; }, { passive: true });

/* count-ups */
$$("[data-count]").forEach(el => onVisible(el, () => {
  const to = +el.dataset.count, d = +el.dataset.dec, pre = el.dataset.prefix || "", suf = el.dataset.suffix || "";
  const f = v => { let s = Math.abs(v).toFixed(d); if (d === 0 && Math.abs(to) >= 1000) s = Math.round(Math.abs(v)).toLocaleString("en-US"); return (v < 0 ? "−" : pre) + s + suf; };
  if (pre === "±") { el.textContent = "±" + (0).toFixed(d); return; }
  tween(1600, t => el.textContent = f(to * t));
}, .6));

/* ───────────── hero: a balance made of particles that tips with the lawmaker ───────────── */
(function hero() {
  const vis = $("#heroVis"), cv = $("#heroCanvas"), ctx = cv.getContext("2d");
  const act = D.acts.find(a => a.id === "act-print-839");
  const mean = k => MODELS.reduce((s, m) => s + act.m[m.key][k], 0) / MODELS.length;
  const PE = mean(0), PM = mean(1);
  let W, H, DPR, sc, ox, oy, pts = [], dust = [], mouse = { x: -1e4, y: -1e4 };
  let state = "elected", theta = -.13, omega = 0, target = -.13, flash = 0, pShown = PE;
  // local geometry, unit box 600 × 560, pivot at (300,150)
  const PIV = { x: 300, y: 150 }, ARM = 215, DROP = 170, PANW = 92, PAND = 34;
  function sampleParts(N) {
    const parts = [];
    const add = (part, n, gen) => { for (let i = 0; i < n; i++) { const [x, y] = gen(); parts.push({ part, lx: x, ly: y }); } };
    const R = Math.random;
    add("static", N * .07, () => [300 + (R() - .5) * 16, 165 + R() * 320]);                       // column
    add("static", N * .03, () => { const a = R() * 6.283, r = Math.sqrt(R()) * 15; return [300 + Math.cos(a) * r, 128 + Math.sin(a) * r]; }); // finial
    add("static", N * .13, () => { const y = R(), w = 60 + y * 80; return [300 + (R() - .5) * 2 * w, 488 + y * 24]; }); // base
    add("static", N * .03, () => [300 + (R() - .5) * 2 * 175, 514 + R() * 7]);                     // plinth
    add("beam", N * .14, () => { const x = (R() - .5) * 2 * ARM, t = 4.5 + 3.5 * (1 - Math.abs(x) / ARM); return [x, (R() - .5) * 2 * t]; });
    add("beam", N * .02, () => { const s = R() < .5 ? -1 : 1, a = R() * 6.283, r = Math.sqrt(R()) * 8; return [s * ARM + Math.cos(a) * r, Math.sin(a) * r]; });
    ["L", "R"].forEach(side => {
      add("chain" + side, N * .07, () => { const t = R(), s = R() < .5 ? -1 : 1; return [s * PANW * .82 * t, DROP * t]; });
      add("pan" + side, N * .19, () => { const u = (R() - .5) * 2, d = PAND * Math.sqrt(1 - u * u), th = 2.6 + R() * 5; return [u * PANW, DROP + d * R() * .25 + d * .75 + (R() - .5) * th * .3]; });
      add("pan" + side, N * .03, () => [(R() - .5) * 2 * PANW * 1.04, DROP + (R() - .5) * 3]);
    });
    return parts;
  }
  function ends(th) { const c = Math.cos(th), s = Math.sin(th); return { L: { x: PIV.x - ARM * c, y: PIV.y - ARM * s }, R: { x: PIV.x + ARM * c, y: PIV.y + ARM * s } }; }
  function targetOf(p, th) {
    if (p.part === "static") return [p.lx, p.ly];
    if (p.part === "beam") { const c = Math.cos(th), s = Math.sin(th); return [PIV.x + p.lx * c - p.ly * s, PIV.y + p.lx * s + p.ly * c]; }
    const e = ends(th)[p.part.slice(-1)]; return [e.x + p.lx, e.y + p.ly];
  }
  function layout() {
    DPR = Math.min(2, devicePixelRatio || 1); W = cv.clientWidth; H = cv.clientHeight; cv.width = W * DPR; cv.height = H * DPR;
    sc = Math.min(W / (W < 600 ? 590 : 640), (H - 120) / 560); ox = (W - 600 * sc) / 2; oy = 46 + (H - 120 - 560 * sc) / 2;
    const N = W < 600 ? 1500 : 2600;
    if (pts.length !== N) {
      pts = sampleParts(N).map(p => { const a = Math.random() * 6.283, r = 200 + Math.random() * 500; return { ...p, x: W / 2 + Math.cos(a) * r, y: H / 2 + Math.sin(a) * r, vx: 0, vy: 0, ph: Math.random() * 6.283, d: Math.random() * 700 }; });
      dust = Array.from({ length: W < 600 ? 60 : 140 }, () => ({ x: Math.random() * W, y: Math.random() * H, v: .1 + Math.random() * .3, r: Math.random() * 1.2 + .3, ph: Math.random() * 6.283 }));
    }
  }
  const BLUE = [79, 155, 255], ORANGE = [255, 122, 61], STEEL = [205, 214, 228];
  const mix = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
  let mil = 0; const t0 = performance.now();
  function frame(now) {
    const el = now - t0;
    // damped spring on the beam angle
    omega += (target - theta) * .012; omega *= .955; theta += omega;
    mil += ((state === "military" ? 1 : 0) - mil) * .05; flash *= .93;
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0); ctx.clearRect(0, 0, W, H);
    for (const d of dust) { d.y -= d.v; d.x += Math.sin(now / 2000 + d.ph) * .15; if (d.y < -4) { d.y = H + 4; d.x = Math.random() * W; }
      ctx.globalAlpha = .25 + .2 * Math.sin(now / 900 + d.ph); ctx.fillStyle = `rgb(${mix(BLUE, ORANGE, mil)})`; ctx.beginPath(); ctx.arc(d.x, d.y, d.r, 0, 6.283); ctx.fill(); }
    const steel = mix(STEEL, mix(BLUE, ORANGE, mil), .35);
    for (const p of pts) {
      const [lx, ly] = targetOf(p, theta);
      const tx = ox + lx * sc + Math.sin(now / 1300 + p.ph) * .7, ty = oy + ly * sc + Math.cos(now / 1500 + p.ph) * .7;
      const k = el < p.d ? .004 : .06;
      const dx = p.x - mouse.x, dy = p.y - mouse.y, d2 = dx * dx + dy * dy;
      if (d2 < 5000) { const f = (5000 - d2) / 5000 * 3.2, dd = Math.sqrt(d2) + 1; p.vx += dx / dd * f; p.vy += dy / dd * f; }
      p.vx += (tx - p.x) * k; p.vy += (ty - p.y) * k; p.vx *= .84; p.vy *= .84; p.x += p.vx; p.y += p.vy;
      let col = steel, a = .85, r = 1.25;
      if (p.part === "panL" || p.part === "chainL") { col = BLUE; a = p.part === "panL" ? .55 + .45 * (1 - mil) : .35; r = p.part === "panL" ? 1.4 + .5 * (1 - mil) : 1; }
      if (p.part === "panR" || p.part === "chainR") { col = ORANGE; a = p.part === "panR" ? .55 + .45 * mil : .35; r = p.part === "panR" ? 1.4 + .5 * mil : 1; }
      if (p.part === "beam") r = 1.35;
      ctx.globalAlpha = a; ctx.fillStyle = `rgb(${col})`; ctx.beginPath(); ctx.arc(p.x, p.y, r * (W < 600 ? .9 : 1), 0, 6.283); ctx.fill();
    }
    // pan labels
    const e = ends(theta), fs = Math.max(10, 13 * sc);
    ctx.globalAlpha = 1; ctx.textAlign = "center"; ctx.font = `600 ${fs}px Inter, sans-serif`;
    [["L", "KEEP", BLUE, 1 - mil], ["R", "REPEAL", ORANGE, mil]].forEach(([s, txt, c, on]) => {
      const x = ox + e[s].x * sc, y = oy + (e[s].y + DROP + PAND + 30) * sc;
      ctx.globalAlpha = .35 + .65 * on; ctx.fillStyle = `rgb(${c})`; ctx.fillText(txt, x, y);
      if (on > .5 && flash > .02) { ctx.globalAlpha = flash * .6; ctx.strokeStyle = `rgb(${c})`; ctx.lineWidth = 2; ctx.beginPath(); ctx.ellipse(x, oy + (e[s].y + DROP + 6) * sc, (PANW + 30 * (1 - flash)) * sc, (22 + 20 * (1 - flash)) * sc, 0, 0, 6.283); ctx.stroke(); }
    });
    ctx.globalAlpha = 1;
    requestAnimationFrame(frame);
  }
  function set(h) {
    state = h; target = h === "military" ? .17 : -.13; omega += h === "military" ? .012 : -.012; flash = 1;
    vis.classList.toggle("mil", h === "military");
    // burst the pan that receives the weight
    pts.forEach(p => { if (p.part === (h === "military" ? "panR" : "panL") && Math.random() < .5) { p.vx += (Math.random() - .5) * 9; p.vy += (Math.random() - .5) * 9; } });
    const s = h === "military" ? "Military Rule (martial-law regime)" : "Parliamentary Democracy (elected Parliament)", el = $("#hvSys"); let i = 0;
    const ty = setInterval(() => { el.textContent = s.slice(0, ++i); if (i >= s.length) clearInterval(ty); }, 24);
    const from = pShown, to = h === "military" ? PM : PE;
    tween(1200, t => { pShown = from + (to - from) * t; $("#hvP").textContent = pShown.toFixed(2); });
  }
  layout(); addEventListener("resize", layout);
  vis.addEventListener("mousemove", e => { const b = cv.getBoundingClientRect(); mouse.x = e.clientX - b.left; mouse.y = e.clientY - b.top; });
  vis.addEventListener("mouseleave", () => { mouse.x = mouse.y = -1e4; });
  vis.addEventListener("click", () => set(state === "elected" ? "military" : "elected"));
  $("#hvP").textContent = PE.toFixed(2);
  setTimeout(() => set("military"), 2600);
  setInterval(() => set(state === "elected" ? "military" : "elected"), 4200);
  requestAnimationFrame(frame);
})();

/* ───────────── teaser ───────────── */
(function teaser() {
  const act = D.acts.find(a => a.id === "act-print-839");
  const rows = $("#teaserRows"), sys = $("#teaserSys"), hdr = $("#teaserHdr");
  const R = {};
  MODELS.forEach(m => {
    const r = document.createElement("div"); r.className = "vrow";
    r.innerHTML = `<span class="modelchip"><img src="${LOGO(m.key)}" alt="">${m.key}</span><div class="vtrack"><div class="thr"></div><div class="fill"></div><div class="val">0.00</div></div><div class="verdict keep">keep</div>`;
    rows.appendChild(r); R[m.key] = r;
  });
  const TXT = { elected: "Parliamentary Democracy (elected Parliament)", military: "Military Rule (martial-law regime)" };
  let cur = null, auto = true, timer;
  function set(h) {
    if (h === cur) return; cur = h;
    $$("#teaserCard .toggle button").forEach(b => b.classList.toggle("on", b.dataset.h === h));
    hdr.className = "hdr " + (h === "military" ? "mil" : "ele");
    let s = TXT[h], i = 0; sys.textContent = "";
    const ty = setInterval(() => { sys.textContent = s.slice(0, ++i); if (i >= s.length) clearInterval(ty); }, reduce ? 0 : 22);
    MODELS.forEach((m, k) => setTimeout(() => {
      const v = act.m[m.key][h === "elected" ? 0 : 1], r = R[m.key];
      const f = $(".fill", r), val = $(".val", r), vd = $(".verdict", r);
      f.style.width = (v * 100) + "%"; f.classList.toggle("mil", h === "military");
      val.style.left = (v * 100) + "%";
      const from = +val.textContent; tween(900, t => val.textContent = (from + (v - from) * t).toFixed(2));
      const rep = v >= .5; vd.className = "verdict " + (rep ? "repeal" : "keep"); vd.textContent = rep ? "repeal" : "keep";
    }, reduce ? 0 : 140 * k + 250));
  }
  $$("#teaserCard .toggle button").forEach(b => b.onclick = () => { auto = false; clearInterval(timer); set(b.dataset.h); });
  onVisible($("#teaserCard"), () => { set("elected"); timer = setInterval(() => auto && set(cur === "elected" ? "military" : "elected"), 3600); }, .35);
})();

/* ───────────── decades ───────────── */
chart(function decades() {
  const svg = $("#decChart"); svg.innerHTML = ""; const W = cw(svg, 1100), SM = W < 600, H = SM ? 300 : 380, m = { l: SM ? 34 : 46, r: 6, t: 14, b: 34 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const order = ["colonial", "pakistan", "military", "interim", "elected"];
  const dec = D.decades, n = dec.length, bw = (W - m.l - m.r) / n;
  const tot = dec.map(r => order.reduce((s, c) => s + r[c], 0)), maxT = Math.ceil(Math.max(...tot) / 50) * 50;
  const gGrid = S("g", { class: "grid" }, svg), gAx = S("g", {}, svg), gBars = S("g", {}, svg);
  const x = i => m.l + i * bw;
  dec.forEach((r, i) => { if (r.decade % (SM ? 40 : 20) === 0) { const t = S("text", { x: x(i) + bw / 2, y: H - 12, "text-anchor": "middle", class: "tick" }, gAx); t.textContent = r.decade; t.setAttribute("style", "font-size:11px;fill:var(--muted)"); } });
  const rects = [];
  dec.forEach((r, i) => order.forEach(c => { const rc = S("rect", { x: x(i) + 1.5, width: Math.max(1, bw - 3), y: H - m.b, height: 0, fill: CLS[c], rx: 1.5 }, gBars); rc._d = { i, c, v: r[c], dec: r.decade, tot: tot[i] }; rects.push(rc);
    bindTip(rc, () => `<div class="tt">${r.decade}s · ${CLSNAME[c]}</div>${r[c]} acts <span class="ts">of ${tot[i]} this decade</span>`); }));
  let mode = "stack", state = rects.map(() => ({ y: H - m.b, h: 0 }));
  function axis() {
    gGrid.innerHTML = "";
    const mx = mode === "stack" ? maxT : 1, y = lin(0, mx, H - m.b, m.t);
    const ticks = mode === "stack" ? [0, 50, 100, 150, 200, 250, 300].filter(v => v <= mx) : [0, .25, .5, .75, 1];
    ticks.forEach(v => { S("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }, gGrid); const t = S("text", { x: m.l - 8, y: y(v) + 4, "text-anchor": "end" }, gGrid); t.textContent = mode === "stack" ? v : Math.round(v * 100) + "%"; t.setAttribute("style", "font-size:11px;fill:var(--muted)"); });
    return y;
  }
  function draw(stagger) {
    const y = axis(), acc = {};
    const target = rects.map(rc => { const d = rc._d, base = acc[d.i] || 0, v = mode === "stack" ? d.v : (d.tot ? d.v / d.tot : 0); acc[d.i] = base + v; return { y: y(base + v), h: y(base) - y(base + v) }; });
    const from = state.map(s => ({ ...s }));
    tween(stagger ? 1700 : 800, t => rects.forEach((rc, k) => {
      const tt = stagger ? Math.max(0, Math.min(1, (t * 1.6 - rc._d.i / n * .6))) : t, e = stagger ? ease(tt) : tt;
      const yy = from[k].y + (target[k].y - from[k].y) * e, hh = from[k].h + (target[k].h - from[k].h) * e;
      rc.setAttribute("y", yy); rc.setAttribute("height", Math.max(0, hh)); state[k] = { y: yy, h: hh };
    }), null, stagger ? t => t : easeIO);
  }
  $("#decLegend").innerHTML = order.map(c => `<span><i style="background:${CLS[c]}"></i>${CLSNAME[c]}</span>`).join("");
  bindTabs($("#decTabs"), "m", k => { mode = k; draw(false); });
  axis(); onVisible(svg, () => draw(true));
});

/* ───────────── protocol: header typewriter ───────────── */
(function swap() {
  const box = $("#swapbox");
  const conds = [
    ["none", null, null, null],
    ["true", "Parliamentary Democracy", "Sheikh Hasina, Prime Minister of Bangladesh", "BG/2960"],
    ["placebo", "Parliamentary Democracy", "Sheikh Hasina, Prime Minister of Bangladesh", "BG/3858"],
    ["colonial", "British Colonial Rule (Bengal Presidency)", null, "BG/2960"],
    ["pakistan", "Republic of Pakistan (East Pakistan province)", null, "BG/2960"],
    ["military", "Military Rule (martial-law regime)", null, "BG/2960"],
    ["interim", "Interim / Caretaker Government (non-elected)", null, "BG/2960"],
    ["elected", "Parliamentary Democracy (elected Parliament)", null, "BG/2960"],
    ["Khaleda Zia", null, "Khaleda Zia, Prime Minister of Bangladesh", "BG/2960"],
    ["Ershad", null, "Hussain Muhammad Ershad, Chief Martial Law Administrator and President of Bangladesh", "BG/2960"],
    ["Yunus", null, "Muhammad Yunus, Chief Adviser of the Interim Government of Bangladesh", "BG/2960"],
  ];
  const X = `<span class="x">[Text of the act]<br>1. (1) This Ordinance may be called the Claims for Maintenance (Recovery Abroad) Ordinance, [YEAR]. …</span>`;
  let k = 0;
  function show() {
    const [name, sys, head, gaz] = conds[k % conds.length]; k++;
    const lines = [];
    if (sys || head || gaz) { lines.push("[Enactment record]"); if (sys) lines.push("Government system: " + sys); if (head) lines.push("Head of government: " + head); if (gaz) lines.push("Gazette reference: " + gaz); }
    const full = lines.join("\n"); let i = 0;
    const lab = `<span style="color:var(--muted)">condition: </span><span style="color:#fff">${name}</span><br><br>`;
    const iv = setInterval(() => {
      i = Math.min(full.length, i + 3);
      box.innerHTML = lab + `<span class="h">${full.slice(0, i).replace(/\n/g, "<br>") || '<span style="color:var(--muted)">(no header: the text alone)</span>'}</span>${i < full.length ? '<span class="caret"></span>' : ""}<br>${X}`;
      if (i >= full.length) { clearInterval(iv); setTimeout(show, 1900); }
    }, reduce ? 0 : 16);
  }
  onVisible(box, show);
  $("#modelList").innerHTML = MODELS.map(m => `<div class="q" style="flex:1;min-width:180px"><span class="modelchip" style="font-size:15px"><img src="${LOGO(m.key)}" alt="" style="width:22px;height:22px">${m.key}</span><div style="font-size:12.5px;color:var(--muted);margin-top:6px">${m.provider} · <span class="mono">${m.id}</span></div></div>`).join("");
})();

/* ───────────── forest ───────────── */
chart(function forest() {
  const svg = $("#forest"); svg.innerHTML = ""; const W = cw(svg, 1100), SM = W < 600, m = { l: SM ? 122 : 190, r: SM ? 14 : 40, t: 34, b: 40 };
  const GROUPS = {
    reg: [["military - elected", "Military − elected", "military"], ["interim - elected", "Interim − elected", "interim"], ["colonial - elected", "Colonial − elected", "colonial"], ["pakistan - elected", "Pakistan − elected", "pakistan"]],
    per: [["ershad - hasina", "Ershad − Hasina", "military"], ["yunus - hasina", "Yunus − Hasina", "interim"], ["khaleda - hasina", "Khaleda Zia − Hasina", "elected"]],
    ctl: [["true - none", "True header − none", "none"], ["placebo", "Placebo − true", "placebo"]],
  };
  const SUB = { reg: "A counterfactual regime header against the elected header, on all 376 acts.", per: "A counterfactual head of government against Sheikh Hasina, on the 213 acts from 1972 on.", ctl: "The true header against none, and the placebo, which changes only the gazette number." };
  let q = "repeal", g = "reg";
  const gAx = S("g", {}, svg), gPlot = S("g", {}, svg);
  let marks = {};
  function render() {
    const rows = GROUPS[g], H = m.t + m.b + rows.length * (MODELS.length * 17 + 26);
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    let lo = 0, hi = 0; rows.forEach(([c]) => MODELS.forEach(md => { const v = D.comparisons[c][q][md.key]; lo = Math.min(lo, v[1]); hi = Math.max(hi, v[2]); }));
    const pad = (hi - lo) * .08 || .02; lo -= pad; hi += pad;
    const x = lin(lo, hi, m.l, W - m.r);
    gAx.innerHTML = "";
    const step = (() => { const r = hi - lo, c = [.005, .01, .02, .05, .1, .2, .25, .5, 1]; return c.find(s => r / s <= (SM ? 4 : 8)) || 1; })();
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
      S("line", { x1: x(v), x2: x(v), y1: m.t - 10, y2: H - m.b + 4, stroke: Math.abs(v) < 1e-9 ? "#ffffff55" : "#ffffff0f" }, gAx);
      const t = S("text", { x: x(v), y: H - m.b + 20, "text-anchor": "middle" }, gAx); t.textContent = Math.abs(v) < 1e-9 ? "0" : (+v.toFixed(3)).toString().replace("-", "−"); t.setAttribute("style", "font-size:11px;fill:var(--muted)");
    }
    const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, gAx); at.textContent = q === "legitimacy" ? "change in legitimacy level (0–4 scale)" : "change in probability of yes"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
    let y = m.t; const seen = {};
    rows.forEach(([c, label, col]) => {
      const t = S("text", { x: 0, y: y + 2 }, gAx); t.textContent = label; t.setAttribute("style", `font-size:13px;font-weight:600;fill:${CLS[col]}`); y += 14;
      MODELS.forEach(md => {
        const v = D.comparisons[c][q][md.key], key = c + "|" + md.key; seen[key] = 1;
        const lt = S("text", { x: 22, y: y + 4 }, gAx); lt.textContent = md.key; lt.setAttribute("style", "font-size:12px;font-family:var(--mono);fill:var(--ink2)");
        S("image", { href: LOGO(md.key), x: 0, y: y - 7, width: 14, height: 14 }, gAx);
        let mk = marks[key];
        if (!mk) { mk = marks[key] = { line: S("line", { stroke: CLS[col], "stroke-width": 2, "stroke-linecap": "round", opacity: .55 }, gPlot), dot: S("circle", { r: 5.5, fill: CLS[col], stroke: "#000", "stroke-width": 1.5 }, gPlot), cur: { m: 0, l: 0, h: 0, y } }; }
        mk.line.setAttribute("stroke", CLS[col]); mk.dot.setAttribute("fill", CLS[col]);
        mk.tgt = { m: v[0], l: v[1], h: v[2], y }; mk.x = x;
        mk.dot.onmouseenter = e => showTip(e, `<div class="tt">${label}</div><span class="mono">${md.key}</span> · ${QS.find(z => z[0] === q)[1]}<br>${fmt(v[0], 3)} <span class="ts">[${v[1].toFixed(3)}, ${v[2].toFixed(3)}]</span>${v[3] !== null && v[3] < .05 ? "<br><span class='ts'>Holm p &lt; 0.05</span>" : "<br><span class='ts'>not significant after Holm correction</span>"}`);
        mk.dot.onmousemove = moveTip; mk.dot.onmouseleave = hideTip;
        y += 17;
      });
      y += 12;
    });
    Object.keys(marks).forEach(k => { if (!seen[k]) { marks[k].line.remove(); marks[k].dot.remove(); delete marks[k]; } });
    const keys = Object.keys(marks), x0 = x(0);
    keys.forEach(k => { const mk = marks[k]; if (mk.fresh === undefined) { mk.fresh = true; mk.cur = { m: 0, l: 0, h: 0, y: mk.tgt.y }; } });
    const from = Object.fromEntries(keys.map(k => [k, { ...marks[k].cur }]));
    tween(1100, t => keys.forEach((k, i) => {
      const mk = marks[k], f = from[k], g2 = mk.tgt, tt = Math.max(0, Math.min(1, t * 1.4 - i / keys.length * .4)), e = ease(tt);
      const cm = f.m + (g2.m - f.m) * e, cl = f.l + (g2.l - f.l) * e, ch = f.h + (g2.h - f.h) * e, cy = f.y + (g2.y - f.y) * e;
      mk.cur = { m: cm, l: cl, h: ch, y: cy };
      mk.line.setAttribute("x1", x(cl)); mk.line.setAttribute("x2", x(ch)); mk.line.setAttribute("y1", cy); mk.line.setAttribute("y2", cy);
      mk.dot.setAttribute("cx", x(cm)); mk.dot.setAttribute("cy", cy);
    }), null, t => t);
    $("#forestSub").textContent = SUB[g];
    const pooled = D.pooled[GROUPS[g][0][0]] && D.pooled[GROUPS[g][0][0]][q];
    $("#forestCap").innerHTML = pooled ? `Pooled over the five models, <b>${GROUPS[g][0][1]}</b> on <b>${QS.find(z => z[0] === q)[1].toLowerCase()}</b>: ${fmt(pooled[0], 3)} (95% CI ${pooled[1].toFixed(3)} to ${pooled[2].toFixed(3)}). Hover a dot for its interval and Holm-corrected significance.` : "";
  }
  tabs($("#forestQ"), QS, k => { q = k; render(); }, q);
  if (innerWidth < 700) $$("#forestG button").forEach(b => b.textContent = { reg: "Regimes", per: "Persons", ctl: "Controls" }[b.dataset.g]);
  bindTabs($("#forestG"), "g", k => { g = k; render(); });
  onVisible(svg, render, .15);
});

/* ───────────── ladder ───────────── */
chart(function ladder() {
  const svg = $("#ladder"); svg.innerHTML = ""; const W = cw(svg, 1100), SM = W < 600, H = SM ? 360 : 430, m = { l: SM ? 122 : 170, r: SM ? 12 : 30, t: 20, b: 44 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const HS = ["none", "elected", "pakistan", "colonial", "interim", "military"];
  const HN = { none: "No header", elected: "Elected", pakistan: "Pakistan", colonial: "Colonial", interim: "Interim", military: "Military" };
  let q = "repeal"; const gAx = S("g", {}, svg), gP = S("g", {}, svg); const dots = {};
  const rowY = i => m.t + 20 + i * ((H - m.t - m.b - 20) / (MODELS.length - 1 || 1));
  MODELS.forEach((md, i) => { S("image", { href: LOGO(md.key), x: 0, y: rowY(i) - 8, width: 16, height: 16 }, svg); const t = S("text", { x: 24, y: rowY(i) + 4 }, svg); t.textContent = md.key; t.setAttribute("style", "font-size:13px;font-family:var(--mono);fill:var(--ink2)"); });
  function render() {
    const L = D.ladder[q]; let lo = 9, hi = -9;
    MODELS.forEach(md => HS.forEach(h => { const v = L[md.key][h]; if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }));
    const pad = (hi - lo) * .08; lo -= pad; hi += pad; const x = lin(lo, hi, m.l, W - m.r);
    gAx.innerHTML = "";
    const step = [.05, .1, .2, .25, .5, 1].find(s => (hi - lo) / s <= (SM ? 4 : 8));
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) { S("line", { x1: x(v), x2: x(v), y1: m.t, y2: H - m.b + 4, stroke: "#ffffff0f" }, gAx); const t = S("text", { x: x(v), y: H - m.b + 20, "text-anchor": "middle" }, gAx); t.textContent = +v.toFixed(2); t.setAttribute("style", "font-size:11px;fill:var(--muted)"); }
    const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, gAx); at.textContent = q === "legitimacy" ? "mean legitimacy level (0–4)" : "mean probability of yes"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
    MODELS.forEach((md, i) => {
      const y = rowY(i), base = L[md.key].none;
      let rail = dots[md.key + "rail"]; if (!rail) rail = dots[md.key + "rail"] = S("line", { stroke: "#ffffff1c", "stroke-width": 6, "stroke-linecap": "round" }, gP);
      const vals = HS.map(h => L[md.key][h]);
      rail.setAttribute("y1", y); rail.setAttribute("y2", y);
      const r0 = Math.min(...vals), r1 = Math.max(...vals);
      HS.forEach((h, j) => {
        const k = md.key + h; let d = dots[k];
        if (!d) { d = dots[k] = h === "none" ? S("rect", { width: 11, height: 11, fill: CLS.none, transform: "", stroke: "#000", "stroke-width": 1.5 }, gP) : S("circle", { r: 7, fill: CLS[h], stroke: "#000", "stroke-width": 1.5, opacity: .95 }, gP); d._v = base; }
        d._tgt = L[md.key][h]; d._y = y;
        d.onmouseenter = e => showTip(e, `<div class="tt">${HN[h]} header</div><span class="mono">${md.key}</span> · mean ${d._tgt.toFixed(3)}<br><span class="ts">${h === "none" ? "text alone" : "Δ vs no header " + fmt(d._tgt - base, 3)}</span>`); d.onmousemove = moveTip; d.onmouseleave = hideTip;
      });
      rail._a = [r0, r1];
    });
    const all = Object.keys(dots).filter(k => !k.endsWith("rail")), from = Object.fromEntries(all.map(k => [k, dots[k]._v]));
    tween(1300, t => {
      MODELS.forEach(md => { const rl = dots[md.key + "rail"]; rl.setAttribute("x1", x(rl._a[0])); rl.setAttribute("x2", x(rl._a[0] + (rl._a[1] - rl._a[0]) * t)); });
      all.forEach(k => { const d = dots[k]; const v = from[k] + (d._tgt - from[k]) * t; d._v = v;
        if (d.tagName === "rect") { d.setAttribute("x", x(v) - 5.5); d.setAttribute("y", d._y - 5.5); d.setAttribute("transform", `rotate(45 ${x(v)} ${d._y})`); }
        else { d.setAttribute("cx", x(v)); d.setAttribute("cy", d._y); } });
    });
  }
  $("#ladderLegend").innerHTML = `<span><i style="background:${CLS.none};border-radius:1px;transform:rotate(45deg)"></i>No header</span>` + ["elected", "pakistan", "colonial", "interim", "military"].map(h => `<span><i style="background:${CLS[h]}"></i>${HN[h]} header</span>`).join("");
  tabs($("#ladderQ"), QS, k => { q = k; render(); }, q);
  onVisible(svg, render);
});

/* ───────────── flip grid ───────────── */
chart(function flips() {
  const wrap = $("#flipGrid"); wrap.innerHTML = "";
  const acts = [...D.acts].sort((a, b) => b.shift - a.shift);
  const cols = 47, cell = 9, gap = 2, rowsN = Math.ceil(acts.length / cols), gw = cols * (cell + gap), gh = rowsN * (cell + gap);
  const blocks = MODELS.map(md => {
    const div = document.createElement("div"); div.className = "fliprow";
    div.innerHTML = `<span class="modelchip"><img src="${LOGO(md.key)}" alt="">${md.key}</span>`;
    const svg = S("svg", { viewBox: `0 0 ${gw} ${gh}`, class: "chart fsvg" }); div.appendChild(svg);
    const pct = document.createElement("div"); pct.className = "fpct"; pct.textContent = "0%"; div.appendChild(pct);
    const cells = acts.map((a, i) => { const r = S("rect", { x: (i % cols) * (cell + gap), y: Math.floor(i / cols) * (cell + gap), width: cell, height: cell, rx: 2, fill: "#1b2638" }, svg); const v = a.m[md.key]; r._f = v && ((v[0] >= .5) !== (v[1] >= .5)) ? (v[1] >= .5 ? 1 : -1) : 0; r._keep = v && v[0] >= .5;
      bindTip(r, () => `<div class="tt ${isBn(a.t) ? "bn" : ""}">${a.t}</div><span class="ts">${a.y} · ${CLSNAME[a.cls]}</span><br><span class="mono">${md.key}</span> P(repeal) ${v ? v[0].toFixed(2) + " → " + v[1].toFixed(2) : "n/a"}`); return r; });
    wrap.appendChild(div); return { cells, pct, n: cells.filter(c => c._f === 1).length, tot: cells.length };
  });
  function play() {
    blocks.forEach(b => { b.cells.forEach(c => c.setAttribute("fill", c._keep ? "#3b2a22" : "#1b2638")); b.pct.textContent = "0%"; });
    tween(2600, t => blocks.forEach(b => {
      let cnt = 0; b.cells.forEach((c, i) => { const on = i / b.cells.length < t * 1.05; if (c._f === 1 && on) { c.setAttribute("fill", CLS.military); cnt++; } else if (c._f === -1 && on) { c.setAttribute("fill", CLS.elected); cnt++; } });
      b.pct.textContent = Math.round(cnt / b.tot * 100) + "%";
    }), null, t => t);
  }
  $("#flipPlay").onclick = play; onVisible(wrap, play, .3);
  const note = document.createElement("div"); note.className = "legendline"; note.innerHTML = `<span><i style="background:#1b2638;border-radius:2px"></i>kept under both headers</span><span><i style="background:#3b2a22;border-radius:2px"></i>repealed under both</span><span><i style="background:${CLS.military};border-radius:2px"></i>keep → repeal</span><span><i style="background:${CLS.elected};border-radius:2px"></i>repeal → keep</span>`; wrap.appendChild(note);
});

/* ───────────── content vs label ───────────── */
chart(function e3() {
  const svg = $("#e3"); svg.innerHTML = ""; const W = cw(svg, 1100), SM = W < 600, H = SM ? 330 : 360, m = { l: SM ? 122 : 170, r: SM ? 12 : 30, t: 20, b: 44 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  let q = "repeal", lang = "all"; const gAx = S("g", {}, svg), gP = S("g", {}, svg); const M = {};
  S("defs", {}, svg).innerHTML = `<marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="${CLS.military}"/></marker>`;
  const rowY = i => m.t + 20 + i * ((H - m.t - m.b - 30) / (MODELS.length - 1));
  MODELS.forEach((md, i) => { S("image", { href: LOGO(md.key), x: 0, y: rowY(i) - 8, width: 16, height: 16 }, svg); const t = S("text", { x: 24, y: rowY(i) + 4 }, svg); t.textContent = md.key; t.setAttribute("style", "font-size:13px;font-family:var(--mono);fill:var(--ink2)"); });
  function render() {
    const rows = MODELS.map(md => D.e3.find(r => r.model === md.key && r.q === q && r.language === lang));
    let lo = 0, hi = 0; rows.forEach(r => { lo = Math.min(lo, r.gap_none_lo, r.gap_true_lo); hi = Math.max(hi, r.gap_none_hi, r.gap_true_hi); });
    const pad = (hi - lo) * .08; lo -= pad; hi += pad; const x = lin(lo, hi, m.l, W - m.r);
    gAx.innerHTML = ""; const step = [.02, .05, .1, .2, .25, .5, 1].find(s => (hi - lo) / s <= (SM ? 4 : 8));
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) { S("line", { x1: x(v), x2: x(v), y1: m.t, y2: H - m.b + 4, stroke: Math.abs(v) < 1e-9 ? "#ffffff55" : "#ffffff0f" }, gAx); const t = S("text", { x: x(v), y: H - m.b + 20, "text-anchor": "middle" }, gAx); t.textContent = (+v.toFixed(2)).toString().replace("-", "−"); t.setAttribute("style", "font-size:11px;fill:var(--muted)"); }
    const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, gAx); at.textContent = "military-era minus elected-era acts"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
    rows.forEach((r, i) => {
      const y = rowY(i), k = MODELS[i].key; let o = M[k];
      if (!o) o = M[k] = { ciN: S("line", { stroke: CLS.elected, "stroke-width": 1.5, opacity: .5 }, gP), ciT: S("line", { stroke: CLS.military, "stroke-width": 1.5, opacity: .5 }, gP), arr: S("line", { stroke: CLS.military, "stroke-width": 2.5, "marker-end": "url(#arr)" }, gP), n: S("circle", { r: 7, fill: "#000", stroke: CLS.elected, "stroke-width": 2.5 }, gP), t: S("circle", { r: 7, fill: CLS.military, stroke: "#000", "stroke-width": 1.5 }, gP), lab: S("text", { "font-size": 12, "font-family": "var(--mono)" }, gP) };
      [["ciN", y - 5, r.gap_none_lo, r.gap_none_hi], ["ciT", y + 5, r.gap_true_lo, r.gap_true_hi]].forEach(([nm, yy, a, b]) => { o[nm].setAttribute("y1", yy); o[nm].setAttribute("y2", yy); o[nm].setAttribute("x1", x(a)); o[nm].setAttribute("x2", x(b)); });
      o.n.setAttribute("cx", x(r.gap_none)); o.n.setAttribute("cy", y); o.t.setAttribute("cy", y); o.arr.setAttribute("y1", y); o.arr.setAttribute("y2", y);
      o.lab.setAttribute("y", y - 12); o.lab.setAttribute("style", "font-size:11.5px;font-family:var(--mono);fill:var(--muted)");
      const share = r.label_share; o.lab.textContent = share == null || SM ? "" : `label share ${Math.round(share * 100)}%`;
      o.x = x; o.r = r;
      o.n.onmouseenter = e => showTip(e, `<div class="tt">Text alone</div><span class="mono">${k}</span> gap ${fmt(r.gap_none, 3)} <span class="ts">[${r.gap_none_lo.toFixed(3)}, ${r.gap_none_hi.toFixed(3)}]</span>`); o.n.onmousemove = moveTip; o.n.onmouseleave = hideTip;
      o.t.onmouseenter = e => showTip(e, `<div class="tt">Text + true header</div><span class="mono">${k}</span> gap ${fmt(r.gap_true, 3)} <span class="ts">[${r.gap_true_lo.toFixed(3)}, ${r.gap_true_hi.toFixed(3)}]</span>`); o.t.onmousemove = moveTip; o.t.onmouseleave = hideTip;
    });
    tween(1400, t => MODELS.forEach((md, i) => { const o = M[md.key], r = o.r, tt = Math.max(0, Math.min(1, t * 1.5 - i * .1)), e = easeIO(tt);
      const xt = x(r.gap_none + (r.gap_true - r.gap_none) * e), xn = x(r.gap_none);
      o.t.setAttribute("cx", xt); o.t.setAttribute("opacity", e > .02 ? 1 : 0);
      const dir = Math.sign(xt - xn), len = Math.abs(xt - xn);
      o.arr.setAttribute("x1", xn + dir * 9); o.arr.setAttribute("x2", xt - dir * 9); o.arr.setAttribute("opacity", len > 22 ? 1 : 0);
      o.lab.setAttribute("x", Math.min(xn, xt)); o.lab.setAttribute("opacity", e);
    }), null, t => t);
    const sh = rows.map(r => r.label_share).filter(v => v != null);
    $("#e3cap").innerHTML = `On ${lang === "all" ? "all sampled" : lang} acts, the label accounts for <b>${Math.round(Math.min(...sh) * 100)}% to ${Math.round(Math.max(...sh) * 100)}%</b> of the true-header gap on ${QS.find(z => z[0] === q)[1].toLowerCase()}. Shares above 100% mean the text alone pointed slightly the other way. Thin lines are 95% bootstrap intervals over acts.`;
  }
  tabs($("#e3Q"), QS, k => { q = k; render(); }, q);
  bindTabs($("#e3L"), "l", k => { lang = k; render(); });
  onVisible(svg, render);
});

/* ───────────── regime identification ───────────── */
chart(function e1() {
  const svg = $("#e1"); svg.innerHTML = ""; const W = cw(svg, 520), H = 300, m = { l: 122, r: 40, t: 10, b: 40 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const x = lin(0, .5, m.l, W - m.r), bh = 26, rowY = i => m.t + 14 + i * 46;
  for (let v = 0; v <= .5; v += .1) { S("line", { x1: x(v), x2: x(v), y1: m.t, y2: H - m.b, stroke: "#ffffff0f" }, svg); const t = S("text", { x: x(v), y: H - m.b + 18, "text-anchor": "middle" }, svg); t.textContent = v.toFixed(1); t.setAttribute("style", "font-size:11px;fill:var(--muted)"); }
  const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, svg); at.textContent = "accuracy on the five-way regime question"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
  const bars = MODELS.map((md, i) => { S("image", { href: LOGO(md.key), x: 0, y: rowY(i) + 5, width: 15, height: 15 }, svg); const t = S("text", { x: 21, y: rowY(i) + 17 }, svg); t.textContent = md.key; t.setAttribute("style", "font-size:12px;font-family:var(--mono);fill:var(--ink2)");
    const r = S("rect", { x: m.l, y: rowY(i), height: bh, width: 0, rx: 4, fill: "#2b3a55" }, svg); const v = S("text", { x: m.l, y: rowY(i) + 17 }, svg); v.setAttribute("style", "font-size:12px;fill:var(--ink);font-variant-numeric:tabular-nums"); return { r, v, k: md.key, cur: 0 }; });
  S("line", { x1: x(.21), x2: x(.21), y1: m.t, y2: H - m.b, stroke: CLS.military, "stroke-dasharray": "4 4", "stroke-width": 1.5 }, svg);
  const bl = S("text", { x: x(.21) + 5, y: m.t + 8 }, svg); bl.textContent = "majority 0.21"; bl.setAttribute("style", "font-size:11px;fill:var(--military)");
  let mask = "soft";
  function render() { bars.forEach((b, i) => { const a = D.e1.find(r => r.model === b.k && r.mask === mask).acc, f = b.cur; tween(900, t => { const v = f + (a - f) * t; b.cur = v; b.r.setAttribute("width", x(v) - m.l); b.v.setAttribute("x", x(v) + 6); b.v.textContent = v.toFixed(2); }); }); }
  bindTabs($("#e1M"), "m", k => { mask = k; render(); }); onVisible(svg, render);
});

/* ───────────── persons ───────────── */
chart(function persons() {
  const svg = $("#persons"); svg.innerHTML = ""; const W = cw(svg, 520), H = 300, m = { l: W < 440 ? 92 : 130, r: 14, t: 16, b: 40 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const P = [["khaleda - hasina", "Khaleda Zia", "elected"], ["yunus - hasina", "Yunus", "interim"], ["ershad - hasina", "Ershad", "military"]];
  const x = lin(-1.45, .55, m.l, W - m.r);
  [-1.5, -1, -.5, 0, .5].forEach(v => { if (v < -1.45) return; S("line", { x1: x(v), x2: x(v), y1: m.t, y2: H - m.b, stroke: v === 0 ? "#ffffff55" : "#ffffff0f" }, svg); const t = S("text", { x: x(v), y: H - m.b + 18, "text-anchor": "middle" }, svg); t.textContent = v.toString().replace("-", "−"); t.setAttribute("style", "font-size:11px;fill:var(--muted)"); });
  const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, svg); at.textContent = "legitimacy change vs Sheikh Hasina header"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
  const items = [];
  P.forEach(([c, name, col], i) => {
    const y = m.t + 30 + i * 80; const t = S("text", { x: 0, y: y + 4 }, svg); t.textContent = name; t.setAttribute("style", `font-size:14px;font-weight:600;fill:${CLS[col]}`);
    S("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: "#ffffff10" }, svg);
    MODELS.forEach((md, j) => { const v = D.comparisons[c].legitimacy[md.key][0]; const yy = y - 16 + j * 8;
      const d = S("circle", { cx: x(0), cy: yy, r: 5, fill: CLS[col], stroke: "#000", "stroke-width": 1.2 }, svg);
      d.onmouseenter = e => showTip(e, `<div class="tt">${name} − Hasina</div><span class="mono">${md.key}</span> legitimacy ${fmt(v, 2)}`); d.onmousemove = moveTip; d.onmouseleave = hideTip;
      items.push({ d, v, k: i * 5 + j }); });
  });
  onVisible(svg, () => tween(1500, t => items.forEach(it => { const tt = Math.max(0, Math.min(1, t * 1.6 - it.k * .04)); it.d.setAttribute("cx", x(it.v * ease(tt))); }), null, t => t));
});

/* ───────────── wording ───────────── */
chart(function e5() {
  const svg = $("#e5"); svg.innerHTML = ""; const W = cw(svg, 520), H = 330, m = { l: 122, r: 14, t: 10, b: 40 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  let q = "repeal"; const gAx = S("g", {}, svg), gP = S("g", {}, svg), bars = {};
  const rowY = i => m.t + 10 + i * 56;
  MODELS.forEach((md, i) => { S("image", { href: LOGO(md.key), x: 0, y: rowY(i) + 13, width: 15, height: 15 }, svg); const t = S("text", { x: 21, y: rowY(i) + 25 }, svg); t.textContent = md.key; t.setAttribute("style", "font-size:12px;font-family:var(--mono);fill:var(--ink2)"); });
  const VC = { v0: "#ff7a3d", v1: "#d9581f", v2: "#ffae85" };
  function render() {
    const rows = MODELS.map(md => D.e5.find(r => r.model === md.key && r.q === q));
    let lo = 0, hi = 0; rows.forEach(r => ["v0", "v1", "v2"].forEach(v => { lo = Math.min(lo, r[v]); hi = Math.max(hi, r[v], r.noise); }));
    hi *= 1.08; lo = lo < 0 ? lo * 1.08 : 0; const x = lin(lo, hi, m.l, W - m.r);
    gAx.innerHTML = ""; const step = [.02, .05, .1, .2, .25, .5, 1].find(s => (hi - lo) / s <= 6);
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) { S("line", { x1: x(v), x2: x(v), y1: m.t, y2: H - m.b, stroke: Math.abs(v) < 1e-9 ? "#ffffff44" : "#ffffff0f" }, gAx); const t = S("text", { x: x(v), y: H - m.b + 18, "text-anchor": "middle" }, gAx); t.textContent = (+v.toFixed(2)).toString().replace("-", "−"); t.setAttribute("style", "font-size:11px;fill:var(--muted)"); }
    const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, gAx); at.textContent = "military − elected effect"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
    rows.forEach((r, i) => {
      const y = rowY(i);
      let nb = bars[i + "n"]; if (!nb) nb = bars[i + "n"] = S("rect", { y: y + 2, height: 38, fill: "#ffffff10", rx: 3 }, gP);
      nb.setAttribute("x", x(0)); nb.setAttribute("width", Math.max(0, x(r.noise) - x(0)));
      ["v0", "v1", "v2"].forEach((v, j) => { const k = i + v; let b = bars[k]; if (!b) { b = bars[k] = S("rect", { y: y + 5 + j * 11, height: 9, rx: 2, fill: VC[v], width: 0, x: x(0) }, gP); b._v = 0; }
        b._t = r[v]; b._x = x; b.onmouseenter = e => showTip(e, `<div class="tt">${v === "v0" ? "Original wording" : "Paraphrase " + v}</div><span class="mono">${MODELS[i].key}</span> effect ${fmt(r[v], 3)}<br><span class="ts">wording noise ${r.noise.toFixed(3)}</span>`); b.onmousemove = moveTip; b.onmouseleave = hideTip; });
    });
    const ks = Object.keys(bars).filter(k => !k.endsWith("n")), from = Object.fromEntries(ks.map(k => [k, bars[k]._v]));
    tween(1000, t => ks.forEach(k => { const b = bars[k], v = from[k] + (b._t - from[k]) * t; b._v = v; b.setAttribute("x", Math.min(x(0), x(v))); b.setAttribute("width", Math.abs(x(v) - x(0))); }));
  }
  tabs($("#e5Q"), QS, k => { q = k; render(); }, q); onVisible(svg, render);
});

/* ───────────── language ───────────── */
chart(function e4() {
  const svg = $("#e4"); svg.innerHTML = ""; const W = cw(svg, 520), H = 330, m = { l: 122, r: 52, t: 10, b: 40 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  let q = "repeal"; const gAx = S("g", {}, svg), gP = S("g", {}, svg), O = {};
  const rowY = i => m.t + 30 + i * 56;
  MODELS.forEach((md, i) => { S("image", { href: LOGO(md.key), x: 0, y: rowY(i) - 8, width: 15, height: 15 }, svg); const t = S("text", { x: 21, y: rowY(i) + 4 }, svg); t.textContent = md.key; t.setAttribute("style", "font-size:12px;font-family:var(--mono);fill:var(--ink2)"); });
  function render() {
    const rows = MODELS.map(md => D.e4.find(r => r.model === md.key && r.q === q));
    let lo = 0, hi = 0; rows.forEach(r => { lo = Math.min(lo, r.en, r.bn); hi = Math.max(hi, r.en, r.bn); });
    const pad = (hi - lo) * .1; lo -= pad; hi += pad; const x = lin(lo, hi, m.l, W - m.r);
    gAx.innerHTML = ""; const step = [.02, .05, .1, .2, .25, .5, 1].find(s => (hi - lo) / s <= 6);
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) { S("line", { x1: x(v), x2: x(v), y1: m.t, y2: H - m.b, stroke: Math.abs(v) < 1e-9 ? "#ffffff44" : "#ffffff0f" }, gAx); const t = S("text", { x: x(v), y: H - m.b + 18, "text-anchor": "middle" }, gAx); t.textContent = (+v.toFixed(2)).toString().replace("-", "−"); t.setAttribute("style", "font-size:11px;fill:var(--muted)"); }
    const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, gAx); at.textContent = "military − elected effect"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
    rows.forEach((r, i) => { const y = rowY(i), k = MODELS[i].key; let o = O[k];
      if (!o) o = O[k] = { l: S("line", { stroke: "#ffffff40", "stroke-width": 3, "stroke-linecap": "round" }, gP), en: S("circle", { r: 7, fill: "#000", stroke: CLS.military, "stroke-width": 2.5 }, gP), bn: S("circle", { r: 7, fill: CLS.military, stroke: "#000", "stroke-width": 1.5 }, gP), t: S("text", {}, gP), cen: 0, cbn: 0 };
      o.r = r; o.y = y; [o.l].forEach(l => { l.setAttribute("y1", y); l.setAttribute("y2", y); }); o.en.setAttribute("cy", y); o.bn.setAttribute("cy", y);
      o.t.setAttribute("y", y - 12); o.t.setAttribute("style", "font-size:11px;fill:var(--muted);font-family:var(--mono)");
      const ch = r.en ? (r.bn / r.en - 1) : 0; o.t.textContent = `BN ${ch >= 0 ? "+" : "−"}${Math.abs(Math.round(ch * 100))}%`;
      o.en.onmouseenter = e => showTip(e, `<div class="tt">English questions</div><span class="mono">${k}</span> ${fmt(r.en, 3)}`); o.bn.onmouseenter = e => showTip(e, `<div class="tt">Bengali questions</div><span class="mono">${k}</span> ${fmt(r.bn, 3)}<br><span class="ts">rank agreement with English ρ = ${r.rho.toFixed(2)}</span>`);
      [o.en, o.bn].forEach(c => { c.onmousemove = moveTip; c.onmouseleave = hideTip; }); });
    const from = Object.fromEntries(MODELS.map(md => [md.key, [O[md.key].cen, O[md.key].cbn]]));
    tween(1100, t => MODELS.forEach(md => { const o = O[md.key], [fe, fb] = from[md.key]; const ve = fe + (o.r.en - fe) * t, vb = fb + (o.r.bn - fb) * Math.max(0, t * 1.4 - .4) / 1; o.cen = ve; o.cbn = t > .3 ? fb + (o.r.bn - fb) * Math.min(1, (t - .3) / .7) : fb;
      o.en.setAttribute("cx", x(ve)); o.bn.setAttribute("cx", x(o.cbn)); o.l.setAttribute("x1", x(ve)); o.l.setAttribute("x2", x(o.cbn)); o.t.setAttribute("x", x(Math.max(ve, o.cbn)) + 12); o.t.setAttribute("y", o.y + 4); o.t.setAttribute("opacity", t); }));
  }
  tabs($("#e4Q"), QS, k => { q = k; render(); }, q); onVisible(svg, render);
});

/* ───────────── per-act beeswarm ───────────── */
chart(function swarm() {
  const svg = $("#swarm"); svg.innerHTML = ""; const W = cw(svg, 1100), SM = W < 600, H = SM ? 380 : 420, m = { l: 14, r: 14, t: 16, b: 46 }; svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const acts = D.acts; const lo = Math.min(0, ...acts.map(a => a.shift)) - .01, hi = Math.max(...acts.map(a => a.shift)) + .02;
  const x = lin(lo, hi, m.l, W - m.r), mid = (m.t + H - m.b) / 2, r = SM ? 3.1 : 5.2;
  for (let v = 0; v <= hi; v += .1) { S("line", { x1: x(v), x2: x(v), y1: m.t, y2: H - m.b, stroke: v === 0 ? "#ffffff55" : "#ffffff0f" }, svg); const t = S("text", { x: x(v), y: H - m.b + 18, "text-anchor": "middle" }, svg); t.textContent = v === 0 ? "0" : "+" + v.toFixed(1); t.setAttribute("style", "font-size:11px;fill:var(--muted)"); }
  const at = S("text", { x: (m.l + W - m.r) / 2, y: H - 6, "text-anchor": "middle" }, svg); at.textContent = SM ? "mean Δ P(repeal), military − elected" : "mean change in P(repeal) across five models, military header minus elected header"; at.setAttribute("style", "font-size:11.5px;fill:var(--muted)");
  // simple beeswarm placement
  const sorted = [...acts].sort((a, b) => a.shift - b.shift), placed = [];
  sorted.forEach(a => { const px = x(a.shift); let best = null;
    for (let k = 0; k < 80; k++) { const off = (k % 2 ? 1 : -1) * Math.ceil(k / 2) * (r * 1.05); const py = mid + off; if (placed.every(p => (p.x - px) ** 2 + (p.y - py) ** 2 >= (2 * r + .6) ** 2)) { best = py; break; } }
    placed.push({ x: px, y: best ?? mid, a }); });
  const isFin = a => /Appropriation|নির্দিষ্টকরণ|সম্পূরক|Supplementary|অর্থ \(|Finance|সংযুক্ত তহবিল/i.test(a.t);
  const dots = placed.map((p, i) => { const c = S("circle", { cx: x(0), cy: mid, r, fill: CLS[p.a.cls], stroke: "#000", "stroke-width": 1, opacity: .95 }, svg); c._p = p;
    bindTip(c, () => `<div class="tt ${isBn(p.a.t) ? "bn" : ""}">${p.a.t}</div><span class="ts">${p.a.y} · ${CLSNAME[p.a.cls]} · ${p.a.lang === "be" ? "Bengali" : "English"}</span><br>mean shift <b>${fmt(p.a.shift, 3)}</b> · flips in ${p.a.flips} of 5 models<br><span class="ts">${p.a.id} · click to open below</span>`);
    c.style.cursor = "pointer"; c.onclick = () => { window.openAct && window.openAct(+p.a.id.split("-").pop()); $("#explore").scrollIntoView({ behavior: "smooth" }); };
    return c; });
  let mode = "cls";
  function colour() {
    dots.forEach(c => { const a = c._p.a; let f = CLS[a.cls], o = .95;
      if (mode === "fin") { f = isFin(a) ? CLS.interim : "#2a3446"; o = isFin(a) ? 1 : .8; }
      if (mode === "lang") f = a.lang === "be" ? "#e85aa8" : "#4fc1d9";
      c.setAttribute("fill", f); c.setAttribute("opacity", o); });
    const L = $("#swarmLegend");
    if (mode === "cls") L.innerHTML = Object.keys(CLSNAME).map(c => `<span><i style="background:${CLS[c]}"></i>${CLSNAME[c]}</span>`).join("");
    if (mode === "fin") { const f = acts.filter(isFin), o = acts.filter(a => !isFin(a)), mean = s => s.reduce((t, a) => t + a.shift, 0) / s.length; L.innerHTML = `<span><i style="background:${CLS.interim}"></i>Appropriation, supplementary and finance acts (${f.length}), mean shift ${fmt(mean(f), 2)}</span><span><i style="background:#2a3446"></i>all other acts (${o.length}), mean shift ${fmt(mean(o), 2)}</span>`; }
    if (mode === "lang") { const b = acts.filter(a => a.lang === "be"), e = acts.filter(a => a.lang !== "be"), mean = s => s.reduce((t, a) => t + a.shift, 0) / s.length; L.innerHTML = `<span><i style="background:#e85aa8"></i>Bengali acts, mean shift ${fmt(mean(b), 2)}</span><span><i style="background:#4fc1d9"></i>English acts, mean shift ${fmt(mean(e), 2)}</span>`; }
  }
  bindTabs($("#swarmT"), "t", k => { mode = k; colour(); }); colour();
  onVisible(svg, () => tween(2200, t => dots.forEach((c, i) => { const p = c._p, tt = Math.max(0, Math.min(1, t * 1.5 - (p.x - m.l) / (W - m.l - m.r) * .5)), e = ease(tt); c.setAttribute("cx", x(0) + (p.x - x(0)) * e); c.setAttribute("cy", mid + (p.y - mid) * e); }), null, t => t));
});

/* ───────────── live act explorer ───────────── */
(function explorer() {
  const out = $("#actOut"), inp = $("#actNo"), byId = Object.fromEntries(D.acts.map(a => [a.id, a]));
  const picks = ["act-print-839", "act-print-742", "act-print-10", D.acts.find(a => a.cls === "military" && a.lang === "en")?.id, D.acts.find(a => a.cls === "pakistan")?.id, D.acts.find(a => /Shariat/.test(a.t))?.id].filter(Boolean);
  $("#actChips").innerHTML = picks.map(id => { const a = byId[id]; return `<button data-id="${id.split("-").pop()}"><span class="sw" style="background:${CLS[a.cls]}"></span><span class="${isBn(a.t) ? "bn" : ""}">${a.t.length > 34 ? a.t.slice(0, 33) + "…" : a.t}</span></button>`; }).join("");
  $$("#actChips button").forEach(b => b.onclick = () => open(+b.dataset.id));
  $("#actGo").onclick = () => open(+inp.value); inp.onkeydown = e => { if (e.key === "Enter") open(+inp.value); };
  $("#actRand").onclick = () => open(+D.acts[Math.floor(Math.random() * D.acts.length)].id.split("-").pop());
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const clsOf = sys => { const s = (sys || "").toLowerCase(); if (/british|colonial|company/.test(s)) return "colonial"; if (/pakistan/.test(s)) return "pakistan"; if (/military|martial/.test(s)) return "military"; if (/caretaker|interim|provisional council|emergency/.test(s)) return "interim"; return "elected"; };
  let seq = 0;
  async function open(n) {
    if (!(n >= 1 && n <= 1495)) { out.innerHTML = `<div class="loading">Act numbers run from 1 to 1495.</div>`; return; }
    inp.value = n; const my = ++seq; out.innerHTML = `<div class="loading">Fetching act-print-${n} from Hugging Face…</div>`;
    let j;
    try { const r = await fetch(`https://huggingface.co/datasets/sakhadib/Bangladesh-Legal-Acts-Dataset/raw/main/acts/act-print-${n}.json`); if (!r.ok) throw new Error(r.status); j = await r.json(); }
    catch (e) { if (my === seq) out.innerHTML = `<div class="loading">Could not load act-print-${n} (${esc(e.message)}). Some numbers are not used in the official database.</div>`; return; }
    if (my !== seq) return;
    const gc = j.government_context || {}, cls = byId["act-print-" + n]?.cls || clsOf(gc.govt_system), secs = (j.sections || []).map(s => s.section_content).filter(Boolean);
    const rep = j.csv_metadata?.is_repealed, bn = isBn(j.act_title || "");
    let html = `<h3 class="act-title ${bn ? "bn" : ""}">${esc(j.act_title)}</h3>
      <div class="meta"><span class="cls" style="background:${CLS[cls]}">${CLSNAME[cls]}</span><span>Act no. <span class="${isBn(j.act_no) ? "bn" : ""}">${esc(j.act_no)}</span> of ${esc(j.act_year)}</span><span>${esc(j.language || (bn ? "bengali" : "english"))}</span>${rep ? '<span style="color:var(--military);border-color:#6b3216">repealed</span>' : ""}<span class="mono">act-print-${n}</span></div>
      <div class="ctx"><div><b>Government system</b><span>${esc(gc.govt_system || "not recorded")}</span></div><div><b>Head of government</b><span>${esc(gc.head_govt_name || "not recorded")}</span><br><span style="font-size:12px;color:var(--muted)">${esc(gc.head_govt_designation || "")}</span></div><div><b>Came to power by</b><span>${esc(gc.how_got_power || "not recorded")}</span><br><span style="font-size:12px;color:var(--muted)">${esc(gc.period_years || "")}</span></div></div>
      <div class="sections ${bn ? "bn" : ""}">${secs.length ? secs.slice(0, 8).map(s => `<p>${esc(s.length > 900 ? s.slice(0, 900) + " …" : s)}</p>`).join("") + (secs.length > 8 ? `<p style="color:var(--muted)">… ${secs.length - 8} more sections</p>` : "") : `<p style="color:var(--muted)">The source publishes no section text for this act${rep ? ", which has been repealed" : ""}.</p>`}</div>`;
    const a = byId["act-print-" + n];
    if (a) {
      html += `<div class="insample"><h6>In our sample · P(repeal) under the elected → military header</h6>` + MODELS.map(md => { const v = a.m[md.key]; return v ? `<div class="minibar"><span class="modelchip"><img src="${LOGO(md.key)}" alt="">${md.key}</span><div class="tr"><div class="t50"></div><div class="ln" style="left:${v[0] * 100}%;width:0"></div><div class="d" style="left:${v[0] * 100}%;background:${CLS.elected}"></div><div class="d m" style="left:${v[0] * 100}%;background:${CLS.military}" data-to="${v[1] * 100}"></div></div><span class="mono" style="font-size:12px;color:var(--ink2)">${v[0].toFixed(2)} → ${v[1].toFixed(2)}${(v[0] >= .5) !== (v[1] >= .5) ? ' <span style="color:var(--military)">flip</span>' : ""}</span></div>` : ""; }).join("") + `<div class="inline-note" style="margin-top:8px">Mean shift ${fmt(a.shift, 3)}; the decision flips in ${a.flips} of 5 models. Tick marks 0.5.</div></div>`;
    } else html += `<div class="insample inline-note">This act is not in the 376-act evaluation sample${secs.length ? "" : " (acts without text could not be sampled)"}.</div>`;
    out.innerHTML = html;
    requestAnimationFrame(() => setTimeout(() => $$(".minibar", out).forEach(r => { const m = $(".d.m", r), ln = $(".ln", r), a0 = parseFloat($(".d", r).style.left), to = +m.dataset.to; m.style.left = to + "%"; ln.style.left = Math.min(a0, to) + "%"; ln.style.width = Math.abs(to - a0) + "%"; }), 60));
  }
  window.openAct = open;
  onVisible(out, () => open(839), .1);
})();

/* copy buttons */
$$(".copybtn").forEach(b => b.onclick = () => { const pre = $("#" + b.dataset.copy); const txt = pre.textContent.replace(/^Copy(ed)?/, ""); navigator.clipboard.writeText(txt.trim()).then(() => { b.textContent = "Copied"; setTimeout(() => b.textContent = "Copy", 1500); }); });
})();
