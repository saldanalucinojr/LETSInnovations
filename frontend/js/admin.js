// Super admin dashboard. All data comes from /api/v1/; the API decides who may see it, this page only shows what it is given.
import { api, ApiError } from "./api.js";
import "./guard.js";
import { lockDialog } from "./dialogs.js";
import { showCredentials } from "./credentials.js";
import { bars, pie, statCards } from "./charts.js";

const ROLES = ["School admin", "Accountant", "Registrar", "Cashier"];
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

let state = { schools: [], users: [], log: [], requests: [] };
let selected = "all"; // "all" or a school id

const toTime = (iso) => (iso ? Date.parse(iso) : null);
async function loadAll() {
  const [schools, users, log, requests] = await Promise.all([api("GET", "/schools/"), api("GET", "/users/"), api("GET", "/activity/"), api("GET", "/signup-requests/")]);
  state = {
    schools,
    users: users.map((u) => ({ ...u, schoolId: u.school, last: toTime(u.last_active) })),
    log: log.map((e) => ({ t: toTime(e.created_at), text: e.text })),
    requests: requests.map((r) => ({ ...r, t: toTime(r.created_at) })),
  };
  if (selected !== "all" && !state.schools.some((s) => s.id === selected)) selected = "all";
}

const school = (id) => state.schools.find((s) => s.id === id);
const effStatus = (u) => (school(u.schoolId)?.status === "Suspended" ? "Suspended" : u.status);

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

/* ---------- render ---------- */
function renderRail() {
  const item = (id, name, sub, badge) =>
    el("li", {}, el("button", { class: "school-btn", type: "button", "aria-current": selected === id ? "true" : null, onclick: () => { selected = id; render(); } },
      el("span", { class: "school-name" }, name),
      badge ? el("span", { class: "badge-sm" }, badge) : "",
      el("span", { class: "school-sub" }, sub)));
  $("school-list").replaceChildren(
    item("all", "All schools", `${plural(state.users.length, "user")} in ${plural(state.schools.length, "school")}`),
    ...state.schools.map((s) => item(s.id, s.name, `${plural(state.users.filter((u) => u.schoolId === s.id).length, "user")}, ${s.plan} plan`, s.status === "Suspended" ? "Suspended" : s.plan === "Trial" ? "Trial" : ""))
  );
}

function scopedUsers() { return selected === "all" ? state.users : state.users.filter((u) => u.schoolId === selected); }

function renderHead() {
  const s = selected === "all" ? null : school(selected);
  $("title").textContent = s ? s.name : "All schools";
  if (s) {
    const admin = state.users.find((u) => u.schoolId === s.id && u.role === "School admin");
    $("subtitle").textContent = `${s.plan} plan.${s.email ? ` ${s.email}.` : ""} ${admin ? `School admin: ${admin.email}.` : "No school admin yet."} ${s.status === "Suspended" ? "Suspended: no one from this school can log in." : ""}`.trim();
  } else {
    $("subtitle").textContent = "Every school and every user on the School Information System.";
  }
  $("toggle-school").hidden = $("change-plan").hidden = !s;
  if (s) $("toggle-school").textContent = s.status === "Suspended" ? "Reactivate school" : "Suspend school";
}

function renderStats() {
  const us = scopedUsers();
  const count = (st) => us.filter((u) => effStatus(u) === st).length;
  const pct = (n) => (us.length ? `${Math.round((n / us.length) * 100)}% of ${selected === "all" ? "all users" : "this school"}` : "No users yet");
  const s = selected === "all" ? null : school(selected);
  statCards($("stats"), selected === "all" ? [
    { icon: "school", tone: 1, label: "Schools", value: String(state.schools.length), caption: `${state.schools.filter((x) => x.status === "Active").length} active, ${state.schools.filter((x) => x.status === "Suspended").length} suspended` },
    { icon: "users", tone: 2, label: "Users", value: String(us.length), caption: `Across ${plural(state.schools.length, "school")}` },
    { icon: "check", tone: 3, label: "Active users", value: String(count("Active")), caption: pct(count("Active")) },
    { icon: "ban", tone: 4, label: "Suspended users", value: String(count("Suspended")), caption: "Includes users at suspended schools" },
  ] : [
    { icon: "users", tone: 1, label: "Users", value: String(us.length), caption: `${s.plan} plan` },
    { icon: "check", tone: 2, label: "Active", value: String(count("Active")), caption: pct(count("Active")) },
    { icon: "clock", tone: 3, label: "Invited", value: String(count("Invited")), caption: "Waiting for their first log in" },
    { icon: "ban", tone: 4, label: "Suspended", value: String(count("Suspended")), caption: s.status === "Suspended" ? "The whole school is suspended" : pct(count("Suspended")) },
  ]);
}

function renderCharts() {
  bars($("chart-main"), state.schools.map((s) => ({ label: s.name, value: state.users.filter((u) => u.schoolId === s.id).length, current: s.id === selected })), (n) => plural(n, "user"));
  $("c2-note").textContent = selected === "all" ? "All schools" : school(selected).name;
  pie($("chart-side"), ROLES.map((r) => ({ label: r, value: scopedUsers().filter((u) => u.role === r).length })));
}

function filters() { return { q: $("q").value.trim().toLowerCase(), role: $("f-role").value, status: $("f-status").value }; }

function renderTable() {
  const f = filters();
  const rows = scopedUsers().filter((u) =>
    (!f.q || u.name.toLowerCase().includes(f.q) || u.email.toLowerCase().includes(f.q)) &&
    (!f.role || u.role === f.role) && (!f.status || effStatus(u) === f.status));
  $("users").classList.toggle("single", selected !== "all");
  $("rows").replaceChildren(...rows.map((u) => {
    const st = effStatus(u);
    const lockedBySchool = school(u.schoolId)?.status === "Suspended";
    return el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, u.name), el("span", { class: "u-email" }, u.email)),
      el("td", { class: "col-school", "data-label": "School" }, school(u.schoolId)?.name ?? ""),
      el("td", { "data-label": "Role" }, u.role),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${st}` }, st)),
      el("td", { "data-label": "Last active" }, ago(u.last)),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${u.name}`, onclick: () => openUserDialog(u) }, "Edit"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Reset password for ${u.name}`, onclick: () => resetPassword(u) }, "Reset password"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: lockedBySchool, title: lockedBySchool ? "Reactivate the school first" : null,
          "aria-label": `${u.status === "Suspended" ? "Reactivate" : "Suspend"} ${u.name}`, onclick: () => toggleUser(u) }, u.status === "Suspended" ? "Reactivate" : "Suspend"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Remove ${u.name}`, onclick: () => removeUser(u) }, "Remove"))));
  }));
  const filtered = !!(f.q || f.role || f.status);
  $("empty").hidden = rows.length > 0;
  $("empty-text").textContent = filtered ? "No users match these filters." : "This school has no users yet. Select the + button to add its school admin.";
  $("clear-filters").hidden = !filtered;
}

function renderLog() {
  $("activity").replaceChildren(...state.log.slice(0, 6).map((e) => el("li", {}, el("span", {}, e.text), el("time", {}, ago(e.t)))));
}

function renderRequests() {
  const list = state.requests;
  $("requests").hidden = !list.length;
  $("req-note").textContent = `${plural(list.length, "application")} waiting`;
  $("req-list").replaceChildren(...list.map((r) =>
    el("li", { class: "req" },
      el("div", { class: "req-who" }, el("strong", {}, r.school_name), el("span", {}, r.school_email), el("span", {}, r.school_phone)),
      el("div", { class: "req-school" }, r.name, el("span", {}, r.email), r.similar_school ? el("span", { class: "tag" }, `Looks like ${r.similar_school}`) : ""),
      el("time", {}, ago(r.t)),
      el("div", { class: "row-actions" },
        el("button", { class: "btn btn-sm", type: "button", "aria-label": `Approve ${r.school_name}`, onclick: () => approveRequest(r) }, "Approve"),
        el("button", { class: "btn btn-sm btn-outline", type: "button", "aria-label": `Deny ${r.school_name}`, onclick: () => denyRequest(r) }, "Deny")))));
}

function render() { renderRequests(); renderRail(); renderHead(); renderStats(); renderCharts(); renderTable(); renderLog(); }

/* ---------- dialogs ---------- */
["user-dialog", "school-dialog", "plan-dialog", "confirm-dialog"].forEach((id) => lockDialog($(id)));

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

let editingId = null;
function openUserDialog(user) {
  editingId = user ? user.id : null;
  $("user-title").textContent = user ? "Edit user" : "Add school admin";
  $("user-submit").textContent = user ? "Save changes" : "Add school admin";
  $("u-role-label").hidden = !user; // a new user here is always a school admin
  $("u-school").replaceChildren(...state.schools.map((s) => el("option", { value: s.id }, s.name)));
  $("u-role").replaceChildren(...ROLES.map((r) => el("option", {}, r)));
  $("u-name").value = user ? user.name : "";
  $("u-email").value = user ? user.email : "";
  $("u-school").value = String(user ? user.schoolId : selected === "all" ? state.schools[0].id : selected);
  // Opened from a school's own page, a new school admin goes to that school only.
  const locked = !user && selected !== "all";
  $("u-school").disabled = locked;
  $("u-school-hint").hidden = !locked;
  $("u-role").value = user ? user.role : "School admin";
  $("user-error").textContent = "";
  $("user-dialog").showModal();
  $("u-name").focus();
}

// Run an API change, then reload everything so the screen always shows what is saved in the database.
async function commit(action, fail) {
  try {
    await action();
    await loadAll();
    render();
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
  const role = editingId ? $("u-role").value : "School admin";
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

$("add-school").addEventListener("click", () => {
  $("s-name").value = ""; $("s-email").value = ""; $("s-plan").value = "Trial"; $("school-error").textContent = "";
  $("school-form").hidden = false; $("school-done").hidden = true;
  $("school-dialog").showModal();
  $("s-name").focus();
});
$("school-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("s-name").value.trim();
  const email = $("s-email").value.trim();
  const err = $("school-error");
  if (!name) { err.textContent = "Enter the school’s name."; $("s-name").focus(); return; }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { err.textContent = "Enter the school’s email address, like office@school.example."; $("s-email").focus(); return; }
  let created;
  const ok = await commit(async () => { created = await api("POST", "/schools/", { name, plan: $("s-plan").value, email }); }, (m) => { err.textContent = m; });
  if (!ok) return;
  selected = created.id;
  render();
  // The dialog stays open until the user closes it: it now offers the next step.
  $("school-form").hidden = true;
  $("school-done").hidden = false;
  $("school-done-text").textContent = `${name} is ready. It has no log ins yet. Add its school admin next.`;
  $("school-done-admin").focus();
});
$("school-done-admin").addEventListener("click", () => { $("school-dialog").close(); openUserDialog(null); });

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
$("change-plan").addEventListener("click", () => {
  $("p-plan").value = school(selected).plan;
  $("plan-error").textContent = "";
  $("plan-title").textContent = `Change plan for ${school(selected).name}`;
  $("plan-dialog").showModal();
});
$("plan-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const s = school(selected);
  const plan = $("p-plan").value;
  if (plan === s.plan) { $("plan-dialog").close(); return; }
  if (await commit(() => api("PATCH", `/schools/${s.id}/`, { plan }), (m) => { $("plan-error").textContent = m; })) {
    $("plan-dialog").close();
    toast(`${s.name} is now on the ${plan} plan`);
  }
});
$("toggle-school").addEventListener("click", async () => {
  const s = school(selected);
  const suspend = s.status === "Active";
  if (suspend) {
    const n = state.users.filter((u) => u.schoolId === s.id).length;
    if (!(await ask(`Suspend ${s.name}?`, `${plural(n, "user")} will lose access until you reactivate the school.`, "Suspend school"))) return;
  }
  if (await commit(() => api("PATCH", `/schools/${s.id}/`, { status: suspend ? "Suspended" : "Active" }), actionFailed))
    toast(`${s.name} ${suspend ? "suspended" : "reactivated"}`);
});
$("add-user").addEventListener("click", () => {
  if (!state.schools.length) { toast("Add a school first, then add its school admin."); $("add-school").click(); return; }
  openUserDialog(null);
});

/* ---------- filters ---------- */
$("f-role").append(...ROLES.map((r) => el("option", {}, r)));
$("filters").addEventListener("input", renderTable);
$("filters").addEventListener("submit", (e) => e.preventDefault());
$("clear-filters").addEventListener("click", () => { $("q").value = ""; $("f-role").value = ""; $("f-status").value = ""; renderTable(); });

$("signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } catch { /* the cookies are cleared server-side or already expired */ }
  location.href = "index.html";
});

// Start-up: the page stays hidden until the API confirms a super admin session.
(async () => {
  try {
    const me = await api("GET", "/auth/me/");
    if (!me.is_super_admin) return location.replace(me.role === "School admin" ? "school.html" : me.role === "Cashier" ? "cashier.html" : "index.html");
    await loadAll();
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    document.body.hidden = false;
    $("load-error").textContent = "Could not load the dashboard. Check the server is running, then reload.";
    $("load-error").hidden = false;
    return;
  }
  document.body.hidden = false;
  render();
})();


/* ---------- reset password ---------- */
async function resetPassword(u) {
  if (!(await ask(`Reset password for ${u.name}?`, `${u.name} is signed out everywhere. You get a new random password to send them, and they choose their own at their next log in.`, "Reset password"))) return;
  let password;
  if (await commit(async () => { ({ temporary_password: password } = await api("POST", `/users/${u.id}/password/`)); }, actionFailed))
    showCredentials({ title: `New password for ${u.name}`, user: u, password });
}


/* ---------- account requests ---------- */
async function approveRequest(r) {
  const similar = r.similar_school ? ` Its name looks like ${r.similar_school}, which is already a client.` : "";
  if (!(await ask(`Approve ${r.school_name}?`, `${r.school_name} is added on the Trial plan, and ${r.name} becomes its School admin. They log in right away with the password they chose.${similar}`, "Approve"))) return;
  if (await commit(() => api("POST", `/signup-requests/${r.id}/approve/`), actionFailed)) toast(`${r.school_name} approved.`);
}
async function denyRequest(r) {
  if (!(await ask(`Deny ${r.school_name}?`, `The application is deleted. Nothing about ${r.school_name} or ${r.name} is kept, and they cannot log in.`, "Deny application"))) return;
  if (await commit(() => api("DELETE", `/signup-requests/${r.id}/`), actionFailed)) toast("Application denied and deleted.");
}
