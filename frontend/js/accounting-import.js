// Upload a student list: a CSV file is read in the browser, shown, then saved by the server, all of it or nothing.
import { GRADES } from "./grades.js";
import { downloadTemplate } from "./export.js";
import { lockDialog } from "./dialogs.js";
import { hasLrn } from "./accounting-till.js";

// field: [heading in the template, other headings we understand]. Headings are compared by their letters only.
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
const letters = (s) => s.toLowerCase().replace(/[^a-z]/g, "");

/** The rows of a CSV text: [{line, cells}]. Handles quoted cells, and commas, semicolons or tabs between them. */
export function parseCsv(text) {
  const head = text.slice(0, text.search(/[\r\n]|$/)), comma = [",", ";", "\t"].sort((a, b) => head.split(b).length - head.split(a).length)[0];
  const rows = [];
  let cells = [], cell = "", quoted = false, line = 1, from = 1;
  const endRow = () => { cells.push(cell.trim()); if (cells.some(Boolean)) rows.push({ line: from, cells }); cells = []; cell = ""; };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "\n") line++;
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += c; i++; } else quoted = false; }
    else if (c === '"' && !cell.trim()) { quoted = true; cell = ""; }
    else if (c === comma) { cells.push(cell.trim()); cell = ""; }
    else if (c === "\n") { endRow(); from = line; }
    else if (c !== "\r") cell += c;
  }
  endRow();
  return rows;
}

/** "7", "grade 7" and "G7" are Grade 7; "Kinder 1" is K-1. Anything else is left for the server to refuse. */
export function gradeOf(text) {
  const t = text.toLowerCase().replace(/[^a-z0-9]/g, ""), n = t.match(/^(?:grade|g)?0*(\d+)$/), k = t.match(/^(?:k|kinder|kindergarten)([12])$/);
  const grade = k ? `K-${k[1]}` : n ? `Grade ${n[1]}` : text;
  return GRADES.includes(grade) ? grade : text;
}

/** The students in a file, each with its line. Throws an Error that says what to do when the file cannot be used. */
export function readStudents(bytes) {
  if (bytes[0] === 0x50 && bytes[1] === 0x4b) throw new Error("This is an Excel file. In Excel, choose File, Save As, and the type CSV UTF-8. Then upload that file.");
  let text;
  try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes); } catch { text = new TextDecoder("windows-1252").decode(bytes); } // Excel's plain "CSV" type
  const [head, ...rows] = parseCsv(text);
  const at = {};
  for (const [field, names] of Object.entries(COLUMNS)) at[field] = head ? head.cells.findIndex((h) => names.some((n) => letters(n) === letters(h))) : -1;
  const missing = NEEDED.filter((f) => at[f] < 0).map((f) => COLUMNS[f][0]);
  if (missing.length) throw new Error(`The first line has no column named ${missing.join(", ")}. Use the template so the names match.`);
  if (!rows.length) throw new Error("The file has no students under its first line.");
  return rows.map(({ line, cells }) => {
    const row = Object.fromEntries(Object.keys(COLUMNS).map((f) => [f, cells[at[f]] ?? ""]));
    if (/^\d[.,]\d*e\+?\d+$/i.test(row.lrn)) throw new Error(`Line ${line}: Excel shortened the LRN to ${row.lrn}. Format the LRN column as Text, type the LRN again, then save the file as CSV.`);
    return { ...row, line, lrn: row.lrn.replace(/[\s-]/g, ""), grade: gradeOf(row.grade) };
  });
}

/** kit: helpers of accounting.js. people: everyone on file, to show who is new. */
export function uploadForm({ el, call, table, button, link, count, problem, done }, people) {
  const fullName = (r) => `${r.last_name}, ${[r.first_name, r.middle_name].filter(Boolean).join(" ")}`, plainName = (n) => n.toLowerCase().split(/\s+/).join(" ").trim();
  const students = people.filter((p) => p.kind === "Student"), byCode = new Map(students.map((p) => [p.code, p])), waiting = new Map(students.filter((p) => !hasLrn(p)).map((p) => [plainName(p.name), p]));
  const onFile = (r) => byCode.get(r.lrn) ?? waiting.get(plainName(fullName(r)));
  let rows = [];
  const error = el("p", { class: "form-error", role: "alert" }), result = el("div", { class: "import-result", role: "status" });
  const file = el("input", { type: "file", accept: ".csv,text/csv", required: true });
  const save = el("button", { type: "submit", class: "btn", disabled: true }, "Save students");
  const what = (r) => { const p = onFile(r); return !p ? "New" : plainName(p.name) === plainName(fullName(r)) ? "Updated" : `Updated. Renames ${p.name}`; };
  file.addEventListener("change", async () => {
    rows = []; error.textContent = ""; result.replaceChildren(); save.disabled = true;
    if (!file.files[0]) return;
    try { rows = readStudents(new Uint8Array(await file.files[0].arrayBuffer())); } catch (e) { error.textContent = e.message; return; }
    const known = rows.filter(onFile).length;
    result.replaceChildren(el("p", {}, el("strong", {}, count(rows.length, "student")), ` in this file: ${rows.length - known} new, ${known} to update.`),
      el("div", { class: "import-rows", tabindex: "0", role: "region", "aria-label": "Students in this file" }, table([["Line", (r) => String(r.line)], ["LRN", (r) => r.lrn || "None"], ["Name", fullName], ["Grade and section", (r) => [r.grade, r.section].filter(Boolean).join(", ")], ["Result", what]], rows, "")));
    save.disabled = false;
  });
  const dialog = el("dialog", { class: "wide", "aria-labelledby": "dlg-title", onclose: () => dialog.remove() }, el("form", { onsubmit: async (e) => {
    e.preventDefault();
    error.textContent = ""; save.disabled = true;
    try {
      const saved = await call("POST", "customers/import/", { students: rows.map(({ line, ...r }) => r) });
      dialog.close();
      await done(`${count(saved.added, "student")} added, ${saved.updated} updated`);
    } catch (err) {
      error.textContent = problem(err);
      const wrong = err.body?.problems;
      if (wrong) result.replaceChildren(el("p", {}, el("strong", {}, `${count(wrong.length, "line")} to correct`)), el("ul", { class: "import-rows import-wrong" }, wrong.map((w) => el("li", {}, `Line ${rows[w.row].line}: ${w.text}`))));
      else save.disabled = false;
      file.value = ""; // the same file, corrected, can be chosen again
    }
  } },
  el("h2", { id: "dlg-title" }, "Upload students"),
  el("ol", { class: "import-steps" }, el("li", {}, link("Download the template", () => downloadTemplate(Object.values(COLUMNS).map(([name]) => name), "Student list")), " and fill it in, one student per line."),
    el("li", {}, "In Excel, choose File, Save As, and the type CSV UTF-8."), el("li", {}, "Choose that file here and check the list, then save.")),
  el("p", { class: "acc-note" }, "A student already on file is updated, so you can upload again each school year. Nobody is ever removed. Only K-1 and K-2 may have no LRN."),
  el("label", {}, "Your CSV file", file), result, error,
  el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Cancel"), save)));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
