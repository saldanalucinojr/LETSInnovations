// Upload a list of students or employees: a CSV file is read in the browser, shown, then saved by the server, all of it or nothing.
import { readRows, readStudents } from "./student-csv.js";
import { downloadTemplate } from "./export.js";
import { lockDialog } from "./dialogs.js";
import { hasLrn } from "./accounting-till.js";

const COLUMNS = {
  lrn: ["LRN", "learnerreferencenumber"],
  last_name: ["Last name", "surname", "familyname"],
  first_name: ["First name", "givenname"],
  middle_name: ["Middle name"],
  grade: ["Grade level", "grade"],
  section: ["Section"],
  guardian_name: ["Guardian", "guardianname", "parent", "parentguardian"],
  phone: ["Guardian's phone", "guardianphone", "phone", "contactnumber"],
};
const NEEDED = ["lrn", "last_name", "first_name", "grade"];

/** kit: helpers of accounting.js. people: everyone on file, to show who is new. */
export function uploadForm({ el, call, table, button, link, count, problem, done }, people) {
  const fullName = (r) => `${r.last_name}, ${[r.first_name, r.middle_name].filter(Boolean).join(" ")}`, plainName = (n) => n.toLowerCase().split(/\s+/).join(" ").trim();
  const students = people.filter((p) => p.kind === "Student"), byCode = new Map(students.map((p) => [p.code, p])), waiting = new Map(students.filter((p) => !hasLrn(p)).map((p) => [plainName(p.name), p]));
  const onFile = (r) => byCode.get(r.lrn) ?? waiting.get(plainName(fullName(r)));
  const what = (r) => { const p = onFile(r); return !p ? "New" : plainName(p.name) === plainName(fullName(r)) ? "Updated" : `Updated. Renames ${p.name}`; };
  listForm({ el, call, link, count, problem, done }, {
    title: "Upload students", noun: "student", path: "customers/import/", key: "students", template: "Student list", columns: COLUMNS,
    read: (bytes) => readStudents(bytes, COLUMNS, NEEDED),
    known: (r) => !!onFile(r),
    preview: (list) => table([["Line", (r) => String(r.line)], ["LRN", (r) => r.lrn || "None"], ["Name", fullName], ["Grade and section", (r) => [r.grade, r.section].filter(Boolean).join(", ")], ["", what]], list),
    note: "A student already on file is updated, so you can upload again each school year. Nobody is ever removed. Only K-1 and K-2 may have no LRN.",
  });
}

const EMPLOYEE_COLUMNS = {
  last_name: ["Last name", "surname", "familyname"],
  first_name: ["First name", "givenname"],
  middle_name: ["Middle name"],
  position: ["Position", "jobtitle"],
  monthly_salary: ["Monthly salary", "salary"],
  minimum_wage: ["Minimum wage (yes or no)", "minimumwage"],
  phone: ["Phone", "contactnumber"],
  email: ["Email"],
  address: ["Address"],
  sss_no: ["SSS number", "sss", "sssno"],
  philhealth_no: ["PhilHealth number", "philhealth", "philhealthno"],
  pagibig_no: ["Pag-IBIG number", "pagibig", "pagibigno"],
  tin: ["TIN"],
};

/** A line as the server takes it. An empty minimum wage box keeps what is on file, so it is not sent. */
function employeeRow({ minimum_wage, ...r }) {
  const wage = minimum_wage.trim().toLowerCase();
  if (wage && !["yes", "y", "no", "n"].includes(wage)) throw new Error(`Line ${r.line}: type yes or no under Minimum wage, or leave it empty.`);
  const row = { ...r, monthly_salary: r.monthly_salary.replace(/[₱,\s]|php/gi, "") };
  if (wage) row.minimum_wage = wage.startsWith("y");
  return row;
}

/** people: the active employees on file, to show who is new. */
export function employeeUploadForm(kit, people) {
  const fullName = (r) => `${r.last_name}, ${[r.first_name, r.middle_name].filter(Boolean).join(" ")}`, plain = (n) => n.toLowerCase().split(/\s+/).join(" ").trim();
  const names = new Set(people.map((p) => plain(p.name))), known = (r) => names.has(plain(fullName(r)));
  listForm(kit, {
    title: "Upload employees", noun: "employee", path: "employees/import/", key: "employees", template: "Employee list", columns: EMPLOYEE_COLUMNS,
    read: (bytes) => readRows(bytes, EMPLOYEE_COLUMNS, ["last_name", "first_name", "position", "monthly_salary"], "employees").map(employeeRow),
    known,
    preview: (list) => kit.table([["Line", (r) => String(r.line)], ["Name", fullName], ["Position", (r) => r.position || "None"], ["Monthly salary", (r) => r.monthly_salary || "None", true], ["", (r) => (known(r) ? "Updated" : "New")]], list),
    note: "Someone already on file is found by name and updated. Nobody is ever removed. Upload makes no log in, and finance officers are added one at a time.",
  });
}

function listForm({ el, call, link, count, problem, done }, { title, noun, path, key, template, columns, read, known, preview, note }) {
  let rows = [];
  const error = el("p", { class: "form-error", role: "alert" }), result = el("div", { class: "import-result", role: "status" });
  const file = el("input", { type: "file", accept: ".csv,text/csv", required: true });
  const save = el("button", { type: "submit", class: "btn", disabled: true }, `Save ${noun}s`);
  file.addEventListener("change", async () => {
    rows = []; error.textContent = ""; result.replaceChildren(); save.disabled = true;
    if (!file.files[0]) return;
    try { rows = read(new Uint8Array(await file.files[0].arrayBuffer())); } catch (e) { error.textContent = e.message; return; }
    const there = rows.filter(known).length;
    result.replaceChildren(el("p", {}, el("strong", {}, count(rows.length, noun)), ` in this file: ${rows.length - there} new, ${there} to update.`),
      el("div", { class: "import-rows", tabindex: "0", role: "region", "aria-label": `${noun}s in this file` }, preview(rows)));
    save.disabled = false;
  });
  const dialog = el("dialog", { class: "wide", "aria-labelledby": "dlg-title", onclose: () => dialog.remove() }, el("form", { onsubmit: async (e) => {
    e.preventDefault();
    error.textContent = ""; save.disabled = true;
    try {
      const saved = await call("POST", path, { [key]: rows.map(({ line, ...r }) => r) });
      dialog.close();
      await done(`${count(saved.added, noun)} added, ${saved.updated} updated`);
    } catch (err) {
      error.textContent = problem(err);
      const wrong = err.body?.problems;
      if (wrong) result.replaceChildren(el("p", {}, el("strong", {}, `${count(wrong.length, "line")} to correct`)), el("ul", { class: "import-rows import-wrong" }, wrong.map((w) => el("li", {}, `Line ${rows[w.row].line}: ${w.text}`))));
      else save.disabled = false;
      file.value = ""; // the same file, corrected, can be chosen again
    }
  } },
  el("h2", { id: "dlg-title" }, title),
  el("ol", { class: "import-steps" }, el("li", {}, link("Download the template", () => downloadTemplate(Object.values(columns).map(([name]) => name), template)), ` and fill it in, one ${noun} per line.`),
    el("li", {}, "In Excel, choose File, Save As, and the type CSV UTF-8."), el("li", {}, "Choose that file here and check the list, then save.")),
  el("p", { class: "acc-note" }, note),
  el("label", {}, "Your CSV file", file), result, error,
  el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Cancel"), save)));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
