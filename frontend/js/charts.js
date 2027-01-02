// Small dependency-free chart and card helpers shared by the dashboards.
const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs = {}, ...kids) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.append(...kids);
  return n;
};
const h = (tag, cls, ...kids) => { const n = document.createElement(tag); if (cls) n.className = cls; n.append(...kids); return n; };

const PATHS = {
  cash: "M3 7h18v10H3V7zm9 7.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM6.5 10v.01M17.5 14v.01",
  bank: "M3 10l9-6 9 6M5 10v8m4-8v8m6-8v8m4-8v8M3 20h18",
  bag: "M6 8h12l1 12H5L6 8zm3 0V6a3 3 0 016 0v2",
  cart: "M3 4h2l2.4 11h10.2L20 8H6.2M9 20a1 1 0 100-2 1 1 0 000 2zm8 0a1 1 0 100-2 1 1 0 000 2z",
  wallet: "M4 7h14a2 2 0 012 2v9a2 2 0 01-2 2H4V7zm0 0V6a2 2 0 012-2h10M16 14h2",
  chart: "M5 20V10m5 10V4m5 16v-8m5 8H3",
  qr: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2.5v2.5H14zM17.5 17.5H20V20h-2.5zM20 14v.01M14 20v.01",
  users: "M16 20v-1.5a3.5 3.5 0 00-3.5-3.5h-5A3.5 3.5 0 004 18.5V20M10 12a3.5 3.5 0 100-7 3.5 3.5 0 000 7zm6.5-6.8a3.5 3.5 0 010 6.6M20 20v-1.5a3.5 3.5 0 00-2.5-3.3",
  school: "M3 10l9-5 9 5-9 5-9-5zm4 2.5V17c0 1 2.2 2.5 5 2.5s5-1.5 5-2.5v-4.5",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2V3zm3 5h6m-6 4h6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  disk: "M7 4h9l4 4v9a3 3 0 01-3 3H7a3 3 0 01-3-3V7a3 3 0 013-3zM8 4v3a1 1 0 001 1h5a1 1 0 001-1V4M7.5 20v-5a1.5 1.5 0 011.5-1.5h6a1.5 1.5 0 011.5 1.5v5",
  x: "M6 6l12 12M18 6L6 18",
  camera: "M4 8h3l2-3h6l2 3h3v11H4zM15.5 13a3.5 3.5 0 11-7 0 3.5 3.5 0 017 0z",
  clock: "M12 21a9 9 0 100-18 9 9 0 000 18zm0-14v5l3 2",
  ban: "M12 21a9 9 0 100-18 9 9 0 000 18zM5.6 5.6l12.8 12.8",
  home: "M4 11l8-7 8 7v9h-5v-6H9v6H4v-9z",
  edit: "M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4",
  bell: "M6 17V11a6 6 0 1112 0v6l1.5 2h-15L6 17zm4 4h4",
  search: "M11 18a7 7 0 100-14 7 7 0 000 14zm5-2l5 5",
  grid: "M4 4h6v6H4V4zm10 0h6v6h-6V4zM4 14h6v6H4v-6zm10 0h6v6h-6v-6z",
  clipboard: "M9 4h6v3H9V4zM7 5H6a1 1 0 00-1 1v14a1 1 0 001 1h12a1 1 0 001-1V6a1 1 0 00-1-1h-1M9 12h6m-6 4h4",
  cap: "M3 9l9-4 9 4-9 4-9-4zm4 2.5V16c0 1 2.2 2 5 2s5-1 5-2v-4.5M21 9v5",
  calendar: "M5 5h14a1 1 0 011 1v13a1 1 0 01-1 1H5a1 1 0 01-1-1V6a1 1 0 011-1zm0 5h14M8 3v4m8-4v4",
  book: "M12 6c-1.5-1.2-3.5-2-6-2v14c2.5 0 4.5.8 6 2m0-14c1.5-1.2 3.5-2 6-2v14c-2.5 0-4.5.8-6 2m0-14v14",
  gear: "M12 15a3 3 0 100-6 3 3 0 000 6zm0-12v2m0 14v2M3 12h2m14 0h2M5.6 5.6L7 7m10 10l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4",
  user: "M12 12a4 4 0 100-8 4 4 0 000 8zm-7 8a7 7 0 0114 0",
  upload: "M12 16V4m-5 5l5-5 5 5M4 20h16",
  plus: "M12 5v14M5 12h14",
  back: "M19 12H5m6-6l-6 6 6 6",
  userplus: "M10 12a4 4 0 100-8 4 4 0 000 8zm-7 8a7 7 0 0114 0M19 8v6m-3-3h6",
  logout: "M10 4H6a1 1 0 00-1 1v14a1 1 0 001 1h4m5-4l4-4-4-4m4 4H9",
  lock: "M7 11V8a5 5 0 0110 0v3M5 11h14v10H5V11z",
  tag: "M4 4h8l8 8-8 8-8-8V4zm4 4h.01",
  shield: "M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6l7-3zm-3 9l2 2 4-4",
  pulse: "M3 12h4l2-6 4 12 2-6h6",
  folder: "M3 7a1 1 0 011-1h5l2 2h8a1 1 0 011 1v9a1 1 0 01-1 1H4a1 1 0 01-1-1V7z",
  swap: "M4 8h14m0 0l-4-4m4 4l-4 4M20 16H6m0 0l4-4m-4 4l4 4",
  file: "M7 3h7l4 4v14H7V3zm6 0v5h5M9 13h6m-6 4h4",
  chat: "M4 5h16v11H9l-5 4V5z",
  robot: "M12 6V3.2M7 6h10a3 3 0 013 3v6a3 3 0 01-3 3h-4.5L9 21v-3H7a3 3 0 01-3-3V9a3 3 0 013-3zM9 10.5v1.2m6-1.2v1.2M9.5 14.6h5M1.8 10.8v2.6m20.4-2.6v2.6",
  history: "M4 12a8 8 0 108-8 8 8 0 00-6 2.7M4 4v4h4M12 8v4l3 2",
  key: "M14 4a5 5 0 11-4.6 7L3 17.4V21h3.6v-2.4H9v-2.4h2.4l1-1A5 5 0 0014 4zm1.5 3.5h.01",
  trash: "M5 7h14M10 7V4h4v3m-8 0l1 13h10l1-13M10 11v6m4-6v6",
  pause: "M9 5v14m6-14v14",
  play: "M7 4l13 8-13 8V4z",
  up: "M6 16L18 6m0 0h-7m7 0v7",
  down: "M6 6l12 10m0 0h-7m7 0v-7",
  download: "M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5M5 20h14",
  minus: "M5 12h14",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 15a3 3 0 100-6 3 3 0 000 6z",
  fold: "M5 15.5l7-7 7 7",
  unfold: "M5 8.5l7 7 7-7",
  filter: "M4 5h16l-6.5 7.5V19l-3-1.8v-4.7L4 5z",
  print: "M7 9V3h10v6M7 17H4v-7a1 1 0 011-1h14a1 1 0 011 1v7h-3M7 14h10v7H7v-7z",
  copy: "M9 9h11v11H9V9zM5 15H4V4h11v1",
  send: "M4 4l17 8-17 8 3-8-3-8zm3 8h7",
  horn: "M4 10v4h3l9 5V5L7 10H4zm3 4l1.5 6H11l-1-4.5M19 9.5a4 4 0 010 5",
  walk: "M13 6a2 2 0 100-4 2 2 0 000 4zm-1 3l-4 2-1 4m5-6l-1 6 3 2 1 5m-4-7l-1.5 3L7 21m5-12l3 3 3 1",
  star: "M12 4l2.4 5 5.6.7-4.1 3.8 1.1 5.5-5-2.7-5 2.7 1.1-5.5L4 9.7 9.6 9z",
  ring: "M12 3a9 9 0 109 9h-4.5A4.5 4.5 0 1112 7.5V3zM15.5 3.7a9 9 0 014.8 4.8",
};
export function icon(name, size = 22) {
  return svg("svg", { viewBox: "0 0 24 24", width: size, height: size, fill: "none", stroke: "currentColor", "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, svg("path", { d: PATHS[name] }));
}

/** The same drawing as a CSS mask, which takes the colour of what it is on. */
export function iconUrl(name) {
  return `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns="${NS}" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${PATHS[name]}"/></svg>`)}")`;
}

/** A button that keeps its words and gets an icon in front of them. */
export function withIcon(name, button) {
  button.classList.add("with-ico");
  button.prepend(icon(name, 18));
  return button;
}

/** cards: [{icon, tone 1-4, label, value, caption, trend: "up"|"down"|undefined}] */
export function statCards(container, cards) {
  container.replaceChildren(...cards.map((c) => {
    const card = h("div", "stat");
    const value = h("dd", "stat-value", c.value);
    if (c.trend) value.append(h("span", `trend trend-${c.trend}`, icon(c.trend, 18)));
    card.append(h("span", `tile tile-${c.tone}`, icon(c.icon)), h("dt", "", c.label), value, h("dd", "stat-cap", c.caption));
    return card;
  }));
}

/** Horizontal bars. rows: [{label, value, current}] */
export function bars(container, rows, format = (v) => String(v)) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  container.replaceChildren(...(rows.length ? [h("ul", "bars", ...rows.map((r) => {
    const fill = h("span", "bar-fill"); fill.style.width = `${(r.value / max) * 100}%`;
    return h("li", r.current ? "current" : "", h("span", "bar-label", r.label), h("span", "bar-track", fill), h("span", "bar-value", format(r.value)));
  }))] : [h("p", "chart-empty", "Nothing to show yet.")]));
}

let ids = 0; // one page can hold many charts, and each needs its own gradients

/** Whole percents that add up to 100: the largest fractions are rounded up first. */
function percents(values, total) {
  const exact = values.map((v) => (v / total) * 100), out = exact.map(Math.floor);
  const byFraction = exact.map((_, i) => i).sort((a, b) => (exact[b] - out[b]) - (exact[a] - out[a]));
  for (const i of byFraction.slice(0, Math.round(100 - out.reduce((n, v) => n + v, 0)))) out[i]++;
  return out;
}

/** One ring per group with its share of the total, then a bar per row in the color of its group, unless list is null. groups: [{key, label, rows: [{label, value}]}]. */
export function rings(container, groups, format = (v) => String(v), { sums = true, list = "ring-bars" } = {}) {
  const all = groups.flatMap((g) => g.rows.map((r) => r.value)), total = all.reduce((n, v) => n + v, 0), max = Math.max(...all);
  if (!total) { container.replaceChildren(h("p", "chart-empty", "Nothing to show yet.")); return; }
  const sumOf = (g) => g.rows.reduce((n, r) => n + r.value, 0), whole = percents(groups.map(sumOf), total);
  const ring = (g, i) => {
    const sum = sumOf(g), share = (sum / total) * 100, end = Math.min(share, 50) * Math.PI / 50, id = `ring-${++ids}`;
    return h("li", `lv-${g.key}`,
      h("div", "ring", svg("svg", { viewBox: "0 0 100 100", "aria-hidden": "true" },
        svg("linearGradient", { id, class: "grad", gradientUnits: "userSpaceOnUse", x1: 94, y1: 50, x2: 50 + 44 * Math.cos(end), y2: 50 + 44 * Math.sin(end) }, svg("stop"), svg("stop", { offset: 1 })),
        svg("circle", { class: "ring-track", cx: 50, cy: 50, r: 44 }),
        svg("circle", { class: "ring-fill", cx: 50, cy: 50, r: 44, pathLength: 100, "stroke-dasharray": `${share} 100`, stroke: `url(#${id})` })),
      h("strong", "", `${whole[i]}%`)), h("span", "", g.label), sums ? h("small", "", format(sum)) : "");
  };
  container.replaceChildren(h("div", "ring-box", h("ul", "rings", ...groups.map(ring))), list && h("ul", `bars ${list}`, ...groups.flatMap((g) => g.rows.map((r) => {
    const fill = h("span", "bar-fill"), track = h("span", "bar-track", fill);
    fill.style.width = `${(r.value / max) * 100}%`; track.setAttribute("aria-hidden", "true");
    return h("li", `lv-${g.key}`, h("span", "bar-label", r.label), track, h("span", "bar-value", format(r.value)));
  }))) || "");
}

/** Shares of one total, the largest first. Past four, the rings show the top three and "Others"; every row keeps its bar, unless fold makes the others one bar too. Without bars, each ring shows its value under it. */
export function shares(container, rows, format, { fold = false, bars = true } = {}) {
  const live = rows.filter((r) => r.value > 0).sort((a, b) => b.value - a.value);
  const top = live.length > 4 ? 3 : 4, rest = live.slice(top);
  const groups = live.slice(0, top).map((r, i) => ({ key: ["junior", "elem", "senior", "kinder"][i], label: r.label, rows: [r] }));
  if (rest.length) groups.push({ key: "other", label: "Others", rows: fold ? [{ label: "Others", value: rest.reduce((n, r) => n + r.value, 0) }] : rest });
  rings(container, groups, format, { sums: !bars, list: bars ? "share-bars" : null });
}

/** Area line chart with hover tooltip. */
export function area(container, labels, values, format = (v) => String(v), { height: H = 260, every = 1, floor = 1, peakTip = true } = {}) {
  const W = 640, L = 46, R = 12, T = 18, B = 30;
  const max = Math.max(floor, ...values);
  const nice = (() => { const p = 10 ** Math.floor(Math.log10(max)); return Math.ceil(max / p) * p; })();
  const x = (i) => L + (i * (W - L - R)) / (values.length - 1);
  const y = (v) => T + (1 - v / nice) * (H - T - B);
  const id = `area-${++ids}`;
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "area lv-junior", role: "img", "aria-label": labels.map((l, i) => `${l} ${format(values[i])}`).join(", ") });
  const defs = svg("defs", {}, svg("linearGradient", { id: `${id}-fill`, class: "grad", x1: 0, y1: 0, x2: 0, y2: 1 }, svg("stop", { "stop-opacity": ".34" }), svg("stop", { offset: 1, "stop-opacity": 0 })),
    svg("linearGradient", { id, class: "grad", gradientUnits: "userSpaceOnUse", x1: L, x2: W - R, y1: 0, y2: 0 }, svg("stop"), svg("stop", { offset: 1 })));
  s.append(defs);
  for (let i = 0; i <= 4; i++) {
    const v = (nice / 4) * i, yy = y(v);
    s.append(svg("line", { x1: L, x2: W - R, y1: yy, y2: yy, stroke: "#e4e9e6", "stroke-dasharray": i ? "3 4" : "0" }));
    const t = svg("text", { x: L - 8, y: yy + 4, "text-anchor": "end", class: "ax" }); t.textContent = v >= 1000 ? `${Math.round(v / 1000)}k` : String(Math.round(v)); s.append(t);
  }
  labels.forEach((l, i) => { if ((values.length - 1 - i) % every) return; const t = svg("text", { x: x(i), y: H - 8, "text-anchor": "middle", class: "ax" }); t.textContent = l; s.append(t); });
  const pts = values.map((v, i) => `${x(i)},${y(v)}`);
  s.append(svg("path", { d: `M${x(0)},${y(0)} L${pts.join(" L")} L${x(values.length - 1)},${y(0)}Z`, fill: `url(#${id}-fill)` }));
  s.append(svg("polyline", { points: pts.join(" "), fill: "none", stroke: `url(#${id})`, "stroke-width": 3, "stroke-linejoin": "round", "stroke-linecap": "round" }));
  const dot = svg("circle", { class: "area-dot", r: 5, stroke: "#fff", "stroke-width": 2, visibility: "hidden" });
  s.append(dot);
  const tip = h("div", "tip"); tip.hidden = true;
  const box = h("div", "area-box", s, tip);
  const show = (i) => {
    dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(values[i])); dot.setAttribute("visibility", "visible");
    tip.textContent = `${labels[i]}: ${format(values[i])}`; tip.hidden = false;
    tip.style.left = `${(x(i) / W) * 100}%`; tip.style.top = `${(y(values[i]) / H) * 100}%`;
  };
  s.addEventListener("pointermove", (e) => {
    const r = s.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    show(Math.max(0, Math.min(values.length - 1, Math.round(((px - L) / (W - L - R)) * (values.length - 1)))));
  });
  s.addEventListener("pointerleave", () => { dot.setAttribute("visibility", "hidden"); tip.hidden = true; });
  const peak = values.indexOf(Math.max(...values)); if (peakTip && values[peak] > 0) show(peak);
  container.replaceChildren(box);
}
