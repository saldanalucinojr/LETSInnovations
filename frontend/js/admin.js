// Super admin dashboard. All data comes from /api/v1/; the API decides who may see it, this page only shows what it is given.
import { ZONE, now, today } from "./time.js";
import { api, ApiError } from "./api.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { lockDialog } from "./dialogs.js";
import { showCredentials } from "./credentials.js";
import { startBell } from "./notifications.js";
import { bars, icon, pie, statCards, withIcon } from "./charts.js";
import { strength } from "./strength.js";
import "./password-eye.js";

const ADMIN_ROLE = { SIS: "School admin", Accounting: "Accounting admin" }; // the first user of a client, by the system it registered for
const SYSTEM = { SIS: "School Information System", Accounting: "Accounting System" };
const ROLES = Object.values(ADMIN_ROLE);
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

const VIEWS = {
  dashboard: { title: "Dashboard", sub: "Overall platform statistics and activity", icon: "grid" },
  schools: { title: "School Management", sub: "Register, approve, edit and manage schools", icon: "school" },
  users: { title: "User Management", sub: "Manage users across all schools", icon: "users" },
  billing: { title: "Subscription & Billing", sub: "Plans, payments, renewals and subscription status", icon: "wallet" },
  plans: { title: "Plans & Pricing", sub: "Create and manage SaaS subscription packages", icon: "tag", soon: "Plans and pricing are not built yet. Today there are two fixed plans, Trial and Standard, and you set a school's plan on School Management.", go: ["schools", "Open School Management"] },
  reports: { title: "Platform Reports", sub: "Revenue, schools, users and system analytics", icon: "chart", soon: "Platform reports are not built yet. The dashboard shows schools, users and recent activity in the meantime.", go: ["dashboard", "Back to the dashboard"] },
  announcements: { title: "Announcements", sub: "Platform-wide notifications and announcements", icon: "bell", soon: "Announcements are not built yet. They will let you send a notice to every school.", go: ["dashboard", "Back to the dashboard"] },
  roles: { title: "Roles & Permissions", sub: "Manage platform-level access and permissions", icon: "shield" },
  monitoring: { title: "System Monitoring", sub: "System health, errors and activity logs", icon: "pulse" },
  settings: { title: "Platform Settings", sub: "Global configuration and system settings", icon: "gear", soon: "Platform settings are not built yet. Configuration still lives in the server environment.", go: ["dashboard", "Back to the dashboard"] },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me = null;
let current = "dashboard";
let state = { schools: [], users: [], log: [], requests: [] };

const toTime = (iso) => (iso ? Date.parse(iso) : null);
const asRequest = (r) => ({ ...r, t: toTime(r.created_at) });
async function loadAll() {
  const [schools, users, log, requests] = await Promise.all([api("GET", "/schools/"), api("GET", "/users/"), api("GET", "/activity/"), api("GET", "/signup-requests/")]);
  state = {
    schools,
    users: users.map((u) => ({ ...u, schoolId: u.school, last: toTime(u.last_active) })),
    log: log.map((e) => ({ t: toTime(e.created_at), text: e.text })),
    requests: requests.map(asRequest),
  };
}

const school = (id) => state.schools.find((s) => s.id === id);
const effStatus = (u) => (school(u.schoolId)?.status === "Suspended" ? "Suspended" : u.status);
const usersOf = (id) => state.users.filter((u) => u.schoolId === id);
const adminOf = (id) => usersOf(id).find((u) => ROLES.includes(u.role));
const productTag = (x) => (x.product === "Accounting" ? el("span", { class: "tag" }, "Accounting") : "");

function ago(ts) {
  if (ts == null) return "Never";
  const m = Math.floor((now() - ts) / 60000);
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
  return el("a", { class: "nav-item", href: `#${name}`, "aria-current": current === name ? "page" : null },
    icon(v.icon, 22), el("span", { class: "nav-title" }, v.title), v.soon ? el("span", { class: "nav-soon" }, "Soon") : "", el("span", { class: "nav-sub" }, v.sub));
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
  $("subtitle").textContent = v.sub;
  $("add-school").hidden = current !== "schools";
  $("add-user").hidden = current !== "users";
  document.title = `${v.title} — Super admin`;
}
function show(name) {
  if (!VIEWS[name]) name = "dashboard";
  current = name;
  document.querySelectorAll(".view").forEach((s) => { s.hidden = s.id !== `view-${VIEWS[name].soon ? "soon" : name}`; });
  renderNav();
  renderHead();
  RENDERS[name]();
}
function render() { renderHead(); RENDERS[current](); }

/* ---------- sections ---------- */
function renderDashboard() {
  const sc = state.schools;
  const us = state.users;
  const active = us.filter((u) => effStatus(u) === "Active").length;
  statCards($("stats"), [
    { icon: "school", tone: 1, label: "Schools", value: String(sc.length), caption: `${sc.filter((x) => x.status === "Active").length} active, ${sc.filter((x) => x.status === "Suspended").length} suspended` },
    { icon: "users", tone: 2, label: "Users", value: String(us.length), caption: `${active} active across ${plural(sc.length, "client")}` },
    { icon: "wallet", tone: 3, label: "Standard plan", value: String(sc.filter((x) => x.plan === "Standard").length), caption: `${plural(sc.filter((x) => x.plan === "Trial").length, "client")} on Trial` },
    { icon: "clipboard", tone: 4, label: "Applications", value: String(state.requests.length), caption: state.requests.length ? "Waiting for your answer" : "Nothing waiting" },
  ]);
  $("pending-note").hidden = !state.requests.length;
  $("pending-text").textContent = `${plural(state.requests.length, "client")} applied and waiting for approval.`;
  bars($("chart-main"), sc.map((s) => ({ label: s.name, value: usersOf(s.id).length })), (n) => plural(n, "user"));
  pie($("chart-side"), ["Trial", "Standard"].map((p) => ({ label: p, value: sc.filter((s) => s.plan === p).length })));
  $("activity").replaceChildren(...state.log.slice(0, 6).map((e) => el("li", {}, el("span", {}, e.text), el("time", {}, ago(e.t)))));
}

function renderRequests() {
  const list = state.requests;
  $("requests").hidden = !list.length;
  $("req-note").textContent = `${plural(list.length, "application")} waiting`;
  $("req-list").replaceChildren(...list.map((r) =>
    el("li", { class: "req", id: `req-${r.id}`, tabindex: "-1" },
      el("div", { class: "req-who" }, el("strong", {}, r.school_name, productTag(r)), el("span", {}, r.school_email), el("span", {}, r.school_phone), r.school_tin ? el("span", {}, `TIN ${r.school_tin}`) : "", el("span", {}, [r.school_address, r.school_barangay, r.school_city, r.school_province].filter(Boolean).join(", "))),
      el("div", { class: "req-school" }, r.name, el("span", {}, r.email), r.similar_school ? el("span", { class: "tag" }, `Looks like ${r.similar_school}`) : ""),
      el("time", {}, ago(r.t)),
      el("div", { class: "row-actions cell-actions" }, // rowicons.js makes them icons
        el("button", { class: "btn btn-sm", type: "button", "aria-label": `Approve ${r.school_name}`, onclick: () => approveRequest(r) }, "Approve"),
        el("button", { class: "btn btn-sm btn-outline", type: "button", "aria-label": `Deny ${r.school_name}`, onclick: () => denyRequest(r) }, "Deny")))));
}

// Only the Accounting System's Trial ends.
function planText(s) {
  if (s.plan !== "Trial" || !s.trial_ends_on) return s.plan;
  return s.trial_ends_on < today() ? "Trial ended" : `Trial until ${new Date(`${s.trial_ends_on}T00:00`).toLocaleDateString("en-PH", { month: "short", day: "numeric", year: "numeric" })}`;
}

function renderSchools() {
  renderRequests();
  const q = $("sch-q").value.trim().toLowerCase();
  const status = $("sch-status").value;
  const rows = state.schools.filter((s) => (!q || s.name.toLowerCase().includes(q) || (s.email || "").toLowerCase().includes(q)) && (!status || s.status === status));
  $("sch-rows").replaceChildren(...rows.map((s) => {
    const admin = adminOf(s.id);
    const susp = s.status === "Suspended";
    return el("tr", { id: `school-${s.id}`, tabindex: "-1" },
      el("td", {}, el("span", { class: "u-name" }, s.name, productTag(s), s.unseen ? el("span", { class: "tag" }, "New") : ""), el("span", { class: "u-email" }, [s.email, s.phone].filter(Boolean).join(", ") || "No contact details")),
      el("td", { "data-label": "Plan" }, planText(s), s.upgrade_requested_at ? el("span", { class: "tag" }, "Asks for Standard") : ""),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
      el("td", { class: "num", "data-label": "Users" }, String(usersOf(s.id).length)),
      el("td", { "data-label": "Admin" }, admin ? admin.email : "None yet"),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Add ${ADMIN_ROLE[s.product].toLowerCase()} to ${s.name}`, onclick: () => openUserDialog(null, s.id) }, "Add admin"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Change plan for ${s.name}`, onclick: () => openPlan(s) }, "Change plan"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `${susp ? "Reactivate" : "Suspend"} ${s.name}`, onclick: () => toggleSchool(s) }, susp ? "Reactivate" : "Suspend"))));
  }));
  $("sch-empty").hidden = rows.length > 0;
  $("sch-empty-text").textContent = q || status ? "No schools match these filters." : "No schools yet. Approve an application or select Add school.";
}

function renderUsers() {
  const q = $("q").value.trim().toLowerCase(), sid = $("f-school").value, role = $("f-role").value, status = $("f-status").value;
  const rows = state.users.filter((u) =>
    (!q || u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q)) && (!sid || String(u.schoolId) === sid) &&
    (!role || u.role === role) && (!status || effStatus(u) === status));
  $("rows").replaceChildren(...rows.map((u) => {
    const st = effStatus(u);
    const lockedBySchool = school(u.schoolId)?.status === "Suspended";
    return el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, u.name), el("span", { class: "u-email" }, u.email)),
      el("td", { class: "col-school", "data-label": "School" }, school(u.schoolId)?.name ?? ""),
      el("td", { "data-label": "Role" }, u.role),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${st}` }, st)),
      el("td", { "data-label": "Online status" }, el("span", { class: `presence${u.online ? " is-online" : ""}` }, u.online ? "Online" : "Offline"),
        u.online ? "" : el("span", { class: "u-email" }, u.last == null ? "Never logged in" : `Last active ${ago(u.last)}`)),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${u.name}`, onclick: () => openUserDialog(u) }, "Edit"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Reset password for ${u.name}`, onclick: () => resetPassword(u) }, "Reset password"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: lockedBySchool, title: lockedBySchool ? "Reactivate the school first" : null,
          "aria-label": `${u.status === "Suspended" ? "Reactivate" : "Suspend"} ${u.name}`, onclick: () => toggleUser(u) }, u.status === "Suspended" ? "Reactivate" : "Suspend"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Remove ${u.name}`, onclick: () => removeUser(u) }, "Remove"))));
  }));
  const filtered = !!(q || sid || role || status);
  $("empty").hidden = rows.length > 0;
  $("empty-text").textContent = filtered ? "No users match these filters." : "No users yet. Add a school, then add its school admin.";
  $("clear-filters").hidden = !filtered;
}

function renderBilling() {
  const sc = state.schools;
  const n = (f) => sc.filter(f).length;
  statCards($("bill-stats"), [
    { icon: "wallet", tone: 3, label: "Standard", value: String(n((s) => s.plan === "Standard")), caption: "Schools on the paid plan" },
    { icon: "clock", tone: 2, label: "Trial", value: String(n((s) => s.plan === "Trial")), caption: "Schools still trying it" },
    { icon: "ban", tone: 4, label: "Suspended", value: String(n((s) => s.status === "Suspended")), caption: "Schools with no access" },
  ]);
  $("bill-rows").replaceChildren(...sc.map((s) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.email || "")),
    el("td", { "data-label": "Plan" }, s.plan),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
    el("td", { "data-label": "Client since" }, new Date(s.created_at).toLocaleDateString("en-US", { dateStyle: "medium", timeZone: ZONE })),
    el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
      el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Change plan for ${s.name}`, onclick: () => openPlan(s) }, "Change plan"))))));
  $("bill-empty").hidden = sc.length > 0;
}

const ROLE_INFO = [
  ["Super admin", "Adds and approves schools, adds School admins, resets passwords, changes plans and suspends schools. Sees every school.", "Yes"],
  ["School admin", "Adds the school's staff. Sees the school's students, payments and activity. Cannot see other schools.", "Yes"],
  ["Accounting admin", "Runs the Accounting System for one school and adds its staff. Cannot open the School Information System.", "Yes"],
  ["Finance officer", "Takes payments, prints and voids receipts, and handles invoices and expenses for one school. Does not add staff.", "Yes"],
  ["Payer", "A student or other payer of the Accounting System. Sees only their own bills and payments.", "Yes"],
  ["Employee", "Someone a school pays through the Accounting System. Sees only their own payslips.", "Yes"],
  ["School Cashier", "Takes payments, prints and voids receipts for one school. Does not add students.", "Yes"],
  ["Registrar", "Registers walk-ins, approves registrations and edits student profiles for one school, but cannot set sections. Never sees payments.", "Yes"],
  ["Teacher", "Sees the school's students.", "Yes"],
  ["Student", "Sees their own profile and payments.", "Yes"],
  ["Parent", "Sees their children's profiles and payments.", "Yes"],
];
function renderRoles() {
  $("role-rows").replaceChildren(...ROLE_INFO.map(([r, what, dash]) => el("tr", {}, el("td", {}, el("span", { class: "u-name" }, r)), el("td", { "data-label": "What they can do" }, what), el("td", { "data-label": "Dashboard" }, dash))));
}
function renderMonitoring() {
  $("mon-note").textContent = plural(state.log.length, "recent event");
  $("activity-all").replaceChildren(...(state.log.length ? state.log.map((e) => el("li", {}, el("span", {}, e.text), el("time", {}, e.t ? new Date(e.t).toLocaleString("en-US", { timeZone: ZONE, month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""))) : [el("li", {}, "Nothing has happened yet.")]));
}
function renderProfile() {
  $("profile-card").replaceChildren(...[["Name", me.name], ["Log in username", me.email], ["Role", "Super admin"]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
}
function renderSoon() {
  const v = VIEWS[current];
  $("soon-h").textContent = `${v.title} is coming`;
  $("soon-text").textContent = v.soon;
  $("soon-link").href = `#${v.go[0]}`;
  $("soon-link").textContent = v.go[1];
}
const RENDERS = {
  dashboard: renderDashboard, schools: renderSchools, users: renderUsers, billing: renderBilling, roles: renderRoles, monitoring: renderMonitoring, profile: renderProfile,
  plans: renderSoon, reports: renderSoon, announcements: renderSoon, settings: renderSoon,
};

/* ---------- dialogs ---------- */
["user-dialog", "school-dialog", "plan-dialog", "confirm-dialog"].forEach((id) => lockDialog($(id)));

function ask(title, text, ok, mark) {
  return new Promise((resolve) => {
    $("confirm-title").textContent = title;
    $("confirm-text").textContent = text;
    $("confirm-ok").textContent = ok;
    if (mark) withIcon(mark, $("confirm-ok"));
    let yes = false;
    const onSubmit = () => { yes = true; };
    $("confirm-form").addEventListener("submit", onSubmit, { once: true });
    $("confirm-dialog").addEventListener("close", () => { $("confirm-form").removeEventListener("submit", onSubmit); resolve(yes); }, { once: true });
    $("confirm-dialog").showModal();
  });
}

let editingId = null;
function openUserDialog(user, lockSchoolId = null) {
  editingId = user ? user.id : null;
  $("u-role-label").hidden = !user; // a new user here is always the school admin or accounting admin
  // A user stays in the system their school registered for.
  const product = user && school(user.schoolId).product;
  $("u-school").replaceChildren(...state.schools.filter((s) => !user || s.product === product).map((s) => el("option", { value: s.id }, s.name)));
  if (user) $("u-role").replaceChildren(...[...new Set([ADMIN_ROLE[product], user.role])].map((r) => el("option", {}, r)));
  $("u-name").value = user ? user.name : "";
  $("u-email").value = user ? user.email : "";
  $("u-school").value = String(user ? user.schoolId : lockSchoolId ?? state.schools[0].id);
  // Opened from a school's own page, a new school admin goes to that school only.
  const locked = !user && lockSchoolId != null;
  $("u-school").disabled = locked;
  $("u-school-hint").hidden = !locked;
  if (user) $("u-role").value = user.role;
  titleUserDialog();
  $("user-error").textContent = "";
  $("user-dialog").showModal();
  $("u-name").focus();
}

const newAdminRole = () => ADMIN_ROLE[school(Number($("u-school").value)).product];
function titleUserDialog() {
  const add = `Add ${newAdminRole().toLowerCase()}`;
  $("user-title").textContent = editingId ? "Edit user" : add;
  $("user-submit").textContent = editingId ? "Save changes" : add;
}
$("u-school").addEventListener("change", titleUserDialog);

// Run an API change, then reload everything so the screen always shows what is saved in the database.
async function commit(action, fail) {
  try {
    await action();
    await loadAll();
    fillSchoolFilter();
    render();
    refreshBell();
    return true;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    fail(e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
    return false;
  }
}

$("user-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("u-name").value.trim();
  const email = $("u-email").value.trim();
  const schoolId = Number($("u-school").value);
  const role = editingId ? $("u-role").value : newAdminRole();
  const err = $("user-error");
  if (!name) { err.textContent = "Enter the user’s full name."; $("u-name").focus(); return; }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) && !/^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$/.test(email)) { err.textContent = "Enter an email address, or a username of 3 to 40 letters, numbers, dots, dashes or underscores."; $("u-email").focus(); return; }
  const body = { name, email, school: schoolId, role };
  let created;
  const ok = await commit(async () => {
    if (editingId) await api("PATCH", `/users/${editingId}/`, body);
    else created = await api("POST", "/users/", body);
  }, (m) => { err.textContent = m; });
  if (!ok) return;
  $("user-dialog").close();
  toast(editingId ? `Saved changes to ${name}` : `Added ${name}`);
  if (created) showCredentials({ title: `Log in details for ${name}`, user: created, password: created.temporary_password });
});

function showStrength() {
  $("s-health").dataset.level = $("s-pw-level").value = strength($("s-pw").value);
}
$("s-pw").addEventListener("input", showStrength);
$("add-school").addEventListener("click", () => {
  $("school-form").reset(); showStrength(); $("school-error").textContent = "";
  $("school-form").hidden = false; $("school-done").hidden = true;
  $("school-dialog").showModal();
  $("s-name").focus();
});
$("school-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("school-error");
  const val = (id) => $(id).value.trim();
  const fail = (id, message) => { err.textContent = message; $(id).focus(); };
  if (!val("s-name")) return fail("s-name", "Enter the school’s name.");
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(val("s-email"))) return fail("s-email", "Enter the school’s email address, like office@school.example.");
  if (!val("s-phone")) return fail("s-phone", "Enter the school’s telephone number.");
  if (!val("s-last")) return fail("s-last", "Enter the school admin’s last name.");
  if (!val("s-first")) return fail("s-first", "Enter the school admin’s first name.");
  if (!val("s-login")) return fail("s-login", "Enter the school admin’s email or username.");
  if ($("s-pw").value.length < 10) return fail("s-pw", "Use a password of at least 10 characters.");
  if ($("s-pw").value !== $("s-pw2").value) return fail("s-pw2", "The two passwords do not match. Type the same password in both boxes.");
  const name = val("s-name");
  const body = { name, plan: $("s-plan").value, email: val("s-email"), phone: val("s-phone"), first_name: val("s-first"), middle_name: val("s-middle"), last_name: val("s-last"), login: val("s-login"), password: $("s-pw").value };
  if (!(await commit(() => api("POST", "/schools/", body), (m) => { err.textContent = m; }))) return;
  render();
  $("school-form").reset();
  $("school-form").hidden = true;
  $("school-done").hidden = false;
  $("school-done-text").textContent = `${name} is ready. Its school admin logs in as ${body.login} with the password you typed, then chooses a new one.`;
});

/* ---------- actions ---------- */
const actionFailed = (m) => toast(m);
async function toggleUser(u) {
  const suspend = u.status !== "Suspended";
  if (await commit(() => api("PATCH", `/users/${u.id}/`, { status: suspend ? "Suspended" : "Active" }), actionFailed))
    toast(`${u.name} ${suspend ? "suspended" : "reactivated"}`);
}
async function removeUser(u) {
  if (!(await ask(`Remove ${u.name}?`, `${u.name} will lose access to ${school(u.schoolId).name}. This cannot be undone.`, "Remove user"))) return;
  if (await commit(() => api("DELETE", `/users/${u.id}/`), actionFailed)) toast(`${u.name} removed`);
}
let planTarget = null;
function openPlan(s) {
  planTarget = s;
  $("p-plan").value = s.plan;
  $("plan-error").textContent = "";
  $("plan-title").textContent = `Change plan for ${s.name}`;
  $("plan-dialog").showModal();
}
$("plan-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const s = planTarget;
  const plan = $("p-plan").value;
  if (plan === s.plan) { $("plan-dialog").close(); return; }
  if (await commit(() => api("PATCH", `/schools/${s.id}/`, { plan }), (m) => { $("plan-error").textContent = m; })) {
    $("plan-dialog").close();
    toast(`${s.name} is now on the ${plan} plan`);
  }
});
async function toggleSchool(s) {
  const suspend = s.status === "Active";
  if (suspend) {
    const n = usersOf(s.id).length;
    if (!(await ask(`Suspend ${s.name}?`, `${plural(n, "user")} will lose access until you reactivate the school.`, "Suspend school"))) return;
  }
  if (await commit(() => api("PATCH", `/schools/${s.id}/`, { status: suspend ? "Suspended" : "Active" }), actionFailed))
    toast(`${s.name} ${suspend ? "suspended" : "reactivated"}`);
}
$("add-user").addEventListener("click", () => {
  if (!state.schools.length) { toast("Add a school first, then add its school admin."); $("add-school").click(); return; }
  openUserDialog(null);
});

// Who is online changes by itself, so the user list reloads while it is on screen.
setInterval(async () => {
  if (current !== "users" || document.hidden || !me || $("rows").contains(document.activeElement)) return;
  try {
    state.users = (await api("GET", "/users/?live")).map((u) => ({ ...u, schoolId: u.school, last: toTime(u.last_active) }));
    renderUsers();
  } catch { /* the next tick tries again */ }
}, 30000);

/* ---------- filters ---------- */
$("f-role").append(...ROLES.map((r) => el("option", {}, r)));
$("filters").addEventListener("input", renderUsers);
$("filters").addEventListener("submit", (e) => e.preventDefault());
$("clear-filters").addEventListener("click", () => { $("q").value = ""; $("f-school").value = ""; $("f-role").value = ""; $("f-status").value = ""; renderUsers(); });
$("sch-q").addEventListener("input", renderSchools);
$("sch-status").addEventListener("input", renderSchools);
addEventListener("hashchange", () => show(location.hash.slice(1)));

$("signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } catch { /* the cookies are cleared server-side or already expired */ }
  location.href = "index.html";
});

function fillSchoolFilter() {
  const keep = $("f-school").value;
  $("f-school").replaceChildren(el("option", { value: "" }, "All schools"), ...state.schools.map((s) => el("option", { value: s.id }, s.name)));
  $("f-school").value = keep;
}

// Start-up: the page stays hidden until the API confirms a super admin session.
(async () => {
  try {
    me = await api("GET", "/auth/me/");
    if (!me.is_super_admin) return location.replace(homeFor(me));
    await loadAll();
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    document.body.hidden = false;
    $("load-error").textContent = "Could not load the dashboard. Check the server is running, then reload.";
    $("load-error").hidden = false;
    return;
  }
  fillSchoolFilter();
  document.body.hidden = false;
  show(location.hash.slice(1));
  refreshBell = bell();
})();


/* ---------- reset password ---------- */
async function resetPassword(u) {
  if (!(await ask(`Reset password for ${u.name}?`, `${u.name} is signed out everywhere. You get a new random password to send them, and they choose their own at their next log in.`, "Reset password"))) return;
  let password;
  if (await commit(async () => { ({ temporary_password: password } = await api("POST", `/users/${u.id}/password/`)); }, actionFailed))
    showCredentials({ title: `New password for ${u.name}`, user: u, password });
}


/* ---------- account requests ---------- */
let refreshBell = () => {};
/** New clients of both systems. What the bell finds also shows on the page that is open. */
const bell = () => startBell({
  word: "notice",
  waiting: (n) => `${plural(n, "notice")} for you`,
  load: async () => {
    const [requests, schools] = await Promise.all([api("GET", "/signup-requests/"), api("GET", "/schools/")]);
    const found = requests.map(asRequest), watch = (reqs, list) => JSON.stringify([reqs.map((r) => r.id), list.map((s) => [s.id, s.plan, s.status, s.unseen, s.upgrade_requested_at])]);
    if (watch(found, schools) !== watch(state.requests, state.schools)) {
      const newSchool = schools.some((s) => !school(s.id));
      state.requests = found;
      state.schools = schools;
      if (newSchool) await loadAll(); // its admin too
      if (current === "dashboard") renderDashboard();
      if (current === "schools") renderSchools();
    }
    const items = [
      ...found.map((r) => ({ id: r.id, name: r.school_name, line: SYSTEM[r.product], created_at: r.created_at })),
      ...schools.filter((s) => s.unseen).map((s) => ({ id: `school-${s.id}`, name: s.name, line: "New Trial, Accounting System", created_at: s.created_at })),
      ...schools.filter((s) => s.upgrade_requested_at).map((s) => ({ id: `school-${s.id}`, name: s.name, line: "Asks for the Standard plan", created_at: s.upgrade_requested_at })),
    ].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
    return { count: items.length, latest: items.slice(0, 5) };
  },
  open: async (id) => {
    if (current !== "schools") { history.pushState(null, "", "#schools"); show("schools"); }
    const aSchool = String(id).startsWith("school-");
    const card = $(!id ? "requests" : aSchool ? id : `req-${id}`);
    card?.scrollIntoView({ block: "center" });
    if (id) card?.focus({ preventScroll: true });
    if (state.schools.some((s) => s.unseen) && (!id || aSchool)) {
      await commit(() => api("POST", "/schools/seen/"), actionFailed); // the rows keep their place
      refreshBell();
    }
  },
});
async function approveRequest(r) {
  const similar = r.similar_school ? ` Its name looks like ${r.similar_school}, which is already a client.` : "";
  if (!(await ask(`Approve ${r.school_name}?`, `${r.school_name} is added on the Trial plan, and ${r.name} becomes its ${ADMIN_ROLE[r.product]}, for the ${SYSTEM[r.product]} only. They log in right away with the password they chose.${similar}`, "Approve", "check"))) return;
  if (await commit(() => api("POST", `/signup-requests/${r.id}/approve/`), actionFailed)) toast(`${r.school_name} approved.`);
}
async function denyRequest(r) {
  if (!(await ask(`Deny ${r.school_name}?`, `The application is deleted. Nothing about ${r.school_name} or ${r.name} is kept, and they cannot log in.`, "Deny application", "x"))) return;
  if (await commit(() => api("DELETE", `/signup-requests/${r.id}/`), actionFailed)) toast("Application denied and deleted.");
}
