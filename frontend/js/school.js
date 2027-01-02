// School admin dashboard. The API only ever returns this school's data; this page never sends a school id.
import { ZONE } from "./time.js";
import { api, ApiError } from "./api.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { GRADES, nameParts } from "./grades.js";
import { setSchoolName } from "./brand.js";
import { lockDialog } from "./dialogs.js";
import { resetPasswordDialog, studentPassword, TOO_SHORT } from "./credentials.js";
import { addRetype, NO_MATCH } from "./password-eye.js";
import { area, icon, shares, statCards } from "./charts.js";
import { makeAcademics } from "./academics.js";
import { setSection } from "./sections.js";
import { childPicker } from "./kids.js";
import { staffChat } from "./chat.js";
import { makeFiles } from "./files.js";
import { makeApplications } from "./applications.js";
import { openDetails } from "./student-details.js";
import { uploadStudents } from "./student-upload.js";
import { loadReports } from "./reports.js";
import { registrationLink } from "./registration-link.js";
import { startBell } from "./notifications.js";
import { renderAnnouncements, startAnnouncements } from "./school-announcements.js";
import { ago, presence } from "./portal-kit.js";

const ROLES = ["School admin", "Teacher", "Registrar", "Cashier", "Student", "Parent"];
const STAFF_ROLES = ["Teacher", "Registrar", "Cashier"]; // the employees the school admin adds on Teachers & Staff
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
  academics: { title: "Academics", sub: "School year, sections, subjects and grades", icon: "book" },
  enrollment: { title: "Enrollment", sub: "Applications and admissions", icon: "clipboard" },
  staff: { title: "Teachers & Staff", sub: "Teachers, registrars, school cashiers and other employees", icon: "cap" },
  students: { title: "Students", sub: "Student profiles and records", icon: "users" },
  finance: { title: "Accounting & Finance", sub: "Tuition, payments and receipts", icon: "wallet" },
  attendance: { title: "Attendance", sub: "Student and teacher attendance", icon: "calendar", soon: "Attendance is not built yet. It will record who was present each day, for students and for teachers.", go: ["students", "See students"] },
  announcements: { title: "Announcements", sub: "Write to your staff, students and parents", icon: "bell" },
  reports: { title: "Reports", sub: "Student, academic and financial reports", icon: "chart" },
  files: { title: "File Management", sub: "Upload and download school files", icon: "folder" },
  settings: { title: "Settings", sub: "School profile, accounts and permissions", icon: "gear" },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me = null;
let current = "dashboard";
let state = { school: null, users: [], log: [], summary: null, latest: [], students: [], payments: [], teachers: [] };

const toTime = (iso) => (iso ? Date.parse(iso) : null);
async function loadCore() {
  const [school, users, log] = await Promise.all([api("GET", "/school/"), api("GET", "/school/users/"), api("GET", "/school/activity/")]);
  state.school = school;
  state.users = users.map((u) => ({ ...u, last: toTime(u.last_active) }));
  state.log = log.map((e) => ({ t: toTime(e.created_at), text: e.text }));
}
// Each section loads what it shows every time it opens, so cashiers' new receipts appear without a reload.
const LOADERS = {
  files: () => files.reload(),
  dashboard: async () => { [state.summary, state.latest] = await Promise.all([api("GET", "/school/summary/"), api("GET", "/school/payments/?limit=6"), loadCore()]); },
  students: async () => { [state.students, state.academics] = await Promise.all([api("GET", "/school/students/"), api("GET", "/school/academics/"), loadCore()]); }, // shortcut: whole list, add paging when a school has thousands of students
  staff: async () => { [state.teachers] = await Promise.all([api("GET", "/school/teacher-registrations/"), loadCore()]); },
  academics: async () => { await Promise.all([academics.load(), loadCore()]); },
  finance: async () => { [state.summary, state.payments] = await Promise.all([api("GET", "/school/summary/"), api("GET", "/school/payments/?limit=100")]); },
  enrollment: () => Promise.all([applications.reload(), loadCore()]),
  reports: async () => { const [academic] = await Promise.all([api("GET", "/school/academics/"), loadCore()]); await loadReports(academic.years); },
  settings: loadCore,
};

// Who is online changes by itself, so these two lists reload while they are on screen.
setInterval(async () => {
  if (!["staff", "students"].includes(current) || document.hidden || !me || document.activeElement?.closest("tbody")) return;
  try {
    if (current === "staff") state.users = (await api("GET", "/school/users/?live")).map((u) => ({ ...u, last: toTime(u.last_active) }));
    else state.students = await api("GET", "/school/students/?live");
    RENDERS[current]();
  } catch { /* the next tick tries again */ }
}, 30000);

const money = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: ZONE });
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
  $("add-parent").hidden = $("upload-students").hidden = current !== "students";
  $("walk-in").hidden = !["students", "enrollment"].includes(current);
  $("add-employee").hidden = $("teacher-qr").hidden = current !== "staff";
  $("add-announcement").hidden = current !== "announcements";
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
const chat = staffChat({ home: "dashboard", onRead: () => refreshBell() });
const files = makeFiles({ say: (m) => toast(m) });
let onlyTeachers = false; // whom "See all registrations" in the bell shows
let refreshBell = () => {}; // set once the signed-in role is known to have the bell
const applications = makeApplications({
  say: (m) => toast(m),
  onChange: () => refreshBell(),
  sections: async () => {
    const { years, sections } = await api("GET", "/school/academics/");
    const names = new Map(years.map((y) => [y.id, y.name]));
    return sections.map((s) => ({ ...s, school_year_name: names.get(s.school_year) }));
  },
});

function renderDashboard() {
  if (!chat.isConnected) $("view-dashboard").append(chat);
  chat.start();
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
  area($("chart-year"), MONTHS, month.year.map(Number), money, { height: 480 });
  shares($("chart-cat"), month.by_category.map((c) => ({ label: c.category, value: Number(c.total) })), money, { fold: true });
  $("latest").replaceChildren(...(state.latest.length ? state.latest.map(paymentRow) : [el("li", {}, "No payments yet. They appear here when a school cashier posts one.")]));
  $("activity").replaceChildren(...state.log.slice(0, 6).map((e) => el("li", {}, el("span", {}, e.text), el("time", {}, ago(e.t)))));
}
const paymentRow = (p) => el("li", {},
  el("span", {}, p.student_name, el("small", {}, `${p.receipt}, ${when(p.created_at)}`)),
  el("span", { class: p.status === "Voided" ? "amt voided" : "amt" }, money(p.amount)));

const studentActions = (s) => el("div", { class: "row-actions" },
  el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${s.name}`, onclick: () => editStudent(s) }, "Edit"),
  el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: !s.user_id, title: s.user_id ? null : "This student has no log in",
    "aria-label": `${s.has_password || !s.user_id ? "Reset password for" : "Give password to"} ${s.name}`, onclick: () => studentPassword(s, () => commit(async () => {}, actionFailed)) }, s.has_password || !s.user_id ? "Reset password" : "Give password"),
  el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `${s.status === "Inactive" ? "Reactivate" : "Suspend"} ${s.name}`, onclick: () => toggleStudent(s) }, s.status === "Inactive" ? "Reactivate" : "Suspend"),
  el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Remove ${s.name}`, onclick: () => removeStudent(s) }, "Remove"));

function renderStudents() {
  const q = $("stu-q").value.trim().toLowerCase();
  const status = $("stu-status").value, type = $("stu-type").value;
  const gradeSel = $("stu-grade-filter"), grade = gradeSel.value;
  const levels = [...GRADES, ...new Set(state.students.map((s) => s.grade).filter((g) => g && !GRADES.includes(g)))]; // older free-text grades stay filterable
  gradeSel.replaceChildren(new Option("", ""), new Option("All grades", "all"), ...levels.map((g) => new Option(g, g)));
  gradeSel.value = grade === "all" || levels.includes(grade) ? grade : "";
  const idle = !q && !status && !type && !gradeSel.value; // nothing is listed until someone searches or picks a filter
  const rows = idle ? [] : state.students.filter((s) =>
    (!q || [s.name, s.student_no, s.guardian_name].some((x) => x.toLowerCase().includes(q))) && (["", "all"].includes(status) || s.status === status) && (["", "all"].includes(gradeSel.value) || s.grade === gradeSel.value) && (["", "all"].includes(type) || s.student_type === type));
  $("stu-rows").replaceChildren(...rows.map((s) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.student_no)),
    el("td", { "data-label": "Type" }, s.student_type || "Not set", s.transferred_from ? el("span", { class: "u-email" }, `Transferee from ${s.transferred_from}`) : ""),
    el("td", { "data-label": "Grade" }, s.grade || "None", s.grade ? el("span", { class: s.section_name ? "u-email" : "u-email no-section" }, s.section_name || "No section yet") : ""),
    el("td", { "data-label": "Guardian" }, s.guardian_name ? `${s.guardian_name}${s.guardian_phone ? `, ${s.guardian_phone}` : ""}` : "None"),
    el("td", { "data-label": "Log in" }, s.login || "None", s.login && !s.has_password ? el("span", { class: "u-email no-section" }, "No password yet") : ""),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
    el("td", { "data-label": "Online status" }, ...(s.login ? presence(s) : ["No log in"])),
    el("td", { class: "num", "data-label": "Total paid" }, money(s.total_paid)),
    el("td", { class: "cell-actions" }, studentActions(s)))));
  $("stu-empty").hidden = rows.length > 0;
  renderParents(rows, !idle, idle);
  $("stu-empty-text").textContent = idle ? (state.students.length ? "Search for a student, or choose a grade level, type or status, to see students." : "No students yet. Upload the students you already have, or approve a registration in Enrollment.") : "No students match these filters.";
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
  renderTeachers();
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
      el("td", { "data-label": "Online status" }, ...presence(u)),
      el("td", { class: "cell-actions" }, userActions(u)));
  }));
  const filtered = !!(q || role || status);
  $("empty").hidden = rows.length > 0;
  $("empty-text").textContent = filtered ? "No users match these filters." : "No teachers or staff yet. Use Add employee above to add the first one.";
  $("clear-filters").hidden = !filtered;
}

/* ---------- teachers who register themselves ---------- */
function renderTeachers() {
  $("teacher-wait").hidden = !state.teachers.length;
  $("teacher-wait-count").textContent = `${state.teachers.length} to check`;
  $("teacher-rows").replaceChildren(...state.teachers.map((t) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, t.name), el("span", { class: "u-email" }, t.email)),
    el("td", { "data-label": "Registration no." }, t.number),
    el("td", { "data-label": "Phone" }, t.contact_number || "None"),
    el("td", { "data-label": "Sent" }, when(t.created_at)),
    el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
      el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Review ${t.name}`, onclick: () => reviewTeacher(t.id) }, "Review"),
      el("button", { class: "btn btn-danger btn-sm", type: "button", "aria-label": `Remove the registration of ${t.name}`, onclick: () => removeTeacher(t) }, "Remove"))))));
}
async function reviewTeacher(id) {
  try { await openUserDialog(null, null, await api("GET", `/school/teacher-registrations/${id}/`)); }
  catch (e) { toast(e instanceof ApiError && e.status === 404 ? "Someone else already checked this registration." : "Could not reach the server. Check your connection and try again."); }
}
async function removeTeacher(t) {
  if (!(await ask(`Remove the registration of ${t.name}?`, `What ${t.name} sent is deleted and no account is made. They can send the form again while it is open.`, "Remove registration"))) return;
  if (await commit(() => api("DELETE", `/school/teacher-registrations/${t.id}/`), actionFailed)) toast(`Removed the registration of ${t.name}`);
  refreshBell();
}
$("teacher-qr").addEventListener("click", () => {
  const said = el("p", { class: "panel-note", role: "status" }), say = (text) => { said.textContent = text; }; // the page's own messages are behind this window
  const draw = () => link.set({ school: state.school.name, slug: state.school.slug, open: state.school.teacher_registration_open });
  const link = registrationLink({
    say, page: "register-teacher.html", title: "Teacher registration",
    opened: "Teachers scan this code or open the link and fill in their own details. Each one then waits on this page until you check and approve it.",
    closed: "The form is closed. Teachers who scan the code are told to contact your school. Open it to start taking registrations.",
    onToggle: async (open) => { if (await commit(() => api("PATCH", "/school/", { teacher_registration_open: open }), say)) { draw(); say(`Teacher registration ${open ? "opened" : "closed"}`); } },
  });
  draw();
  const dialog = el("dialog", { class: "qr-window", "aria-label": "Teacher registration", onclose: () => dialog.remove() }, link.root);
  link.root.append(said, el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Close")));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
});

function renderFinance() {
  const { today, month } = state.summary;
  statCards($("fin-stats"), [
    { icon: "wallet", tone: 3, label: "Collected today", value: money(today.total), caption: plural(today.count, "receipt") },
    { icon: "chart", tone: 4, label: "Collected this month", value: money(month.total), caption: plural(month.count, "receipt") },
    { icon: "clock", tone: 2, label: "Collected last month", value: money(month.last_total), caption: "For comparison" },
    { icon: "ban", tone: 1, label: "Voided this month", value: String(month.voided), caption: "Receipts cancelled by a school cashier" },
  ]);
  shares($("fin-cats"), month.by_category.map((c) => ({ label: c.category, value: Number(c.total) })), money);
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
    el("td", { "data-label": "Mode of payment" }, p.method),
    el("td", { "data-label": "Received by" }, p.received_by || "Unknown"),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}`, title: p.void_reason || null }, p.status)),
    el("td", { class: "num", "data-label": "Amount" }, money(p.amount)))));
  $("pay-empty").hidden = rows.length > 0;
  $("pay-empty-text").textContent = q || status ? "No payments match these filters." : "No payments yet. They appear here when a school cashier posts one.";
}

const ROLE_INFO = [
  ["School admin", "Adds and manages staff accounts. Sees students, payments and activity.", "Yes"],
  ["School Cashier", "Takes payments, prints and voids receipts. Does not add students.", "Yes"],
  ["Registrar", "Registers walk-ins, approves registrations and edits student profiles and gives students their passwords, but cannot set sections. Never sees payments.", "Yes"],
  ["Teacher", "Sees the school's students. Classes and grades are not built yet.", "Yes"],
  ["Student", "Sees their own profile and payments.", "Yes"],
  ["Parent", "Sees their children's profiles and payments.", "Yes"],
];
function renderSettings() {
  const s = state.school;
  $("school-profile").replaceChildren(...[
    ["School name", s.name], ["School email", s.email || "Not set"], ["Telephone number", s.phone || "Not set"], ["TIN No.", s.tin || "Not set"], ["Address", [s.address, s.barangay, s.city, s.province].filter(Boolean).join(", ") || "Not set"],
    ["Plan", s.plan], ["Status", s.status], ["Registered", new Date(s.created_at).toLocaleDateString("en-US", { dateStyle: "medium", timeZone: ZONE })],
  ].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
  $("accounts-note").textContent = `${plural(state.users.length, "staff account")}. Add people, suspend them or reset what they can do on the Teachers & Staff screen.`;
  $("role-rows").replaceChildren(...ROLE_INFO.map(([r, what, dash]) => el("tr", {}, el("td", {}, el("span", { class: "u-name" }, r)), el("td", { "data-label": "What they can do" }, what), el("td", { "data-label": "Dashboard" }, dash))));
}
const registration = registrationLink({
  say: (m) => toast(m),
  onToggle: async (open) => {
    if (await commit(() => api("PATCH", "/school/", { registration_open: open }), actionFailed)) toast(`Online registration ${open ? "opened" : "closed"}`);
  },
  onYear: async (year) => {
    if (await commit(() => api("PATCH", "/school/", { enrollment_year: year }), actionFailed)) toast(`Registration is now for ${year || "the current school year"}`);
  },
});
function renderEnrollment() {
  registration.set({ school: state.school.name, slug: state.school.slug, open: state.school.registration_open, year: state.school.enrollment_year });
  if (!registration.root.isConnected) $("view-enrollment").append(applications.root, registration.root);
}
function renderProfile() {
  $("profile-card").replaceChildren(...[["Name", me.name], ["Log in username", me.email], ["Role", roleName(me.role)], ["School", state.school?.name ?? ""]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
}
function renderSoon() {
  const v = VIEWS[current];
  $("soon-h").textContent = `${v.title} is coming`;
  $("soon-text").textContent = v.soon;
  $("soon-link").href = `#${v.go[0]}`;
  $("soon-link").textContent = v.go[1];
}

const RENDERS = {
  files: () => { if (!files.root.isConnected) $("view-files").append(files.root); },
  dashboard: renderDashboard, students: renderStudents, staff: renderStaff, finance: renderFinance, settings: renderSettings, profile: renderProfile,
  enrollment: renderEnrollment, attendance: renderSoon, announcements: renderAnnouncements, academics: () => academics.render(), reports: () => {},
};

/* ---------- dialogs ---------- */
["user-dialog", "download-dialog", "confirm-dialog", "ac-dialog", "ac-sub-dialog", "ac-roster-dialog", "school-edit-dialog"].forEach((id) => lockDialog($(id)));

function ask(title, text, ok, safe = false) { // safe: it removes nothing, so the button is not red
  return new Promise((resolve) => {
    $("confirm-title").textContent = title;
    $("confirm-text").textContent = text;
    $("confirm-ok").textContent = ok;
    $("confirm-ok").classList.toggle("btn-danger", !safe);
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

const profileInputs = [...$("school-edit-form").querySelectorAll("input")];
$("school-edit").addEventListener("click", () => {
  for (const i of profileInputs) i.value = state.school[i.name] ?? "";
  $("school-edit-error").textContent = "";
  $("school-edit-dialog").showModal();
});
$("school-edit-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("school-edit-error"), save = e.submitter;
  // Only what changed is sent, so an old entry that would not pass today's checks does not stop the rest.
  const changed = profileInputs.filter((i) => i.value.trim() !== (state.school[i.name] ?? ""));
  if (!changed.length) return $("school-edit-dialog").close();
  const blank = changed.find((i) => i.required && !i.value.trim());
  if (blank) { err.textContent = blank.name === "name" ? "Enter the school’s name." : "Enter the school’s email address."; blank.focus(); return; }
  err.textContent = "";
  if (save) save.disabled = true;
  const saved = await commit(() => api("PATCH", "/school/", Object.fromEntries(changed.map((i) => [i.name, i.value.trim()]))), (m) => { err.textContent = m; });
  if (save) save.disabled = false;
  if (!saved) return;
  $("school-edit-dialog").close();
  me.school_name = state.school.name;
  document.querySelector("#school-name > span").textContent = me.school_name;
  toast("School profile saved");
});

const passwordAgain = addRetype($("u-pw"));
let editingId = null;
let registered = null; // the online registration being checked, if the dialog was opened from one
let newRole = null; // Parent when adding a parent, or null when the role is picked in the dialog
const empInputs = [...$("u-employee").querySelectorAll("[data-emp]")];
const empByName = Object.fromEntries(empInputs.map((i) => [i.dataset.emp, i]));
const isEmployee = (role) => role !== "Parent" && role !== "Student";
function showEmployeeFields() {
  const role = newRole ?? $("u-role").value;
  $("u-employee").hidden = !isEmployee(role);
  $("u-prc").hidden = role !== "Teacher";
  $("user-dialog").classList.toggle("wide", isEmployee(role));
}
$("u-role").addEventListener("change", showEmployeeFields);
async function openUserDialog(user, role = null, registration = null) {
  registered = registration;
  editingId = user ? user.id : null;
  newRole = user ? null : role;
  // The list leaves out employee details, so fetch them first. Without them, saving could blank what is on file.
  let employee = registration?.employee ?? {};
  if (user && isEmployee(user.role)) {
    try {
      employee = (await api("GET", `/school/users/${user.id}/`)).employee;
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
      return;
    }
  }
  const label = registration ? "Check teacher registration" : user ? (isEmployee(user.role) ? "Edit employee" : "Edit user") : role === "Parent" ? "Add parent" : "Add employee";
  $("user-title").textContent = label;
  $("user-submit").textContent = user ? "Save changes" : registration ? "Approve" : label;
  $("user-from").hidden = !registration;
  if (registration) $("user-from").textContent = `${registration.on_file ? "Someone with this name already works here. Check before you approve. " : ""}Sent ${when(registration.created_at)}, no. ${registration.number}. They agreed to the privacy notice. ${registration.has_password ? "When you approve, they log in with the username and password they chose." : "They chose no password, so type one for them."}`;
  // Roles you can pick: any role when editing (School admin only for the school admins themselves), a staff role when adding an employee.
  const choices = user ? ROLES.filter((r) => r !== "School admin" || user.role === "School admin") : STAFF_ROLES;
  $("u-role").replaceChildren(...choices.map((r) => el("option", { value: r }, roleName(r))));
  $("u-role-label").hidden = !!newRole && !user;
  [$("u-last").value, $("u-first").value, $("u-middle").value] = nameParts(user ?? registration);
  $("u-contact").value = (user ?? registration)?.contact_number ?? "";
  $("u-email").value = (user ?? registration)?.email ?? "";
  $("u-role").value = user ? user.role : choices[0];
  $("u-role").disabled = !!user && user.id === me.id; // you cannot change your own role
  empInputs.forEach((i) => { i.value = employee[i.dataset.emp] ?? ""; });
  // An address saved before it was split has no barangay, city or province: editing something else must not demand them.
  for (const name of ["barangay", "city", "province"]) empByName[name].required = !user || !!empByName[name].value;
  $("u-pw").value = passwordAgain.value = "";
  $("u-pw-label").hidden = passwordAgain.closest("label").hidden = !!user; // Reset password changes it later
  $("u-pw-opt").hidden = !registration?.has_password;
  $("u-pw-hint").textContent = registration?.has_password ? "Leave it blank to keep the one they chose" : "At least 8 characters, not only numbers. Tell it to them privately.";
  showEmployeeFields();
  $("user-error").textContent = "";
  const kids = $("u-kids");
  kids.hidden = role !== "Parent" || !!user;
  if (!kids.hidden) {
    const students = await api("GET", "/school/students/").catch(() => []);
    kidPicker.fill(students);
  }
  $("user-dialog").showModal();
  $("u-last").focus();
}

const kidPicker = childPicker($("u-kids-list"), $("u-kids-q"), $("u-kids-note"));

$("user-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const last = $("u-last").value.trim(), first = $("u-first").value.trim(), name = `${first} ${last}`;
  const email = $("u-email").value.trim();
  const err = $("user-error");
  if (!last) { err.textContent = "Enter the user’s last name."; $("u-last").focus(); return; }
  if (!first) { err.textContent = "Enter the user’s first name."; $("u-first").focus(); return; }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) && !/^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$/.test(email)) { err.textContent = "Enter an email address, or a username of 3 to 40 letters, numbers, dots, dashes or underscores."; $("u-email").focus(); return; }
  const password = $("u-pw").value;
  if (!editingId && password.length < 8 && (password || !registered?.has_password)) { err.textContent = TOO_SHORT; $("u-pw").focus(); return; }
  if (!editingId && password !== passwordAgain.value) { err.textContent = NO_MATCH; passwordAgain.focus(); return; }
  if (!$("u-employee").hidden) {
    const missing = empInputs.find((i) => i.required && !i.value.trim());
    if (missing) {
      err.textContent = missing.dataset.emp.startsWith("emergency_") ? "Enter the emergency contact: person, relationship and phone." : "Fill in the personal details: birth date, sex, civil status, province, city/town, barangay and purok/street.";
      missing.focus(); return;
    }
  }
  const body = { last_name: last, first_name: first, middle_name: $("u-middle").value.trim(), contact_number: $("u-contact").value.trim(), email };
  if (!editingId && password) body.password = password;
  if (newRole) body.role = newRole;
  else if (!$("u-role").disabled) body.role = $("u-role").value;
  if (newRole === "Parent") body.students = kidPicker.ids();
  if (!$("u-employee").hidden) body.employee = Object.fromEntries(empInputs.map((i) => [i.dataset.emp, i.value.trim() || (i.type === "date" ? null : "")]));
  const ok = await commit(async () => {
    if (editingId) await api("PATCH", `/school/users/${editingId}/`, body);
    else await api("POST", registered ? `/school/teacher-registrations/${registered.id}/approve/` : "/school/users/", body);
  }, (m) => { err.textContent = m; });
  if (!ok) return;
  $("user-dialog").close();
  if (registered) refreshBell();
  toast(editingId ? `Saved changes to ${name}` : `Added ${name}. They can log in now.`);
});
$("add-employee").addEventListener("click", () => openUserDialog(null));

const academics = makeAcademics({ $, el, commit, ask, toast, teachers: () => state.users.filter((u) => u.role === "Teacher" && u.status !== "Suspended") });
$("add-section").addEventListener("click", () => academics.addSection());
$("add-subject").addEventListener("click", () => academics.addSubject());
$("add-parent").addEventListener("click", () => openUserDialog(null, "Parent"));
$("upload-students").addEventListener("click", () => uploadStudents(state.school.name, async (message) => { if (await commit(async () => {}, actionFailed)) toast(message); }));
const sectionSelect = el("select", { id: "st-section" });
// Only the school admin may choose the section.
const studentRecord = {
  extra: el("label", { for: "st-section" }, el("span", {}, "Section"), sectionSelect),
  fill(s, grade) {
    const yr = new Map((state.academics?.years ?? []).map((y) => [y.id, y.name]));
    setSection(grade, sectionSelect, state.academics?.sections ?? [], s.section, (x) => yr.get(x.school_year));
  },
  save: (s, core, details, fail) => commit(async () => {
    await api("PATCH", `/school/students/${s.id}/`, { ...core, section: sectionSelect.value ? Number(sectionSelect.value) : null });
    await api("PATCH", `/students/${s.id}/details/`, details);
  }, fail),
};
const editStudent = (s) => openDetails(s, { say: toast, record: studentRecord });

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

const resetPassword = (u) => resetPasswordDialog(u.name, async (password, fail) => {
  const ok = await commit(() => api("POST", `/school/users/${u.id}/password/`, { password }), fail);
  if (ok) toast(`New password for ${u.name} saved`);
  return ok;
});

/* ---------- filters ---------- */
$("f-role").append(...["School admin", ...STAFF_ROLES].map((r) => el("option", { value: r }, roleName(r))));
$("filters").addEventListener("input", renderStaff);
$("filters").addEventListener("submit", (e) => e.preventDefault());
$("clear-filters").addEventListener("click", () => { $("q").value = ""; $("f-role").value = ""; $("f-status").value = ""; renderStaff(); });
$("stu-q").addEventListener("input", renderStudents);
$("stu-grade-filter").addEventListener("input", renderStudents);
$("stu-status").addEventListener("input", renderStudents);
$("stu-type").addEventListener("input", renderStudents);
$("pay-q").addEventListener("input", renderPayments);
$("pay-status").addEventListener("input", renderPayments);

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
    setSchoolName(me.school_name, me.role === "School admin");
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
  refreshBell = startBell({ chat: chat.show, word: "registration", load: async () => {
    const [students, teachers] = await Promise.all([api("GET", "/applications/pending/"), api("GET", "/school/teacher-registrations/")]);
    const fresh = teachers.map((t) => t.id).join() !== state.teachers.map((t) => t.id).join();
    state.teachers = teachers;
    if (fresh && current === "staff") renderTeachers();
    const latest = [...students.latest, ...teachers.map((t) => ({ id: `t${t.id}`, name: t.name, line: `Teacher, no. ${t.number}`, created_at: t.created_at }))];
    onlyTeachers = !students.count && teachers.length > 0;
    return { count: students.count + teachers.length, latest: latest.sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 5) };
  }, open: (id) => {
    if (id ? String(id).startsWith("t") : onlyTeachers) {
      location.hash = "staff";
      if (id) reviewTeacher(id.slice(1));
      return;
    }
    if (location.hash === "#enrollment") applications.reload().catch(() => {}); // no hashchange to do it
    else location.hash = "enrollment";
    if (id) applications.review(id);
  } });
  startAnnouncements({ ask: (title, text, ok, mark) => ask(title, text, ok, mark === "pause"), toast, onRead: () => refreshBell() });
  show(location.hash.slice(1));
})();
