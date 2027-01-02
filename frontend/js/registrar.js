// Registrar dashboard. Registrars keep student profiles; the API never gives them payment details.
import { api, ApiError } from "./api.js";
import { lockDialog } from "./dialogs.js";
import { byLevel, GRADES } from "./grades.js";
import { icon, rings, statCards } from "./charts.js";
import { $, el, plural, drawNav, soonCard, setHead, kv, announce, passwordLink, presence } from "./portal-kit.js";
import { LETS, noticesPage, SCHOOL } from "./notices.js";
import { startBell } from "./notifications.js";
import { inOrder } from "./names.js";
import { childPicker } from "./kids.js";
import { staffChat } from "./chat.js";
import { makeFiles } from "./files.js";
import { studentPassword, TOO_SHORT } from "./credentials.js";
import { addPasswordEye, addRetype, NO_MATCH } from "./password-eye.js";
import { makeApplications } from "./applications.js";
import { openDetails } from "./student-details.js";
import { registrationLink } from "./registration-link.js";

const VIEWS = {
  dashboard: { title: "Dashboard", sub: "Enrollment overview and pending tasks", icon: "grid" },
  enrollment: { title: "Enrollment", sub: "Review online applications, enroll new students and move returning students up", icon: "clipboard" },
  students: { title: "Student Records", sub: "Add, update and manage student profiles", icon: "users" },
  documents: { title: "Student Documents", sub: "Manage submitted requirements and files", icon: "folder", soon: "Student Documents is not built yet. It will keep each student's submitted requirements and files." },
  transfer: { title: "Student Transfer", sub: "Process incoming and outgoing transfers", icon: "swap", soon: "Student Transfer is not built yet. Until then, set a leaving student to Inactive on Student Records." },
  staff: { title: "Teachers & Staff", sub: "See who is online", icon: "cap" },
  files: { title: "File Management", sub: "Upload and download school files", icon: "folder" },
  announcements: { title: "Announcements", sub: "From your school and LETS Innovations", icon: "bell" },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me, students = [], staff = [], current = "dashboard";
let redraw = () => {}; // redraws the rows of the list on screen
const gradeOf = (s) => s.grade || "No grade";
const byNumber = (a, b) => a.localeCompare(b, undefined, { numeric: true });

const chat = staffChat({ home: "dashboard", onRead: () => refreshBell() });
const files = makeFiles({ say: (m) => announce(m) });
let refreshBell = () => {}; // set once the registrar is signed in
const applications = makeApplications({ say: (m) => announce(m), onChange: () => refreshBell(), onApproved: async () => { students = await api("GET", "/portal/registrar/students/"); } });
const registration = registrationLink({ say: (m) => announce(m) });

function dashboard() {
  queueMicrotask(chat.start); // after the box is on the page
  const active = students.filter((s) => s.status === "Active");
  const levels = byLevel(students);
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "users", tone: 2, label: "Active students", value: String(active.length), caption: "On the school's records" },
    { icon: "ban", tone: 4, label: "Inactive", value: String(students.length - active.length), caption: "Left or not enrolled now" },
    { icon: "cap", tone: 1, label: "Grade levels", value: String(levels.reduce((n, l) => n + l.rows.length, 0)), caption: "Among active students" },
    { icon: "clipboard", tone: 3, label: "Missing details", value: String(students.filter((s) => !s.grade || !s.guardian_name).length), caption: "No grade or guardian on file" },
  ]);
  const chart = el("div");
  rings(chart, levels, (n) => plural(n, "student"));
  const latest = [...students].sort((a, b) => b.id - a.id).slice(0, 5);
  return [stats, el("div", { class: "panels even" },
    el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Students by grade")), chart),
    el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Newest records"), el("a", { class: "panel-note", href: "#students" }, "See all")),
      el("ul", { class: "mini-list" }, ...(latest.length ? latest.map((s) => el("li", {}, el("span", {}, s.name, el("small", {}, gradeOf(s))), el("span", { class: "amt" }, s.student_no))) : [el("li", {}, "No students yet. Approve a registration in Enrollment.")])))), chat];
}

function enrollmentView() {
  const q = el("input", { type: "search", placeholder: "Name or LRN", autocomplete: "off", "aria-label": "Find a returning student" });
  const list = el("ul", { class: "enroll-list" });
  const note = el("p", { class: "read-note" });
  const draw = () => {
    const needle = q.value.trim().toLowerCase();
    const found = needle ? students.filter((s) => `${s.name} ${s.student_no}`.toLowerCase().includes(needle)).slice(0, 8) : [];
    note.textContent = needle ? (found.length ? "" : "No student matches. If they are new to the school, select Register a walk-in.") : "Type a name or LRN to find a returning student.";
    list.replaceChildren(...found.map((s) => {
      const next = GRADES[GRADES.indexOf(s.grade) + 1] ?? "";
      const pick = el("select", { "aria-label": `New grade level for ${s.name}` }, el("option", { value: "" }, "Choose grade level"), ...GRADES.map((g) => el("option", { value: g }, g)));
      pick.value = next;
      const go = el("button", { class: "btn btn-sm", type: "button", onclick: async () => {
        if (!pick.value) return announce("Choose the new grade level first.");
        if (pick.value === s.grade) return announce(`${s.name} is already in ${s.grade}.`);
        go.disabled = true;
        try {
          const r = await api("PATCH", `/portal/registrar/students/${s.id}/grade/`, { grade: pick.value });
          announce(`${s.name} moved from ${s.grade || "no grade"} to ${r.grade}.${r.section_cleared ? " Choose the new section on Student Records." : ""}`);
          students = await api("GET", "/portal/registrar/students/");
          draw();
        } catch (e) { go.disabled = false; announce(e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again."); }
      } }, "Change grade level");
      return el("li", {}, el("span", { class: "who" }, el("strong", {}, s.name), el("small", {}, `LRN ${s.student_no}, now ${s.grade || "no grade"}`, ...(s.grade ? [", ", s.section_name ? s.section_name : el("span", { class: "no-section" }, "no section yet")] : []), s.status === "Inactive" ? ", inactive" : "")), pick, go);
    }));
  };
  q.addEventListener("input", draw);
  draw();
  return [applications.root, registration.root,
    el("section", { class: "panel", "aria-labelledby": "en-old" }, el("div", { class: "panel-head" }, el("h2", { id: "en-old" }, "Returning student")),
      el("p", {}, "For a student already on file who passed or was accelerated. Only the grade level changes. Their other details stay as they are."),
      el("label", { class: "search" }, "Find the student", q), note, list),
    el("p", { class: "read-note" }, "A student's section belongs to one grade level. When the grade level changes, the old section is cleared and you choose the new one on Student Records.")];
}

function studentsView() {
  const q = el("input", { type: "search", placeholder: "Name, LRN or guardian", autocomplete: "off" });
  const grade = el("select", {}, el("option", { value: "" }), el("option", { value: "all" }, "All grades"), ...[...new Set(students.map(gradeOf))].sort(byNumber).map((g) => el("option", {}, g)));
  const status = el("select", {}, el("option", { value: "" }), el("option", { value: "all" }, "All statuses"), el("option", {}, "Active"), el("option", {}, "Inactive"));
  const type = el("select", {}, el("option", { value: "" }), el("option", { value: "all" }, "All types"), ...["New student", "Old student", "Transferee"].map((t) => el("option", {}, t)));
  const body = el("tbody");
  const empty = el("div", { class: "empty" }, el("p"));
  const draw = () => {
    const n = q.value.trim().toLowerCase();
    const idle = !n && !grade.value && !status.value && !type.value;
    const rows = idle ? [] : students.filter((s) => (!n || [s.name, s.student_no, s.guardian_name].some((x) => x.toLowerCase().includes(n))) && (["", "all"].includes(grade.value) || gradeOf(s) === grade.value) && (["", "all"].includes(status.value) || s.status === status.value) && (["", "all"].includes(type.value) || s.student_type === type.value));
    body.replaceChildren(...rows.map((s) => el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.student_no)),
      el("td", { "data-label": "Type" }, s.student_type || "Not set", s.transferred_from ? el("span", { class: "u-email" }, `Transferee from ${s.transferred_from}`) : ""),
      el("td", { "data-label": "Grade" }, s.grade || "None", s.grade ? el("span", { class: s.section_name ? "u-email" : "u-email no-section" }, s.section_name || "No section yet") : ""),
      el("td", { "data-label": "Guardian" }, s.guardian_name ? `${s.guardian_name}${s.guardian_phone ? `, ${s.guardian_phone}` : ""}` : "None"),
      el("td", { "data-label": "Log in" }, s.login || "None", s.login && !s.has_password ? el("span", { class: "u-email no-section" }, "No password yet") : ""),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
      el("td", { "data-label": "Online status" }, ...presence(s)),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${s.name}`, onclick: () => editStudent(s) }, "Edit"),
        el("button", { class: "btn btn-outline btn-sm", type: "button", disabled: !s.login, title: s.login ? null : "This student has no log in", "aria-label": `${s.has_password || !s.login ? "Reset password for" : "Give password to"} ${s.name}`,
          onclick: () => studentPassword(s, async () => { students = await api("GET", "/portal/registrar/students/"); redraw(); }) }, s.has_password || !s.login ? "Reset password" : "Give password"))))));
    empty.hidden = rows.length > 0;
    empty.firstChild.textContent = idle ? (students.length ? "Search for a student, or choose a grade level, type or status, to see students." : "No students yet. They appear here when a registration is approved in Enrollment.") : "No students match these filters.";
  };
  for (const c of [q, grade, type, status]) c.addEventListener("input", draw);
  draw();
  redraw = draw;
  return [el("form", { class: "toolbar four", role: "search", "aria-label": "Filter students", onsubmit: (e) => e.preventDefault() },
      el("label", { class: "search" }, "Search students", q), el("label", {}, "Grade", grade), el("label", {}, "Type", type), el("label", {}, "Status", status)),
    el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "Students"),
      el("thead", {}, el("tr", {}, ...["Student", "Type", "Grade", "Guardian", "Log in", "Status", "Online status"].map((h) => el("th", { scope: "col" }, h)), el("th", { scope: "col" }, el("span", { class: "sr" }, "Actions")))), body), empty),
    el("p", { class: "read-note" }, "Payments are handled by the cashier and are not shown to registrars. Students log in with their LRN. Those who registered use the password they chose, once you approve them. A student the school uploaded has no password until they ask: give them one here. You can also reset a lost one.")];
}

const profile = () => [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your account")), kv([["Name", me.name], ["Log in username", me.email], ["Role", "Registrar"], ["School", me.school_name]]), ...passwordLink())];

/* ---------- edit dialog ---------- */
const field = (id, label, extra = {}) => el("label", {}, label, el("input", { id, autocomplete: "off", ...extra }));
const statusSelect = el("select", { id: "rg-status" }, el("option", {}, "Active"), el("option", {}, "Inactive"));
const studentRecord = {
  extra: el("label", { for: "rg-status" }, el("span", {}, "Status"), statusSelect),
  fill(s) { statusSelect.value = s.status; },
  async save(s, core, details, fail) {
    try {
      await api("PATCH", `/portal/registrar/students/${s.id}/`, { ...core, status: statusSelect.value });
      await api("PATCH", `/students/${s.id}/details/`, details);
    } catch (x) { fail(x instanceof ApiError ? x.message : "Could not reach the server. Check your connection and try again."); return false; }
    await show();
    return true;
  },
};
const editStudent = (s) => openDetails(s, { say: announce, record: studentRecord });

/* ---------- add parent: the same form as the school admin's ---------- */
const kidsSearch = el("input", { id: "u-kids-q", type: "search", autocomplete: "off", placeholder: "For example: Santos or 123456789012" });
const kidsList = el("div", { id: "u-kids-list" });
const kidsNote = el("small", { class: "hint", role: "status" });
const parentDialog = el("dialog", { class: "staff", "aria-labelledby": "rp-title" },
  el("form", { id: "rp-form", novalidate: true },
    el("h2", { id: "rp-title" }, "Add parent"),
    el("div", { class: "st-names" }, field("rp-last", "Last name", { required: true, maxlength: 70 }), field("rp-first", "First name", { required: true, maxlength: 70 }), field("rp-middle", "Middle name", { maxlength: 70 })),
    field("rp-contact", "Contact number", { type: "tel", maxlength: 40 }),
    field("rp-email", "Email or username", { required: true, autocapitalize: "none", spellcheck: "false" }),
    field("rp-pw", "Password", { type: "password", autocomplete: "new-password", required: true, maxlength: 256, placeholder: "At least 8 characters" }),
    el("fieldset", { class: "kids" }, el("legend", {}, "Children"), el("label", { for: "u-kids-q" }, "Find a student by LRN or name"), kidsSearch, kidsList, kidsNote),
    el("p", { class: "form-error", id: "rp-error", role: "alert" }),
    el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, "Cancel"), el("button", { class: "btn", type: "submit" }, "Add parent"))));
document.body.append(parentDialog);
lockDialog(parentDialog);
addPasswordEye($("rp-pw"));
const passwordAgain = addRetype($("rp-pw"));
const kidPicker = childPicker(kidsList, kidsSearch, kidsNote);

function openParentDialog() {
  $("rp-form").reset();
  $("rp-error").textContent = "";
  kidPicker.fill(students);
  parentDialog.showModal();
  $("rp-last").focus();
}
$("rp-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("rp-error");
  const val = (id) => $(id).value.trim();
  const fail = (id, message) => { err.textContent = message; $(id).focus(); };
  if (!val("rp-last")) return fail("rp-last", "Enter the parent’s last name.");
  if (!val("rp-first")) return fail("rp-first", "Enter the parent’s first name.");
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(val("rp-email")) && !/^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$/.test(val("rp-email"))) return fail("rp-email", "Enter an email address, or a username of 3 to 40 letters, numbers, dots, dashes or underscores.");
  const password = $("rp-pw").value;
  if (password.length < 8) return fail("rp-pw", TOO_SHORT);
  if (password !== passwordAgain.value) { err.textContent = NO_MATCH; passwordAgain.focus(); return; }
  const body = { password, last_name: val("rp-last"), first_name: val("rp-first"), middle_name: val("rp-middle"), contact_number: val("rp-contact"), email: val("rp-email"), students: kidPicker.ids() };
  try { await api("POST", "/portal/registrar/parents/", body); }
  catch (x) { err.textContent = x instanceof ApiError ? x.message : "Could not reach the server. Check your connection and try again."; return; }
  parentDialog.close();
  const name = `${body.first_name} ${body.last_name}`;
  await show();
  announce(`Added ${name}. They can log in now.`);
});

function staffView() {
  const body = el("tbody");
  redraw = () => body.replaceChildren(...staff.map((u) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, u.name + (u.id === me.id ? " (you)" : ""))),
    el("td", { "data-label": "Role" }, u.role === "Cashier" ? "School Cashier" : u.role),
    el("td", { "data-label": "Online status" }, ...presence(u)))));
  redraw();
  return [el("section", { class: "panel" }, el("div", { class: "table-wrap" }, el("table", { class: "single" },
    el("caption", { class: "sr" }, "Teachers and staff"),
    el("thead", {}, el("tr", {}, ...["Name", "Role", "Online status"].map((h) => el("th", { scope: "col" }, h)))), body)))];
}

// Who is online changes by itself, so the list on screen reloads.
setInterval(async () => {
  if (!me || !["staff", "students"].includes(current) || document.hidden || document.activeElement?.closest("tbody")) return;
  try {
    if (current === "staff") staff = await api("GET", "/portal/registrar/staff/?live");
    else students = await api("GET", "/portal/registrar/students/?live");
    redraw();
  } catch { /* the next tick tries again */ }
}, 30000);

async function show() {
  const name = location.hash.slice(1);
  current = VIEWS[name] ? name : "dashboard";
  const v = VIEWS[current];
  drawNav(VIEWS, current);
  setHead(current === "dashboard" ? `Welcome, ${inOrder(me.name).split(/\s+/)[0]}` : v.title, current === "dashboard" ? `${me.school_name}. ${v.sub}.` : v.sub);
  $("add-parent").hidden = current !== "students";
  $("walk-in").hidden = !["students", "enrollment"].includes(current);
  if (["dashboard", "students", "enrollment"].includes(current)) students = await api("GET", "/portal/registrar/students/");
  if (current === "enrollment") await Promise.all([applications.reload(), api("GET", "/applications/link/").then(registration.set)]);
  if (current === "staff") staff = await api("GET", "/portal/registrar/staff/");
  if (current === "files") await files.reload();
  const news = current === "announcements" ? await noticesPage(refreshBell, true) : null;
  $("content").replaceChildren(...(v.soon ? soonCard(v) : { dashboard, students: studentsView, staff: staffView, enrollment: enrollmentView, files: () => [files.root], announcements: () => news, profile }[current]()));
}

export async function startRegistrar(user) {
  me = user;
  $("signout").prepend(icon("logout", 22));
  $("add-parent").addEventListener("click", openParentDialog);
  addEventListener("hashchange", show);
  refreshBell = startBell({ notices: [SCHOOL, LETS], chat: chat.show, open: (id) => {
    if (location.hash === "#enrollment") applications.reload().catch(() => {}); // no hashchange to do it
    else location.hash = "enrollment";
    if (id) applications.review(id);
  } });
  await show();
}
