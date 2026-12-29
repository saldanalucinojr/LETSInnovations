// Cashier dashboard. The API only ever returns this school's students and payments; this page never sends a school id.
import { ZONE, today } from "./time.js";
import { api, ApiError } from "./api.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { GRADES, setGrade } from "./grades.js";
import { setSchoolName } from "./brand.js";
import { lockDialog } from "./dialogs.js";
import { area, bars, icon, pie, statCards } from "./charts.js";
import { downloadDocx, downloadPdf, downloadXlsx } from "./export.js";
import { staffChat } from "./chat.js";
import { makeFiles } from "./files.js";
import { detailsButton } from "./student-details.js";

const CATEGORIES = ["Tuition Fee", "Enrollment Fee", "Registration Fee", "Miscellaneous Fee", "Science Laboratory Fee", "Computer Laboratory Fee", "Library Fee", "Medical Fee", "Student ID Fee", "Student Insurance", "School Development Fee", "Technology Fee", "Guidance Fee", "Sports Fee", "Internet Fee", "School Uniform", "PE Uniform", "Textbooks", "Learning Modules", "School Supplies", "School Activities", "Graduation Fee", "Recognition Fee", "Educational Field Trip", "School Transportation", "School Publication Fee", "Competition Fee", "Other"];
const METHODS = ["Cash", "GCash", "Maya", "Bank transfer", "E-Wallet"];
const REPORT_METHODS = [...METHODS, "Card"]; // Card is retired but old receipts still carry it
// Icons only: the name is read out and shown on hover. GCash and Maya get plain colored letter badges, not their logos.
const METHOD_MARK = {
  "Cash": () => icon("cash", 30), "Bank transfer": () => icon("bank", 30), "E-Wallet": () => icon("wallet", 30),
  "GCash": () => el("b", { class: "mark mark-gcash" }, "G"), "Maya": () => el("b", { class: "mark mark-maya" }, "m"),
};
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v === true) n.setAttribute(k, "");
    else if (v !== false && v != null) n.setAttribute(k, v);
  }
  n.append(...kids);
  return n;
};
const fmt = (s) => Number(s).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const when = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: ZONE });
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

let me = null;
let data = { summary: null, students: [], payments: [] };
let view = "dash";
let picked = null; // student chosen on the payment slip
let category = "";
let items = []; // lines on the receipt being built: {category, description, cents}

const toCents = (s) => { const [w, f = ""] = s.split("."); return Number(w) * 100 + Number((f + "00").slice(0, 2)); };
const fromCents = (c) => `${Math.floor(c / 100)}.${String(c % 100).padStart(2, "0")}`;
const lineLabel = (i) => (i.description ? `${i.category} (${i.description})` : i.category);
const summary = (p) => p.items.map(lineLabel).join(", ");

let toastTimer;
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 3500);
}

async function loadAll() {
  const [summary, students, payments] = await Promise.all([api("GET", "/cashier/summary/"), api("GET", "/cashier/students/"), api("GET", "/cashier/payments/?limit=200")]);
  data = { summary, students, payments };
  if (picked) picked = students.find((s) => s.id === picked.id) ?? null;
}
const failMsg = (e) => (e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
function authLost(e) {
  if (e instanceof ApiError && (e.status === 401 || e.status === 403)) { location.replace("index.html"); return true; }
  return false;
}

/* ---------- views ---------- */
const VIEWS = {
  dash: { title: "Dashboard", sub: "Daily collection and financial overview", icon: "grid" },
  pay: { title: "Payment Collection", sub: "Record tuition and other school payments", icon: "receipt" },
  payments: { title: "Payment History", sub: "View previous student transactions", icon: "history" },
  receipts: { title: "Receipts", sub: "Generate, print and reprint receipts", icon: "file" },
  students: { title: "Student Accounts", sub: "Search students and see what each has paid", icon: "search" },
  fees: { title: "Fee Management", sub: "View tuition fees and payment schedules", icon: "wallet", soon: "Fee Management is not built yet. It will hold your tuition fees and payment schedules. Until then, enter the amount on Payment Collection.", go: ["pay", "Open Payment Collection"] },
  report: { title: "Reports", sub: "Pick a date, view the details, print or download", icon: "clipboard" },
  files: { title: "File Management", sub: "Upload and download school files", icon: "folder" },
  announcements: { title: "Announcements", sub: "View school announcements", icon: "bell", soon: "Announcements are not built yet. Notices from your school will appear here.", go: ["dash", "Back to the dashboard"] },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};
const pageOf = (k) => (VIEWS[k].soon ? "soon" : k);
function setView(v) {
  if (!VIEWS[v]) v = "dash";
  view = v;
  document.querySelectorAll("main .view").forEach((s) => { s.hidden = s.id !== `view-${pageOf(v)}`; });
  if (location.hash.slice(1) !== v) history.replaceState(null, "", `#${v}`);
  render();
  if (v === "report") startReportDates();
  if (v === "files") { if (!files.root.isConnected) $("view-files").append(files.root); files.reload(); }
}
addEventListener("hashchange", () => setView(location.hash.slice(1)));

function renderRail() {
  const item = (k, withSub) => {
    const v = VIEWS[k];
    return el("a", { class: "nav-item", href: `#${k}`, "aria-current": view === k ? "page" : null, onclick: (e) => { e.preventDefault(); setView(k); } },
      icon(v.icon, 22), el("span", { class: "nav-title" }, v.title), v.soon ? el("span", { class: "nav-soon" }, "Soon") : "", withSub ? el("span", { class: "nav-sub" }, v.sub) : "");
  };
  $("nav-list").replaceChildren(...Object.keys(VIEWS).filter((k) => !VIEWS[k].own).map((k) => el("li", {}, item(k, true))));
  $("nav-profile").replaceChildren(item("profile", false));
  const out = $("signout");
  if (!out.querySelector("svg")) out.prepend(icon("logout", 22));
}

function renderHead() {
  const v = VIEWS[view];
  $("title").textContent = v.title;
  $("subtitle").textContent = view === "dash" ? `${data.summary.school}. ${v.sub}.` : v.sub;
  const actions = $("head-actions");
  actions.replaceChildren(); // only the school admin and the registrar add students
  document.title = `${v.title} — School Cashier`;
}

/* ---------- dashboard ---------- */
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const chat = staffChat();
const files = makeFiles({ say: (m) => toast(m) });

function renderDash() {
  if (!chat.isConnected) $("view-dash").append(chat);
  queueMicrotask(chat.start); // after the view is shown
  const { today, month } = data.summary;
  const total = Number(month.total), last = Number(month.last_total);
  const change = last ? Math.round(((total - last) / last) * 100) : null;
  statCards($("dash-stats"), [
    { icon: "bag", tone: 1, label: "Collected today", value: fmt(today.total), caption: today.count ? `${plural(today.count, "receipt")} posted today` : "No receipts yet today" },
    { icon: "wallet", tone: 2, label: "This month", value: fmt(month.total), trend: change == null ? undefined : change >= 0 ? "up" : "down",
      caption: change == null ? (total ? "No payments last month to compare" : "No payments this month yet") : `${Math.abs(change)}% ${change >= 0 ? "more" : "less"} than last month` },
    { icon: "receipt", tone: 3, label: "Receipts this month", value: String(month.count), caption: month.voided ? `${plural(month.voided, "receipt")} voided this month` : "None voided this month" },
    { icon: "users", tone: 4, label: "Active students", value: String(month.active_students), caption: `${plural(data.students.length, "student")} on file` },
  ]);
  $("sr-note").textContent = String(month.year_label);
  area($("chart-main"), MONTHS, month.year.map(Number), fmt);
  pie($("chart-side"), month.by_category.filter((c) => Number(c.total) > 0).map((c) => ({ label: c.category, value: Number(c.total) })), fmt);
  const rows = data.payments.slice(0, 8);
  $("dash-rows").replaceChildren(...rows.map((p) => el("tr", {},
    el("td", { "data-label": "Receipt" }, p.receipt),
    el("td", {}, el("span", { class: "u-name" }, p.student_name), el("span", { class: "u-email" }, `LRN ${p.student_no}`)),
    el("td", { "data-label": "For" }, summary(p)),
    el("td", { class: `num ${p.status === "Voided" ? "void-amt" : ""}`, "data-label": "Amount" }, fmt(p.amount)),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}` }, p.status)),
    el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, el("button", { class: "btn btn-sm", type: "button", "aria-label": `Open receipt ${p.receipt}`, onclick: () => showReceipt(p) }, "Receipt"))))));
  $("dash-empty").hidden = rows.length > 0;
}
$("dash-pay").addEventListener("click", () => setView("pay"));
document.addEventListener("bell", () => setView("payments"));
document.addEventListener("topsearch", (e) => { setView("payments"); $("pf-q").value = e.detail; renderPayments(); });

/* ---------- take a payment ---------- */
function renderToday() {
  const t = data.summary.today;
  $("today-total").textContent = fmt(t.total);
  $("today-count").textContent = t.count ? `${plural(t.count, "payment")} posted` : "No payments yet today.";
  $("today-cats").replaceChildren(...t.by_category.filter((c) => c.count).map((c) => el("li", {}, el("span", {}, c.category), el("span", {}, fmt(c.total)))));
}
function renderLatest() {
  const rows = data.payments.slice(0, 5);
  $("latest").replaceChildren(...(rows.length ? rows.map((p) =>
    el("li", {}, el("button", { type: "button", "aria-label": `Open receipt ${p.receipt}`, onclick: () => showReceipt(p) },
      el("span", { class: "who" }, el("span", {}, p.student_name), el("small", {}, `${p.receipt}, ${[...new Set(p.items.map((i) => i.category))].join(", ")}`)),
      el("span", { class: p.status === "Voided" ? "void" : "" }, fmt(p.amount)))))
    : [el("li", {}, el("span", {}, "Receipts you post appear here."))]));
}

// Type or pick the kind of payment. Only a listed type can be chosen, so reports stay clean.
let catActive = -1;
let catList = [];
function renderCategories() { $("cat-q").value = category; }
function closeCats() { $("cat-results").hidden = true; $("cat-q").setAttribute("aria-expanded", "false"); catActive = -1; }
function chooseCat(c) { category = c; $("cat-q").value = c; closeCats(); $("pay-error").textContent = ""; $("amount").focus(); }
function renderCats() {
  const q = $("cat-q").value.trim().toLowerCase();
  catList = CATEGORIES.filter((c) => !q || c.toLowerCase().includes(q));
  $("cat-results").replaceChildren(...(catList.length
    ? catList.map((c, i) => el("li", { role: "option", id: `cat-opt-${i}`, "aria-selected": i === catActive ? "true" : "false" },
        el("button", { type: "button", tabindex: "-1", onclick: () => chooseCat(c) }, c)))
    : [el("li", { class: "none" }, "No payment type matches. Try another word, or choose Other.")]));
  $("cat-results").querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  $("cat-results").hidden = false;
  $("cat-q").setAttribute("aria-expanded", "true");
}
$("cat-q").addEventListener("input", () => { category = CATEGORIES.find((c) => c.toLowerCase() === $("cat-q").value.trim().toLowerCase()) || ""; catActive = -1; renderCats(); });
$("cat-q").addEventListener("focus", () => { $("cat-q").select(); renderCats(); });
$("cat-q").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); if ($("cat-results").hidden) renderCats(); catActive = Math.min(catActive + 1, catList.length - 1); renderCats(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); catActive = Math.max(catActive - 1, 0); renderCats(); }
  else if (e.key === "Enter") { e.preventDefault(); if (!$("cat-results").hidden && catList.length) chooseCat(catList[Math.max(catActive, 0)]); else if (category) $("amount").focus(); }
  else if (e.key === "Escape" && !$("cat-results").hidden) { e.stopPropagation(); closeCats(); }
});
document.addEventListener("click", (e) => { if (!e.target.closest("#cat-field")) { closeCats(); if (!category) $("cat-q").value = ""; else renderCategories(); } });

function renderItems() {
  const total = items.reduce((n, i) => n + i.cents, 0);
  $("items-box").classList.toggle("has-items", items.length > 0);
  $("items-rows").replaceChildren(...items.map((i, idx) => el("tr", {},
    el("td", { class: "item-name" }, i.category, i.description ? el("small", {}, i.description) : ""),
    el("td", { class: "num" }, fmt(i.cents / 100)),
    el("td", {}, el("button", { class: "rm", type: "button", "aria-label": `Remove ${lineLabel(i)}`, onclick: () => { items.splice(idx, 1); renderItems(); } }, "\u00D7")))));
  $("items-total").textContent = fmt(total / 100);
  $("pay-submit").textContent = items.length ? `Post payment of ${fmt(total / 100)}` : "Post payment";
}

// Moves the category, details and amount being typed onto the receipt. Returns false and shows why when they are not ready.
function addItem() {
  const err = $("pay-error");
  const amount = $("amount").value.trim().replace(/,/g, "");
  if (!category) { err.textContent = "Choose what this item is for."; $("cat-q").focus(); return false; }
  if (!/^\d{1,8}(\.\d{1,2})?$/.test(amount) || toCents(amount) <= 0) { err.textContent = "Enter an amount above zero, like 1500 or 1500.50."; $("amount").focus(); return false; }
  if (items.length >= 20) { err.textContent = "A receipt can hold up to 20 items. Post this one, then start another."; return false; }
  items.push({ category, description: $("desc").value.trim(), cents: toCents(amount) });
  category = ""; $("amount").value = ""; $("desc").value = ""; err.textContent = "";
  renderCategories(); renderItems();
  return true;
}
$("add-item").addEventListener("click", () => { if (addItem()) $("cat-q").focus(); });
// Enter in the item fields adds the item. It never posts the receipt by accident.
for (const id of ["amount", "desc", "note"]) $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); if (id !== "note") addItem(); } });

function renderPicked() {
  $("stu-picked").hidden = !picked;
  $("stu-search").hidden = !!picked;
  if (picked) {
    $("stu-picked-name").textContent = picked.name;
    $("stu-picked-meta").textContent = `LRN ${picked.student_no}${picked.grade ? `, ${picked.grade}` : ""}. Paid so far: ${fmt(picked.total_paid)}`;
  }
}
function pick(s) { picked = s; $("stu-q").value = ""; closeResults(); renderPicked(); $("pay-error").textContent = ""; if (!category) $("cat-q").focus(); }

let active = -1;
function closeResults() { $("stu-results").hidden = true; $("stu-q").setAttribute("aria-expanded", "false"); active = -1; }
function renderResults() {
  const q = $("stu-q").value.trim().toLowerCase();
  const list = data.students.filter((s) => s.status === "Active" && (!q || `${s.name} ${s.student_no}`.toLowerCase().includes(q))).slice(0, 8);
  $("stu-results").replaceChildren(...(list.length
    ? list.map((s, i) => el("li", { role: "option", id: `stu-opt-${i}`, "aria-selected": i === active ? "true" : "false" },
        el("button", { type: "button", tabindex: "-1", onclick: () => pick(s) }, el("span", {}, s.name), el("small", {}, `LRN ${s.student_no}${s.grade ? `, ${s.grade}` : ""}`))))
    : [el("li", { class: "none" }, q ? "No active student matches. Ask the registrar or school admin to add the student." : "No students yet. The registrar or school admin adds them.")]));
  $("stu-results")._list = list;
  $("stu-results").hidden = false;
  $("stu-q").setAttribute("aria-expanded", "true");
}
$("stu-q").addEventListener("input", () => { active = -1; renderResults(); });
$("stu-q").addEventListener("focus", renderResults);
$("stu-q").addEventListener("keydown", (e) => {
  const list = $("stu-results")._list ?? [];
  if (e.key === "ArrowDown") { e.preventDefault(); if ($("stu-results").hidden) renderResults(); active = Math.min(active + 1, list.length - 1); renderResults(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(active - 1, 0); renderResults(); }
  else if (e.key === "Enter" && !$("stu-results").hidden && list.length) { e.preventDefault(); pick(list[Math.max(active, 0)]); }
  else if (e.key === "Escape" && !$("stu-results").hidden) { e.stopPropagation(); closeResults(); }
});
document.addEventListener("click", (e) => { if (!e.target.closest("#stu-search")) closeResults(); });
$("stu-change").addEventListener("click", () => { picked = null; renderPicked(); $("stu-q").focus(); });

$("pay-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("pay-error");
  if (!picked) { err.textContent = "Choose the student who is paying."; $("stu-q").focus(); return; }
  // An item typed but not yet added is added now, so nothing the cashier entered is left out.
  if ((category || $("amount").value.trim() || $("desc").value.trim()) && !addItem()) return;
  if (!items.length) { err.textContent = "Add at least one item to the receipt."; $("cat-q").focus(); return; }
  err.textContent = "";
  $("pay-submit").disabled = true;
  try {
    const payment = await api("POST", "/cashier/payments/", {
      student: picked.id, method: document.querySelector("#methods input:checked").value, note: $("note").value.trim(),
      items: items.map((i) => ({ category: i.category, description: i.description, amount: fromCents(i.cents) })),
    });
    picked = null; category = ""; items = []; $("amount").value = ""; $("desc").value = ""; $("note").value = "";
    await loadAll();
    render();
    showLast(payment);
    toast(`Posted receipt ${payment.receipt}`);
  } catch (ex) {
    if (!authLost(ex)) err.textContent = failMsg(ex);
  } finally {
    $("pay-submit").disabled = false;
  }
});

/* ---------- receipts ---------- */
function buildSlip(p) {
  const row = ([k, v], cls = "") => el("div", { class: cls }, el("dt", {}, k), el("dd", {}, v));
  const tail = [["Received by", p.received_by || "-"], ...(p.note ? [["Paid by", p.note]] : []), ["Mode of payment", p.method]];
  const rule = () => el("hr", { class: "receipt-rule" });
  return el("div", { class: "receipt thermal" },
    el("p", { class: "receipt-school" }, data.summary.school),
    el("p", { class: "receipt-sub" }, "Payment acknowledgment"),
    el("p", { class: "receipt-sub receipt-fine" }, "Not a BIR invoice. Not valid for claim of input tax."),
    el("h2", {}, `LRN ${p.receipt}`),
    ...(p.status === "Voided" ? [el("p", { class: "receipt-status" }, `Voided: ${p.void_reason}`)] : []),
    rule(),
    el("dl", {}, ...[["Date", when(p.created_at)], ["Student", p.student_name], ["LRN", p.student_no]].map((r) => row(r))),
    rule(),
    el("dl", {}, ...p.items.map((i) => el("div", { class: "item" }, el("dt", {}, i.category, i.description ? el("small", {}, i.description) : ""), el("dd", {}, fmt(i.amount))))),
    rule(),
    el("p", { class: "receipt-total" }, el("span", {}, "TOTAL"), el("span", {}, fmt(p.amount))),
    rule(),
    el("dl", {}, ...tail.map((r) => row(r))),
    el("p", { class: "receipt-foot" }, "Thank you.", el("br"), "Please keep this receipt."));
}
// Printing copies the slip into #print-root; the print stylesheet hides everything else.
function printSlip(p) {
  const root = $("print-root");
  root.replaceChildren(buildSlip(p));
  root.style.cssText = "display: block; position: absolute; left: -9999px"; // laid out but unseen, to measure it
  const height = Math.max(81, Math.ceil(root.offsetHeight * 25.4 / 96) + 3); // mm, never wider than long or it prints sideways
  root.style.cssText = "";
  const page = el("style", {}, `@page { size: 80mm ${height}mm; margin: 0; }`);
  document.head.append(page);
  window.addEventListener("afterprint", () => { page.remove(); root.replaceChildren(); }, { once: true });
  window.print();
}
let shown = null;
function showReceipt(p) {
  shown = p;
  $("r-slot").replaceChildren(buildSlip(p));
  $("receipt-dialog").showModal();
}
$("r-print").addEventListener("click", () => printSlip(shown));

// After posting, the new receipt stays on the Take a payment tab with its own Print button.
let lastPosted = null;
function showLast(p) {
  lastPosted = p;
  $("last-slot").replaceChildren(buildSlip(p));
  $("last").hidden = false;
  $("last").scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  $("last-print").focus({ preventScroll: true });
}
$("last-print").addEventListener("click", () => printSlip(lastPosted));
$("last-done").addEventListener("click", () => { $("last").hidden = true; lastPosted = null; $("stu-q").focus(); });

/* ---------- payments list ---------- */
function renderPayments() {
  const q = $("pf-q").value.trim().toLowerCase(), cat = $("pf-cat").value, st = $("pf-status").value;
  const rows = data.payments.filter((p) => (!q || `${p.receipt} ${p.student_name} ${p.student_no} ${summary(p)}`.toLowerCase().includes(q)) && (!cat || p.items.some((i) => i.category === cat)) && (!st || p.status === st));
  $("pay-rows").replaceChildren(...rows.map((p) => el("tr", {},
    el("td", { "data-label": "Receipt" }, p.receipt),
    el("td", {}, el("span", { class: "u-name" }, p.student_name), el("span", { class: "u-email" }, `LRN ${p.student_no}`)),
    el("td", { "data-label": "For" }, summary(p)),
    el("td", { class: `num ${p.status === "Voided" ? "void-amt" : ""}`, "data-label": "Amount" }, fmt(p.amount)),
    el("td", { "data-label": "Mode of payment" }, p.method),
    el("td", { "data-label": "Date" }, when(p.created_at)),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}` }, p.status)),
    el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
      el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Open receipt ${p.receipt}`, onclick: () => showReceipt(p) }, "Receipt"),
      p.status === "Posted" ? el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Void receipt ${p.receipt}`, onclick: () => openVoid(p) }, "Void") : "")))));
  $("pay-empty").hidden = rows.length > 0;
  $("pay-empty-text").textContent = q || cat || st ? "No receipts match these filters." : "No payments yet. Post the first one from Take a payment.";
}
$("pf-cat").append(...CATEGORIES.map((c) => el("option", {}, c)));
$("pay-filters").addEventListener("input", renderPayments);
$("pay-filters").addEventListener("submit", (e) => e.preventDefault());

let voiding = null;
function openVoid(p) {
  voiding = p;
  $("void-title").textContent = `Void receipt ${p.receipt}?`;
  $("void-reason").value = ""; $("void-error").textContent = "";
  $("void-dialog").showModal();
  $("void-reason").focus();
}
$("void-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const reason = $("void-reason").value.trim();
  if (!reason) { $("void-error").textContent = "Enter why this receipt is being voided."; $("void-reason").focus(); return; }
  try {
    await api("POST", `/cashier/payments/${voiding.id}/void/`, { reason });
    await loadAll();
    render();
    $("void-dialog").close();
    toast(`Receipt ${voiding.receipt} voided`);
  } catch (ex) {
    if (!authLost(ex)) $("void-error").textContent = failMsg(ex);
  }
});

/* ---------- students ---------- */
function renderStudents() {
  const q = $("sf-q").value.trim().toLowerCase(), st = $("sf-status").value;
  const gsel = $("sf-grade"), g0 = gsel.value;
  const levels = [...GRADES, ...new Set(data.students.map((s) => s.grade).filter((g) => g && !GRADES.includes(g)))];
  gsel.replaceChildren(new Option("All grades", ""), ...levels.map((g) => new Option(g, g)));
  gsel.value = levels.includes(g0) ? g0 : "";
  const idle = !q && !st && !gsel.value; // nothing is listed until someone searches or picks a filter
  const rows = idle ? [] : data.students.filter((s) => (!q || `${s.name} ${s.student_no} ${s.guardian_name}`.toLowerCase().includes(q)) && (!st || s.status === st) && (!gsel.value || s.grade === gsel.value));
  $("stu-rows").replaceChildren(...rows.map((s) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, `LRN ${s.student_no}`)),
    el("td", { "data-label": "Grade" }, s.grade || "-"),
    el("td", { "data-label": "Guardian" }, [s.guardian_name, s.guardian_phone].filter(Boolean).join(", ") || "-"),
    el("td", { class: "num", "data-label": "Total paid" }, fmt(s.total_paid)),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
    el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
      el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: s.status !== "Active", title: s.status !== "Active" ? "Make the student Active first" : null,
        "aria-label": `Take a payment from ${s.name}`, onclick: () => { picked = s; setView("pay"); } }, "Take payment"),
      el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${s.name}`, onclick: () => openStudentDialog(s) }, "Edit"), detailsButton(s, { say: toast }))))));
  $("stu-empty").hidden = rows.length > 0;
  $("stu-empty-text").textContent = idle ? (data.students.length ? "Search for a student, or choose a grade level or status, to see students." : "No students yet. The registrar or school admin adds them.") : "No students match these filters.";
}
$("stu-filters").addEventListener("input", renderStudents);
$("stu-filters").addEventListener("submit", (e) => e.preventDefault());

let editing = null;
function openStudentDialog(s) { // edit only: cashiers cannot add students
  editing = s;
  $("student-title").textContent = "Edit student";
  $("student-submit").textContent = "Save changes";
  $("st-no").value = s?.student_no ?? ""; $("st-name").value = s?.name ?? ""; setGrade($("st-grade"), s?.grade ?? "");
  $("st-guardian").value = s?.guardian_name ?? ""; $("st-phone").value = s?.guardian_phone ?? "";
  $("st-status-wrap").hidden = !s; $("st-status").value = s?.status ?? "Active";
  $("student-error").textContent = "";
  $("student-dialog").showModal();
  $("st-no").focus();
}
$("student-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("student-error");
  const body = { student_no: $("st-no").value.trim(), name: $("st-name").value.trim(), grade: $("st-grade").value.trim(), guardian_name: $("st-guardian").value.trim(), guardian_phone: $("st-phone").value.trim() };
  if (editing) body.status = $("st-status").value;
  if (!body.student_no) { err.textContent = "Enter the LRN."; $("st-no").focus(); return; }
  if (!body.name) { err.textContent = "Enter the student’s full name."; $("st-name").focus(); return; }
  let saved;
  try {
    saved = await api("PATCH", `/cashier/students/${editing.id}/`, body);
    await loadAll();
  } catch (ex) { if (!authLost(ex)) err.textContent = failMsg(ex); return; }
  $("student-dialog").close();
  render();
  toast(`Saved changes to ${saved.name}`);
});

/* ---------- shared ---------- */
["student-dialog", "void-dialog", "receipt-dialog", "download-dialog"].forEach((id) => lockDialog($(id)));

/* ---------- receipts, daily report, profile, soon ---------- */
function renderReceipts() {
  const q = $("rc-q").value.trim().toLowerCase(), st = $("rc-status").value;
  const rows = data.payments.filter((p) => (!q || `${p.receipt} ${p.student_name} ${p.student_no}`.toLowerCase().includes(q)) && (!st || p.status === st));
  $("rc-rows").replaceChildren(...rows.map((p) => el("tr", {},
    el("td", { "data-label": "Receipt" }, p.receipt),
    el("td", {}, el("span", { class: "u-name" }, p.student_name), el("span", { class: "u-email" }, `LRN ${p.student_no}`)),
    el("td", { "data-label": "Date" }, when(p.created_at)),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}` }, p.status)),
    el("td", { class: `num ${p.status === "Voided" ? "void-amt" : ""}`, "data-label": "Amount" }, fmt(p.amount)),
    el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `View and print receipt ${p.receipt}`, onclick: () => showReceipt(p) }, "View and print"))))));
  $("rc-empty").hidden = rows.length > 0;
  $("rc-empty-text").textContent = q || st ? "No receipts match." : "No receipts yet. Post a payment first.";
}
$("rc-filters").addEventListener("input", renderReceipts);
$("rc-filters").addEventListener("submit", (e) => e.preventDefault());

// Reports: the cashier picks a period and the server totals it. Voided receipts are listed but never counted.
let report = null;
const day = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { dateStyle: "long" });
const periodText = (r) => (r.from === r.to ? day(r.from) : `${day(r.from)} to ${day(r.to)}`);
function startReportDates() { if (!$("rp-from").value) $("rp-from").value = $("rp-to").value = today(); }
async function loadReport(e) {
  e?.preventDefault();
  const err = $("rp-error");
  err.textContent = "";
  if (!$("rp-from").value || !$("rp-to").value) { err.textContent = "Choose a start and an end date."; return false; }
  try {
    report = await api("GET", `/cashier/report/?start=${$("rp-from").value}&end=${$("rp-to").value}`);
  } catch (e) { err.textContent = e instanceof ApiError ? e.message : "Could not load the report. Check your connection and try again."; return false; }
  renderReport();
  return true;
}
// Download and Print use the report on screen. If the dates changed since View, they fetch the new period first.
async function readyReport() {
  if (report && report.from === $("rp-from").value && report.to === $("rp-to").value) return true;
  return loadReport();
}
function renderReport() {
  if (!report) return;
  const r = report;
  $("rp-result").hidden = false;
  $("rp-hint").hidden = true;
  $("rp-period").textContent = periodText(r);
  statCards($("rp-stats"), [
    { icon: "wallet", tone: 3, label: "Collected", value: fmt(r.total), caption: plural(r.count, "receipt") },
    { icon: "bag", tone: 1, label: "Cash in drawer", value: fmt(r.by_method.find((m) => m.method === "Cash")?.total ?? 0), caption: "Cash receipts only" },
    { icon: "ban", tone: 4, label: "Voided", value: String(r.voided), caption: "Not in the totals" },
  ]);
  bars($("rp-cats"), r.by_category.map((c) => ({ label: c.category, value: Number(c.total) })), fmt);
  bars($("rp-methods"), r.by_method.map((m) => ({ label: m.method, value: Number(m.total) })), fmt);
  $("rp-rows").replaceChildren(...r.payments.map((p) => el("tr", {},
    el("td", { "data-label": "Receipt" }, p.receipt),
    el("td", {}, el("span", { class: "u-name" }, p.student_name), el("span", { class: "u-email" }, `LRN ${p.student_no}`)),
    el("td", { "data-label": "Date and time" }, when(p.created_at)),
    el("td", { "data-label": "Mode of payment" }, p.method),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}` }, p.status)),
    el("td", { class: `num ${p.status === "Voided" ? "void-amt" : ""}`, "data-label": "Amount" }, fmt(p.amount)))));
  $("rp-empty").hidden = r.payments.length > 0;
}
// One description of the report feeds the printout and the three files.
function reportDoc() {
  const r = report;
  return {
    title: "Collection report", lines: [r.school, periodText(r)],
    summary: [["Collected", fmt(r.total)], ["Receipts", String(r.count)], ["Voided", String(r.voided)]],
    tables: [
      ...(r.by_method.length ? [{ heading: "By mode of payment", head: ["Mode of payment", "Receipts", "Amount"], rows: r.by_method.map((m) => [m.method, String(m.count), Number(m.total)]), right: [1, 2] }] : []),
      ...(r.by_category.length ? [{ heading: "By type of payment", head: ["Type", "Receipts", "Amount"], rows: r.by_category.map((c) => [c.category, String(c.count), Number(c.total)]), right: [1, 2] }] : []),
      { heading: "Receipts", head: ["Receipt", "Student", "Date and time", "Mode of payment", "Status", "Amount"], right: [5],
        rows: r.payments.map((p) => [p.receipt, p.student_name, when(p.created_at), p.method, p.status, Number(p.amount)]) },
    ],
  };
}
function printReport() {
  const d = reportDoc();
  const table = (t) => el("table", {}, el("caption", {}, t.heading), el("thead", {}, el("tr", {}, ...t.head.map((h, i) => el("th", { class: t.right?.includes(i) ? "num" : "" }, h)))),
    el("tbody", {}, ...t.rows.map((row) => el("tr", {}, ...row.map((c, i) => el("td", { class: t.right?.includes(i) ? "num" : "" }, typeof c === "number" ? fmt(c) : c))))));
  $("print-root").replaceChildren(el("article", { class: "report-print" }, el("h1", {}, d.title), ...d.lines.map((l) => el("p", {}, l)),
    el("p", { class: "report-sum" }, d.summary.map(([k, v]) => `${k}: ${v}`).join("   ")), ...d.tables.map(table)));
  document.body.classList.add("printing-report");
  const page = el("style", {}, "@page { size: A4; margin: 12mm; }"); // the receipt's page margin is global, so override it just for this print
  document.head.append(page);
  addEventListener("afterprint", () => { page.remove(); document.body.classList.remove("printing-report"); $("print-root").replaceChildren(); }, { once: true });
  window.print();
}
const reportFile = () => `Collection report ${report.from}${report.from === report.to ? "" : ` to ${report.to}`}`;
$("rp-form").addEventListener("submit", loadReport);
$("rp-print").addEventListener("click", async () => { if (await readyReport()) printReport(); });
$("rp-download").addEventListener("click", async () => {
  if (!(await readyReport())) return;
  $("dl-sub").textContent = periodText(report);
  $("download-dialog").showModal();
});
document.querySelectorAll("[data-export]").forEach((b) => b.addEventListener("click", () => {
  ({ docx: downloadDocx, xlsx: downloadXlsx, pdf: downloadPdf })[b.dataset.export](reportDoc(), reportFile());
  $("download-dialog").close();
}));

function renderProfile() {
  $("profile-card").replaceChildren(...[["Name", me.name], ["Log in username", me.email], ["Role", "School Cashier"], ["School", data.summary.school]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
}
function renderSoon() {
  const v = VIEWS[view];
  if (!v.soon) return;
  $("soon-h").textContent = `${v.title} is coming`;
  $("soon-text").textContent = v.soon;
  $("soon-link").href = `#${v.go[0]}`;
  $("soon-link").textContent = v.go[1];
}

function render() { renderReceipts(); renderReport(); renderProfile(); renderSoon(); renderDash(); renderItems(); renderRail(); renderHead(); renderToday(); renderLatest(); renderCategories(); renderPicked(); renderPayments(); renderStudents(); }

const showMethod = () => { $("method-name").textContent = document.querySelector("#methods input:checked").value; };
$("methods").append(...METHODS.map((m, i) => el("label", { class: "chip method", "data-tip": m }, el("input", { type: "radio", name: "method", value: m, checked: i === 0, "aria-label": m, onchange: showMethod }), el("span", {}, METHOD_MARK[m]()))));
$("signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});

// Start-up: the page stays hidden until the API confirms a cashier session.
(async () => {
  try {
    me = await api("GET", "/auth/me/");
    setSchoolName(me.school_name);
    if (me.is_super_admin || me.role !== "Cashier") return location.replace(homeFor(me));
    await loadAll();
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    document.body.hidden = false;
    $("load-error").textContent = "Could not load the dashboard. Check the server is running, then reload.";
    $("load-error").hidden = false;
    return;
  }
  document.body.hidden = false;
  setView(location.hash.slice(1));
})();
