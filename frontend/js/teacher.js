// Teacher dashboard. The API gives a teacher the school's students without money or log in details.
import { api } from "./api.js";
import { bars, icon, statCards } from "./charts.js";
import { keepFresh, weekGrid } from "./timetable.js";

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
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

const VIEWS = {
  dashboard: { title: "Dashboard", sub: "Overview of classes and activities", icon: "grid" },
  classes: { title: "My Classes", sub: "Assigned sections and subjects", icon: "book", soon: "My Classes is not built yet. It will list the sections and subjects your school assigns to you." },
  students: { title: "My Students", sub: "View student profiles and records", icon: "users" },
  attendance: { title: "Attendance", sub: "Record and manage student attendance", icon: "check", soon: "Attendance is not built yet. It will let you mark who is present in each class, every day." },
  grades: { title: "Grades", sub: "Encode grades for the subjects you teach", icon: "clipboard" },
  schedule: { title: "Class Schedule", sub: "View teaching schedule", icon: "calendar" },
  announcements: { title: "Announcements", sub: "View school announcements", icon: "bell", soon: "Announcements are not built yet. Notices from your school will appear here." },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me, students = [], slots = [], classes = [], current = "dashboard";

function renderNav() {
  const item = (name, v, sub = true) => el("a", { class: "nav-item", href: `#${name}`, "aria-current": current === name ? "page" : null },
    icon(v.icon, 22), el("span", { class: "nav-title" }, v.title), v.soon ? el("span", { class: "nav-soon" }, "Soon") : "", sub ? el("span", { class: "nav-sub" }, v.sub) : "");
  $("nav-list").replaceChildren(...Object.entries(VIEWS).filter(([, v]) => !v.own).map(([n, v]) => el("li", {}, item(n, v))));
  $("nav-profile").replaceChildren(item("profile", VIEWS.profile, false));
}

const initial = (s) => s.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
const byGrade = () => {
  const map = new Map();
  for (const s of students.filter((x) => x.status === "Active")) map.set(s.grade || "No grade", (map.get(s.grade || "No grade") ?? 0) + 1);
  return [...map].sort((a, b) => a[0].localeCompare(b[0], undefined, { numeric: true }));
};

function dashboard() {
  const active = students.filter((s) => s.status === "Active");
  const grades = byGrade();
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "users", tone: 2, label: "Active students", value: String(active.length), caption: `${students.length - active.length} inactive` },
    { icon: "cap", tone: 1, label: "Grade levels", value: String(grades.length), caption: grades.length ? "Among active students" : "No students yet" },
  ]);
  const chart = el("div");
  bars(chart, grades.map(([label, value]) => ({ label, value })), (n) => plural(n, "student"));
  const latest = [...students].sort((a, b) => b.id - a.id).slice(0, 5);
  const list = el("ul", { class: "mini-list" }, ...(latest.length
    ? latest.map((s) => el("li", {}, el("span", {}, s.name, el("small", {}, s.grade || "No grade")), el("span", { class: "amt" }, s.student_no)))
    : [el("li", {}, "No students yet. Your school adds them.")]));
  return [stats,
    el("div", { class: "panels even" },
      el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Students by grade")), chart),
      el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Newest students"), el("a", { class: "panel-note", href: "#students" }, "See all")), list)),
    el("p", { class: "read-note" }, "Classes and attendance are marked Soon in the menu. They show here when your school turns them on.")];
}

function studentsView() {
  const q = el("input", { id: "t-q", type: "search", placeholder: "Name, student number or guardian", autocomplete: "off" });
  const grade = el("select", { id: "t-grade" }, el("option", { value: "" }, "All grades"), ...[...new Set(students.map((s) => s.grade).filter(Boolean))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).map((g) => el("option", {}, g)));
  const status = el("select", { id: "t-status" }, el("option", { value: "" }, "All statuses"), el("option", {}, "Active"), el("option", {}, "Inactive"));
  const section = el("select", { id: "t-section" }, el("option", { value: "" }, "All sections"), ...[...new Set(students.map((s) => s.section_name).filter(Boolean))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).map((g) => el("option", { value: g }, g)));
  const body = el("tbody");
  const empty = el("div", { class: "empty" }, el("p"));
  const draw = () => {
    const needle = q.value.trim().toLowerCase();
    const idle = !needle && !grade.value && !status.value && !section.value;
    const rows = idle ? [] : students.filter((s) => (!needle || [s.name, s.student_no, s.guardian_name].some((x) => x.toLowerCase().includes(needle))) && (!grade.value || s.grade === grade.value) && (!section.value || s.section_name === section.value) && (!status.value || s.status === status.value));
    body.replaceChildren(...rows.map((s) => el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.student_no)),
      el("td", { "data-label": "Grade" }, s.grade || "None"),
      el("td", { "data-label": "Section" }, s.section_name, el("span", { class: "u-email" }, [s.adviser && "Adviser", s.subjects.length && `Teaches ${s.subjects.join(", ")}`].filter(Boolean).join(", "))),
      el("td", { "data-label": "Guardian" }, s.guardian_name || "None"),
      el("td", { "data-label": "Phone" }, s.guardian_phone || "None"),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)))));
    empty.hidden = rows.length > 0;
    empty.firstChild.textContent = idle ? (students.length ? "Search for a student, or choose a grade level, section or status, to see students." : "No students yet. You see the students of the sections you advise or teach in, once your school assigns you.") : "No students match these filters.";
  };
  for (const c of [q, grade, section, status]) c.addEventListener("input", draw);
  draw();
  return [
    el("form", { class: "toolbar four", role: "search", "aria-label": "Filter students", onsubmit: (e) => e.preventDefault() },
      el("label", { class: "search" }, "Search students", q), el("label", {}, "Grade", grade), el("label", {}, "Section", section), el("label", {}, "Status", status)),
    el("div", { class: "table-wrap" }, el("table", { class: "single" },
      el("caption", { class: "sr" }, "Students"),
      el("thead", {}, el("tr", {}, ...["Student", "Grade", "Section", "Guardian", "Phone", "Status"].map((h) => el("th", { scope: "col" }, h)))), body), empty),
    el("p", { class: "read-note" }, "You see the students of the sections you advise, and of the sections where you teach a subject. Payments are not shown to teachers.")];
}

const QUARTERS = [1, 2, 3, 4];
const average = (g) => { const v = QUARTERS.filter((q) => g[q] != null && g[q] !== "").map((q) => Number(g[q])); return v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(2) : ""; };

function gradesView() {
  const box = el("div");
  if (!classes.length) return [el("section", { class: "panel soon-card" }, el("h2", {}, "No subjects assigned to you yet"),
    el("p", {}, "The school admin assigns you to a subject in a section. You can encode grades for that section as soon as it does."))];
  const pick = el("select", { id: "g-class" }, ...classes.map((c) => el("option", { value: c.id }, `${c.section_name}: ${c.subject_name}${c.is_current ? "" : ` (${c.school_year})`}`)));
  const status = el("p", { class: "panel-note", role: "status" });
  async function load() {
    status.textContent = "";
    let data;
    try { data = await api("GET", `/portal/teacher/grades/?class=${pick.value}`); } catch (e) { box.replaceChildren(el("p", { class: "demo-note" }, e.message)); return; }
    const rows = data.students.map((st) => {
      const avg = el("td", { class: "num", "data-label": "Average" }, average(st.grades));
      const cells = QUARTERS.map((qr) => {
        const input = el("input", { type: "number", inputmode: "decimal", min: "0", max: "100", step: "0.01", value: st.grades[qr] ?? "", "aria-label": `${st.name}, quarter ${qr}`, class: "grade-in" });
        input.addEventListener("change", async () => {
          const raw = input.value.trim();
          input.removeAttribute("aria-invalid");
          try {
            const r = await api("PUT", "/portal/teacher/grades/", { section_subject: data.id, student: st.id, quarter: qr, score: raw === "" ? null : raw });
            if (r.score == null) delete st.grades[qr]; else { st.grades[qr] = r.score; input.value = r.score; }
            avg.textContent = average(st.grades);
            status.textContent = `Saved ${st.name}, quarter ${qr}.`;
          } catch (e) { input.setAttribute("aria-invalid", "true"); status.textContent = `Not saved: ${e.message}`; input.focus(); }
        });
        return el("td", { "data-label": `Quarter ${qr}` }, input);
      });
      return el("tr", {}, el("td", {}, el("span", { class: "u-name" }, st.name), el("span", { class: "u-email" }, st.student_no)), ...cells, avg);
    });
    box.replaceChildren(rows.length
      ? el("div", { class: "table-wrap" }, el("table", { class: "single grades" }, el("caption", { class: "sr" }, `${data.subject_name} grades, ${data.section_name}`),
          el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Student"), ...QUARTERS.map((qr) => el("th", { scope: "col" }, `Quarter ${qr}`)), el("th", { scope: "col", class: "num" }, "Average"))), el("tbody", {}, ...rows)))
      : el("div", { class: "empty" }, el("p", {}, "No active students in this section yet. Your school office puts students in sections.")));
  }
  pick.addEventListener("change", load);
  load();
  return [el("div", { class: "tt-bar" }, el("label", {}, "Class", pick), status), box,
    el("p", { class: "read-note" }, "Enter a score from 0 to 100. It saves when you leave the box. Clear the box to remove a grade. You can grade only the subjects the school assigned to you.")];
}

const profile = () => [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your account")),
  el("dl", { class: "kv" }, ...[["Name", me.name], ["Log in name", me.email], ["Role", "Teacher"], ["School", me.school_name]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])))];

const schedule = () => [slots.length
  ? el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your week"), el("span", { class: "panel-note" }, plural(slots.length, "class period") + " a week")),
      weekGrid(slots, { line: (s) => s.section_name }),
      el("p", { class: "read-note" }, "Only the subjects the school assigned to you. When the school changes the timetable, this page updates by itself."))
  : el("section", { class: "panel soon-card" }, el("h2", {}, "No classes on your schedule yet"),
      el("p", {}, "The school admin builds the timetable and assigns you to subjects. Your classes appear here as soon as they do."))];

const soon = (v) => [el("section", { class: "panel soon-card" }, el("h2", {}, `${v.title} is coming`), el("p", {}, v.soon), el("a", { class: "btn btn-outline", href: "#dashboard" }, "Back to the dashboard"))];

async function show() {
  const name = location.hash.slice(1);
  current = VIEWS[name] ? name : "dashboard";
  const v = VIEWS[current];
  renderNav();
  $("title").textContent = current === "dashboard" ? `Welcome, ${me.name.split(/\s+/)[0]}` : v.title;
  $("subtitle").textContent = current === "dashboard" ? `${me.school_name}. ${v.sub}.` : v.sub;
  document.title = `${v.title} — Teacher`;
  if (current === "dashboard" || current === "students") students = await api("GET", "/portal/teacher/students/");
  if (current === "schedule") slots = await api("GET", "/portal/teacher/timetable/");
  if (current === "grades") classes = await api("GET", "/portal/teacher/classes/");
  if (current !== (VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "dashboard")) return; // moved on while loading
  $("content").replaceChildren(...(v.soon ? soon(v) : { dashboard, students: studentsView, schedule, grades: gradesView, profile }[current]()));
}

export async function startTeacher(user) {
  me = user;
  $("school-tag").textContent = "Teacher Portal";
  $("signout").prepend(icon("logout", 22));
  addEventListener("hashchange", show);
  keepFresh(() => current === "schedule", show);
  await show();
}
