// School admin dashboard. The API only ever returns this school's data; this page never sends a school id.
import { api, ApiError } from "./api.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { GRADES, nameParts, setGrade } from "./grades.js";
import { setSchoolName } from "./brand.js";
import { lockDialog } from "./dialogs.js";
import { showCredentials } from "./credentials.js";
import { area, bars, icon, statCards } from "./charts.js";
import { makeAcademics } from "./academics.js";
import { setSection } from "./sections.js";

const ROLES = ["School admin", "Teacher", "Registrar", "Cashier", "Student", "Parent"];
const STAFF_ROLES = ["Teacher", "Registrar", "Cashier"]; // the employees the school admin adds on Teachers & Staff, one button each
const roleName = (r) => (r === "Cashier" ? "School Cashier" : r); // the stored role stays "Cashier"; people see "School Cashier"
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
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

// The sections. "soon" ones have no data behind them yet and say so.
const VIEWS = {
  dashboard: { title: "Dashboard", sub: "School overview and statistics", icon: "grid" },
  students: { title: "Students", sub: "Student profiles and records", icon: "users" },
  enrollment: { title: "Enrollment", sub: "Applications and admissions", icon: "clipboard", soon: "Enrollment is not built yet. It will hold applications and admissions. Until then, add students on the Students screen, or ask your registrar to.", go: ["students", "See students"] },
  staff: { title: "Teachers & Staff", sub: "Teachers, registrars, school cashiers and other employees", icon: "cap" },
  attendance: { title: "Attendance", sub: "Student and teacher attendance", icon: "calendar", soon: "Attendance is not built yet. It will record who was present each day, for students and for teachers.", go: ["students", "See students"] },
  finance: { title: "Accounting & Finance", sub: "Tuition, payments and receipts", icon: "wallet" },
  academics: { title: "Academics", sub: "School year, sections, subjects and grades", icon: "book" },
  reports: { title: "Reports", sub: "Student, academic and financial reports", icon: "chart", soon: "Reports are not built yet. Until then, Accounting & Finance shows what you collected, by month and by category.", go: ["finance", "Open Accounting & Finance"] },
  settings: { title: "Settings", sub: "School profile, accounts and permissions", icon: "gear" },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me = null;
let current = "dashboard";
let state = { school: null, users: [], log: [], summary: null, latest: [], students: [], payments: [] };

const toTime = (iso) => (iso ? Date.parse(iso) : null);
async function loadCore() {
  const [school, users, log] = await Promise.all([api("GET", "/school/"), api("GET", "/school/users/"), api("GET", "/school/activity/")]);
  state.school = school;
  state.users = users.map((u) => ({ ...u, last: toTime(u.last_active) }));
  state.log = log.map((e) => ({ t: toTime(e.created_at), text: e.text }));
}
// Each section loads what it shows every time it opens, so cashiers' new receipts appear without a reload.
const LOADERS = {
  dashboard: async () => { [state.summary, state.latest] = await Promise.all([api("GET", "/school/summary/"), api("GET", "/school/payments/?limit=6"), loadCore()]); },
  students: async () => { [state.students, state.academics] = await Promise.all([api("GET", "/school/students/"), api("GET", "/school/academics/"), loadCore()]); }, // shortcut: whole list, add paging when a school has thousands of students
  staff: loadCore,
  academics: async () => { await Promise.all([academics.load(), loadCore()]); },
  finance: async () => { [state.summary, state.payments] = await Promise.all([api("GET", "/school/summary/"), api("GET", "/school/payments/?limit=100")]); },
  settings: loadCore,
};

const money = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
function ago(ts) {
  if (ts == null) return "Never";
  const m = Math.floor((Date.now() - ts) / 60000);
  if (m < 1) return "Just now";
  if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.floor(m / 60)} h ago`;
  if (m < 43200) return `${Math.floor(m / 1440)} days ago`;
  return `${Math.floor(m / 43200)} months ago`;
}
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

let toastTimer;
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 3500);
}

/* ---------- navigation ---------- */
function navItem(name, v) {
  const a = el("a", { class: "nav-item", href: `#${name}`, "aria-current": current === name ? "page" : null },
    icon(v.icon, 22), el("span", { class: "nav-title" }, v.title), v.soon ? el("span", { class: "nav-soon" }, "Soon") : "", el("span", { class: "nav-sub" }, v.sub));
  return a;
}
function renderNav() {
  $("nav-list").replaceChildren(...Object.entries(VIEWS).filter(([, v]) => !v.own).map(([name, v]) => el("li", {}, navItem(name, v))));
  $("nav-profile").replaceChildren(navItem("profile", VIEWS.profile));
  $("nav-profile").querySelector(".nav-sub").remove();
  const out = $("signout"); if (!out.querySelector("svg")) out.prepend(icon("logout", 22));
}

function renderHead() {
  const v = VIEWS[current];
  $("title").textContent = v.title;
  const s = state.school;
  $("subtitle").textContent = current === "dashboard" && s
    ? (s.status === "Suspended" ? "This school is suspended. Contact LETS Innovations to restore access." : `${s.name}. ${s.plan} plan.`)
    : v.sub;
  $("add-student").hidden = $("add-parent").hidden = current !== "students";
  $("add-teacher").hidden = $("add-registrar").hidden = $("add-cashier").hidden = current !== "staff";
  $("add-section").hidden = $("add-subject").hidden = $("add-year").hidden = current !== "academics";
  document.title = `${v.title} — ${s ? s.name : "School admin"}`;
}

async function show(name) {
  if (!VIEWS[name]) name = "dashboard";
  current = name;
  document.querySelectorAll(".view").forEach((s) => { s.hidden = s.id !== `view-${VIEWS[name].soon ? "soon" : name}`; });
  renderNav();
  renderHead();
  try {
    await LOADERS[name]?.();
  } catch (e) {
    return loadFailed(e);
  }
  if (current !== name) return; // the user moved on while this was loading
  $("load-error").hidden = true;
  renderHead();
  RENDERS[name]();
}
function loadFailed(e) {
  if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
  $("load-error").textContent = "Could not load this section. Check the server is running, then try again.";
  $("load-error").hidden = false;
}

/* ---------- sections ---------- */
function renderDashboard() {
  const { today, month } = state.summary;
  const active = state.users.filter((u) => u.status === "Active").length;
  const diff = Number(month.total) - Number(month.last_total);
  statCards($("stats"), [
    { icon: "users", tone: 2, label: "Active students", value: String(month.active_students), caption: "On the student list" },
    { icon: "cap", tone: 1, label: "Staff accounts", value: String(state.users.length), caption: `${active} active` },
    { icon: "wallet", tone: 3, label: "Collected today", value: money(today.total), caption: plural(today.count, "receipt") },
    { icon: "chart", tone: 4, label: "Collected this month", value: money(month.total), trend: diff > 0 ? "up" : diff < 0 ? "down" : undefined,
      caption: Number(month.last_total) > 0 ? `${money(Math.abs(diff))} ${diff >= 0 ? "more" : "less"} than last month` : "Nothing collected last month" },
  ]);
  $("year-note").textContent = String(month.year_label);
  area($("chart-year"), MONTHS, month.year.map(Number), money);
  bars($("chart-cat"), month.by_category.filter((c) => Number(c.total) > 0).map((c) => ({ label: c.category, value: Number(c.total) })), money);
  $("latest").replaceChildren(...(state.latest.length ? state.latest.map(paymentRow) : [el("li", {}, "No payments yet. They appear here when a school cashier posts one.")]));
  $("activity").replaceChildren(...state.log.slice(0, 6).map((e) => el("li", {}, el("span", {}, e.text), el("time", {}, ago(e.t)))));
}
const paymentRow = (p) => el("li", {},
  el("span", {}, p.student_name, el("small", {}, `${p.receipt}, ${when(p.created_at)}`)),
  el("span", { class: p.status === "Voided" ? "amt voided" : "amt" }, money(p.amount)));

const studentActions = (s) => el("div", { class: "row-actions" },
  el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${s.name}`, onclick: () => openStudentDialog(s) }, "Edit"),
  el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: !s.user_id, title: s.user_id ? null : "This student has no log in",
    "aria-label": `Reset password for ${s.name}`, onclick: () => resetPassword({ id: s.user_id, name: s.name, email: s.login }) }, "Reset password"),
  el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `${s.status === "Inactive" ? "Reactivate" : "Suspend"} ${s.name}`, onclick: () => toggleStudent(s) }, s.status === "Inactive" ? "Reactivate" : "Suspend"),
  el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Remove ${s.name}`, onclick: () => removeStudent(s) }, "Remove"));

function renderStudents() {
  const q = $("stu-q").value.trim().toLowerCase();
  const status = $("stu-status").value;
  const gradeSel = $("stu-grade-filter"), grade = gradeSel.value;
  const levels = [...GRADES, ...new Set(state.students.map((s) => s.grade).filter((g) => g && !GRADES.includes(g)))]; // older free-text grades stay filterable
  gradeSel.replaceChildren(new Option("All grades", ""), ...levels.map((g) => new Option(g, g)));
  gradeSel.value = levels.includes(grade) ? grade : "";
  const idle = !q && !status && !gradeSel.value; // nothing is listed until someone searches or picks a filter
  const rows = idle ? [] : state.students.filter((s) =>
    (!q || [s.name, s.student_no, s.guardian_name].some((x) => x.toLowerCase().includes(q))) && (!status || s.status === status) && (!gradeSel.value || s.grade === gradeSel.value));
  $("stu-rows").replaceChildren(...rows.map((s) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.student_no)),
    el("td", { "data-label": "Grade" }, s.grade || "None", s.grade ? el("span", { class: s.section_name ? "u-email" : "u-email no-section" }, s.section_name || "No section yet") : ""),
    el("td", { "data-label": "Guardian" }, s.guardian_name ? `${s.guardian_name}${s.guardian_phone ? `, ${s.guardian_phone}` : ""}` : "None"),
    el("td", { "data-label": "Log in" }, s.login || "None"),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
    el("td", { class: "num", "data-label": "Total paid" }, money(s.total_paid)),
    el("td", { class: "cell-actions" }, studentActions(s)))));
  $("stu-empty").hidden = rows.length > 0;
  renderParents(rows, !idle, idle);
  $("stu-empty-text").textContent = idle ? (state.students.length ? "Search for a student, or choose a grade level or status, to see students." : "No students yet. Select Add student, or ask your registrar to add them.") : "No students match these filters.";
}

const userActions = (u) => {
  const self = u.id === me.id;
  return el("div", { class: "row-actions" },
    el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${u.name}`, onclick: () => openUserDialog(u) }, "Edit"),
    el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: self, "aria-label": `Reset password for ${u.name}`, onclick: () => resetPassword(u) }, "Reset password"),
    el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: self, title: self ? "You cannot suspend yourself" : null,
      "aria-label": `${u.status === "Suspended" ? "Reactivate" : "Suspend"} ${u.name}`, onclick: () => toggleUser(u) }, u.status === "Suspended" ? "Reactivate" : "Suspend"),
    el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: self, title: self ? "You cannot remove yourself" : null,
      "aria-label": `Remove ${u.name}`, onclick: () => removeUser(u) }, "Remove"));
};

// Parents only show when there is a student to belong to: with a filter on, just the parents of the students in view; with none, all parents.
function renderParents(visible, filtered, idle) {
  const ids = new Set(visible.map((s) => s.parent));
  const parents = state.users.filter((u) => u.role === "Parent" && (!filtered || ids.has(u.id)));
  $("par-panel").hidden = idle || !parents.length || !state.students.length;
  $("par-note").textContent = parents.length ? `${plural(parents.length, "parent")}` : "";
  $("par-rows").replaceChildren(...parents.map((u) => {
    const kids = state.students.filter((s) => s.parent === u.id).map((s) => s.name);
    return el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, u.name), el("span", { class: "u-email" }, u.email)),
      el("td", { "data-label": "Children" }, kids.length ? kids.join(", ") : "None linked"),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${u.status}` }, u.status)),
      el("td", { "data-label": "Last active" }, ago(u.last)),
      el("td", { class: "cell-actions" }, userActions(u)));
  }));
  $("par-empty").hidden = parents.length > 0;
}

function renderStaff() {
  const q = $("q").value.trim().toLowerCase();
  const role = $("f-role").value;
  const status = $("f-status").value;
  const rows = state.users.filter((u) => u.role !== "Student" && u.role !== "Parent" &&
    (!q || u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q)) && (!role || u.role === role) && (!status || u.status === status));
  $("rows").replaceChildren(...rows.map((u) => {
    const self = u.id === me.id;
    return el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, u.name + (self ? " (you)" : "")), el("span", { class: "u-email" }, u.email)),
      el("td", { "data-label": "Role" }, roleName(u.role)),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${u.status}` }, u.status)),
      el("td", { "data-label": "Last active" }, ago(u.last)),
      el("td", { class: "cell-actions" }, userActions(u)));
  }));
  const filtered = !!(q || role || status);
  $("empty").hidden = rows.length > 0;
  $("empty-text").textContent = filtered ? "No users match these filters." : "No teachers or staff yet. Use the Add buttons above to add the first one.";
  $("clear-filters").hidden = !filtered;
}

function renderFinance() {
  const { today, month } = state.summary;
  statCards($("fin-stats"), [
    { icon: "wallet", tone: 3, label: "Collected today", value: money(today.total), caption: plural(today.count, "receipt") },
    { icon: "chart", tone: 4, label: "Collected this month", value: money(month.total), caption: plural(month.count, "receipt") },
    { icon: "clock", tone: 2, label: "Collected last month", value: money(month.last_total), caption: "For comparison" },
    { icon: "ban", tone: 1, label: "Voided this month", value: String(month.voided), caption: "Receipts cancelled by a school cashier" },
  ]);
  bars($("fin-cats"), month.by_category.filter((c) => Number(c.total) > 0).map((c) => ({ label: c.category, value: Number(c.total) })), money);
  $("fin-note").textContent = "A mistake is never deleted. A school cashier voids the receipt, and the reason stays on file.";
  renderPayments();
}
function renderPayments() {
  const q = $("pay-q").value.trim().toLowerCase();
  const status = $("pay-status").value;
  const rows = state.payments.filter((p) =>
    (!q || [p.student_name, p.student_no, p.receipt, p.received_by].some((x) => x.toLowerCase().includes(q))) && (!status || p.status === status));
  $("pay-rows").replaceChildren(...rows.map((p) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, p.receipt), el("span", { class: "u-email" }, when(p.created_at))),
    el("td", { "data-label": "Student" }, p.student_name),
    el("td", { class: "items-cell", "data-label": "Items" }, p.items.map((i) => i.description ? `${i.category} (${i.description})` : i.category).join(", ")),
    el("td", { "data-label": "Method" }, p.method),
    el("td", { "data-label": "Received by" }, p.received_by || "Unknown"),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}`, title: p.void_reason || null }, p.status)),
    el("td", { class: "num", "data-label": "Amount" }, money(p.amount)))));
  $("pay-empty").hidden = rows.length > 0;
  $("pay-empty-text").textContent = q || status ? "No payments match these filters." : "No payments yet. They appear here when a school cashier posts one.";
}

const ROLE_INFO = [
  ["School admin", "Adds and manages staff accounts. Sees students, payments and activity.", "Yes"],
  ["School Cashier", "Takes payments, prints and voids receipts. Does not add students.", "Yes"],
  ["Registrar", "Adds and edits student profiles, but cannot set sections. Never sees payments.", "Yes"],
  ["Teacher", "Sees the school's students. Classes and grades are not built yet.", "Yes"],
  ["Student", "Sees their own profile and payments.", "Yes"],
  ["Parent", "Sees their children's profiles and payments.", "Yes"],
];
function renderSettings() {
  const s = state.school;
  $("school-profile").replaceChildren(...[
    ["School name", s.name], ["School email", s.email || "Not set"], ["Contact number", s.phone || "Not set"],
    ["Plan", s.plan], ["Status", s.status], ["Registered", new Date(s.created_at).toLocaleDateString("en-US", { dateStyle: "medium" })],
  ].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
  $("accounts-note").textContent = `${plural(state.users.length, "staff account")}. Add people, suspend them or reset what they can do on the Teachers & Staff screen.`;
  $("role-rows").replaceChildren(...ROLE_INFO.map(([r, what, dash]) => el("tr", {}, el("td", {}, el("span", { class: "u-name" }, r)), el("td", { "data-label": "What they can do" }, what), el("td", { "data-label": "Dashboard" }, dash))));
}
function renderProfile() {
  $("profile-card").replaceChildren(...[["Name", me.name], ["Log in name", me.email], ["Role", roleName(me.role)], ["School", state.school?.name ?? ""]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
}
function renderSoon() {
  const v = VIEWS[current];
  $("soon-h").textContent = `${v.title} is coming`;
  $("soon-text").textContent = v.soon;
  $("soon-link").href = `#${v.go[0]}`;
  $("soon-link").textContent = v.go[1];
}

const RENDERS = {
  dashboard: renderDashboard, students: renderStudents, staff: renderStaff, finance: renderFinance, settings: renderSettings, profile: renderProfile,
  enrollment: renderSoon, attendance: renderSoon, academics: () => academics.render(), reports: renderSoon,
};

/* ---------- dialogs ---------- */
["user-dialog", "student-dialog", "confirm-dialog", "ac-dialog", "ac-sub-dialog"].forEach((id) => lockDialog($(id)));

function ask(title, text, ok) {
  return new Promise((resolve) => {
    $("confirm-title").textContent = title;
    $("confirm-text").textContent = text;
    $("confirm-ok").textContent = ok;
    let yes = false;
    const onSubmit = () => { yes = true; };
    $("confirm-form").addEventListener("submit", onSubmit, { once: true });
    $("confirm-dialog").addEventListener("close", () => { $("confirm-form").removeEventListener("submit", onSubmit); resolve(yes); }, { once: true });
    $("confirm-dialog").showModal();
  });
}

// Run an API change, then reload so the screen always shows what is saved in the database.
async function commit(action, fail) {
  try {
    await action();
    await (LOADERS[current] ?? loadCore)();
    RENDERS[current]();
    return true;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) { location.replace("index.html"); return false; }
    fail(e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
    return false;
  }
}

let editingId = null;
let newRole = null; // Teacher, Parent, or null when the role is picked in the dialog
async function openUserDialog(user, role = null) {
  editingId = user ? user.id : null;
  newRole = user ? null : role;
  const label = user ? "Edit user" : role === "Teacher" ? "Add teacher" : role === "Parent" ? "Add parent" : role === "Cashier" ? "Add school cashier" : role === "Registrar" ? "Add registrar" : "Add staff";
  $("user-title").textContent = label;
  $("user-submit").textContent = user ? "Save changes" : label;
  // Roles you can pick: any role when editing (School admin only for the school admins themselves), a fixed role for each Add button.
  const choices = ROLES.filter((r) => r !== "School admin" || user?.role === "School admin");
  $("u-role").replaceChildren(...choices.map((r) => el("option", { value: r }, roleName(r))));
  $("u-role-label").hidden = !!newRole && !user;
  [$("u-last").value, $("u-first").value, $("u-middle").value] = nameParts(user);
  $("u-contact").value = user?.contact_number ?? "";
  $("u-email").value = user ? user.email : "";
  $("u-role").value = user ? user.role : choices[0];
  $("u-role").disabled = !!user && user.id === me.id; // you cannot change your own role
  $("user-error").textContent = "";
  const kids = $("u-kids");
  kids.hidden = role !== "Parent" || !!user;
  if (!kids.hidden) {
    const students = await api("GET", "/school/students/").catch(() => []);
    $("u-kids-list").replaceChildren(...students.map((s) => {
      const row = el("label", {}, el("input", { type: "checkbox", value: s.id, onchange: findKids }),
        el("span", {}, s.name, el("small", {}, `ID ${s.student_no}${s.grade ? `, ${s.grade}` : ""}${s.parent ? ". Already has a parent; linking moves them to this one" : ""}`)));
      row.dataset.find = `${s.student_no} ${s.name}`.toLowerCase();
      return row;
    }));
    $("u-kids-q").value = "";
    $("u-kids-q").disabled = !students.length;
    findKids();
  }
  $("user-dialog").showModal();
  $("u-last").focus();
}

// Picked children stay listed; others show only while they match what is typed (every word, any order).
function findKids() {
  const words = $("u-kids-q").value.toLowerCase().split(/[\s,]+/).filter(Boolean);
  const rows = [...$("u-kids-list").children];
  let matches = 0, picked = 0;
  for (const row of rows) {
    const checked = row.firstChild.checked;
    const hit = !checked && words.length > 0 && words.every((w) => row.dataset.find.includes(w));
    if (hit) matches++;
    if (checked) picked++;
    row.hidden = !(checked || (hit && matches <= 8));
  }
  $("u-kids-note").textContent = !rows.length ? "No students yet. Add students first, or link the parent later."
    : words.length && !matches ? "No student matches. Check the ID number or spelling."
    : matches > 8 ? `${matches} students match. Type more to narrow them down.`
    : picked ? `${picked} ${picked === 1 ? "child" : "children"} selected.` : "Tick each child. You can also add the parent without any.";
}
$("u-kids-q").addEventListener("input", findKids);
$("u-kids-q").addEventListener("keydown", (e) => { // Enter picks the first match instead of saving the parent
  if (e.key !== "Enter") return;
  e.preventDefault();
  const row = [...$("u-kids-list").children].find((r) => !r.hidden && !r.firstChild.checked);
  if (!row) return;
  row.firstChild.checked = true;
  e.target.value = "";
  findKids();
});

$("user-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const last = $("u-last").value.trim(), first = $("u-first").value.trim(), name = `${first} ${last}`;
  const email = $("u-email").value.trim();
  const err = $("user-error");
  if (!last) { err.textContent = "Enter the user’s last name."; $("u-last").focus(); return; }
  if (!first) { err.textContent = "Enter the user’s first name."; $("u-first").focus(); return; }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) && !/^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$/.test(email)) { err.textContent = "Enter an email address, or a username of 3 to 40 letters, numbers, dots, dashes or underscores."; $("u-email").focus(); return; }
  const body = { last_name: last, first_name: first, middle_name: $("u-middle").value.trim(), contact_number: $("u-contact").value.trim(), email };
  if (newRole) body.role = newRole;
  else if (!$("u-role").disabled) body.role = $("u-role").value;
  if (newRole === "Parent") body.students = [...$("u-kids-list").querySelectorAll("input:checked")].map((i) => Number(i.value));
  let created;
  const ok = await commit(async () => {
    if (editingId) await api("PATCH", `/school/users/${editingId}/`, body);
    else created = await api("POST", "/school/users/", body);
  }, (m) => { err.textContent = m; });
  if (!ok) return;
  $("user-dialog").close();
  toast(editingId ? `Saved changes to ${name}` : `Added ${name}`);
  if (created) showCredentials({ title: `Log in details for ${name}`, user: created, password: created.temporary_password });
});
$("add-teacher").addEventListener("click", () => openUserDialog(null, "Teacher"));
$("add-registrar").addEventListener("click", () => openUserDialog(null, "Registrar"));
$("add-cashier").addEventListener("click", () => openUserDialog(null, "Cashier"));

const academics = makeAcademics({ $, el, commit, ask, toast, teachers: () => state.users.filter((u) => u.role === "Teacher" && u.status !== "Suspended") });
$("add-section").addEventListener("click", () => academics.addSection());
$("add-subject").addEventListener("click", () => academics.addSubject());
$("add-year").addEventListener("click", () => academics.addYear());
$("add-parent").addEventListener("click", () => openUserDialog(null, "Parent"));
let editingStudent = null;
function openStudentDialog(s = null) {
  editingStudent = s;
  $("student-title").textContent = $("student-submit").textContent = s ? "Save changes" : "Add student";
  if (s) $("student-title").textContent = "Edit student";
  [$("st-last").value, $("st-first").value, $("st-middle").value] = nameParts(s); $("st-contact").value = s?.contact_number ?? ""; $("st-no").value = s?.student_no ?? "";
  $("st-guardian").value = s?.guardian_name ?? ""; $("st-phone").value = s?.guardian_phone ?? ""; $("st-login").value = "";
  setGrade($("st-grade"), s?.grade ?? "");
  const yr = new Map((state.academics?.years ?? []).map((y) => [y.id, y.name]));
  setSection($("st-grade"), $("st-section"), state.academics?.sections ?? [], s?.section, (x) => yr.get(x.school_year));
  $("st-login-label").hidden = !!s; // a log in is set when the student is added; afterwards use Reset password
  $("student-error").textContent = "";
  $("student-dialog").showModal();
  $("st-no").focus();
}
$("add-student").addEventListener("click", () => openStudentDialog());
$("student-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("student-error");
  const no = $("st-no").value.trim(), login = $("st-login").value.trim();
  const last = $("st-last").value.trim(), first = $("st-first").value.trim(), name = `${first} ${last}`;
  if (!no) { err.textContent = "Enter the student ID number."; $("st-no").focus(); return; }
  if (!last) { err.textContent = "Enter the student’s last name."; $("st-last").focus(); return; }
  if (!first) { err.textContent = "Enter the student’s first name."; $("st-first").focus(); return; }
  if (login && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(login) && !/^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$/.test(login)) { err.textContent = "Enter an email address, or a username of 3 to 40 letters, numbers, dots, dashes or underscores."; $("st-login").focus(); return; }
  const body = { student_no: no, last_name: last, first_name: first, middle_name: $("st-middle").value.trim(), contact_number: $("st-contact").value.trim(), grade: $("st-grade").value.trim(), guardian_name: $("st-guardian").value.trim(), guardian_phone: $("st-phone").value.trim(), section: $("st-section").value ? Number($("st-section").value) : null };
  if (login && !editingStudent) body.login = login;
  let created;
  if (!(await commit(async () => {
    if (editingStudent) await api("PATCH", `/school/students/${editingStudent.id}/`, body);
    else created = await api("POST", "/school/students/", body);
  }, (m) => { err.textContent = m; }))) return;
  $("student-dialog").close();
  toast(editingStudent ? `Saved changes to ${name}` : `Added ${name}`);
  if (!created) return;
  if (created.temporary_password) showCredentials({ title: `Log in details for ${name}`, user: { name, email: created.login }, password: created.temporary_password });
});

/* ---------- actions ---------- */
const actionFailed = (m) => toast(m);
async function toggleUser(u) {
  const suspend = u.status !== "Suspended";
  if (await commit(() => api("PATCH", `/school/users/${u.id}/`, { status: suspend ? "Suspended" : "Active" }), actionFailed))
    toast(`${u.name} ${suspend ? "suspended" : "reactivated"}`);
}
async function toggleStudent(s) {
  const off = s.status !== "Inactive";
  if (await commit(() => api("PATCH", `/school/students/${s.id}/`, { status: off ? "Inactive" : "Active" }), actionFailed))
    toast(`${s.name} ${off ? "made inactive" : "reactivated"}${s.user_id ? (off ? " and their log in suspended" : " and their log in restored") : ""}`);
}
async function removeStudent(s) {
  if (!(await ask(`Remove ${s.name}?`, `${s.name}${s.user_id ? " and their log in" : ""} will be deleted from ${state.school.name}. This cannot be undone. A student with receipts cannot be removed: make them Inactive instead.`, "Remove student"))) return;
  if (await commit(() => api("DELETE", `/school/students/${s.id}/`), actionFailed)) toast(`${s.name} removed`);
}
async function removeUser(u) {
  if (!(await ask(`Remove ${u.name}?`, `${u.name} will lose access to ${state.school.name}. This cannot be undone.`, "Remove user"))) return;
  if (await commit(() => api("DELETE", `/school/users/${u.id}/`), actionFailed)) toast(`${u.name} removed`);
}

async function resetPassword(u) {
  if (!(await ask(`Reset password for ${u.name}?`, `${u.name} is signed out everywhere. You get a new random password to pass on, and they choose their own at their next log in.`, "Reset password"))) return;
  let password;
  if (await commit(async () => { ({ temporary_password: password } = await api("POST", `/school/users/${u.id}/password/`)); }, actionFailed))
    showCredentials({ title: `New password for ${u.name}`, user: u, password });
}

/* ---------- filters ---------- */
$("f-role").append(...["School admin", ...STAFF_ROLES].map((r) => el("option", { value: r }, roleName(r))));
$("filters").addEventListener("input", renderStaff);
$("filters").addEventListener("submit", (e) => e.preventDefault());
$("clear-filters").addEventListener("click", () => { $("q").value = ""; $("f-role").value = ""; $("f-status").value = ""; renderStaff(); });
$("stu-q").addEventListener("input", renderStudents);
$("stu-grade-filter").addEventListener("input", renderStudents);
$("stu-status").addEventListener("input", renderStudents);
$("pay-q").addEventListener("input", renderPayments);
$("pay-status").addEventListener("input", renderPayments);
document.addEventListener("bell", () => { if (current !== "dashboard") location.hash = "dashboard"; });

$("signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});
addEventListener("hashchange", () => show(location.hash.slice(1)));

// Start-up: the page stays hidden until the API confirms a school admin session.
(async () => {
  try {
    me = await api("GET", "/auth/me/");
    setSchoolName(me.school_name);
    if (me.is_super_admin) return location.replace("admin.html");
    if (me.role !== "School admin") return location.replace(homeFor(me));
    await loadCore();
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    document.body.hidden = false;
    $("load-error").textContent = "Could not load the dashboard. Check the server is running, then reload.";
    $("load-error").hidden = false;
    return;
  }
  document.body.hidden = false;
  show(location.hash.slice(1));
})();
