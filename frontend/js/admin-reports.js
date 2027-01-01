// The super admin's Platform Reports: Schools, Users, Database and System Analytics, as rings and bars, or as trends over time.
import { ZONE, today } from "./time.js";
import { api, ApiError } from "./api.js";
import { icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { downloadDocx, downloadPdf, downloadXlsx } from "./export.js";
import { ago, el, plural } from "./portal-kit.js";

const $ = (id) => document.getElementById(id);
const TABS = { schools: "Schools", users: "Users", database: "Database", analytics: "System Analytics" };
const SYSTEM = { SIS: "School Information System", Accounting: "Accounting System" };
const SERIES = {
  new_schools: "New schools", new_students: "New students", receipts: "Receipts issued", new_users: "New users", logins: "Log ins",
  enrollments: "Enrollments", messages: "Chat messages", files: "Files uploaded", demos: "Demos started", errors: "Server errors",
};
const SLICES = 5, LISTED = 5, ROWS = 10; // colors in a ring, names under it, and rows of a table before "Show more"
const COUNTED = "Log ins, demos and server errors are counted from the day this page was released.";

const num = (n) => Number(n).toLocaleString("en-US");
const size = (b) => (b < 1024 ** 2 ? `${Math.ceil(b / 1024)} KB` : b < 1024 ** 3 ? `${(b / 1024 ** 2).toFixed(1)} MB` : `${(b / 1024 ** 3).toFixed(2)} GB`);
const date = (iso, options = { dateStyle: "medium" }) => new Date(iso.length === 10 ? `${iso}T00:00:00+08:00` : iso).toLocaleDateString("en-US", { ...options, timeZone: ZONE });
const last = (iso) => (iso ? ago(Date.parse(iso)) : "Never");
const total = (rows) => rows.reduce((n, r) => n + r.value, 0);

/* ---------- the pieces of a card ---------- */
const card = (title, ...kids) => el("section", { class: "panel pr-card" }, el("h2", {}, title), ...kids);
const empty = (text) => el("p", { class: "chart-empty" }, text);
/** The first rows, and a button that shows the others. */
function folded(rows, first, box, row) {
  box.append(...rows.slice(0, first).map(row));
  if (rows.length <= first) return [box];
  const more = el("button", { class: "pr-more", type: "button", onclick: () => {
    const next = rows.slice(first).map(row);
    box.append(...next);
    more.remove();
    const target = next[0].querySelector("a") ?? next[0];
    if (target === next[0]) target.tabIndex = -1;
    target.focus({ preventScroll: true });
  } }, `Show ${rows.length - first} more`);
  return [box, more];
}
const named = (r) => (r.href ? el("a", { href: r.href }, r.name) : r.name);
const tint = (i) => (i < SLICES ? `var(--pr-${i + 1})` : "var(--pr-rest)");

/** A ring with the total inside and the names under it. Pointing at a part shows its number inside the ring.
    rows: [{name, value, href, color}], largest first. */
function ring(title, rows, { format = num, label = "Total", whole = format(total(rows)), none = "Nothing to show yet." } = {}) {
  const sum = total(rows);
  if (!sum) return card(title, empty(none));
  const small = el("span", {}, label), big = el("strong", {}, whole);
  const say = (r) => { small.textContent = r ? r.name : label; big.textContent = r ? format(r.value) : whole; };
  const live = rows.map((r, i) => ({ ...r, color: r.color ?? tint(i) })).filter((r) => r.value > 0);
  const parts = live.slice(0, SLICES), rest = live.slice(SLICES);
  if (rest.length) parts.push({ name: `${rest.length} more`, value: total(rest), color: "var(--pr-rest)" });
  const NS = "http://www.w3.org/2000/svg";
  const drawing = document.createElementNS(NS, "svg");
  drawing.setAttribute("viewBox", "0 0 100 100");
  drawing.setAttribute("aria-hidden", "true"); // the list under it says the same
  const gap = parts.length > 1 ? 0.7 : 0;
  let at = 0;
  for (const p of parts) {
    const share = (p.value / sum) * 100, arc = document.createElementNS(NS, "circle");
    const shown = Math.max(share - gap, 0.35);
    for (const [k, v] of Object.entries({ cx: 50, cy: 50, r: 45, pathLength: 100, "stroke-dasharray": `${shown} ${100 - shown}`, "stroke-dashoffset": -at })) arc.setAttribute(k, v);
    arc.style.stroke = p.color;
    arc.addEventListener("pointerenter", () => say(p));
    arc.addEventListener("pointerleave", () => say());
    drawing.append(arc);
    at += share;
  }
  const line = (r, i) => el("li", { onpointerenter: () => say(r), onpointerleave: () => say() },
    el("i", { class: "dot", style: `background:${r.color ?? tint(i)}`, "aria-hidden": "true" }), el("span", { class: "pr-name" }, named(r)), el("b", {}, format(r.value)));
  const colored = rows.map((r, i) => ({ ...r, color: r.color ?? tint(i) }));
  return card(title, el("div", { class: "pr-ring" }, drawing, el("p", { class: "pr-centre" }, small, big)), ...folded(colored, LISTED, el("ul", { class: "pr-list" }), line));
}

/** One bar per row, its name and number above it. */
function lines(title, rows, { format = num, head, none = "Nothing to show yet." } = {}) {
  if (!total(rows)) return card(title, empty(none));
  const max = Math.max(...rows.map((r) => r.value));
  const line = (r, i) => el("li", {}, el("span", { class: "pr-name" }, named(r)), el("b", {}, format(r.value)),
    el("i", { class: "pr-fill", style: `width:${Math.max((r.value / max) * 100, r.value ? 1 : 0)}%;background:${r.color ?? tint(i)}`, "aria-hidden": "true" }));
  return card(title, el("p", { class: "pr-head" }, ...(head ?? ["Total", " ", el("strong", {}, format(total(rows)))])), ...folded(rows, 6, el("ul", { class: "pr-lines" }), line));
}

/** One column per day or month. Pointing at a column shows its number in the heading. */
function trend(series, unit, i) {
  const points = series.points, sum = points.reduce((n, p) => n + p.count, 0), max = Math.max(1, ...points.map((p) => p.count));
  const name = (p) => date(p.start, unit === "day" ? { month: "short", day: "numeric" } : { month: "short", year: "numeric" });
  const small = el("span", {}, "Total"), big = el("strong", {}, num(sum));
  const say = (p) => { small.textContent = p ? name(p) : "Total"; big.textContent = num(p ? p.count : sum); };
  const top = points.reduce((a, p) => (p.count > a.count ? p : a), points[0]);
  const text = sum ? `${SERIES[series.name]}: ${num(sum)} in total. The most was ${num(top.count)}, ${name(top)}.` : `${SERIES[series.name]}: none.`;
  return card(SERIES[series.name], el("p", { class: "pr-head" }, small, " ", big),
    el("div", { class: "pr-columns", role: "img", "aria-label": text, onpointerleave: () => say() },
      ...points.map((p) => el("i", { onpointerenter: () => say(p) }, el("b", { style: `height:${(p.count / max) * 100}%;background:${tint(i % SLICES)}` })))),
    el("p", { class: "pr-axis", "aria-hidden": "true" }, el("span", {}, name(points[0])), points.length > 1 ? el("span", {}, name(points.at(-1))) : ""));
}

/** columns: [{head, cell(row), num}]; the first one names the row. */
function table(title, note, columns, rows, none) {
  const body = el("tbody");
  const line = (r) => el("tr", {}, ...columns.map((c, i) => el("td", { class: c.num ? "num" : null, "data-label": i ? c.head : null }, ...[c.cell(r)].flat())));
  const parts = folded(rows, ROWS, body, line);
  return el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, title), el("span", { class: "panel-note" }, note)),
    rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, title),
      el("thead", {}, el("tr", {}, ...columns.map((c) => el("th", { scope: "col", class: c.num ? "num" : null }, c.head)))), body)) : empty(none), ...parts.slice(1));
}
const two = (first, second) => [el("span", { class: "u-name" }, first), el("span", { class: "u-email" }, second)];

const place = (e) => e.address.replace("/api/v1", "").replace(/<[^>]+>/g, "ID") || "Unknown address";

/* ---------- the four reports: what is on the page, and the same in a file ---------- */
const at = (id) => `#school/${id}`;
const byCount = (rows) => rows.map((r) => ({ name: r.name, value: r.count, href: r.id && at(r.id) }));
const planOf = (s) => (s.trial_days_left == null ? s.plan : `${s.plan}, ${plural(s.trial_days_left, "day")} left`);
const REPORTS = {
  schools: {
    cards(r) {
      const most = (key) => r.schools.map((s) => ({ name: s.name, value: s[key], href: at(s.id) })).sort((a, b) => b.value - a.value);
      const users = most("users"), color = Object.fromEntries(users.map((s, i) => [s.href, tint(i)])); // a school keeps its color in the next card
      return [
        ring("Schools by plan", ["Trial", "Starter", "Basic", "Standard"].map((p) => ({ name: p, value: r.schools.filter((s) => s.plan === p).length })), { none: "No schools yet." }),
        ring("Users by school", users, { none: "No users yet." }),
        lines("Students by school", most("students").map((s) => ({ ...s, color: color[s.href] })), { none: "No students yet." }),
      ];
    },
    table: (r) => table("All schools", plural(r.schools.length, "school"), [
      { head: "School", cell: (s) => two(el("a", { href: at(s.id) }, s.name), SYSTEM[s.product]) },
      { head: "Plan", cell: planOf },
      { head: "Status", cell: (s) => el("span", { class: `status status-${s.status}` }, s.status) },
      { head: "Users", num: true, cell: (s) => num(s.users) },
      { head: "Students", num: true, cell: (s) => num(s.students) },
      { head: "Receipts", num: true, cell: (s) => num(s.receipts) },
      { head: "Last activity", cell: (s) => last(s.last_active) },
      { head: "Last backup", cell: (s) => (s.backed_up_at ? date(s.backed_up_at) : "Never") },
    ], r.schools, "No schools yet."),
    note: "Receipts are the ones issued in the chosen dates. Amounts of money are never shown here. Demo schools and schools in the Trash are left out.",
    summary: (r) => [["Schools", r.schools.length], ["On Trial", r.schools.filter((s) => s.plan === "Trial").length], ["On a paid plan", r.schools.filter((s) => s.plan !== "Trial").length],
      ["Suspended", r.schools.filter((s) => s.status === "Suspended").length], ["Users", r.schools.reduce((n, s) => n + s.users, 0)], ["Students", r.schools.reduce((n, s) => n + s.students, 0)]].map(([k, v]) => [k, num(v)]),
    tables: (r) => [{ heading: "Schools", head: ["School", "System", "Plan", "Status", "Users", "Students", "Receipts", "Last activity", "Last backup"], right: [4, 5, 6],
      rows: r.schools.map((s) => [s.name, s.product, planOf(s), s.status, num(s.users), num(s.students), num(s.receipts), s.last_active ? date(s.last_active) : "Never", s.backed_up_at ? date(s.backed_up_at) : "Never"]) }],
  },

  users: {
    cards: (r) => [
      ring("Users by role", byCount(r.roles), { none: "No users yet." }),
      ring("Users by school", byCount(r.schools), { none: "No users yet." }),
      lines("Who is active", [{ name: "Active in the last 7 days", value: r.active_7 }, { name: "Active in the last 30 days", value: r.active_30 }, { name: "Quiet for 30 days or more", value: r.quiet }, { name: "Never logged in", value: r.never }],
        { head: ["Active in 30 days ", el("strong", {}, r.total ? `${Math.round((r.active_30 / r.total) * 100)}%` : "0%")], none: "No users yet." }),
    ],
    table: (r) => table("Inactive staff", plural(r.inactive_staff.length, "account"), [
      { head: "Name", cell: (u) => two(u.name, u.role) },
      { head: "School", cell: (u) => u.school },
      { head: "Last active", cell: (u) => (u.last_active ? last(u.last_active) : "Never logged in") },
    ], r.inactive_staff, "Every staff account was active in the last 30 days."),
    note: (r) => `${r.products.map((p) => `${SYSTEM[p.name]}: ${plural(p.count, "user")}. `).join("")}The list names staff only. Students, parents, payers and employees are counted, not named. Accounts made before this page was released have no date, so new users are counted from then on.`,
    summary: (r) => [["Users", r.total], ["Active in the last 7 days", r.active_7], ["Active in the last 30 days", r.active_30], ["Quiet for 30 days or more", r.quiet], ["Never logged in", r.never]].map(([k, v]) => [k, num(v)]),
    tables: (r) => [
      ...[["Users by role", "Role", r.roles], ["Users by school", "School", r.schools], ["Users by system", "System", r.products.map((p) => ({ ...p, name: SYSTEM[p.name] }))]].map(([heading, first, rows]) => ({ heading, head: [first, "Users"], right: [1], rows: rows.map((x) => [x.name, num(x.count)]) })),
      { heading: "Inactive staff", head: ["Name", "Role", "School", "Last active"], rows: r.inactive_staff.map((u) => [u.name, u.role, u.school, u.last_active ? date(u.last_active) : "Never logged in"]) },
    ],
  },

  database: {
    cards: (r) => [
      ring("Space used", [{ name: "Free", value: Math.max(r.limit - r.size, 0), color: "var(--pr-rest)" }, { name: "System", value: r.system }, { name: "School records", value: r.records }, { name: "Files and logos", value: r.files }, { name: "Demo schools", value: r.demo }].map((x, i) => ({ color: tint(i - 1), ...x })),
        { format: size, label: `Used of ${size(r.limit)}`, whole: size(r.size) }),
      ring("Space by school", r.schools.map((s) => ({ name: s.trashed ? `${s.name} (Trash)` : s.name, value: s.records + s.files, href: s.trashed ? null : at(s.id) })), { format: size, none: "No schools yet." }),
      lines("Biggest tables", r.tables.map((t) => ({ name: t.name, value: t.size })), { format: size, head: ["All tables", " ", el("strong", {}, size(r.tables.reduce((n, t) => n + t.size, 0)))] }),
    ],
    table: (r) => table("Space by school", plural(r.schools.length, "school"), [
      { head: "School", cell: (s) => two(s.trashed ? s.name : el("a", { href: at(s.id) }, s.name), s.trashed ? "In the Trash" : SYSTEM[s.product]) },
      { head: "Records", num: true, cell: (s) => size(s.records) },
      { head: "Files and logo", num: true, cell: (s) => size(s.files) },
      { head: "Total", num: true, cell: (s) => size(s.records + s.files) },
    ], r.schools, "No schools yet."),
    note: "The total size is exact. The space of each school is an estimate from its records and files. System is what no single school owns, such as log in sessions and the files of PostgreSQL itself.",
    summary: (r) => [["Used", `${size(r.size)} of ${size(r.limit)} (${r.percent}%)`], ["School records", size(r.records)], ["Files and logos", size(r.files)], ["Demo schools", size(r.demo)], ["System", size(r.system)],
      ["Expires on", r.expires_on ? date(r.expires_on) : "Does not expire"]],
    tables: (r) => [
      { heading: "Space by school (estimate)", head: ["School", "System", "Records", "Files", "Total"], right: [2, 3, 4], rows: r.schools.map((s) => [s.trashed ? `${s.name} (Trash)` : s.name, s.product, size(s.records), size(s.files), size(s.records + s.files)]) },
      { heading: "Tables", head: ["Table", "Rows (about)", "Size"], right: [1, 2], rows: r.tables.map((t) => [t.name, num(t.rows), size(t.size)]) },
    ],
  },

  analytics: {
    cards(r) {
      const places = {};
      r.errors.forEach((e) => { const k = place(e); places[k] = (places[k] ?? 0) + e.count; });
      return [
        ring("Activity", ["receipts", "enrollments", "messages", "files", "demos"].map((k) => ({ name: SERIES[k], value: r.totals[k] })), { none: "Nothing happened in these dates." }),
        ring("Log ins by school", byCount(r.logins), { none: "No log ins counted in these dates." }),
        lines("Server errors", Object.entries(places).map(([name, value]) => ({ name, value, color: "var(--pr-bad)" })).sort((a, b) => b.value - a.value), { none: "No server errors in these dates." }),
      ];
    },
    table: (r) => table("Server errors by day", plural(r.totals.errors, "error"), [
      { head: "Address", cell: (e) => two(place(e), e.error) },
      { head: "Day", cell: (e) => date(e.day) },
      { head: "Times", num: true, cell: (e) => num(e.count) },
    ], r.errors, "No server errors in these dates."),
    note: `${COUNTED} Errors are never tied to a person or a school; their full details are in the logs on Render.`,
    summary: (r) => Object.entries(r.totals).map(([k, v]) => [SERIES[k], num(v)]),
    tables: (r) => [
      { heading: "Log ins by school", head: ["School", "Log ins"], right: [1], rows: r.logins.map((s) => [s.name, num(s.count)]) },
      { heading: "Server errors", head: ["Day", "Address", "Type", "Times"], right: [3], widest: 64, rows: r.errors.map((e) => [date(e.day), place(e), e.error, num(e.count)]) },
    ],
  },
};

/* ---------- the page ---------- */
let tab = "schools", trends = false, shown = null, asked = 0; // shown: the report on screen, { tab, data, start, end, product }

function dates() {
  const end = today(), back = (days) => new Date(Date.parse(`${end}T00:00:00Z`) - days * 864e5).toISOString().slice(0, 10);
  return { 7: [back(6), end], 30: [back(29), end], month: [`${end.slice(0, 8)}01`, end], year: [`${end.slice(0, 5)}01-01`, end], custom: [$("pr-from").value, $("pr-to").value] }[$("pr-period").value];
}
const periodText = () => (shown.tab === "database" ? `As of ${date(today())}` : `${date(shown.start)} to ${date(shown.end)}`);

function draw() {
  const { data } = shown, report = REPORTS[shown.tab], over = trends && data.trends;
  $("pr-cards").classList.toggle("is-trend", Boolean(over));
  $("pr-cards").replaceChildren(...(over ? data.trends.series.map((s, i) => trend(s, data.trends.unit, i)) : report.cards(data)));
  $("pr-table").replaceChildren(over ? "" : report.table(data));
  $("pr-note").textContent = over ? (shown.tab === "schools" ? "" : COUNTED) : typeof report.note === "function" ? report.note(data) : report.note;
  const warnings = shown.tab === "database" ? databaseWarnings(data) : [];
  $("pr-warning").hidden = !warnings.length;
  $("pr-warning").textContent = warnings.map((w) => w.text).join(" ");
}

/** What the bell and the Database tab say. */
export function databaseWarnings(h) {
  const left = h.days_left;
  return [
    h.nearly_full && { line: `Database ${Math.round(h.percent)}% full`, text: `The database is ${h.percent}% full. When it is full, nothing new can be saved. Move to a bigger plan on Render.` },
    h.expires_soon && { line: left < 0 ? "Database expired" : left === 0 ? "Database expires today" : `Database expires in ${plural(left, "day")}`,
      text: `The database ${left < 0 ? "expired" : "expires"} on ${date(h.expires_on)}${left > 0 ? `, in ${plural(left, "day")}` : ""}. Upgrade it on Render before then to keep every school's data.` },
  ].filter(Boolean);
}

async function load() {
  const custom = $("pr-period").value === "custom", now = tab === "database", [start, end] = dates(), product = $("pr-system").value;
  document.querySelectorAll("#pr-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === tab)));
  document.querySelectorAll("[data-trends]").forEach((b) => b.setAttribute("aria-pressed", String((b.dataset.trends === "yes") === (trends && !now))));
  $("pr-trends").disabled = now;
  $("pr-trends").title = now ? "The database report shows today only" : "";
  $("pr-period-label").hidden = now;
  document.querySelectorAll(".pr-date").forEach((l) => { l.hidden = now || !custom; });
  $("pr-error").textContent = "";
  if (!now && (!start || !end)) { $("pr-error").textContent = "Choose a From and a To date."; return; }
  if (!now && start > end) { $("pr-error").textContent = "The From date is after the To date."; return; }
  const mine = ++asked, wanted = tab;
  $("pr-body").setAttribute("aria-busy", "true");
  $("pr-download").disabled = true;
  try {
    const query = new URLSearchParams({ ...(now ? {} : { start, end }), product });
    const data = await api("GET", `/platform-reports/${wanted}/?${query}`);
    if (mine !== asked) return; // another choice was made meanwhile
    shown = { tab: wanted, data, start, end, product };
    $("pr-body").hidden = false;
    draw();
    $("pr-download").disabled = false;
  } catch (e) {
    if (mine !== asked) return;
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    $("pr-body").hidden = true; // never old numbers under new choices
    $("pr-error").textContent = e instanceof ApiError ? e.message : "Could not load the report. Check your connection and try again.";
  } finally {
    if (mine === asked) $("pr-body").removeAttribute("aria-busy");
  }
}

/** Show the page. name: the tab in the address, such as #reports/users. */
export function renderReports(name) {
  tab = TABS[name] ? name : "schools";
  load();
}

function file() {
  const { data } = shown, report = REPORTS[shown.tab], t = data.trends;
  return {
    title: `Platform report: ${TABS[shown.tab]}`, lines: ["LETS Innovations", periodText(), shown.product ? SYSTEM[shown.product] : "All systems"], summary: report.summary(data),
    tables: [...report.tables(data).filter((x) => x.rows.length), ...(t ? [{ heading: t.unit === "day" ? "By day" : "By month", head: [t.unit === "day" ? "Day" : "Month", ...t.series.map((s) => SERIES[s.name])], right: t.series.map((_, i) => i + 1),
      rows: t.series[0].points.map((p, i) => [date(p.start, t.unit === "day" ? undefined : { month: "short", year: "numeric" }), ...t.series.map((s) => num(s.points[i].count))]) }] : [])],
  };
}

export function startReports({ toast }) {
  $("pr-tabs").replaceChildren(...Object.entries(TABS).map(([name, label]) => el("button", { type: "button", "data-tab": name, onclick: () => { location.hash = `reports/${name}`; } }, label)));
  $("pr-download").prepend(icon("download", 20));
  $("pr-totals").prepend(icon("ring", 18));
  $("pr-trends").prepend(icon("chart", 18));
  $("pr-from").value = dates()[0];
  $("pr-to").value = today();
  $("pr-bar").addEventListener("submit", (e) => e.preventDefault());
  $("pr-bar").addEventListener("change", load);
  document.querySelectorAll("[data-trends]").forEach((b) => b.addEventListener("click", () => {
    trends = b.dataset.trends === "yes";
    document.querySelectorAll("[data-trends]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    if (shown && !$("pr-body").hidden) draw();
  }));
  lockDialog($("download-dialog"));
  $("pr-download").addEventListener("click", () => { $("dl-sub").textContent = `${TABS[shown.tab]}, ${periodText()}`; $("download-dialog").showModal(); });
  document.querySelectorAll("[data-export]").forEach((b) => b.addEventListener("click", () => {
    const save = { docx: downloadDocx, xlsx: downloadXlsx, pdf: downloadPdf }[b.dataset.export];
    save(file(), `Platform report ${TABS[shown.tab]} ${shown.tab === "database" ? today() : `${shown.start} to ${shown.end}`}`);
    $("download-dialog").close();
    toast("Report downloaded");
  }));
}
