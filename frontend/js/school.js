// School admin dashboard. The API only ever returns this school's data; this page never sends a school id.
import { api, ApiError } from "./api.js";
import { showSetupLink } from "./setup-link.js";
import { pie, statCards } from "./charts.js";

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

let me = null;
let state = { school: null, users: [], log: [] };
let roleFilter = ""; // "" = everyone

const toTime = (iso) => (iso ? Date.parse(iso) : null);
async function loadAll() {
  const [school, users, log] = await Promise.all([api("GET", "/school/"), api("GET", "/school/users/"), api("GET", "/school/activity/")]);
  state = { school, users: users.map((u) => ({ ...u, last: toTime(u.last_active) })), log: log.map((e) => ({ t: toTime(e.created_at), text: e.text })) };
}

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
  const item = (role, label, n) =>
    el("li", {}, el("button", { class: "school-btn", type: "button", "aria-current": roleFilter === role ? "true" : null, onclick: () => { roleFilter = role; $("f-role").value = role; render(); } },
      el("span", { class: "school-name" }, label), el("span", { class: "school-sub" }, plural(n, "user"))));
  $("role-list").replaceChildren(
    item("", "Everyone", state.users.length),
    ...ROLES.map((r) => item(r, r, state.users.filter((u) => u.role === r).length))
  );
}

function renderHead() {
  const s = state.school;
  $("title").textContent = s.name;
  $("subtitle").textContent = s.status === "Suspended" ? "This school is suspended. Contact LETS Solution to restore access." : `${s.plan} plan. Signed in as ${me.name}. You manage users for this school only.`;
}

function renderStats() {
  const n = state.users.length;
  const count = (st) => state.users.filter((u) => u.status === st).length;
  const pct = (x) => (n ? `${Math.round((x / n) * 100)}% of your users` : "No users yet");
  statCards($("stats"), [
    { icon: "users", tone: 1, label: "Users", value: String(n), caption: `${state.school.plan} plan` },
    { icon: "check", tone: 2, label: "Active", value: String(count("Active")), caption: pct(count("Active")) },
    { icon: "clock", tone: 3, label: "Invited", value: String(count("Invited")), caption: "Waiting for their first log in" },
    { icon: "ban", tone: 4, label: "Suspended", value: String(count("Suspended")), caption: pct(count("Suspended")) },
  ]);
  pie($("chart-side"), ROLES.map((r) => ({ label: r, value: state.users.filter((u) => u.role === r).length })));
}

function renderTable() {
  const q = $("q").value.trim().toLowerCase();
  const role = $("f-role").value;
  const status = $("f-status").value;
  const rows = state.users.filter((u) =>
    (!q || u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q)) && (!role || u.role === role) && (!status || u.status === status));
  $("rows").replaceChildren(...rows.map((u) => {
    const self = u.id === me.id;
    return el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, u.name + (self ? " (you)" : "")), el("span", { class: "u-email" }, u.email)),
      el("td", { "data-label": "Role" }, u.role),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${u.status}` }, u.status)),
      el("td", { "data-label": "Last active" }, ago(u.last)),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${u.name}`, onclick: () => openUserDialog(u) }, "Edit"),
        u.status === "Invited" ? el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Setup link for ${u.name}`, onclick: () => showSetupLink(`/school/users/${u.id}/setup-link/`, u, toast) }, "Setup link") : "",
        el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: self, title: self ? "You cannot suspend yourself" : null,
          "aria-label": `${u.status === "Suspended" ? "Reactivate" : "Suspend"} ${u.name}`, onclick: () => toggleUser(u) }, u.status === "Suspended" ? "Reactivate" : "Suspend"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: self, title: self ? "You cannot remove yourself" : null,
          "aria-label": `Remove ${u.name}`, onclick: () => removeUser(u) }, "Remove"))));
  }));
  const filtered = !!(q || role || status);
  $("empty").hidden = rows.length > 0;
  $("empty-text").textContent = filtered ? "No users match these filters." : "No users yet. Select Add user to invite the first one.";
  $("clear-filters").hidden = !filtered;
}

function renderLog() {
  $("activity").replaceChildren(...state.log.slice(0, 6).map((e) => el("li", {}, el("span", {}, e.text), el("time", {}, ago(e.t)))));
}

function render() { renderRail(); renderHead(); renderStats(); renderTable(); renderLog(); }

/* ---------- dialogs ---------- */
function bindDialog(d) {
  d.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => d.close()));
  d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
}
["user-dialog", "confirm-dialog"].forEach((id) => bindDialog($(id)));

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
    await loadAll();
    render();
    return true;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) { location.replace("index.html"); return false; }
    fail(e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
    return false;
  }
}

let editingId = null;
function openUserDialog(user) {
  editingId = user ? user.id : null;
  $("user-title").textContent = user ? "Edit user" : "Add user";
  $("user-submit").textContent = user ? "Save changes" : "Add user";
  // New staff can be any role except School admin; only the super admin adds school admins.
  $("u-role").replaceChildren(...ROLES.filter((r) => user || r !== "School admin").map((r) => el("option", {}, r)));
  $("u-name").value = user ? user.name : "";
  $("u-email").value = user ? user.email : "";
  $("u-role").value = user ? user.role : "Accountant";
  $("u-role").disabled = !!user && user.id === me.id; // you cannot change your own role
  $("user-error").textContent = "";
  $("user-dialog").showModal();
  $("u-name").focus();
}

$("user-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("u-name").value.trim();
  const email = $("u-email").value.trim();
  const err = $("user-error");
  if (!name) { err.textContent = "Enter the user’s full name."; $("u-name").focus(); return; }
  if (!$("u-email").checkValidity() || !email) { err.textContent = "Enter a valid email address, like name@school.example."; $("u-email").focus(); return; }
  const body = { name, email };
  if (!$("u-role").disabled) body.role = $("u-role").value;
  let created;
  const ok = await commit(async () => {
    if (editingId) await api("PATCH", `/school/users/${editingId}/`, body);
    else created = await api("POST", "/school/users/", body);
  }, (m) => { err.textContent = m; });
  if (!ok) return;
  $("user-dialog").close();
  toast(editingId ? `Saved changes to ${name}` : `Added ${name}. Status is Invited.`);
  if (created) showSetupLink(`/school/users/${created.id}/setup-link/`, created, toast);
});
$("add-user").addEventListener("click", () => openUserDialog(null));

/* ---------- actions ---------- */
const actionFailed = (m) => toast(m);
async function toggleUser(u) {
  const suspend = u.status !== "Suspended";
  if (await commit(() => api("PATCH", `/school/users/${u.id}/`, { status: suspend ? "Suspended" : "Active" }), actionFailed))
    toast(`${u.name} ${suspend ? "suspended" : "reactivated"}`);
}
async function removeUser(u) {
  if (!(await ask(`Remove ${u.name}?`, `${u.name} will lose access to ${state.school.name}. This cannot be undone.`, "Remove user"))) return;
  if (await commit(() => api("DELETE", `/school/users/${u.id}/`), actionFailed)) toast(`${u.name} removed`);
}

/* ---------- filters ---------- */
$("f-role").append(...ROLES.map((r) => el("option", {}, r)));
$("filters").addEventListener("input", () => { roleFilter = $("f-role").value; render(); });
$("filters").addEventListener("submit", (e) => e.preventDefault());
$("clear-filters").addEventListener("click", () => { $("q").value = ""; $("f-role").value = ""; $("f-status").value = ""; roleFilter = ""; render(); });

$("signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});

// Start-up: the page stays hidden until the API confirms a school admin session.
(async () => {
  try {
    me = await api("GET", "/auth/me/");
    if (me.is_super_admin) return location.replace("admin.html");
    if (me.role === "Cashier") return location.replace("cashier.html");
    if (me.role !== "School admin") throw new ApiError(403, null);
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
