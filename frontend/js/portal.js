// Dashboards for Teacher, Registrar, Student and Parent. The API only returns this person's own records.
import { api, ApiError } from "./api.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { icon, statCards } from "./charts.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (v !== false && v != null) n.setAttribute(k, v);
  }
  n.append(...kids);
  return n;
};
const money = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const ROLES = ["Teacher", "Registrar", "Student", "Parent"];

const TITLES = {
  Teacher: ["Teacher dashboard", "Your classes and students"],
  Registrar: ["Registrar dashboard", "Student records and enrollment"],
  Student: ["My record", "Your school record and payments"],
  Parent: ["My children", "Your children's school records and payments"],
};

function payments(list) {
  const rows = list.map((p) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, p.receipt), el("span", { class: "u-email" }, when(p.created_at))),
    el("td", { "data-label": "Items" }, p.items.map((i) => i.description ? `${i.category} (${i.description})` : i.category).join(", ")),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}` }, p.status)),
    el("td", { class: "num", "data-label": "Amount" }, money(p.amount))));
  if (!rows.length) return el("p", { class: "read-note" }, "No payments yet.");
  return el("div", { class: "table-wrap" }, el("table", { class: "single" },
    el("caption", { class: "sr" }, "Payments"),
    el("thead", {}, el("tr", {}, ...["Receipt", "Items", "Status", "Amount"].map((h, i) => el("th", { scope: "col", class: i === 3 ? "num" : null }, h)))),
    el("tbody", {}, ...rows)));
}

function studentBlock(s) {
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "cap", tone: 1, label: "Grade", value: s.grade || "None", caption: `Student no. ${s.student_no}` },
    { icon: "wallet", tone: 3, label: "Total paid", value: money(s.total_paid), caption: `${s.payments.length} receipt${s.payments.length === 1 ? "" : "s"}` },
    { icon: "check", tone: 2, label: "Status", value: s.status, caption: "At your school" },
  ]);
  return el("section", { class: "panel", "aria-label": s.name }, el("div", { class: "panel-head" }, el("h2", {}, s.name)), stats, payments(s.payments));
}

function soon(role) {
  return el("section", { class: "panel soon-card" },
    el("h2", {}, `The ${role.toLowerCase()} dashboard is coming`),
    el("p", {}, `Your ${role.toLowerCase()} account is set up and you are signed in. This screen has nothing to show yet. Your school will tell you when it does.`));
}

async function render(me) {
  const [title, sub] = TITLES[me.role];
  $("title").textContent = title;
  $("subtitle").textContent = sub;
  document.title = `${title} — LETS Solution`;
  let content;
  if (me.role === "Student") {
    try { content = [studentBlock(await api("GET", "/portal/student/"))]; }
    catch (e) { if (e instanceof ApiError && e.status === 404) content = [el("p", { class: "demo-note" }, e.message)]; else throw e; }
  } else if (me.role === "Parent") {
    const kids = await api("GET", "/portal/children/");
    content = kids.length ? kids.map(studentBlock) : [el("p", { class: "demo-note" }, "No children are linked to your account yet. Ask your school office to link them.")];
  } else content = [soon(me.role)];
  $("content").replaceChildren(...content);
}

$("signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});

(async () => {
  try {
    const me = await api("GET", "/auth/me/");
    if (!ROLES.includes(me.role) || me.is_super_admin) return location.replace(homeFor(me));
    if (me.role === "Student") { await (await import("./student.js")).startStudent(me); document.body.hidden = false; return; }
    if (me.role === "Teacher") { await (await import("./teacher.js")).startTeacher(me); document.body.hidden = false; return; }
    $("school-tag").textContent = me.role;
    $("nav-list").replaceChildren(el("li", {}, el("a", { class: "nav-item", href: "#", "aria-current": "page" }, icon("grid", 22), el("span", { class: "nav-title" }, TITLES[me.role][0]))));
    $("nav-profile").replaceChildren(el("a", { class: "nav-item", href: "#", "aria-current": null }, icon("user", 22), el("span", { class: "nav-title" }, "My Profile")));
    $("signout").prepend(icon("logout", 22));
    await render(me);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    $("load-error").textContent = "Could not load your dashboard. Check the server is running, then reload.";
    $("load-error").hidden = false;
  }
  document.body.hidden = false;
})();
