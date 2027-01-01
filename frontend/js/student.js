// Student dashboard. The API only ever returns the record linked to this student's own account.
import { ZONE } from "./time.js";
import { api, ApiError } from "./api.js";
import { icon, statCards } from "./charts.js";
import { DAYS, keepFresh, span, weekGrid } from "./timetable.js";
import { inOrder } from "./names.js";
import { detailsPanel } from "./student-details.js";
import { noticesPage, SCHOOL } from "./notices.js";
import { startBell } from "./notifications.js";
import { passwordLink } from "./portal-kit.js";
import { returningView } from "./enroll-returning.js";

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
const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: ZONE });
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

const VIEWS = {
  dashboard: { title: "Dashboard", sub: "Overview of academic activities", icon: "grid" },
  profile: { title: "My Profile", sub: "Personal information and student details", icon: "user" },
  enrollment: { title: "Enrollment", sub: "Register for your next grade level", icon: "clipboard" },
  subjects: { title: "My Subjects", sub: "Enrolled subjects and teachers", icon: "book" },
  grades: { title: "My Grades", sub: "Subject grades and report cards", icon: "cap" },
  attendance: { title: "My Attendance", sub: "Attendance and absence records", icon: "check", soon: "My Attendance is not built yet. It will show the days you were present or absent." },
  schedule: { title: "Class Schedule", sub: "Daily and weekly class schedules", icon: "calendar" },
  payments: { title: "My Payments", sub: "Tuition fees, balances and payment history", icon: "wallet" },
  announcements: { title: "Announcements", sub: "School news and announcements", icon: "bell" },
};

let me, rec, tt = null, mine = null, marks = [], current = "dashboard";

function renderNav() {
  $("nav-list").replaceChildren(...Object.entries(VIEWS).map(([name, v]) => el("li", {}, el("a", { class: "nav-item", href: `#${name}`, "aria-current": current === name ? "page" : null },
    icon(v.icon, 22), el("span", { class: "nav-title" }, v.title), v.soon ? el("span", { class: "nav-soon" }, "Soon") : "", el("span", { class: "nav-sub" }, v.sub)))));
}

const posted = () => rec.payments.filter((p) => p.status === "Posted");
const kv = (pairs) => el("dl", { class: "kv" }, ...pairs.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v || "None")]));

function dashboard() {
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "cap", tone: 1, label: "Grade", value: rec.grade || "None", caption: `LRN ${rec.student_no}` },
    { icon: "wallet", tone: 3, label: "Total paid", value: money(rec.total_paid), caption: plural(posted().length, "receipt") },
    { icon: "check", tone: 2, label: "Status", value: rec.status, caption: me.school_name },
  ]);
  const latest = rec.payments.slice(0, 5);
  const list = el("ul", { class: "mini-list" }, ...(latest.length
    ? latest.map((p) => el("li", {}, el("span", {}, p.receipt, el("small", {}, when(p.created_at))), el("span", { class: p.status === "Voided" ? "amt voided" : "amt" }, money(p.amount))))
    : [el("li", {}, "No payments yet.")]));
  return [stats,
    el("div", { class: "panels even" },
      el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Latest payments"), el("a", { class: "panel-note", href: "#payments" }, "See all")), list),
      el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your guardian")), kv([["Name", rec.guardian_name], ["Phone", rec.guardian_phone]]),
        el("p", { class: "read-note" }, "Wrong details? Tell your school office.")))];
}

const profile = () => [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Student details")),
  kv([["Name", rec.name], ["LRN", rec.student_no], ["Grade", rec.grade], ["Status", rec.status], ["School", me.school_name], ["Guardian", rec.guardian_name], ["Guardian phone", rec.guardian_phone], ["Log in username", me.email]]), ...passwordLink()), detailsPanel(rec)];

function payments() {
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "wallet", tone: 3, label: "Total paid", value: money(rec.total_paid), caption: "Receipts that are not voided" },
    { icon: "clipboard", tone: 2, label: "Receipts", value: String(posted().length), caption: `${rec.payments.length - posted().length} voided` },
  ]);
  const rows = rec.payments.map((p) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, p.receipt), el("span", { class: "u-email" }, when(p.created_at))),
    el("td", { class: "items-cell", "data-label": "Items" }, p.items.map((i) => i.description ? `${i.category} (${i.description})` : i.category).join(", ")),
    el("td", { "data-label": "Mode of payment" }, p.method),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}`, title: p.void_reason || null }, p.status)),
    el("td", { class: "num", "data-label": "Amount" }, money(p.amount))));
  return [stats,
    rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "Payments"),
      el("thead", {}, el("tr", {}, ...["Receipt", "Items", "Mode of payment", "Status", "Amount"].map((h, i) => el("th", { scope: "col", class: i === 4 ? "num" : null }, h)))), el("tbody", {}, ...rows)))
      : el("p", { class: "read-note" }, "No payments yet. They appear here after the school office posts them."),
    el("p", { class: "read-note" }, "Balances and amounts due are not tracked yet. This shows what the school has received.")];
}

const schedule = () => [tt?.slots.length
  ? el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, `Section ${tt.section}`), el("span", { class: "panel-note" }, plural(tt.slots.length, "class period") + " a week")),
      weekGrid(tt.slots, { line: (s) => s.teacher_name }),
      el("p", { class: "read-note" }, "This is your section's timetable. When the school changes it, this page updates by itself."))
  : el("section", { class: "panel soon-card" }, el("h2", {}, tt?.section ? "No classes on the timetable yet" : "You are not in a section yet"),
      el("p", {}, tt?.section ? "Your school has not added classes for your section. They appear here as soon as it does." : "Your school office puts each student in a section. Your timetable appears here once it does."))];

// One line per time, with the days that share it: "Mon, Wed: 8:00 AM to 9:00 AM".
function classTimes(periods) {
  if (!periods.length) return el("span", { class: "muted" }, "No time set yet");
  const days = new Map();
  [...periods].sort((a, b) => a.day - b.day || a.start_time.localeCompare(b.start_time))
    .forEach((p) => days.set(span(p), [...(days.get(span(p)) ?? []), DAYS[p.day].slice(0, 3)]));
  return el("div", {}, ...[...days].map(([time, on]) => el("div", {}, `${on.join(", ")}: ${time}`)));
}

function subjects() {
  if (!mine?.subjects.length) return [el("section", { class: "panel soon-card" }, el("h2", {}, mine?.section ? "No subjects yet" : "You are not in a section yet"),
    el("p", {}, mine?.section ? "Your school has not added subjects to your section. They appear here as soon as it does." : "Your school office puts each student in a section. Your subjects appear here once it does."))];
  const rows = mine.subjects.map((s) => el("tr", {},
    el("td", { "data-label": "Subject" }, el("strong", {}, s.subject_name)),
    el("td", { "data-label": "Teacher" }, s.teacher_name ?? el("span", { class: "muted" }, "No teacher yet")),
    el("td", { "data-label": "Time" }, classTimes(s.periods))));
  return [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, `Section ${mine.section}`), el("span", { class: "panel-note" }, plural(rows.length, "subject"))),
    mine.adviser ? el("p", {}, `Adviser: ${mine.adviser}`) : "",
    el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "My subjects"),
      el("thead", {}, el("tr", {}, ...["Subject", "Teacher", "Time"].map((h) => el("th", { scope: "col" }, h)))), el("tbody", {}, ...rows))))];
}

function grades() {
  if (!marks.length) return [el("section", { class: "panel soon-card" }, el("h2", {}, "No grades yet"),
    el("p", {}, "Your subjects and grades appear here once your school puts you in a section."))];
  const cols = ["Subject", "Quarter 1", "Quarter 2", "Quarter 3", "Quarter 4", "Average"];
  const cell = (label, value, cls = "num") => el("td", { class: cls, "data-label": label }, value ?? el("span", { class: "muted", title: "Not graded yet" }, "—"));
  return [...marks.map((m) => {
    const rows = m.subjects.map((s) => {
      const scores = [1, 2, 3, 4].map((q) => s.grades[q]);
      const given = scores.filter((x) => x != null).map(Number);
      return el("tr", {},
        el("td", {}, el("span", { class: "u-name" }, s.subject_name), el("span", { class: "u-email" }, s.teacher_name ?? "No teacher yet")),
        ...scores.map((x, i) => cell(cols[i + 1], x == null ? null : String(Number(x)))),
        cell("Average", given.length ? el("strong", {}, (given.reduce((a, b) => a + b, 0) / given.length).toFixed(2)) : null));
    });
    return el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, `Section ${m.section}`), el("span", { class: "panel-note" }, `School year ${m.school_year}`)),
      el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, `Grades in ${m.section}, ${m.school_year}`),
        el("thead", {}, el("tr", {}, ...cols.map((h, i) => el("th", { scope: "col", class: i ? "num" : null }, h)))), el("tbody", {}, ...rows))));
  }), el("p", { class: "read-note" }, "The average counts only the quarters graded so far.")];
}

const soon = (v) => [el("section", { class: "panel soon-card" }, el("h2", {}, `${v.title} is coming`), el("p", {}, v.soon), el("a", { class: "btn btn-outline", href: "#dashboard" }, "Back to the dashboard"))];

let refreshBell; // set once the student is signed in

async function show() {
  current = VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "dashboard";
  const v = VIEWS[current];
  renderNav();
  $("title").textContent = current === "dashboard" ? `Welcome, ${inOrder(rec.name).split(/\s+/)[0]}` : v.title;
  $("subtitle").textContent = v.sub;
  document.title = `${v.title} — Student`;
  if (current === "schedule") tt = await api("GET", "/portal/student/timetable/");
  if (current === "subjects") mine = await api("GET", "/portal/student/subjects/");
  if (current === "grades") marks = await api("GET", "/portal/student/grades/");
  const news = current === "announcements" ? await noticesPage(refreshBell) : null;
  const enrollment = current === "enrollment" ? await returningView(me.school_name, show) : null;
  if (current !== (VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "dashboard")) return; // moved on while loading
  $("content").replaceChildren(...(v.soon ? soon(v) : { dashboard, enrollment: () => enrollment, profile, subjects, grades, payments, schedule, announcements: () => news }[current]()));
}

export async function startStudent(user) {
  me = user;
  $("school-tag").textContent = "Student Portal";
  $("nav-profile").remove();
  $("signout").prepend(icon("logout", 22));
  $("title").textContent = "Dashboard";
  refreshBell = startBell({ word: null, notices: [SCHOOL], every: 60000 }); // there are many students, so it looks less often
  try {
    rec = await api("GET", "/portal/student/");
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) { $("content").replaceChildren(el("p", { class: "demo-note" }, e.message)); return; }
    throw e;
  }
  addEventListener("hashchange", show);
  keepFresh(() => ["schedule", "subjects", "grades"].includes(current), show);
  show();
}
