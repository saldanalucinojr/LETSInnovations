// Teacher dashboard. The API gives a teacher the school's students without money or log in details.
import { api } from "./api.js";
import { icon, rings, statCards } from "./charts.js";
import { byLevel } from "./grades.js";
import { DAYS, keepFresh, span, weekGrid } from "./timetable.js";
import { inOrder } from "./names.js";
import { staffChat } from "./chat.js";
import { makeFiles } from "./files.js";
import { LETS, noticesPage, SCHOOL } from "./notices.js";
import { startBell } from "./notifications.js";
import { announce, passwordLink } from "./portal-kit.js";
import { detailsButton } from "./student-details.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) n.setAttribute(k, v);
  }
  n.append(...kids);
  return n;
};
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

const VIEWS = {
  dashboard: { title: "Dashboard", sub: "Overview of classes and activities", icon: "grid" },
  classes: { title: "My Classes", sub: "Assigned sections and subjects", icon: "book" },
  students: { title: "My Students", sub: "View student profiles and records", icon: "users" },
  attendance: { title: "Attendance", sub: "Record and manage student attendance", icon: "check", soon: "Attendance is not built yet. It will let you mark who is present in each class, every day." },
  grades: { title: "Grades", sub: "Encode grades for the subjects you teach", icon: "clipboard" },
  schedule: { title: "Class Schedule", sub: "View teaching schedule", icon: "calendar" },
  files: { title: "File Management", sub: "Upload and download school files", icon: "folder" },
  announcements: { title: "Announcements", sub: "From your school and LETS Innovations", icon: "bell" },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me, honors = null, students = [], slots = [], classes = [], mine = { advisory: [], classes: [] }, current = "dashboard";
let presetSection = "", presetClass = ""; // set by the buttons on My Classes, used once by the screen they open

function renderNav() {
  const item = (name, v, sub = true) => el("a", { class: "nav-item", href: `#${name}`, "aria-current": current === name ? "page" : null },
    icon(v.icon, 22), el("span", { class: "nav-title" }, v.title), v.soon ? el("span", { class: "nav-soon" }, "Soon") : "", sub ? el("span", { class: "nav-sub" }, v.sub) : "");
  $("nav-list").replaceChildren(...Object.entries(VIEWS).filter(([, v]) => !v.own).map(([n, v]) => el("li", {}, item(n, v))));
  $("nav-profile").replaceChildren(item("profile", VIEWS.profile, false));
}

const initial = (s) => inOrder(s.name).split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();

const chat = staffChat({ home: "dashboard", onRead: () => refreshBell() });
const files = makeFiles({ say: (m) => announce(m) });

/** The top students of the teacher's own advisory section. Nothing shows for a teacher who advises no section. */
function honorCard() {
  if (!honors) return "";
  const names = { 1: "Quarter 1", 2: "Quarter 2", 3: "Quarter 3", 4: "Quarter 4", year: "Whole year" };
  const pick = el("select", { "aria-label": "Period" }, ...Object.keys(honors.periods).map((p) => el("option", { value: p }, names[p])));
  pick.value = String(honors.latest_quarter);
  const body = el("div", { "aria-live": "polite" });
  const draw = () => {
    const { ranked, waiting } = honors.periods[pick.value], period = pick.value === "year" ? "the whole year" : names[pick.value];
    const why = !honors.students ? "No active students in your section yet." : !honors.subjects ? "Your section has no subjects yet. Your school admin adds them."
      : waiting === honors.students ? `No student has complete grades for ${period} yet.` : `No student with complete grades for ${period} passed every subject.`;
    body.replaceChildren(ranked.length
      ? el("ol", { class: "mini-list honor-list" }, ...ranked.map((r) => el("li", {}, el("span", { class: "rank" }, el("span", { class: "sr" }, "Rank "), String(r.rank)), el("span", {}, r.name), el("span", { class: "amt" }, r.average))))
      : el("p", {}, why),
      ranked.length && waiting ? el("p", { class: "read-note" }, `${plural(waiting, "student")} not ranked yet: some grades for ${period} are missing.`) : "");
  };
  pick.addEventListener("change", draw);
  draw();
  return el("section", { class: "panel honors", "aria-labelledby": "honor-h" },
    el("div", { class: "panel-head" }, el("div", {}, el("h2", { id: "honor-h" }, "Honor Students"), el("span", { class: "panel-note" }, `Top 10 of ${honors.section_name}, by average of all subjects`)), pick), body);
}

function dashboard() {
  queueMicrotask(chat.start); // after the box is on the page
  const active = students.filter((s) => s.status === "Active");
  const levels = byLevel(students), grades = levels.reduce((n, l) => n + l.rows.length, 0);
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "users", tone: 2, label: "Active students", value: String(active.length), caption: `${students.length - active.length} inactive` },
    { icon: "cap", tone: 1, label: "Grade levels", value: String(grades), caption: grades ? "Among active students" : "No students yet" },
  ]);
  const chart = el("div");
  rings(chart, levels, (n) => plural(n, "student"));
  const latest = [...students].sort((a, b) => b.id - a.id).slice(0, 5);
  const list = el("ul", { class: "mini-list" }, ...(latest.length
    ? latest.map((s) => el("li", {}, el("span", {}, s.name, el("small", {}, s.grade || "No grade")), el("span", { class: "amt" }, s.student_no)))
    : [el("li", {}, "No students yet. Your school adds them.")]));
  return [stats, honorCard(),
    el("div", { class: "panels even" },
      el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Students by grade")), chart),
      el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Newest students"), el("a", { class: "panel-note", href: "#students" }, "See all")), list)),
    el("p", { class: "read-note" }, "Attendance is marked Soon in the menu. It shows here when your school turns it on."), chat];
}

const plan = (periods) => (periods.length ? periods.map((p) => `${DAYS[p.day].slice(0, 3)} ${span(p)}${p.room ? `, Room ${p.room}` : ""}`).join("; ") : "Not on the timetable yet");
const goTo = (hash, set) => { set(); location.hash = hash; }; // the hashchange handler opens the screen

function classesView() {
  const everything = [...mine.advisory, ...mine.classes];
  if (!everything.length) return [el("section", { class: "panel soon-card" }, el("h2", {}, "No classes assigned to you yet"),
    el("p", {}, "The school admin assigns advisers and subject teachers in Academics. Your sections and subjects appear here as soon as they do."))];
  const levels = [...new Set(everything.map((c) => c.grade_level))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  const level = el("select", { id: "mc-level", "aria-label": "Grade level" }, el("option", { value: "" }, "All grade levels"), ...levels.map((g) => el("option", { value: g }, g)));
  const year = (c) => (c.is_current ? "" : ` (${c.school_year})`);
  const advBox = el("div"), tableBox = el("div");
  const draw = () => {
    const f = (c) => !level.value || c.grade_level === level.value;
    const adv = mine.advisory.filter(f), cls = mine.classes.filter(f);
    advBox.replaceChildren(...(adv.length ? [el("section", { class: "panel", "aria-labelledby": "mc-adv" },
      el("div", { class: "panel-head" }, el("h2", { id: "mc-adv" }, adv.length > 1 ? "Your advisory sections" : "Your advisory section"), el("span", { class: "panel-note" }, "You are the adviser")),
      el("ul", { class: "enroll-list" }, ...adv.map((a) => el("li", {}, el("span", { class: "who" }, el("strong", {}, a.section_name + year(a)), el("small", {}, plural(a.students, "active student"))), el("span", {}),
        el("button", { class: "btn btn-outline btn-sm", type: "button", onclick: () => goTo("students", () => { presetSection = a.section_name; }) }, "View students")))))] : []));
    tableBox.replaceChildren(el("section", { class: "panel", "aria-labelledby": "mc-sub" },
      el("div", { class: "panel-head" }, el("h2", { id: "mc-sub" }, "Subjects you teach"), el("span", { class: "panel-note" }, plural(cls.length, "class"))),
      cls.length ? el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "Subjects you teach"),
        el("thead", {}, el("tr", {}, ...["Section", "Subject", "Students", "Schedule"].map((h) => el("th", { scope: "col" }, h)), el("th", { scope: "col" }, el("span", { class: "sr" }, "Actions")))),
        el("tbody", {}, ...cls.map((c) => el("tr", {},
          el("td", {}, el("strong", {}, c.section_name + year(c))), el("td", { "data-label": "Subject" }, c.subject_name), el("td", { "data-label": "Students" }, String(c.students)),
          el("td", { "data-label": "Schedule" }, plan(c.periods)),
          el("td", { class: "cell-actions" }, el("div", { class: "row-actions" },
            el("button", { class: "btn btn-sm", type: "button", "aria-label": `Enter grades for ${c.subject_name}, ${c.section_name}`, onclick: () => goTo("grades", () => { presetClass = String(c.id); }) }, "Enter grades"),
            el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `View students of ${c.section_name}`, onclick: () => goTo("students", () => { presetSection = c.section_name; }) }, "View students"))))))))
        : el("div", { class: "empty" }, el("p", {}, mine.classes.length ? "No subject classes at this grade level." : "You do not teach a subject yet. You advise the section above."))));
  };
  level.addEventListener("input", draw);
  draw();
  return [levels.length > 1 ? el("div", { class: "tt-bar" }, el("label", {}, "Grade level", level)) : "", advBox, tableBox,
    el("p", { class: "read-note" }, "This is what your school admin assigned in Academics. If something is missing or wrong, ask your school admin.")];
}

function studentsView() {
  const q = el("input", { id: "t-q", type: "search", placeholder: "Name, LRN or guardian", autocomplete: "off" });
  const grade = el("select", { id: "t-grade" }, el("option", { value: "" }), el("option", { value: "all" }, "All grades"), ...[...new Set(students.map((s) => s.grade).filter(Boolean))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).map((g) => el("option", {}, g)));
  const status = el("select", { id: "t-status" }, el("option", { value: "" }), el("option", { value: "all" }, "All statuses"), el("option", {}, "Active"), el("option", {}, "Inactive"));
  const section = el("select", { id: "t-section" }, el("option", { value: "" }), el("option", { value: "all" }, "All sections"), ...[...new Set(students.map((s) => s.section_name).filter(Boolean))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).map((g) => el("option", { value: g }, g)));
  if (presetSection) { section.value = presetSection; presetSection = ""; }
  const body = el("tbody");
  const empty = el("div", { class: "empty" }, el("p"));
  const note = el("p", { class: "form-error", role: "alert" });
  const draw = () => {
    const needle = q.value.trim().toLowerCase();
    const idle = !needle && !grade.value && !status.value && !section.value; // nothing is listed until they search or pick a filter
    const picked = (select, value) => ["", "all", value].includes(select.value);
    const rows = idle ? [] : students.filter((s) => (!needle || [s.name, s.student_no, s.guardian_name].some((x) => x.toLowerCase().includes(needle))) && picked(grade, s.grade) && picked(section, s.section_name) && picked(status, s.status));
    body.replaceChildren(...rows.map((s) => el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.student_no)),
      el("td", { "data-label": "Grade" }, s.grade || "None"),
      el("td", { "data-label": "Section" }, s.section_name, el("span", { class: "u-email" }, [s.adviser && "Adviser", s.subjects.length && `Teaches ${s.subjects.join(", ")}`].filter(Boolean).join(", "))),
      el("td", { "data-label": "Guardian" }, s.guardian_name || "None"),
      el("td", { "data-label": "Phone" }, s.guardian_phone || "None"),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, detailsButton(s, { say: (m) => { note.textContent = m; } }))))));
    empty.hidden = rows.length > 0;
    empty.firstChild.textContent = !students.length ? "No students yet. You see the students of the sections you advise or teach in, once your school assigns you." : idle ? "Search for a student, or choose a grade level, section or status, to see students." : "No students match these filters.";
  };
  for (const c of [q, grade, section, status]) c.addEventListener("input", draw);
  draw();
  return [
    el("form", { class: "toolbar four", role: "search", "aria-label": "Filter students", onsubmit: (e) => e.preventDefault() },
      el("label", { class: "search" }, "Search students", q), el("label", {}, "Grade", grade), el("label", {}, "Section", section), el("label", {}, "Status", status)),
    el("div", { class: "table-wrap" }, el("table", { class: "single" },
      el("caption", { class: "sr" }, "Students"),
      el("thead", {}, el("tr", {}, ...["Student", "Grade", "Section", "Guardian", "Phone", "Status"].map((h) => el("th", { scope: "col" }, h)), el("th", { scope: "col" }, el("span", { class: "sr" }, "Actions")))), body), empty), note,
    el("p", { class: "read-note" }, "You see the students of the sections you advise, and of the sections where you teach a subject. Payments are not shown to teachers.")];
}

const QUARTERS = [1, 2, 3, 4];
const average = (g) => { const v = QUARTERS.filter((q) => g[q] != null && g[q] !== "").map((q) => Number(g[q])); return v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(2) : ""; };

function gradesView() {
  const box = el("div");
  if (!classes.length) return [el("section", { class: "panel soon-card" }, el("h2", {}, "No subjects assigned to you yet"),
    el("p", {}, "The school admin assigns you to a subject in a section. You can encode grades for that section as soon as it does."))];
  const pick = el("select", { id: "g-class" }, ...classes.map((c) => el("option", { value: c.id }, `${c.section_name}: ${c.subject_name}${c.is_current ? "" : ` (${c.school_year})`}`)));
  if (presetClass && classes.some((c) => String(c.id) === presetClass)) pick.value = presetClass;
  presetClass = "";
  const status = el("p", { class: "panel-note", role: "status" });
  const dirty = new Map();
  let current = null, shown = pick.value;
  const save = el("button", { class: "btn", type: "button", disabled: true }, "Save grades");
  const saveRow = el("div", { class: "save-row", hidden: true }, status, save);
  function refreshSave() { save.disabled = !dirty.size; save.textContent = dirty.size ? `Save grades (${dirty.size})` : "Save grades"; }
  save.addEventListener("click", async () => {
    save.disabled = true;
    let saved = 0, failed = 0;
    for (const [key, { st, qr, input, avg }] of [...dirty]) {
      const raw = input.value.trim();
      try {
        const r = await api("PUT", "/portal/teacher/grades/", { section_subject: current.id, student: st.id, quarter: qr, score: raw === "" ? null : raw });
        if (r.score == null) delete st.grades[qr]; else { st.grades[qr] = r.score; input.value = r.score; }
        avg.textContent = average(st.grades);
        input.classList.remove("changed"); dirty.delete(key); saved++;
      } catch (e) { input.setAttribute("aria-invalid", "true"); failed++; status.textContent = `Not saved (${st.name}, quarter ${qr}): ${e.message}`; }
    }
    if (!failed) status.textContent = `Saved ${saved} ${saved === 1 ? "grade" : "grades"}.`;
    refreshSave();
  });
  async function load() {
    status.textContent = "";
    let data;
    try { data = await api("GET", `/portal/teacher/grades/?class=${pick.value}`); } catch (e) { saveRow.hidden = true; box.replaceChildren(el("p", { class: "demo-note" }, e.message)); return; }
    dirty.clear(); refreshSave();
    const rows = [...data.students].sort((x, y) => x.name.localeCompare(y.name, undefined, { sensitivity: "base" })).map((st) => {
      const avg = el("td", { class: "num", "data-label": "Average" }, average(st.grades));
      const cells = QUARTERS.map((qr) => {
        const input = el("input", { type: "number", inputmode: "decimal", min: "0", max: "100", step: "0.01", value: st.grades[qr] ?? "", "aria-label": `${st.name}, quarter ${qr}`, class: "grade-in" });
        const key = `${st.id}:${qr}`;
        input.addEventListener("input", () => {
          input.removeAttribute("aria-invalid");
          const same = input.value.trim() === String(st.grades[qr] ?? "");
          input.classList.toggle("changed", !same);
          if (same) dirty.delete(key); else dirty.set(key, { st, qr, input, avg });
          status.textContent = "";
          refreshSave();
        });
        return el("td", { "data-label": `Quarter ${qr}` }, input);
      });
      return el("tr", {}, el("td", {}, el("span", { class: "u-name" }, st.name), el("span", { class: "u-email" }, st.student_no)), ...cells, avg);
    });
    current = data; saveRow.hidden = !rows.length;
    box.replaceChildren(rows.length
      ? el("div", { class: "table-wrap" }, el("table", { class: "single grades" }, el("caption", { class: "sr" }, `${data.subject_name} grades, ${data.section_name}`),
          el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Student"), ...QUARTERS.map((qr) => el("th", { scope: "col" }, `Quarter ${qr}`)), el("th", { scope: "col", class: "num" }, "Average"))), el("tbody", {}, ...rows)))
      : el("div", { class: "empty" }, el("p", {}, "No active students in this section yet. Your school office puts students in sections.")));
  }
  pick.addEventListener("change", () => {
    if (dirty.size && !confirm("You have grades that are not saved. Switch class and lose them?")) { pick.value = shown; return; }
    shown = pick.value; load();
  });
  load();
  return [el("div", { class: "tt-bar" }, el("label", {}, "Select your class:", pick)), box, saveRow,
    el("p", { class: "read-note" }, "Enter a score from 0 to 100, then press Save grades. Nothing saves until you do. Clear the box to remove a grade. You can grade only the subjects the school assigned to you.")];
}

const profile = () => [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your account")),
  el("dl", { class: "kv" }, ...[["Name", me.name], ["Log in username", me.email], ["Role", "Teacher"], ["School", me.school_name]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])), ...passwordLink())];

const schedule = () => [slots.length
  ? el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your week"), el("span", { class: "panel-note" }, plural(slots.length, "class period") + " a week")),
      weekGrid(slots, { line: (s) => s.section_name }),
      el("p", { class: "read-note" }, "Only the subjects the school assigned to you. When the school changes the timetable, this page updates by itself."))
  : el("section", { class: "panel soon-card" }, el("h2", {}, "No classes on your schedule yet"),
      el("p", {}, "The school admin builds the timetable and assigns you to subjects. Your classes appear here as soon as they do."))];

const soon = (v) => [el("section", { class: "panel soon-card" }, el("h2", {}, `${v.title} is coming`), el("p", {}, v.soon), el("a", { class: "btn btn-outline", href: "#dashboard" }, "Back to the dashboard"))];

let refreshBell; // set once the teacher is signed in

async function show() {
  const name = location.hash.slice(1);
  current = VIEWS[name] ? name : "dashboard";
  const v = VIEWS[current];
  renderNav();
  $("title").textContent = current === "dashboard" ? `Welcome, ${inOrder(me.name).split(/\s+/)[0]}` : v.title;
  $("subtitle").textContent = current === "dashboard" ? `${me.school_name}. ${v.sub}.` : v.sub;
  document.title = `${v.title} — Teacher`;
  if (current === "dashboard" || current === "students") students = await api("GET", "/portal/teacher/students/");
  if (current === "dashboard") honors = (await api("GET", "/portal/teacher/honors/")).advisory;
  if (current === "schedule") slots = await api("GET", "/portal/teacher/timetable/");
  if (current === "classes") mine = await api("GET", "/portal/teacher/my-classes/");
  if (current === "grades") classes = await api("GET", "/portal/teacher/classes/");
  const news = current === "announcements" ? await noticesPage(refreshBell, true) : null;
  if (current !== (VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "dashboard")) return; // moved on while loading
  if (current === "files") await files.reload();
  $("content").replaceChildren(...(v.soon ? soon(v) : { dashboard, classes: classesView, students: studentsView, schedule, grades: gradesView, files: () => [files.root], announcements: () => news, profile }[current]()));
}

export async function startTeacher(user) {
  me = user;
  $("signout").prepend(icon("logout", 22));
  addEventListener("hashchange", show);
  keepFresh(() => current === "schedule", show);
  refreshBell = startBell({ word: null, notices: [SCHOOL, LETS], chat: chat.show });
  await show();
}
