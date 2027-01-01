// Upload a student list: a CSV file is read in the browser, shown, then saved by the server, all of it or nothing.
import { readStudents } from "./student-csv.js";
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
  let rows = [];
  const error = el("p", { class: "form-error", role: "alert" }), result = el("div", { class: "import-result", role: "status" });
  const file = el("input", { type: "file", accept: ".csv,text/csv", required: true });
  const save = el("button", { type: "submit", class: "btn", disabled: true }, "Save students");
  const what = (r) => { const p = onFile(r); return !p ? "New" : plainName(p.name) === plainName(fullName(r)) ? "Updated" : `Updated. Renames ${p.name}`; };
  file.addEventListener("change", async () => {
    rows = []; error.textContent = ""; result.replaceChildren(); save.disabled = true;
    if (!file.files[0]) return;
    try { rows = readStudents(new Uint8Array(await file.files[0].arrayBuffer()), COLUMNS, NEEDED); } catch (e) { error.textContent = e.message; return; }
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
