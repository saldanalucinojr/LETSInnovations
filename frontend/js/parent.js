// Parent dashboard. The API only returns the students linked to this parent's own account.
import { api } from "./api.js";
import { icon, statCards } from "./charts.js";
import { keepFresh, weekGrid } from "./timetable.js";
import { $, el, money, when, plural, kv, drawNav, soonCard, setHead, passwordLink } from "./portal-kit.js";
import { noticesPage, SCHOOL } from "./notices.js";
import { startBell } from "./notifications.js";
import { inOrder } from "./names.js";
import { detailsPanel } from "./student-details.js";

const VIEWS = {
  dashboard: { title: "Dashboard", sub: "Overview of children's school activities", icon: "grid" },
  children: { title: "My Children", sub: "View and switch between children's profiles", icon: "users" },
  performance: { title: "Academic Performance", sub: "View grades and report cards", icon: "cap", soon: "Academic Performance is not built yet. Your children's grades and report cards will appear here." },
  attendance: { title: "Attendance", sub: "Monitor attendance and absences", icon: "check", soon: "Attendance is not built yet. It will show the days your children were present or absent." },
  schedule: { title: "Class Schedule", sub: "View children's class schedules", icon: "calendar" },
  payments: { title: "Payments & Fees", sub: "View tuition balances and payment history", icon: "wallet" },
  announcements: { title: "Announcements", sub: "School news and important updates", icon: "bell" },
  notifications: { title: "Notifications", sub: "Receive school alerts and reminders", icon: "bell", soon: "Notifications are not built yet. Alerts and reminders from the school will appear here." },
  messages: { title: "Messages", sub: "Communicate with teachers and school staff", icon: "chat", soon: "Messages are not built yet. You will be able to write to teachers and school staff here." },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me, kids = [], tts = [], current = "dashboard", childId = null;
const posted = (c) => c.payments.filter((p) => p.status === "Posted");
const items = (p) => p.items.map((i) => i.description ? `${i.category} (${i.description})` : i.category).join(", ");
const totalPaid = () => kids.reduce((n, c) => n + Number(c.total_paid), 0);
const child = () => kids.find((c) => c.id === childId) ?? kids[0];

const noKids = () => [el("p", { class: "demo-note" }, "No children are linked to your account yet. Ask the school office to link them.")];

function dashboard() {
  if (!kids.length) return noKids();
  const stats = el("dl", { class: "stats" });
  const receipts = kids.reduce((n, c) => n + posted(c).length, 0);
  statCards(stats, [
    { icon: "users", tone: 2, label: "Children", value: String(kids.length), caption: me.school_name },
    { icon: "wallet", tone: 3, label: "Total paid", value: money(totalPaid()), caption: plural(receipts, "receipt") },
  ]);
  const cards = kids.map((c) => el("a", { class: "child-card", href: "#children", onclick: () => { childId = c.id; } },
    el("span", { class: "avatar", "aria-hidden": "true" }, inOrder(c.name).split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()),
    el("span", { class: "child-name" }, c.name), el("small", {}, `${c.grade || "No grade"}, ${c.status}`), el("strong", {}, money(c.total_paid))));
  const latest = kids.flatMap((c) => c.payments.map((p) => ({ ...p, child: c.name }))).sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 5);
  return [stats,
    el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your children")), el("div", { class: "child-grid" }, ...cards)),
    el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Latest payments"), el("a", { class: "panel-note", href: "#payments" }, "See all")),
      el("ul", { class: "mini-list" }, ...(latest.length ? latest.map((p) => el("li", {}, el("span", {}, p.child, el("small", {}, `${p.receipt}, ${when(p.created_at)}`)), el("span", { class: p.status === "Voided" ? "amt voided" : "amt" }, money(p.amount)))) : [el("li", {}, "No payments yet.")])))];
}

function childrenView() {
  if (!kids.length) return noKids();
  const c = child();
  const tabs = el("div", { class: "child-tabs", role: "group", "aria-label": "Choose a child" }, ...kids.map((k) =>
    el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-pressed": String(k.id === c.id), onclick: () => { childId = k.id; show(); } }, k.name)));
  return [kids.length > 1 ? tabs : "", el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, c.name)),
    kv([["LRN", c.student_no], ["Grade", c.grade], ["Status", c.status], ["School", me.school_name], ["Guardian on file", c.guardian_name], ["Guardian phone", c.guardian_phone], ["Total paid", money(c.total_paid)]]),
    el("p", { class: "read-note" }, "Wrong details? Tell the school office.")), detailsPanel(c)];
}

function scheduleView() {
  if (!kids.length) return noKids();
  const c = child();
  const t = tts.find((x) => x.student_id === c.id);
  const tabs = el("div", { class: "child-tabs", role: "group", "aria-label": "Choose a child" }, ...kids.map((k) =>
    el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-pressed": String(k.id === c.id), onclick: () => { childId = k.id; show(); } }, k.name)));
  return [kids.length > 1 ? tabs : "", t?.slots.length
    ? el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, `${c.name}, ${t.section}`), el("span", { class: "panel-note" }, plural(t.slots.length, "class period") + " a week")),
        weekGrid(t.slots, { line: (s) => s.teacher_name }),
        el("p", { class: "read-note" }, "When the school changes the timetable, this page updates by itself."))
    : el("section", { class: "panel soon-card" }, el("h2", {}, t?.section ? "No classes on the timetable yet" : `${c.name} is not in a section yet`),
        el("p", {}, t?.section ? "The school has not added classes for this section. They appear here as soon as it does." : "The school office puts each student in a section. The timetable appears here once it does."))];
}

function paymentsView() {
  if (!kids.length) return noKids();
  const rows = kids.flatMap((c) => c.payments.map((p) => ({ ...p, child: c.name }))).sort((a, b) => b.created_at.localeCompare(a.created_at));
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "wallet", tone: 3, label: "Total paid", value: money(totalPaid()), caption: "Receipts that are not voided" },
    { icon: "clipboard", tone: 2, label: "Receipts", value: String(kids.reduce((n, c) => n + posted(c).length, 0)), caption: `${rows.filter((p) => p.status === "Voided").length} voided` },
  ]);
  return [stats, rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "Payments"),
      el("thead", {}, el("tr", {}, ...["Receipt", "Child", "Items", "Status", "Amount"].map((h, i) => el("th", { scope: "col", class: i === 4 ? "num" : null }, h)))),
      el("tbody", {}, ...rows.map((p) => el("tr", {},
        el("td", {}, el("span", { class: "u-name" }, p.receipt), el("span", { class: "u-email" }, when(p.created_at))),
        el("td", { "data-label": "Child" }, p.child),
        el("td", { class: "items-cell", "data-label": "Items" }, items(p)),
        el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}`, title: p.void_reason || null }, p.status)),
        el("td", { class: "num", "data-label": "Amount" }, money(p.amount))))))) : el("p", { class: "read-note" }, "No payments yet. They appear here after the school office posts them."),
    el("p", { class: "read-note" }, "Balances and amounts due are not tracked yet. This shows what the school has received.")];
}

const profile = () => [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your account")), kv([["Name", me.name], ["Log in username", me.email], ["Role", "Parent"], ["School", me.school_name]]), ...passwordLink())];

let refreshBell; // set once the parent is signed in

async function show() {
  const name = location.hash.slice(1);
  current = VIEWS[name] ? name : "dashboard";
  const v = VIEWS[current];
  drawNav(VIEWS, current);
  if (current === "schedule") tts = await api("GET", "/portal/children/timetable/");
  const news = current === "announcements" ? await noticesPage(refreshBell) : null;
  setHead(current === "dashboard" ? `Welcome, ${inOrder(me.name).split(/\s+/)[0]}` : v.title, v.sub);
  $("content").replaceChildren(...(v.soon ? soonCard(v) : { dashboard, children: childrenView, payments: paymentsView, schedule: scheduleView, announcements: () => news, profile }[current]()));
}

export async function startParent(user) {
  me = user;
  $("school-tag").textContent = "Parent Portal";
  $("signout").prepend(icon("logout", 22));
  refreshBell = startBell({ word: null, notices: [SCHOOL], every: 60000 }); // there are many parents, so it looks less often
  kids = await api("GET", "/portal/children/");
  addEventListener("hashchange", show);
  keepFresh(() => current === "schedule", show);
  await show();
}
