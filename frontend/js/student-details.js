// The extra details of one student (LRN, birth date, address, parents). Everyone who can see the student may read them;
// the school admin and the registrar may edit them. The API enforces both.
import { api, ApiError } from "./api.js";
import { lockDialog } from "./dialogs.js";
import { buildFields, documentBoxes, GROUPS, isSenior } from "./enroll-fields.js";
import { nameParts, setGrade } from "./grades.js";
import { el, kv } from "./portal-kit.js";

const failed = (e) => (e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
const day = (iso) => new Date(`${iso}T00:00`).toLocaleDateString("en-US", { dateStyle: "long" });

function pairs(d, grade, shown = null) { // shown: an LRN the page already lists
  const rows = GROUPS.flatMap(([, fields]) => fields).filter((f) => !f.core && !(f.name === "lrn" && d.lrn === shown) && (f.name !== "strand" || isSenior(grade)))
    .map((f) => [f.label, f.name === "birth_date" && d.birth_date ? day(d.birth_date) : d[f.name]]);
  return [...rows, ["Documents received", d.documents.join(", ")]];
}

/** A panel for the student's and the parent's own pages. */
export function detailsPanel(student) {
  const body = el("p", {}, "Loading");
  const panel = el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Registration details")), body);
  api("GET", `/students/${student.id}/details/`).then((d) => body.replaceWith(kv(pairs(d, student.grade, student.student_no))), (e) => { body.textContent = failed(e); });
  return panel;
}

const CORE = GROUPS.flatMap(([, fields]) => fields).filter((f) => f.core).map((f) => f.name);
let ui = null;
function build(extra) {
  const fields = buildFields("sd", { onRecord: true }), docs = documentBoxes("sd");
  if (extra) fields.inputs.grade.closest("label").after(extra);
  const title = el("h2", { id: "sd-title", tabindex: "-1" }), view = el("div"), error = el("p", { class: "form-error", role: "alert" });
  const edit = el("div", { class: "sd-edit" }, ...fields.groups, docs.node);
  const save = el("button", { class: "btn", type: "submit" }, "Save changes");
  const form = el("form", { novalidate: true }, title, view, edit, error, el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, "Close"), save));
  const dialog = el("dialog", { class: "enroll", "aria-labelledby": "sd-title" }, form);
  document.body.append(dialog);
  lockDialog(dialog);
  return { fields, docs, title, view, edit, error, save, form, dialog };
}

/** Open one student: the registration form filled in when record is given, else a list to read. say: shows a short message.
 * record, for the school admin and the registrar: extra (a label with the one field only that role has, shown beside the grade level),
 * fill(student, gradeSelect) and save(student, core, details, fail), which resolves true when everything was saved. */
export async function openDetails(student, { say, record = null }) {
  ui ??= build(record?.extra);
  const { fields, docs } = ui, { inputs } = fields;
  let d;
  try { d = await api("GET", `/students/${student.id}/details/`); } catch (e) { return say(failed(e)); }
  ui.title.textContent = `${record ? "Edit" : "Details of"} ${student.name}`;
  ui.error.textContent = "";
  ui.view.hidden = !!record; ui.edit.hidden = ui.save.hidden = !record;
  if (record) {
    const [last_name, first_name, middle_name] = nameParts(student);
    fields.set({ ...d, ...Object.fromEntries(CORE.map((k) => [k, student[k]])), last_name, first_name, middle_name, lrn: student.student_no }, student.grade);
    setGrade(inputs.grade, student.grade);
    docs.set(d.documents);
    record.fill(student, inputs.grade);
    // A student added before the registration form may lack some answers. They can stay blank, but an answer on file cannot be erased.
    for (const [name, i] of Object.entries(inputs)) if (!["kind", "last_name", "first_name"].includes(name)) i.required &&= !!i.value;
    for (const i of Object.values(inputs)) i.removeAttribute("aria-invalid");
  } else ui.view.replaceChildren(kv(pairs(d, student.grade)));
  let warned = "";
  ui.form.onsubmit = async (e) => {
    e.preventDefault();
    if (!record) return;
    const fail = (m) => { ui.error.textContent = m; };
    fail(fields.check(student.student_no) ?? "");
    if (ui.error.textContent) return;
    if (!inputs.lrn.value.trim()) { fail("Enter the LRN. Without one, keep the number the student had."); return fields.point("lrn"); }
    const details = { ...fields.get(), documents: docs.get() }, core = { student_no: details.lrn };
    for (const k of CORE) { core[k] = details[k]; delete details[k]; }
    if (!/^\d{12}$/.test(details.lrn)) delete details.lrn; // a school number, not an LRN
    // The username follows the LRN. Say so once before it changes, because the student must be told.
    const number = student.student_no, follows = student.login && (student.login === number || student.login.startsWith(`${number}-`) || student.login.startsWith(`${number}.demo-`));
    if (follows && details.lrn && details.lrn !== number && warned !== details.lrn) {
      warned = details.lrn;
      return fail(`The student's username will change from ${student.login} to ${details.lrn}. The password stays the same. Tell the student, then select Save changes again.`);
    }
    ui.save.disabled = true;
    const saved = await record.save(student, core, details, fail);
    ui.save.disabled = false;
    if (saved) { ui.dialog.close(); say(`Saved changes to ${core.first_name} ${core.last_name}`); }
  };
  ui.dialog.showModal();
  ui.dialog.scrollTop = 0;
  ui.title.focus();
}

export const detailsButton = (student, options) => el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Details of ${student.name}`, onclick: () => openDetails(student, options) }, "Details");
