// The school admin's Reports section: grade results, money collected and student data, each as a Word, Excel or PDF file.
import { api, ApiError } from "./api.js";
import { bars, statCards } from "./charts.js";
import { downloadDocx, downloadPdf, downloadXlsx } from "./export.js";
import { el } from "./portal-kit.js";

const $ = (id) => document.getElementById(id);
const money = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const message = (e) => (e instanceof ApiError ? e.message : "Could not load the report. Check your connection and try again.");
const RULE = "A subject passes when the average of its four quarters is 75 or higher. One failed subject fails the student. A student with a missing quarter is incomplete.";

const CLASS_LIST = [["student_no", "LRN"], ["name", "Name"], ["grade", "Grade"], ["section", "Section"], ["status", "Status"],
  ["guardian_name", "Guardian"], ["guardian_phone", "Guardian phone"]];
const PERSONAL = [["contact_number", "Contact number"], ["kind", "Registering as"], ["name_extension", "Name extension"], ["birth_date", "Birth date"],
  ["sex", "Sex"], ["birth_place", "Place of birth"], ["mother_tongue", "Mother tongue"], ["strand", "Strand or track"], ["previous_school", "Previous school"],
  ["address", "Home address"], ["email", "Email"], ["father_name", "Father's name"], ["father_phone", "Father's phone"], ["mother_name", "Mother's name"],
  ["mother_phone", "Mother's phone"], ["guardian_relationship", "Guardian is their"], ["documents", "Documents received"]];

let grades = null; // the grade report on screen
let collections = null; // the money report on screen
let file = null; // { doc, name } waiting for a file type

function chooseType(doc, name, { sub, excelOnly = false }) {
  file = { doc, name };
  $("dl-sub").textContent = sub;
  document.querySelectorAll("[data-export]").forEach((b) => { b.hidden = excelOnly && b.dataset.export !== "xlsx"; });
  $("download-dialog").showModal();
}

/* ---------- grades ---------- */
// One bar per section: how much of it passed, failed or is not finished. The numbers beside it say the same in words.
const resultBar = (s) => el("span", { class: "result-bar", "aria-hidden": "true" },
  ...["passed", "failed", "incomplete"].filter((k) => s[k]).map((k) => el("i", { class: `r-${k}`, style: `flex-grow:${s[k]}` })));
const subjectsText = (f) => f.subjects.map((x) => `${x.name} ${x.grade}`).join(", ");

function renderGrades() {
  const r = grades;
  $("rg-result").hidden = !r;
  $("rg-download").disabled = !r;
  if (!r) return;
  const t = r.totals, all = t.passed + t.failed + t.incomplete;
  const share = (n) => (all ? `${Math.round((n / all) * 100)}% of ${all}` : "No students yet");
  statCards($("rg-stats"), [
    { icon: "cap", tone: 1, label: "Passed", value: String(t.passed), caption: share(t.passed) },
    { icon: "ban", tone: 4, label: "Failed", value: String(t.failed), caption: share(t.failed) },
    { icon: "clipboard", tone: 3, label: "Incomplete", value: String(t.incomplete), caption: share(t.incomplete) },
  ]);
  $("rg-sections").replaceChildren(...r.sections.map((s) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, `${s.grade_level}, ${s.section}`), resultBar(s)),
    el("td", { class: "num", "data-label": "Passed" }, String(s.passed)),
    el("td", { class: "num", "data-label": "Failed" }, String(s.failed)),
    el("td", { class: "num", "data-label": "Incomplete" }, String(s.incomplete)))));
  $("rg-failed").replaceChildren(...r.failed.map((f) => el("tr", {},
    el("td", {}, el("span", { class: "u-name" }, f.name), el("span", { class: "u-email" }, `LRN ${f.student_no}`)),
    el("td", { "data-label": "Grade and section" }, `${f.grade_level}, ${f.section}`),
    el("td", { "data-label": "Failed subjects" }, subjectsText(f)))));
  $("rg-empty").hidden = r.sections.length > 0;
  $("rg-none").hidden = r.failed.length > 0;
}

async function loadGrades() {
  const year = $("rg-year").value;
  $("rg-error").textContent = "";
  try {
    grades = year ? await api("GET", `/school/reports/grades/?year=${year}`) : null;
  } catch (e) { grades = null; $("rg-error").textContent = message(e); }
  if (!year) $("rg-error").textContent = "Add a school year in Academics first.";
  renderGrades();
}

function gradesDoc() {
  const r = grades;
  return {
    title: "Grade results", lines: [r.school, `School year ${r.school_year}`, RULE],
    summary: [["Passed", String(r.totals.passed)], ["Failed", String(r.totals.failed)], ["Incomplete", String(r.totals.incomplete)]],
    tables: [
      { heading: "By section", head: ["Grade", "Section", "Passed", "Failed", "Incomplete"], right: [2, 3, 4],
        rows: r.sections.map((s) => [s.grade_level, s.section, String(s.passed), String(s.failed), String(s.incomplete)]) },
      { heading: "Failed students", head: ["LRN", "Name", "Grade", "Section", "Failed subjects"],
        rows: r.failed.map((f) => [f.student_no, f.name, f.grade_level, f.section, subjectsText(f)]) },
    ],
  };
}

/* ---------- money ---------- */
const period = (r) => (r.from === r.to ? r.from : `${r.from} to ${r.to}`);
function renderMoney() {
  const r = collections;
  $("rm-result").hidden = !r;
  if (!r) return;
  statCards($("rm-stats"), [
    { icon: "wallet", tone: 3, label: "Collected", value: money(r.total), caption: `${r.count} ${r.count === 1 ? "receipt" : "receipts"}` },
    { icon: "ban", tone: 4, label: "Voided", value: String(r.voided), caption: "Not in the totals" },
  ]);
  bars($("rm-cats"), r.by_category.map((c) => ({ label: c.category, value: Number(c.total) })), money);
  bars($("rm-methods"), r.by_method.map((m) => ({ label: m.method, value: Number(m.total) })), money);
  $("rm-rows").replaceChildren(...r.payments.map((p) => el("tr", {},
    el("td", { "data-label": "Receipt" }, p.receipt),
    el("td", {}, el("span", { class: "u-name" }, p.student_name), el("span", { class: "u-email" }, `LRN ${p.student_no}`)),
    el("td", { "data-label": "Date and time" }, when(p.created_at)),
    el("td", { "data-label": "Mode of payment" }, p.method),
    el("td", { "data-label": "Status" }, el("span", { class: `status status-${p.status}` }, p.status)),
    el("td", { class: "num", "data-label": "Amount" }, money(p.amount)))));
  $("rm-empty").hidden = r.payments.length > 0;
}

/** Fetch the dates chosen. Returns false, with the reason on screen, when that fails. */
async function loadMoney() {
  $("rm-error").textContent = "";
  try {
    collections = await api("GET", `/school/reports/collections/?start=${$("rm-from").value}&end=${$("rm-to").value}`);
  } catch (e) { collections = null; $("rm-error").textContent = message(e); }
  renderMoney();
  return !!collections;
}

function moneyDoc() {
  const r = collections;
  return {
    title: "Financial report", lines: [r.school, period(r)],
    summary: [["Collected", money(r.total)], ["Receipts", String(r.count)], ["Voided", String(r.voided)]],
    tables: [
      { heading: "By fee category", head: ["Category", "Receipts", "Amount"], right: [1, 2], rows: r.by_category.map((c) => [c.category, String(c.count), Number(c.total)]) },
      { heading: "By mode of payment", head: ["Mode of payment", "Receipts", "Amount"], right: [1, 2], rows: r.by_method.map((m) => [m.method, String(m.count), Number(m.total)]) },
      { heading: "Receipts", head: ["Receipt", "Student", "Date and time", "Mode of payment", "Status", "Amount"], right: [5],
        rows: r.payments.map((p) => [p.receipt, p.student_name, when(p.created_at), p.method, p.status, Number(p.amount)]) },
    ],
  };
}

/* ---------- student data ---------- */
async function downloadStudents() {
  const details = $("rs-details").checked;
  $("rs-error").textContent = "";
  let data;
  try {
    data = await api("GET", `/school/reports/students/${details ? "?details=1" : ""}`);
  } catch (e) { $("rs-error").textContent = message(e); return; }
  if (!data.students.length) { $("rs-error").textContent = "There are no students to download yet."; return; }
  const columns = details ? [...CLASS_LIST, ...PERSONAL] : CLASS_LIST;
  chooseType({
    title: "Student data", lines: [data.school, `As of ${ymd(new Date())}`], summary: [["Students", String(data.students.length)]],
    tables: [{ heading: "Students", head: columns.map(([, label]) => label), rows: data.students.map((s) => columns.map(([key]) => String(s[key] ?? ""))) }],
  }, `Student data ${ymd(new Date())}`, { sub: details ? "With personal details. Excel only: it is too wide for a page." : "Class list", excelOnly: details });
}

/* ---------- wiring ---------- */
function showPane(name) {
  document.querySelectorAll("[data-rep]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.rep === name)));
  document.querySelectorAll("[data-pane]").forEach((p) => { p.hidden = p.dataset.pane !== name; });
}
document.querySelectorAll("[data-rep]").forEach((b) => b.addEventListener("click", () => showPane(b.dataset.rep)));
$("rg-year").addEventListener("change", loadGrades);
$("rg-download").addEventListener("click", () => chooseType(gradesDoc(), `Grade results ${grades.school_year}`, { sub: `School year ${grades.school_year}` }));
$("rm-form").addEventListener("submit", (e) => { e.preventDefault(); loadMoney(); });
$("rm-download").addEventListener("click", async () => {
  // The file is of the dates in the boxes, so fetch again if they changed since View.
  if (!(collections && collections.from === $("rm-from").value && collections.to === $("rm-to").value) && !(await loadMoney())) return;
  chooseType(moneyDoc(), `Financial report ${period(collections)}`, { sub: period(collections) });
});
$("rs-download").addEventListener("click", downloadStudents);
document.querySelectorAll("[data-export]").forEach((b) => b.addEventListener("click", () => {
  ({ docx: downloadDocx, xlsx: downloadXlsx, pdf: downloadPdf })[b.dataset.export](file.doc, file.name);
  $("download-dialog").close();
}));

/** Fill the pickers and fetch both reports. years: the school's school years. */
export async function loadReports(years) {
  const select = $("rg-year"), chosen = select.value;
  select.replaceChildren(...years.map((y) => new Option(y.name, y.id)));
  select.value = years.some((y) => String(y.id) === chosen) ? chosen : String((years.find((y) => y.is_current) ?? years[0])?.id ?? "");
  const today = new Date();
  if (!$("rm-from").value) {
    $("rm-from").value = ymd(new Date(today.getFullYear(), today.getMonth(), 1));
    $("rm-to").value = ymd(today);
  }
  await Promise.all([loadGrades(), loadMoney()]);
}
