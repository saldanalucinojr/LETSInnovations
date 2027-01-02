// Super admin dashboard. All data comes from /api/v1/; the API decides who may see it, this page only shows what it is given.
import { ZONE, now, today } from "./time.js";
import { api, apiFile, ApiError } from "./api.js";
import { save } from "./export.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { lockDialog } from "./dialogs.js";
import { resetPasswordDialog, showCredentials, TOO_SHORT } from "./credentials.js";
import { startBell } from "./notifications.js";
import { bars, icon, shares, statCards, withIcon } from "./charts.js";
import { renderAnnouncements, startAnnouncements } from "./admin-announcements.js";
import { databaseWarnings, renderReports, startReports } from "./admin-reports.js";
import { renderVisitors } from "./admin-visitors.js";
import { strength } from "./strength.js";
import { addRetype, NO_MATCH } from "./password-eye.js";

const ADMIN_ROLE = { SIS: "School admin", Accounting: "Accounting admin" }; // the first user of a client, by the system it registered for
const SYSTEM = { SIS: "School Information System", Accounting: "Accounting System" };
const PLANS = { SIS: ["Trial", "Basic", "Standard"], Accounting: ["Trial", "Starter", "Standard"] }; // what a school of each system can be on
const ALL_PLANS = ["Trial", "Starter", "Basic", "Standard"];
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
  school: { title: "School", sub: "", icon: "school", own: true }, // one school's page, #school/12
  users: { title: "User Management", sub: "Manage users across all schools", icon: "users" },
  billing: { title: "Subscription & Billing", sub: "Plans, payments, renewals and subscription status", icon: "wallet" },
  plans: { title: "Plans & Pricing", sub: "Prices and what each plan includes", icon: "tag" },
  reports: { title: "Platform Reports", sub: "Schools, users, database and system analytics", icon: "chart" },
  announcements: { title: "Announcements", sub: "Platform-wide notifications and announcements", icon: "bell" },
  roles: { title: "Roles & Permissions", sub: "Manage platform-level access and permissions", icon: "shield" },
  monitoring: { title: "System Monitoring", sub: "System health, errors and activity logs", icon: "pulse" },
  settings: { title: "Platform Settings", sub: "Global configuration and system settings", icon: "gear", soon: "Platform settings are not built yet. Configuration still lives in the server environment.", go: ["dashboard", "Back to the dashboard"] },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me = null;
let current = "dashboard";
let arg = ""; // what follows the page's name in the address: a tab of the school list, or a school's id
let state = { schools: [], trash: [], users: [], log: [], requests: [] };

const toTime = (iso) => (iso ? Date.parse(iso) : null);
const asRequest = (r) => ({ ...r, t: toTime(r.created_at) });
async function loadAll() {
  const [schools, users, log, requests] = await Promise.all([api("GET", "/schools/"), api("GET", "/users/"), api("GET", "/activity/"), api("GET", "/signup-requests/")]);
  state = {
    schools: schools.filter((s) => !s.deleted_at),
    trash: schools.filter((s) => s.deleted_at),
    users: users.map((u) => ({ ...u, schoolId: u.school, last: toTime(u.last_active) })),
    log: log.map((e) => ({ t: toTime(e.created_at), text: e.text })),
    requests: requests.map(asRequest),
  };
}

const school = (id) => state.schools.find((s) => s.id === id) ?? state.trash.find((s) => s.id === id);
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
  return el("a", { class: "nav-item", href: `#${name}`, "aria-current": (current === "school" ? "schools" : current) === name ? "page" : null },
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
  $("add-school").hidden = current !== "schools" || arg !== ""; // schools of the Accounting System register themselves
  $("add-user").hidden = current !== "users";
  $("add-announcement").hidden = current !== "announcements";
  document.title = `${v.title} — Super admin`;
}
function show(address) {
  let name;
  [name, arg = ""] = address.split("/");
  if (!VIEWS[name] || (name === "school" && !school(Number(arg)))) [name, arg] = name === "school" ? ["schools", ""] : ["dashboard", ""];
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
    { icon: "wallet", tone: 3, label: "Paid plans", value: String(sc.filter((x) => x.plan !== "Trial").length), caption: `${plural(sc.filter((x) => x.plan === "Trial").length, "client")} on Trial` },
    { icon: "clipboard", tone: 4, label: "Applications", value: String(state.requests.length), caption: state.requests.length ? "Waiting for your answer" : "Nothing waiting" },
  ]);
  renderVisitors();
  $("pending-note").hidden = !state.requests.length;
  $("pending-text").textContent = `${plural(state.requests.length, "client")} applied and waiting for approval.`;
  bars($("chart-main"), sc.map((s) => ({ label: s.name, value: usersOf(s.id).length })), (n) => plural(n, "user"));
  shares($("chart-side"), ALL_PLANS.map((p) => ({ label: p, value: sc.filter((s) => s.plan === p).length })), (n) => plural(n, "client"), { bars: false });
  $("activity").replaceChildren(...(state.log.length ? state.log.slice(0, 6).map((e) => el("li", {}, el("span", {}, e.text), el("time", {}, ago(e.t)))) : [el("li", {}, "No activity yet.")]));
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

const TABS = { "": "SIS", accounting: "Accounting", trash: null };
const listOf = (s) => (s.deleted_at ? "#schools/trash" : s.product === "Accounting" ? "#schools/accounting" : "#schools");
function renderSchools() {
  if (!(arg in TABS)) arg = "";
  renderRequests();
  const trash = arg === "trash", all = trash ? state.trash : state.schools.filter((s) => s.product === TABS[arg]);
  $("sch-tabs").replaceChildren(...Object.entries(TABS).map(([tab, product]) => el("button", { type: "button", "aria-pressed": String(tab === arg), onclick: () => { location.hash = tab ? `schools/${tab}` : "schools"; } },
    `${product ? SYSTEM[product] : "Trash"} (${product ? state.schools.filter((s) => s.product === product).length : state.trash.length})`)));
  $("open-restore").hidden = $("trash-note").hidden = !trash;
  $("sch-status").closest("label").hidden = trash;
  const q = $("sch-q").value.trim().toLowerCase();
  const status = trash ? "" : $("sch-status").value;
  const rows = all.filter((s) => (!q || s.name.toLowerCase().includes(q) || (s.email || "").toLowerCase().includes(q)) && (!status || s.status === status));
  $("sch-rows").replaceChildren(...rows.map((s) => {
    const admin = adminOf(s.id);
    const susp = s.status === "Suspended";
    return el("tr", { id: `school-${s.id}`, tabindex: "-1" },
      el("td", {}, el("span", { class: "u-name" }, el("a", { href: `#school/${s.id}` }, s.name), trash ? el("span", { class: "tag" }, SYSTEM[s.product]) : "", s.unseen ? el("span", { class: "tag" }, "New") : ""), el("span", { class: "u-email" }, [s.email, s.phone].filter(Boolean).join(", ") || "No contact details")),
      el("td", { "data-label": "Plan" }, planText(s), s.upgrade_requested_at ? el("span", { class: "tag" }, "Asks for Standard") : ""),
      el("td", { "data-label": "Status" }, trash ? `In the Trash since ${day(s.deleted_at)}` : el("span", { class: `status status-${s.status}` }, s.status)),
      el("td", { class: "num", "data-label": "Users" }, trash ? "Locked out" : String(usersOf(s.id).length)),
      el("td", { "data-label": "Admin" }, trash ? "" : admin ? admin.email : "None yet"),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
        el("a", { class: "btn btn-outline btn-sm", href: `#school/${s.id}`, "aria-label": `Open ${s.name}` }, "Details"),
        ...(trash ? [el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Restore ${s.name}`, onclick: () => untrash(s) }, "Restore")] : [
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Add ${ADMIN_ROLE[s.product].toLowerCase()} to ${s.name}`, onclick: () => openUserDialog(null, s.id) }, "Add admin"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Change plan for ${s.name}`, onclick: () => openPlan(s) }, "Change plan"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `${susp ? "Reactivate" : "Suspend"} ${s.name}`, onclick: () => toggleSchool(s) }, susp ? "Reactivate" : "Suspend"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Move to Trash: ${s.name}`, onclick: () => trashSchool(s) }, "Move to Trash")]))));
  }));
  $("sch-empty").hidden = rows.length > 0;
  $("sch-empty-text").textContent = q || status ? "No schools match these filters." : trash ? "The Trash is empty." : arg ? "No schools use the Accounting System yet." : "No schools yet. Approve an application or select Add school.";
}

/* one school's page */
const day = (iso) => new Date(iso).toLocaleDateString("en-PH", { dateStyle: "medium", timeZone: ZONE });
const BACKUP_DAYS = 30;
let logoUrl = "", logoOf = null;
async function drawLogo(s) {
  const box = $("sch-logo");
  if (logoOf !== s.id) { logoOf = s.id; box.replaceChildren(icon("school", 40)); }
  const blob = await apiFile(`/schools/${s.id}/logo/`).catch(() => null);
  if (logoOf !== s.id) return; // another school was opened meanwhile
  URL.revokeObjectURL(logoUrl);
  logoUrl = blob?.size ? URL.createObjectURL(blob) : "";
  box.replaceChildren(logoUrl ? el("img", { src: logoUrl, alt: `Logo of ${s.name}` }) : icon("school", 40));
}
function renderSchool() {
  const s = school(Number(arg));
  if (!s) { location.hash = "schools"; return; }
  const trashed = !!s.deleted_at;
  $("title").textContent = s.name;
  $("subtitle").textContent = SYSTEM[s.product];
  document.title = `${s.name} — Super admin`;
  $("sch-back").href = listOf(s);
  $("sch-trashed").hidden = !trashed;
  if (trashed) $("sch-trashed").replaceChildren(`In the Trash since ${day(s.deleted_at)}. Nobody of this school can log in. `, el("button", { class: "btn btn-sm", type: "button", onclick: () => untrash(s) }, "Restore school"));
  $("sch-edit-actions").replaceChildren(...(trashed ? [] : [
    el("label", { class: "btn btn-outline btn-sm sch-file" }, "Change logo", el("input", { type: "file", accept: "image/png,image/jpeg", onchange: (e) => changeLogo(s, e.target) })),
    el("button", { class: "btn btn-sm", type: "button", onclick: () => openEdit(s) }, "Edit details")]));
  $("sch-kv").replaceChildren(...[["Email", s.email], ["Telephone", s.phone], ["TIN", s.tin], ["Address", [s.address, s.barangay, s.city, s.province].filter(Boolean).join(", ")], ["Plan", planText(s)],
    ["Status", trashed ? "In the Trash" : s.status], ["Client since", day(s.created_at)]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v || "None")]));
  drawLogo(s);

  const users = usersOf(s.id);
  $("sch-users").hidden = trashed;
  $("su-note").textContent = plural(users.length, "user");
  $("su-add").textContent = `Add ${ADMIN_ROLE[s.product].toLowerCase()}`;
  $("su-add").onclick = () => openUserDialog(null, s.id);
  $("su-rows").replaceChildren(...users.map((u) => userRow(u, false)));
  $("su-empty").hidden = users.length > 0;

  const age = s.backed_up_at ? (now() - toTime(s.backed_up_at)) / 86400000 : Infinity;
  $("sb-last").textContent = !s.backed_up_at ? "No backup was downloaded yet." : `Last backup: ${day(s.backed_up_at)} (${ago(toTime(s.backed_up_at)).toLowerCase()}).${age > BACKUP_DAYS ? " It is more than 30 days old. Download a new one." : ""}`;
  $("sb-last").classList.toggle("old-backup", age > BACKUP_DAYS);
  $("sb-go").onclick = () => downloadBackup(s);

  const opens = trashed && now() >= toTime(s.erasable_at), fresh = trashed && !!s.backed_up_at && toTime(s.backed_up_at) >= toTime(s.deleted_at);
  $("sx-h").textContent = trashed ? "Delete forever" : "Move to Trash";
  $("sx-text").textContent = trashed ? "This erases the school, its users and every record. It cannot be undone, except by restoring the backup file you keep."
    : "Its users can no longer log in and its online forms close. Nothing is erased, and you can restore it at any time.";
  $("sx-steps").hidden = !trashed;
  if (trashed) $("sx-steps").replaceChildren(
    el("li", { class: opens ? "done" : null }, opens ? "Done: 30 days in the Trash" : `Opens on ${day(s.erasable_at)}, after 30 days in the Trash`),
    el("li", { class: fresh ? "done" : null }, fresh ? "Done: backup downloaded while in the Trash" : "Download a backup first. One made before the Trash does not count."));
  $("sx-go").textContent = trashed ? "Delete forever" : "Move to Trash";
  $("sx-go").disabled = trashed && !(opens && fresh);
  $("sx-go").onclick = () => (trashed ? eraseSchool(s) : trashSchool(s));
}

function renderUsers() {
  const q = $("q").value.trim().toLowerCase(), sid = $("f-school").value, role = $("f-role").value, status = $("f-status").value;
  const rows = state.users.filter((u) =>
    (!q || u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q)) && (!sid || String(u.schoolId) === sid) &&
    (!role || u.role === role) && (!status || effStatus(u) === status));
  $("rows").replaceChildren(...rows.map((u) => userRow(u)));
  const filtered = !!(q || sid || role || status);
  $("empty").hidden = rows.length > 0;
  $("empty-text").textContent = filtered ? "No users match these filters." : "No users yet. Add a school, then add its school admin.";
  $("clear-filters").hidden = !filtered;
}
function userRow(u, withSchool = true) {
    const st = effStatus(u);
    const lockedBySchool = school(u.schoolId)?.status === "Suspended";
    return el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, u.name), el("span", { class: "u-email" }, u.email)),
      withSchool ? el("td", { class: "col-school", "data-label": "School" }, school(u.schoolId)?.name ?? "") : "",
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
}

// Who holds an LRN, and releasing it. The server decides; releasing makes the student Inactive at that school.
async function findLrn() {
  const lrn = $("lrn-q").value.trim();
  $("lrn-error").textContent = ""; $("lrn-found").replaceChildren();
  if (!/^\d{12}$/.test(lrn)) { $("lrn-error").textContent = "Enter the 12 digits of the LRN."; $("lrn-q").focus(); return; }
  let found;
  try { found = await api("GET", `/student-lrns/?lrn=${lrn}`); }
  catch (e) { $("lrn-error").textContent = e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again."; return; }
  if (!found.length) return $("lrn-found").replaceChildren(el("p", {}, "No school has a student with this LRN."));
  $("lrn-found").replaceChildren(el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "Students with this LRN"),
    el("thead", {}, el("tr", {}, ...["Student", "School", "Status"].map((h) => el("th", { scope: "col" }, h)), el("th", { scope: "col" }, el("span", { class: "sr" }, "Actions")))),
    el("tbody", {}, ...found.map((s) => el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.login || "No log in")),
      el("td", { "data-label": "School" }, s.school_name, s.school_status === "Suspended" ? el("span", { class: "u-email" }, "Suspended school") : ""),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status === "Active" ? "Active" : "Suspended"}` }, s.status)),
      el("td", { class: "cell-actions" }, s.status === "Active" ? el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Release the LRN of ${s.name}`, onclick: () => releaseLrn(s) }, "Release LRN") : "")))))));
}
async function releaseLrn(s) {
  if (!(await ask(`Release the LRN of ${s.name}?`, `${s.name} becomes Inactive at ${s.school_name} and can no longer log in there. The school keeps the student's records. Another school can then add the student.`, "Release LRN"))) return;
  try { await api("POST", `/student-lrns/${s.id}/release/`); }
  catch (e) { $("lrn-error").textContent = e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again."; return; }
  toast(`The LRN of ${s.name} is free`);
  await Promise.all([findLrn(), loadAll().then(render).catch(() => {})]);
}
$("lrn-form").addEventListener("submit", (e) => { e.preventDefault(); findLrn(); });

function renderBilling() {
  const sc = state.schools;
  const n = (f) => sc.filter(f).length;
  statCards($("bill-stats"), [
    { icon: "wallet", tone: 3, label: "Paid plans", value: String(n((s) => s.plan !== "Trial")), caption: "Schools on Starter, Basic or Standard" },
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

const fillPlans = (select, product) => select.replaceChildren(...PLANS[product].map((p) => el("option", {}, p)));
fillPlans($("s-plan"), "SIS"); // schools of the Accounting System register themselves

/* ---------- plans and prices ---------- */
const pesos = (v) => `₱${Number(v).toLocaleString("en-US", { minimumFractionDigits: Number(v) % 1 ? 2 : 0 })}`;
const TRIAL_NOTE = { Accounting: "New schools start on a free 30-day Trial.", SIS: "New schools start on Trial, which has no last day." };
// The printer that comes with the Standard plan of both systems.
const printer = () => el("figure", { class: "price-kit" },
  el("img", { src: "img/epson-tm-t82x.png", width: "443", height: "433", alt: "Black Epson TM-T82X receipt printer" }),
  el("figcaption", {}, el("strong", {}, "Epson TM-T82X"), el("span", {}, "80mm thermal receipt printer, brand new"), el("span", {}, "USB + Serial and LAN (Ethernet)")));
async function renderPlans() {
  let prices;
  try {
    prices = await api("GET", "/plans/");
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    $("price-load").textContent = "Could not load the plans. Reload the page to try again.";
    return;
  }
  $("price-load").textContent = "";
  const on = (product, plan) => plural(state.schools.filter((s) => s.product === product && s.plan === plan).length, "school");
  $("price-body").replaceChildren(...["Accounting", "SIS"].map((product) => el("section", { class: "panel prices", "aria-labelledby": `price-${product}` },
    el("h2", { id: `price-${product}` }, SYSTEM[product]),
    el("p", { class: "panel-note" }, `${TRIAL_NOTE[product]} ${on(product, "Trial")} on it now.`),
    el("div", { class: "price-pair" }, ...prices.filter((p) => p.product === product).map((p) => el("article", { class: p.recommended ? "price best" : "price" },
      el("div", { class: "price-head" }, el("h3", {}, p.title), p.recommended ? el("span", { class: "tag new" }, "Recommended") : "",
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit plan ${p.title}`, onclick: () => openPrice(p) }, "Edit plan")),
      el("p", { class: "price-tag" }, el("strong", {}, pesos(p.price)), ` a ${p.period}`),
      Number(p.setup_fee) ? el("p", { class: "price-once" }, `Plus ${pesos(p.setup_fee)} once for hardware and setup`) : "",
      el("ul", {}, ...p.features.map((f) => el("li", {}, f))),
      p.plan === "Standard" ? printer() : "",
      el("p", { class: "price-on" }, `${on(product, p.plan)} on this plan`)))))));
}

let priceTarget = null;
function openPrice(p) {
  priceTarget = p;
  const f = $("price-form").elements;
  for (const k of ["title", "price", "period", "setup_fee"]) f[k].value = k === "price" || k === "setup_fee" ? String(Number(p[k])) : p[k];
  f.features.value = p.features.join("\n");
  f.recommended.checked = p.recommended;
  $("price-title").textContent = `Edit ${p.title}`;
  $("price-error").textContent = "";
  $("price-dialog").showModal();
}
$("price-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target.elements, err = $("price-error");
  const amount = (input) => input.value.replace(/[₱,\s]/g, "");
  const body = { title: f.title.value.trim(), price: amount(f.price), period: f.period.value, setup_fee: amount(f.setup_fee) || "0",
    recommended: f.recommended.checked, features: f.features.value.split("\n").map((x) => x.trim()).filter(Boolean) };
  const wrong = (input, text) => { err.textContent = text; input.focus(); };
  if (!body.title) return wrong(f.title, "Enter the name of the plan.");
  if (!/^\d{1,8}(\.\d{1,2})?$/.test(body.price) || !Number(body.price)) return wrong(f.price, "Enter the price, like 2500.");
  if (!/^\d{1,8}(\.\d{1,2})?$/.test(body.setup_fee)) return wrong(f.setup_fee, "Enter the setup payment, like 14000, or 0.");
  if (!body.features.length) return wrong(f.features, "Write at least one thing the plan includes.");
  if (body.features.length > 20 || body.features.some((x) => x.length > 120)) return wrong(f.features, "Write up to 20 lines, each up to 120 characters.");
  err.textContent = "";
  if (!(await commit(() => api("PATCH", `/plans/${priceTarget.id}/`, body), (m) => { err.textContent = m; }))) return;
  $("price-dialog").close();
  toast(`${body.title} saved`);
});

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
  dashboard: renderDashboard, schools: renderSchools, school: renderSchool, users: renderUsers, billing: renderBilling, roles: renderRoles, monitoring: renderMonitoring, profile: renderProfile,
  reports: () => renderReports(arg), plans: renderPlans, announcements: renderAnnouncements, settings: renderSoon,
};

/* ---------- dialogs ---------- */
["user-dialog", "school-dialog", "plan-dialog", "price-dialog", "confirm-dialog", "edit-dialog", "pass-dialog", "restore-dialog"].forEach((id) => lockDialog($(id)));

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

const passwordAgain = addRetype($("u-pw"));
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
  $("u-pw").value = passwordAgain.value = "";
  $("u-pw-label").hidden = passwordAgain.closest("label").hidden = !!user; // Reset password changes it later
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
  if (!editingId && $("u-pw").value.length < 8) { err.textContent = TOO_SHORT; $("u-pw").focus(); return; }
  if (!editingId && $("u-pw").value !== passwordAgain.value) { err.textContent = NO_MATCH; passwordAgain.focus(); return; }
  const body = { name, email, school: schoolId, role };
  const ok = await commit(async () => {
    if (editingId) await api("PATCH", `/users/${editingId}/`, body);
    else await api("POST", "/users/", { ...body, password: $("u-pw").value });
  }, (m) => { err.textContent = m; });
  if (!ok) return;
  $("user-dialog").close();
  toast(editingId ? `Saved changes to ${name}` : `Added ${name}. They can log in now.`);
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
  if ($("s-pw").value.length < 8) return fail("s-pw", TOO_SHORT);
  if ($("s-pw").value !== $("s-pw2").value) return fail("s-pw2", NO_MATCH);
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
  fillPlans($("p-plan"), s.product);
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

/* ---------- one school: edit, logo, Trash, backup, restore ---------- */
const EDIT = { name: "e-name", email: "e-email", phone: "e-phone", tin: "e-tin", address: "e-address", barangay: "e-barangay", city: "e-city", province: "e-province", plan: "e-plan", status: "e-status", trial_ends_on: "e-trial" };
let editTarget = null;
const showTrialDay = () => { $("e-trial-label").hidden = !(editTarget.product === "Accounting" && editTarget.plan === "Trial" && $("e-plan").value === "Trial"); };
function openEdit(s) {
  editTarget = s;
  fillPlans($("e-plan"), s.product);
  for (const [field, id] of Object.entries(EDIT)) $(id).value = s[field] ?? "";
  showTrialDay();
  $("edit-title").textContent = `Edit ${s.name}`;
  $("edit-error").textContent = "";
  $("edit-dialog").showModal();
  $("e-name").focus();
}
$("e-plan").addEventListener("change", showTrialDay);
$("edit-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const s = editTarget, err = $("edit-error");
  // Only what changed is sent, so an old entry that would not pass today's checks does not stop the rest.
  const body = Object.fromEntries(Object.entries(EDIT).map(([f, id]) => [f, $(id).value.trim()]).filter(([f, v]) => v !== (s[f] ?? "")));
  if ($("e-trial-label").hidden) delete body.trial_ends_on;
  if (!Object.keys(body).length) return $("edit-dialog").close();
  for (const [f, word] of [["name", "Enter the school’s name."], ["email", "Enter the school’s email address."], ["trial_ends_on", "Choose the last day of the Trial."]])
    if (body[f] === "") { err.textContent = word; $(EDIT[f]).focus(); return; }
  if (!(await commit(() => api("PATCH", `/schools/${s.id}/`, body), (m) => { err.textContent = m; }))) return;
  $("edit-dialog").close();
  toast(`Saved changes to ${body.name ?? s.name}`);
});
async function changeLogo(s, input) {
  const form = new FormData();
  form.append("file", input.files[0]);
  if (await commit(() => api("POST", `/schools/${s.id}/logo/`, form), actionFailed)) toast(`Logo of ${s.name} changed`);
  input.value = ""; // the same file can be chosen again
}

async function trashSchool(s) {
  if (!(await ask(`Move ${s.name} to the Trash?`, `${plural(usersOf(s.id).length, "user")} will be locked out at once and its online forms close. Nothing is erased. You can restore the school at any time.`, "Move to Trash"))) return;
  if (await commit(() => api("POST", `/schools/${s.id}/trash/`), actionFailed)) toast(`${s.name} is in the Trash`);
}
async function untrash(s) {
  if (await commit(() => api("DELETE", `/schools/${s.id}/trash/`), actionFailed)) toast(`${s.name} is back. Its users can log in again.`);
}

/** Asks for the super admin's own password, and for a name when one must be typed. It stays open until run() works. */
let passRun = null;
function askPassword({ title, text, ok, danger = false, name, run }) {
  passRun = { run, name };
  $("pass-form").reset();
  $("pass-title").textContent = title;
  $("pass-text").textContent = text;
  $("pass-ok").textContent = ok;
  $("pass-ok").classList.toggle("btn-danger", danger);
  $("pass-name-label").hidden = !name;
  $("pass-name-is").textContent = name ?? "";
  $("pass-error").textContent = "";
  $("pass-dialog").showModal();
  $(name ? "pass-name" : "pass-pw").focus();
}
$("pass-dialog").addEventListener("close", () => $("pass-form").reset()); // the password does not stay in the page
$("pass-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("pass-error"), { run, name } = passRun;
  if (name && $("pass-name").value !== name) { err.textContent = "Type the school’s name exactly as shown."; $("pass-name").focus(); return; }
  if (!$("pass-pw").value) { err.textContent = "Enter your password."; $("pass-pw").focus(); return; }
  err.textContent = "";
  if (await commit(() => run($("pass-pw").value), (m) => { err.textContent = m; })) $("pass-dialog").close();
});
function downloadBackup(s) {
  askPassword({
    title: `Download a backup of ${s.name}?`, ok: "Download", text: "The file holds personal data and is not locked. Keep it private. The download is written in the activity log.",
    run: async (password) => {
      const zip = await apiFile(`/schools/${s.id}/backup/`, "POST", { password });
      save(zip, `${s.name.replace(/[^\p{L}\p{N} -]/gu, "")} backup ${today()}.zip`);
      toast("Backup downloaded");
    },
  });
}
function eraseSchool(s) {
  askPassword({
    title: `Delete ${s.name} forever?`, ok: "Delete forever", danger: true, name: s.name, text: "The school, its users and every record are erased. This cannot be undone. Check first that you still have the backup file and that it opens.",
    run: async (password) => {
      await api("POST", `/schools/${s.id}/erase/`, { name: s.name, password });
      history.replaceState(null, "", "#schools/trash");
      show("schools/trash");
      toast(`${s.name} was deleted forever`);
    },
  });
}

$("open-restore").addEventListener("click", () => { $("restore-form").reset(); $("restore-error").textContent = ""; $("restore-dialog").showModal(); });
$("restore-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("restore-error"), file = $("restore-file").files[0];
  if (!file) { err.textContent = "Choose the backup file."; return; }
  err.textContent = "";
  const form = new FormData();
  form.append("file", file);
  let done;
  if (!(await commit(async () => { done = await api("POST", "/schools/restore/", form); }, (m) => { err.textContent = m; }))) return;
  $("restore-dialog").close();
  location.hash = `school/${done.school.id}`;
  toast(`${done.school.name} is restored`);
  const renamed = done.renamed.length ? `\n\nThese usernames were taken meanwhile and changed: ${done.renamed.map((r) => `${r.name}: ${r.old} is now ${r.new}`).join("; ")}.` : "";
  if (done.admin_login) showCredentials({ title: `${done.school.name} is restored`, user: { email: done.admin_login }, password: done.temporary_password,
    note: `Send these to the school’s admin. The password is shown only now. Old passwords are not in a backup, so the admin resets the password of every other user.${renamed}` });
  else if (renamed) await ask(`${done.school.name} is restored`, renamed.trim(), "OK");
});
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
  startReports({ toast });
  startAnnouncements({ ask, toast, changed: () => loadAll().catch(() => {}) }); // the activity log has a new line
  document.body.hidden = false;
  show(location.hash.slice(1));
  refreshBell = bell();
})();


/* ---------- reset password ---------- */
const resetPassword = (u) => resetPasswordDialog(u.name, async (password, fail) => {
  const ok = await commit(() => api("POST", `/users/${u.id}/password/`, { password }), fail);
  if (ok) toast(`New password for ${u.name} saved`);
  return ok;
});


/* ---------- account requests ---------- */
let refreshBell = () => {};
let health = null; // { at, warnings }
/** The database changes slowly, so it is asked about once an hour. A failed check never hides the other notices. */
async function databaseNotices() {
  if (!health || now() - health.at > 3600e3) {
    try { health = { at: now(), warnings: databaseWarnings(await api("GET", "/platform-reports/database/health/")) }; } catch { return health?.warnings ?? []; }
  }
  return health.warnings;
}
/** New clients of both systems. What the bell finds also shows on the page that is open. */
const bell = () => startBell({
  word: "notice",
  notices: [], // the super admin writes them
  waiting: (n) => `${plural(n, "notice")} for you`,
  load: async () => {
    const [requests, every, warnings] = await Promise.all([api("GET", "/signup-requests/"), api("GET", "/schools/"), databaseNotices()]);
    const schools = every.filter((s) => !s.deleted_at);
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
    items.unshift(...warnings.map((w) => ({ id: "database", name: w.line, line: "Open the Database report" })));
    return { count: items.length, latest: items.slice(0, 5) };
  },
  open: async (id) => {
    if (id === "database") { location.hash = "reports/database"; return; }
    const aSchool = String(id).startsWith("school-");
    const list = aSchool ? listOf(school(Number(id.slice(7)))) : "#schools";
    if (current !== "schools" || (aSchool && location.hash !== list)) { history.pushState(null, "", list); show(list.slice(1)); }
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
