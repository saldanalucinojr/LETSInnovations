// A school that starts in the middle of a school year uploads the students it already has. The file is read in the browser,
// checked by the server, shown, then saved by the server: all of it or nothing.
import { api, ApiError } from "./api.js";
import { lockDialog } from "./dialogs.js";
import { downloadTemplate } from "./export.js";
import { el, plural } from "./portal-kit.js";
import { readStudents } from "./student-csv.js";

const COLUMNS = {
  lrn: ["LRN", "learnerreferencenumber"],
  last_name: ["Last name", "surname", "familyname"],
  first_name: ["First name", "givenname"],
  middle_name: ["Middle name"],
  name_extension: ["Name extension", "extension", "suffix"],
  grade: ["Grade level", "grade"],
  section: ["Section"],
  birth_date: ["Birth date", "birthday", "dateofbirth", "birthdateyyyymmdd"],
  sex: ["Sex", "gender"],
  guardian_name: ["Guardian", "guardianname", "parent", "parentguardian"],
  guardian_phone: ["Guardian's phone", "guardianphone", "phone", "contactnumber"],
  address: ["Address"],
};
const NEEDED = ["lrn", "last_name", "first_name", "grade"];
const SEXES = { m: "Male", male: "Male", f: "Female", female: "Female" };
// "3/4/2018" is March 4, as the server reads it. Written out, a file with the day first is easy to notice.
const born = (text) => {
  const [, m, d, y] = text.match(/^(\d+)\/(\d+)\/(\d{4})$/) ?? [], date = new Date(y ? `${y}-${m.padStart(2, "0")}-${d.padStart(2, "0")}T00:00` : `${text}T00:00`);
  return isNaN(date) ? text : date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
};
const more = (n) => plural(n, "student");

/** school: the name of the signed-in admin's school, only to show it: the server adds the students to that school whatever the file says.
    done(message) runs after the list is saved. */
export function uploadStudents(school, done) {
  let rows = [];
  const send = (save) => api("POST", "/school/students/import/", { students: rows.map(({ line, ...r }) => ({ ...r, birth_date: r.birth_date || null })), save, consent: agree.checked });
  const error = el("p", { class: "form-error", role: "alert" }), result = el("div", { class: "import-result", role: "status" });
  const file = el("input", { type: "file", accept: ".csv,text/csv", required: true });
  const agree = el("input", { type: "checkbox" });
  const consent = el("label", { class: "en-agree", hidden: true }, agree, `I confirm that ${school} has permission from these students or their parents to keep their details in this system.`);
  const save = el("button", { type: "submit", class: "btn", disabled: true }, "Save students");
  const ready = () => { save.disabled = consent.hidden || !agree.checked; };
  const clear = () => { result.replaceChildren(); consent.hidden = true; agree.checked = false; ready(); };
  agree.addEventListener("change", ready);

  const refused = (e) => {
    clear();
    error.textContent = e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.";
    const wrong = e.body?.problems;
    if (wrong) result.replaceChildren(el("p", {}, el("strong", {}, `${plural(wrong.length, "line")} to correct`)),
      el("ul", { class: "import-rows import-wrong" }, ...wrong.map((w) => el("li", {}, `Line ${rows[w.row].line}: ${w.text}`))));
    file.value = ""; // the same file, corrected, can be chosen again
  };

  file.addEventListener("change", async () => {
    rows = []; error.textContent = ""; clear();
    if (!file.files[0]) return;
    try { rows = readStudents(new Uint8Array(await file.files[0].arrayBuffer()), COLUMNS, NEEDED).map((r) => ({ ...r, sex: SEXES[r.sex.toLowerCase()] ?? r.sex })); }
    catch (e) { error.textContent = e.message; file.value = ""; return; }
    let plan;
    try { plan = await send(false); } catch (e) { return refused(e); }
    const known = new Set(plan.on_file), away = new Set(plan.elsewhere);
    result.replaceChildren(
      el("p", {}, el("strong", {}, `${more(plan.added)} to add`), known.size ? `. ${more(known.size)} already in the system will be skipped.` : "."),
      away.size ? el("p", { class: "notice" }, el("strong", {}, `${more(away.size)} still active at another school`), " will be skipped. Ask the other school to set them to Inactive, then upload them again.") : "",
      plan.new_sections.length ? el("p", {}, el("strong", {}, `${plural(plan.new_sections.length, "new section")}: `), `${plan.new_sections.join(", ")}. Check the spelling.`) : "",
      el("ul", { class: "import-rows import-list", tabindex: "0", "aria-label": "Students in this file" }, ...rows.map((r, n) => el("li", {},
        el("span", {}, el("strong", {}, `${r.last_name}, ${[r.first_name, r.middle_name, r.name_extension].filter(Boolean).join(" ")}`),
          el("small", {}, [`Line ${r.line}`, r.lrn ? `LRN ${r.lrn}` : "No LRN", [r.grade, r.section].filter(Boolean).join(" "), r.birth_date && `born ${born(r.birth_date)}`].filter(Boolean).join(", "))),
        el("span", { class: known.has(n) || away.has(n) ? "import-skip" : "import-new" }, known.has(n) ? "Skipped" : away.has(n) ? "At another school" : "New")))));
    consent.hidden = !plan.added;
    ready();
  });

  const dialog = el("dialog", { class: "wide", "aria-labelledby": "su-title", onclose: () => dialog.remove() }, el("form", { novalidate: true, onsubmit: async (e) => {
    e.preventDefault();
    error.textContent = ""; save.disabled = true; file.disabled = true;
    try {
      const saved = await send(true);
      dialog.close();
      await done(`${more(saved.added)} added${saved.on_file.length + saved.elsewhere.length ? `, ${saved.on_file.length + saved.elsewhere.length} skipped` : ""}. Use Give password when a student asks for one.`);
    } catch (x) { refused(x); } finally { file.disabled = false; }
  } },
  el("h2", { id: "su-title" }, `Upload students to ${school}`),
  el("ol", { class: "import-steps" },
    el("li", {}, el("button", { class: "import-get", type: "button", onclick: () => downloadTemplate(Object.values(COLUMNS).map(([name]) => name), "Student list") }, "Get the template"), " and fill it in, one student per line. LRN, last name, first name and grade level are required."),
    el("li", {}, "In Excel, choose File, Save As, and the type CSV UTF-8."),
    el("li", {}, "Choose that file here, check the list, then save.")),
  el("p", { class: "cred-note" }, `The students are added to ${school} only. No other school can see them. Each student's username is their LRN, and they have no password yet. Students already in the system are skipped. Only K-1 and K-2 may have no LRN: the system gives them a 6-digit number to log in with.`),
  el("label", {}, "Your CSV file", file), result, consent, error,
  el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Cancel"), save)));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
