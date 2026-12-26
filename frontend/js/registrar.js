// Registrar dashboard. Registrars keep student profiles; the API never gives them payment details.
import { api, ApiError } from "./api.js";
import { lockDialog } from "./dialogs.js";
import { GRADES, setGrade, nameParts } from "./grades.js";
import { bars, icon, statCards } from "./charts.js";
import { $, el, plural, drawNav, soonCard, setHead, kv } from "./portal-kit.js";
import { inOrder } from "./names.js";
import { childPicker } from "./kids.js";
import { staffChat } from "./chat.js";
import { showCredentials } from "./credentials.js";
import { makeApplications } from "./applications.js";
import { detailsButton } from "./student-details.js";
import { registrationLink } from "./registration-link.js";

const VIEWS = {
  dashboard: { title: "Dashboard", sub: "Enrollment overview and pending tasks", icon: "grid" },
  enrollment: { title: "Enrollment", sub: "Review online applications, enroll new students and move returning students up", icon: "clipboard" },
  students: { title: "Student Records", sub: "Add, update and manage student profiles", icon: "users" },
  documents: { title: "Student Documents", sub: "Manage submitted requirements and files", icon: "folder", soon: "Student Documents is not built yet. It will keep each student's submitted requirements and files." },
  transfer: { title: "Student Transfer", sub: "Process incoming and outgoing transfers", icon: "swap", soon: "Student Transfer is not built yet. Until then, set a leaving student to Inactive on Student Records." },
  announcements: { title: "Announcements", sub: "View school announcements", icon: "bell", soon: "Announcements are not built yet. Notices from your school will appear here." },
  profile: { title: "My Profile", sub: "Your account", icon: "user", own: true },
};

let me, students = [], current = "dashboard", editing = null;
const gradeOf = (s) => s.grade || "No grade";
const byNumber = (a, b) => a.localeCompare(b, undefined, { numeric: true });

const chat = staffChat();
const applications = makeApplications({ say: (m) => announce(m), onApproved: async () => { students = await api("GET", "/portal/registrar/students/"); } });
const registration = registrationLink({ say: (m) => announce(m) });

function dashboard() {
  queueMicrotask(chat.start); // after the box is on the page
  const active = students.filter((s) => s.status === "Active");
  const map = new Map();
  for (const s of active) map.set(gradeOf(s), (map.get(gradeOf(s)) ?? 0) + 1);
  const stats = el("dl", { class: "stats" });
  statCards(stats, [
    { icon: "users", tone: 2, label: "Active students", value: String(active.length), caption: "On the school's records" },
    { icon: "ban", tone: 4, label: "Inactive", value: String(students.length - active.length), caption: "Left or not enrolled now" },
    { icon: "cap", tone: 1, label: "Grade levels", value: String(map.size), caption: "Among active students" },
    { icon: "clipboard", tone: 3, label: "Missing details", value: String(students.filter((s) => !s.grade || !s.guardian_name || !s.guardian_phone).length), caption: "No grade or guardian on file" },
  ]);
  const chart = el("div");
  bars(chart, [...map].sort((a, b) => byNumber(a[0], b[0])).map(([label, value]) => ({ label, value })), (n) => plural(n, "student"));
  const latest = [...students].sort((a, b) => b.id - a.id).slice(0, 5);
  return [stats, chat, el("div", { class: "panels even" },
    el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Students by grade")), chart),
    el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Newest records"), el("a", { class: "panel-note", href: "#students" }, "See all")),
      el("ul", { class: "mini-list" }, ...(latest.length ? latest.map((s) => el("li", {}, el("span", {}, s.name, el("small", {}, gradeOf(s))), el("span", { class: "amt" }, s.student_no))) : [el("li", {}, "No students yet. Add one on Student Records.")]))))];
}

function enrollmentView() {
  const q = el("input", { type: "search", placeholder: "Name or student number", autocomplete: "off", "aria-label": "Find a returning student" });
  const list = el("ul", { class: "enroll-list" });
  const note = el("p", { class: "read-note" });
  const draw = () => {
    const needle = q.value.trim().toLowerCase();
    const found = needle ? students.filter((s) => `${s.name} ${s.student_no}`.toLowerCase().includes(needle)).slice(0, 8) : [];
    note.textContent = needle ? (found.length ? "" : "No student matches. If they are new to the school, add them with Add new student.") : "Type a name or student number to find a returning student.";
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
      return el("li", {}, el("span", { class: "who" }, el("strong", {}, s.name), el("small", {}, `No. ${s.student_no}, now ${s.grade || "no grade"}`, ...(s.grade ? [", ", s.section_name ? s.section_name : el("span", { class: "no-section" }, "no section yet")] : []), s.status === "Inactive" ? ", inactive" : "")), pick, go);
    }));
  };
  q.addEventListener("input", draw);
  draw();
  return [applications.root, registration.root, el("div", { class: "panels even" },
    el("section", { class: "panel", "aria-labelledby": "en-new" }, el("div", { class: "panel-head" }, el("h2", { id: "en-new" }, "New student")),
      el("p", {}, "For a student who has never been enrolled in this school. You enter their details. The school admin sets their section."),
      el("button", { class: "btn", type: "button", onclick: () => openDialog(null) }, "Add new student")),
    el("section", { class: "panel", "aria-labelledby": "en-old" }, el("div", { class: "panel-head" }, el("h2", { id: "en-old" }, "Returning student")),
      el("p", {}, "For a student already on file who passed or was accelerated. Only the grade level changes. Their other details stay as they are."),
      el("label", { class: "search" }, "Find the student", q), note, list)),
    el("p", { class: "read-note" }, "A student's section belongs to one grade level. When the grade level changes, the old section is cleared and you choose the new one on Student Records.")];
}

function studentsView() {
  const q = el("input", { type: "search", placeholder: "Name, student number or guardian", autocomplete: "off" });
  const grade = el("select", {}, el("option", { value: "" }, "All grades"), ...[...new Set(students.map(gradeOf))].sort(byNumber).map((g) => el("option", {}, g)));
  const status = el("select", {}, el("option", { value: "" }, "All statuses"), el("option", {}, "Active"), el("option", {}, "Inactive"));
  const body = el("tbody");
  const empty = el("div", { class: "empty" }, el("p"));
  const draw = () => {
    const n = q.value.trim().toLowerCase();
    const idle = !n && !grade.value && !status.value;
    const rows = idle ? [] : students.filter((s) => (!n || [s.name, s.student_no, s.guardian_name].some((x) => x.toLowerCase().includes(n))) && (!grade.value || gradeOf(s) === grade.value) && (!status.value || s.status === status.value));
    body.replaceChildren(...rows.map((s) => el("tr", {},
      el("td", {}, el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, s.student_no)),
      el("td", { "data-label": "Grade" }, s.grade || "None", s.grade ? el("span", { class: s.section_name ? "u-email" : "u-email no-section" }, s.section_name || "No section yet") : ""),
      el("td", { "data-label": "Guardian" }, s.guardian_name ? `${s.guardian_name}${s.guardian_phone ? `, ${s.guardian_phone}` : ""}` : "None"),
      el("td", { "data-label": "Status" }, el("span", { class: `status status-${s.status}` }, s.status)),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Edit ${s.name}`, onclick: () => openDialog(s) }, "Edit"), detailsButton(s, { say: announce, canEdit: true }))))));
    empty.hidden = rows.length > 0;
    empty.firstChild.textContent = idle ? (students.length ? "Search for a student, or choose a grade level or status, to see students." : "No students yet. Select Add student to add the first one.") : "No students match these filters.";
  };
  for (const c of [q, grade, status]) c.addEventListener("input", draw);
  draw();
  return [el("form", { class: "toolbar", role: "search", "aria-label": "Filter students", onsubmit: (e) => e.preventDefault() },
      el("label", { class: "search" }, "Search students", q), el("label", {}, "Grade", grade), el("label", {}, "Status", status)),
    el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "Students"),
      el("thead", {}, el("tr", {}, ...["Student", "Grade", "Guardian", "Status"].map((h) => el("th", { scope: "col" }, h)), el("th", { scope: "col" }, el("span", { class: "sr" }, "Actions")))), body), empty),
    el("p", { class: "read-note" }, "Payments are handled by the cashier and are not shown to registrars. Log ins for students are added by the school admin.")];
}

const profile = () => [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Your account")), kv([["Name", me.name], ["Log in name", me.email], ["Role", "Registrar"], ["School", me.school_name]]))];

/* ---------- add / edit dialog ---------- */
const field = (id, label, extra = {}) => el("label", {}, label, el("input", { id, autocomplete: "off", ...extra }));
const dialog = el("dialog", { class: "student", "aria-labelledby": "rg-title" },
  el("form", { id: "rg-form", novalidate: true },
    el("h2", { id: "rg-title" }),
    el("div", { class: "st-cols" },
      el("fieldset", {}, el("legend", {}, "Student"),
        field("rg-no", "Student ID number", { required: true, maxlength: 32 }),
        el("div", { class: "st-names" }, field("rg-last", "Last name", { required: true, maxlength: 70 }), field("rg-first", "First name", { required: true, maxlength: 70 }), field("rg-middle", "Middle name", { maxlength: 70 })),
        field("rg-contact", "Contact number", { type: "tel", maxlength: 40 })),
      el("fieldset", {}, el("legend", {}, "Class and guardian"),
        el("label", {}, "Grade", el("select", { id: "rg-grade" })),
        field("rg-guardian", "Guardian name"), field("rg-phone", "Guardian phone", { inputmode: "tel" }),
        el("label", { id: "rg-status-label" }, "Status", el("select", { id: "rg-status" }, el("option", {}, "Active"), el("option", {}, "Inactive"))))),
    el("p", { class: "form-error", id: "rg-error", role: "alert" }),
    el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, "Cancel"), el("button", { class: "btn", type: "submit", id: "rg-submit" }))));
document.body.append(dialog);
lockDialog(dialog);

async function openDialog(s) {
  editing = s;
  $("rg-title").textContent = s ? "Edit student" : "Add student";
  $("rg-submit").textContent = s ? "Save changes" : "Add student";
  $("rg-status-label").hidden = !s;
  [$("rg-last").value, $("rg-first").value, $("rg-middle").value] = nameParts(s); $("rg-contact").value = s?.contact_number ?? ""; $("rg-no").value = s?.student_no ?? ""; setGrade($("rg-grade"), s?.grade ?? "");
  $("rg-guardian").value = s?.guardian_name ?? ""; $("rg-phone").value = s?.guardian_phone ?? ""; $("rg-status").value = s?.status ?? "Active";
  $("rg-error").textContent = "";
  dialog.showModal();
  $("rg-no").focus();
}
$("rg-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("rg-error");
  const body = { last_name: $("rg-last").value.trim(), first_name: $("rg-first").value.trim(), middle_name: $("rg-middle").value.trim(), contact_number: $("rg-contact").value.trim(), student_no: $("rg-no").value.trim(), grade: $("rg-grade").value.trim(), guardian_name: $("rg-guardian").value.trim(), guardian_phone: $("rg-phone").value.trim() };
  if (editing) body.status = $("rg-status").value;
  if (!body.student_no) { err.textContent = "Enter the student ID number."; $("rg-no").focus(); return; }
  if (!body.last_name) { err.textContent = "Enter the student’s last name."; $("rg-last").focus(); return; }
  if (!body.first_name) { err.textContent = "Enter the student’s first name."; $("rg-first").focus(); return; }
  try {
    if (editing) await api("PATCH", `/portal/registrar/students/${editing.id}/`, body);
    else await api("POST", "/portal/registrar/students/", body);
  } catch (x) { err.textContent = x instanceof ApiError ? x.message : "Could not reach the server. Check your connection and try again."; return; }
  dialog.close();
  const toastMsg = editing ? `Saved changes to ${body.first_name} ${body.last_name}` : `Added ${body.first_name} ${body.last_name}`;
  await show();
  announce(toastMsg);
});
function announce(msg) {
  let t = $("rg-toast");
  if (!t) { t = el("div", { class: "toast", id: "rg-toast", role: "status", "aria-live": "polite" }); document.body.append(t); }
  t.textContent = msg; t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 3500);
}

/* ---------- add parent: the same form as the school admin's ---------- */
const kidsSearch = el("input", { id: "u-kids-q", type: "search", autocomplete: "off", placeholder: "For example: 2026-001 or Santos" });
const kidsList = el("div", { id: "u-kids-list" });
const kidsNote = el("small", { class: "hint", role: "status" });
const parentDialog = el("dialog", { class: "staff", "aria-labelledby": "rp-title" },
  el("form", { id: "rp-form", novalidate: true },
    el("h2", { id: "rp-title" }, "Add parent"),
    el("div", { class: "st-names" }, field("rp-last", "Last name", { required: true, maxlength: 70 }), field("rp-first", "First name", { required: true, maxlength: 70 }), field("rp-middle", "Middle name", { maxlength: 70 })),
    field("rp-contact", "Contact number", { type: "tel", maxlength: 40 }),
    field("rp-email", "Email or username", { required: true, autocapitalize: "none", spellcheck: "false" }),
    el("fieldset", { class: "kids" }, el("legend", {}, "Children"), el("label", { for: "u-kids-q" }, "Find a student by ID number or name"), kidsSearch, kidsList, kidsNote),
    el("p", { class: "form-error", id: "rp-error", role: "alert" }),
    el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, "Cancel"), el("button", { class: "btn", type: "submit" }, "Add parent"))));
document.body.append(parentDialog);
lockDialog(parentDialog);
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
  const body = { last_name: val("rp-last"), first_name: val("rp-first"), middle_name: val("rp-middle"), contact_number: val("rp-contact"), email: val("rp-email"), students: kidPicker.ids() };
  let created;
  try { created = await api("POST", "/portal/registrar/parents/", body); }
  catch (x) { err.textContent = x instanceof ApiError ? x.message : "Could not reach the server. Check your connection and try again."; return; }
  parentDialog.close();
  const name = `${body.first_name} ${body.last_name}`;
  await show();
  announce(`Added ${name}`);
  showCredentials({ title: `Log in details for ${name}`, user: created, password: created.temporary_password });
});

async function show() {
  const name = location.hash.slice(1);
  current = VIEWS[name] ? name : "dashboard";
  const v = VIEWS[current];
  drawNav(VIEWS, current);
  setHead(current === "dashboard" ? `Welcome, ${inOrder(me.name).split(/\s+/)[0]}` : v.title, current === "dashboard" ? `${me.school_name}. ${v.sub}.` : v.sub);
  $("add-student").hidden = $("add-parent").hidden = current !== "students";
  if (["dashboard", "students", "enrollment"].includes(current)) students = await api("GET", "/portal/registrar/students/");
  if (current === "enrollment") await Promise.all([applications.reload(), api("GET", "/applications/link/").then(registration.set)]);
  $("content").replaceChildren(...(v.soon ? soonCard(v) : { dashboard, students: studentsView, enrollment: enrollmentView, profile }[current]()));
}

export async function startRegistrar(user) {
  me = user;
  $("school-tag").textContent = "Registrar Portal";
  $("signout").prepend(icon("logout", 22));
  $("add-student").addEventListener("click", () => openDialog(null));
  $("add-parent").addEventListener("click", openParentDialog);
  addEventListener("hashchange", show);
  await show();
}
