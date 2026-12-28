// "What it covers" on the landing page: four tabs, each with a small demo. Made-up data, nothing is sent.
import { icon } from "./charts.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };

/* tabs */
const tabs = [...document.querySelectorAll(".cv-tabs [role=tab]")];
function show(tab) {
  for (const t of tabs) {
    const on = t === tab;
    t.setAttribute("aria-selected", on);
    t.tabIndex = on ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = !on;
  }
}
tabs.forEach((t, i) => {
  t.prepend(icon(t.dataset.icon, 24));
  t.addEventListener("click", () => show(t));
  t.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = tabs[(i + step + tabs.length) % tabs.length];
    show(next);
    next.focus();
  });
});

/* student records: search, and switch a student between active and inactive */
const students = [["2026-001", "Emma Parker", "Grade 7"], ["2026-002", "Jack Miller", "Grade 9"], ["2026-003", "Lily Carter", "Grade 4"], ["2026-004", "Noah Parker", "Grade 2"]]
  .map(([no, name, grade]) => {
    const state = el("button", { type: "button", className: "cv-mini", textContent: "Active" });
    state.setAttribute("aria-label", `${name} is active. Change status`);
    const row = el("li", {}, el("span", {}, name, el("small", { textContent: `${no}, ${grade}` })), state);
    state.addEventListener("click", () => {
      const off = row.classList.toggle("off");
      state.textContent = off ? "Inactive" : "Active";
      state.setAttribute("aria-label", `${name} is ${off ? "inactive" : "active"}. Change status`);
      count();
    });
    $("cv-students").append(row);
    return { row, find: `${no} ${name}`.toLowerCase() };
  });
function count() {
  const needle = $("cv-q").value.trim().toLowerCase();
  for (const s of students) s.row.hidden = !s.find.includes(needle);
  const active = students.filter((s) => !s.row.classList.contains("off")).length;
  $("cv-bar").style.width = `${(active / students.length) * 100}%`;
  $("cv-count").textContent = students.every((s) => s.row.hidden) ? "No student matches. Check the name or number." : `${active} of ${students.length} students active.`;
}
$("cv-q").addEventListener("input", count);
count();

/* payments: void a receipt with a reason; it stays listed and leaves the total */
const money = (v) => v.toLocaleString("en-US", { minimumFractionDigits: 2 });
function receipts() {
  const list = [[1042, "Emma Parker", 1285], [1043, "Jack Miller", 1200], [1044, "Lily Carter", 155]];
  let total = list.reduce((sum, r) => sum + r[2], 0);
  $("cv-total").textContent = money(total);
  $("cv-receipts").replaceChildren(...list.map(([no, name, amount]) => {
    const why = el("select", {}, ...["Reason", "Wrong student", "Wrong amount", "Entered twice"].map((r, i) => el("option", { textContent: r, value: i ? r : "" })));
    why.setAttribute("aria-label", `Reason to void receipt ${no}`);
    const go = el("button", { type: "button", className: "cv-mini", textContent: "Void" });
    const note = el("small", { textContent: `Receipt ${no}` });
    const row = el("li", {}, el("span", {}, name, note), el("b", { textContent: money(amount) }), why, go);
    go.addEventListener("click", () => {
      if (!why.value) { $("cv-pay-note").textContent = "Choose a reason first."; why.focus(); return; }
      row.classList.add("off");
      note.textContent = `Receipt ${no}, voided: ${why.value}`;
      why.remove();
      go.remove();
      total -= amount;
      $("cv-total").textContent = money(total);
      $("cv-pay-note").textContent = `Receipt ${no} voided. It stays on file.`;
    });
    return row;
  }));
}
$("cv-reset").addEventListener("click", () => { receipts(); $("cv-pay-note").textContent = "Void a receipt to see the total change."; });
receipts();

// Buttons that act like a radio group: one pressed at a time.
function picks(box, names, choose) {
  const buttons = names.map((name, i) => el("button", { type: "button", textContent: name, onclick: () => press(i) }));
  const press = (i) => { buttons.forEach((b, n) => b.setAttribute("aria-pressed", n === i)); choose(i); };
  box.append(...buttons);
  press(0);
}

/* access: what each role can reach */
const AREAS = ["Staff accounts", "Student records", "Payments", "Timetable", "Grades", "Staff chat"];
const ROLES = {
  "School admin": ["Manages", "Manages", "Views", "Manages", "", "Joins"],
  "Registrar": ["Adds parents", "Adds and edits", "", "", "", "Joins"],
  "School cashier": ["", "Views and edits", "Records and voids", "", "", "Joins"],
  "Teacher": ["", "Own classes", "", "Own classes", "Enters", "Joins"],
  "Student": ["", "Own only", "Own only", "Own section", "", ""],
  "Parent": ["", "Own children", "Own children", "Own children", "", ""],
};
const tiles = AREAS.map((area) => el("li", {}, el("strong", { textContent: area }), el("span")));
$("cv-areas").append(...tiles);
picks($("cv-roles"), Object.keys(ROLES), (i) => Object.values(ROLES)[i].forEach((can, n) => {
  tiles[n].className = can ? "yes" : "no";
  tiles[n].lastChild.textContent = can || "No access";
}));

/* classes: one timetable, seen by different people */
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];
const PERIODS = [ // subject, section, teacher; two rows of five days
  ["Math", "Grade 7", "Ms. Reyes"], ["Science", "Grade 8", "Mr. Cruz"], ["Math", "Grade 8", "Ms. Reyes"], ["English", "Grade 7", "Mr. Cruz"], ["Math", "Grade 7", "Ms. Reyes"],
  ["English", "Grade 8", "Mr. Cruz"], ["Math", "Grade 8", "Ms. Reyes"], ["Science", "Grade 7", "Mr. Cruz"], ["Math", "Grade 7", "Ms. Reyes"], ["Science", "Grade 8", "Mr. Cruz"],
];
const cells = PERIODS.map(([subject, section, teacher]) => el("div", {}, el("strong", { textContent: subject }), el("small", { textContent: section }), el("small", { textContent: teacher })));
$("cv-week").append(...DAYS.map((d) => el("b", { textContent: d })), ...cells);
picks($("cv-views"), ["Whole school", "Teacher: Ms. Reyes", "Student: Grade 7"], (i) => {
  const mine = (p) => i === 0 || (i === 1 ? p[2] === "Ms. Reyes" : p[1] === "Grade 7");
  cells.forEach((c, n) => c.classList.toggle("off", !mine(PERIODS[n])));
  $("cv-week-note").textContent = `${PERIODS.filter(mine).length} of ${PERIODS.length} periods shown.`;
});
