// The extra details of one student (LRN, birth date, address, parents). Everyone who can see the student may read them;
// the school admin and the registrar may edit them. The API enforces both.
import { api, ApiError } from "./api.js";
import { lockDialog } from "./dialogs.js";
import { buildFields, documentBoxes, GROUPS, isSenior } from "./enroll-fields.js";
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

let ui = null;
function build() {
  const fields = buildFields("sd", { details: true }), docs = documentBoxes("sd");
  const title = el("h2", { id: "sd-title", tabindex: "-1" }), view = el("div"), error = el("p", { class: "form-error", role: "alert" });
  const edit = el("div", { class: "sd-edit" }, ...fields.groups, docs.node);
  const save = el("button", { class: "btn", type: "submit" }, "Save changes");
  const form = el("form", { novalidate: true }, title, view, edit, error, el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, "Close"), save));
  const dialog = el("dialog", { class: "enroll", "aria-labelledby": "sd-title" }, form);
  document.body.append(dialog);
  lockDialog(dialog);
  return { fields, docs, title, view, edit, error, save, form, dialog };
}

/** Open one student's details. say: shows a short message. canEdit: school admin and registrar.
 * record: the school admin's fields for the student record itself (name, LRN, grade, section, guardian), so one form edits everything.
 * It has node, grade (its select), fill(), check() and save(details, fail), which resolves true when both were saved. */
export async function openDetails(student, { say, canEdit = false, record = null }) {
  ui ??= build();
  let d;
  try { d = await api("GET", `/students/${student.id}/details/`); } catch (e) { return say(failed(e)); }
  ui.title.textContent = `${record ? "Edit" : "Details of"} ${student.name}`;
  ui.error.textContent = "";
  ui.view.hidden = canEdit; ui.edit.hidden = ui.save.hidden = !canEdit;
  if (canEdit) { ui.fields.set(d, student.grade); ui.docs.set(d.documents); } else ui.view.replaceChildren(kv(pairs(d, student.grade)));
  if (record) {
    ui.edit.prepend(record.node);
    record.node.hidden = false;
    ui.fields.inputs.lrn.closest("label").hidden = true; // the record's own LRN field stands for it
    record.fill();
    ui.onGrade ??= record.grade.addEventListener("change", () => ui.fields.sync(record.grade.value)) ?? true; // strand is for Grades 11 and 12; added once, beside the section list's own handler
  }
  ui.form.onsubmit = async (e) => {
    e.preventDefault();
    if (!canEdit) return;
    ui.error.textContent = record?.check() ?? ui.fields.check() ?? "";
    if (ui.error.textContent) return;
    if (record) {
      ui.save.disabled = true;
      const saved = await record.save({ ...ui.fields.get(), documents: ui.docs.get() }, (m) => { ui.error.textContent = m; });
      ui.save.disabled = false;
      if (saved) ui.dialog.close();
      return;
    }
    ui.save.disabled = true;
    const before = student.student_no;
    try { ({ student_no: student.student_no } = await api("PATCH", `/students/${student.id}/details/`, { ...ui.fields.get(), documents: ui.docs.get() })); }
    catch (x) { ui.error.textContent = failed(x); if (x instanceof ApiError) ui.fields.point(Object.keys(x.body ?? {})[0]); return; }
    finally { ui.save.disabled = false; }
    ui.dialog.close();
    say(`Saved the details of ${student.name}${student.student_no === before ? "" : `. LRN is now ${student.student_no}`}`);
  };
  ui.dialog.showModal();
  ui.dialog.scrollTop = 0;
  ui.title.focus();
}

export const detailsButton = (student, options) => el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Details of ${student.name}`, onclick: () => openDetails(student, options) }, "Details");
