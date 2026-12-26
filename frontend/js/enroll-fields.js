// The registration fields, in one place: the public form, the staff review and the student details all build from this list.
import { GRADES } from "./grades.js";
import { el } from "./portal-kit.js";

const PHONE = { type: "tel", max: 40, autocomplete: "off" };
// core: true = stored on the student record itself, so the details form leaves it out.
export const GROUPS = [
  ["Student", [
    { name: "kind", label: "Registering as", options: ["New student", "Transferee"], required: true },
    { name: "last_name", label: "Last name", max: 70, required: true, core: true },
    { name: "first_name", label: "First name", max: 70, required: true, core: true },
    { name: "middle_name", label: "Middle name", max: 70, core: true },
    { name: "name_extension", label: "Name extension", max: 10, hint: "For example: Jr. or III" },
    { name: "birth_date", label: "Birth date", type: "date", required: true },
    { name: "sex", label: "Sex", options: ["Female", "Male"], required: true },
    { name: "birth_place", label: "Place of birth", max: 150, required: true },
    { name: "mother_tongue", label: "Mother tongue", max: 50, required: true, hint: "The language spoken at home" },
    { name: "lrn", label: "Learner Reference Number (LRN)", max: 12, wide: true, inputmode: "numeric", hint: "12 digits, shown on the report card (Form 138). K-1 and K-2 pupils who have none yet may leave it blank." },
  ]],
  ["Enrollment", [
    { name: "grade", label: "Grade level to enter", options: GRADES, required: true, core: true },
    { name: "strand", label: "Strand or track", max: 50, hint: "For example: STEM, ABM or HUMSS" },
    { name: "previous_school", label: "Previous school", max: 150, wide: true },
  ]],
  ["Contact", [
    { name: "address", label: "Home address", max: 300, required: true, wide: true },
    { name: "contact_number", label: "Contact number", ...PHONE, required: true, core: true },
    { name: "email", label: "Email", type: "email", max: 254 },
  ]],
  ["Family", [
    { name: "father_name", label: "Father's name", max: 150, wide: true },
    { name: "father_phone", label: "Father's phone", ...PHONE },
    { name: "mother_name", label: "Mother's name", max: 150, wide: true },
    { name: "mother_phone", label: "Mother's phone", ...PHONE },
    { name: "guardian_name", label: "Guardian's name", max: 150, required: true, core: true },
    { name: "guardian_relationship", label: "Relationship to student", max: 50, required: true, hint: "For example: mother or uncle" },
    { name: "guardian_phone", label: "Guardian's phone", ...PHONE, required: true, core: true },
  ]],
];
export const DOCUMENTS = ["PSA birth certificate", "Report card (Form 138)", "Certificate of good moral character", "ID photo"];
const NO_LRN_GRADES = ["K-1", "K-2"]; // new kindergarten pupils may not have one yet
export const isSenior = (grade) => grade === "Grade 11" || grade === "Grade 12";

/** Build the fields. prefix keeps ids apart when two forms share a page; details: true leaves out what the student record already has. */
export function buildFields(prefix, { details = false } = {}) {
  const inputs = {}, labels = {};
  const make = (f) => {
    const id = `${prefix}-${f.name}`, required = !!f.required && !details;
    const input = f.options
      ? el("select", { id, required }, el("option", { value: "" }, "Choose"), ...f.options.map((o) => el("option", { value: o }, o)))
      : el("input", { id, type: f.type ?? "text", maxlength: f.max, inputmode: f.inputmode, autocomplete: "off", required });
    input.addEventListener("input", () => input.removeAttribute("aria-invalid"));
    if (f.hint) input.setAttribute("aria-describedby", `${id}-hint`);
    inputs[f.name] = input;
    // "optional" is written out, so nobody has to guess what an asterisk means
    return (labels[f.name] = el("label", { for: id, class: f.wide ? "wide" : null }, el("span", {}, f.label, required || details ? "" : el("small", {}, " (optional)")), input, f.hint ? el("small", { class: "hint", id: `${id}-hint` }, f.hint) : ""));
  };
  const groups = GROUPS.map(([title, fields]) => [title, fields.filter((f) => !details || !f.core)])
    .map(([title, fields]) => el("fieldset", { class: "ef-group" }, el("legend", {}, title), el("div", { class: "ef-grid" }, ...fields.map(make))));
  const sync = (grade = inputs.grade?.value) => {
    labels.strand.hidden = !isSenior(grade);
    if (labels.strand.hidden && !details) inputs.strand.value = "";
    if (!details) {
      const moved = inputs.kind.value === "Transferee";
      inputs.previous_school.required = moved;
      labels.previous_school.querySelector("small").hidden = moved;
      inputs.lrn.required = !NO_LRN_GRADES.includes(grade);
      labels.lrn.querySelector("small").hidden = inputs.lrn.required;
    }
  };
  inputs.grade?.addEventListener("change", () => sync());
  inputs.kind.addEventListener("change", () => sync());
  sync();
  return {
    groups, inputs, sync,
    set(data, grade) { for (const [k, i] of Object.entries(inputs)) i.value = data?.[k] ?? ""; sync(grade); },
    get() {
      const out = {};
      for (const [k, i] of Object.entries(inputs)) out[k] = i.value.trim();
      if (!out.birth_date) out.birth_date = null;
      return out;
    },
    /** The first problem, or null. Marks the field and moves the cursor to it. */
    check() {
      const bad = Object.entries(inputs).find(([k, i]) => (i.required && !i.value.trim()) || !i.validity.valid || (k === "lrn" && i.value.trim() && !/^\d{12}$/.test(i.value.trim())));
      if (!bad) return null;
      const [name, input] = bad, label = labels[name].querySelector("span").firstChild.textContent;
      this.point(name);
      if (name === "lrn") return "Enter the LRN. It has 12 digits and is on the report card.";
      return input.value.trim() ? `Check this field: ${label}.` : `Fill in this field: ${label}.`;
    },
    /** Show which field the server refused. */
    point(name) {
      const input = inputs[name];
      if (!input) return;
      input.setAttribute("aria-invalid", "true");
      input.focus();
    },
  };
}

export const documentBoxes = (prefix) => {
  const boxes = DOCUMENTS.map((d) => el("input", { type: "checkbox", id: `${prefix}-doc-${DOCUMENTS.indexOf(d)}`, value: d }));
  return {
    node: el("fieldset", { class: "ef-group" }, el("legend", {}, "Documents received"), el("div", { class: "ef-docs" }, ...boxes.map((b) => el("label", {}, b, el("span", {}, b.value))))),
    set: (list) => boxes.forEach((b) => { b.checked = !!list?.includes(b.value); }),
    get: () => boxes.filter((b) => b.checked).map((b) => b.value),
  };
};
