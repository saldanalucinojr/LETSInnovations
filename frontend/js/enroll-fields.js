// The registration fields, in one place: the public form, the staff review and the Edit student window all build from this list.
import { GRADES } from "./grades.js";
import { addPasswordEye } from "./password-eye.js";
import { el } from "./portal-kit.js";
import { today } from "./time.js";

const PHONE = { type: "tel", max: 40, autocomplete: "off" };
const OLD = "Old student"; // studied here before. One who has a log in registers from the student dashboard instead
// core: true = stored on the student record itself, not with the registration details.
export const GROUPS = [
  ["Student", [
    { name: "kind", label: "Registering as", options: ["New student", "Transferee", OLD], required: true, hint: "New student: K-1, K-2, Grade 1, Grade 7 or Grade 11. Transferee: any other grade level. Old student: already studies at this school." },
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
    { name: "province", label: "Province", max: 100, required: true, hint: "Metro Manila if in NCR" },
    { name: "city", label: "City/Town", max: 100, required: true },
    { name: "barangay", label: "Barangay", max: 100, required: true },
    { name: "address", label: "Purok/Street", max: 300, required: true, wide: true, hint: "Purok, house number and street" },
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
    { name: "guardian_phone", label: "Guardian's phone", ...PHONE, core: true },
  ]],
];
// Only on the form itself. Staff never see the password. The username is the LRN, so nobody types one.
const LOGIN = ["The student's password", [
  { name: "password", label: "Password", type: "password", max: 256, required: true, hint: "At least 8 characters, not only numbers. The student logs in with their LRN and this password" },
  { name: "password2", label: "Type the password again", type: "password", max: 256, required: true },
]];
export const DOCUMENTS = ["PSA birth certificate", "Report card (Form 138)", "Certificate of good moral character", "ID photo"];
const NEW_STUDENT_GRADES = ["K-1", "K-2", "Grade 1", "Grade 7", "Grade 11"]; // the first year of a school level; the server checks the same list
const NO_LRN_GRADES = ["K-1", "K-2"]; // new kindergarten pupils may not have one yet
export const isSenior = (grade) => grade === "Grade 11" || grade === "Grade 12";

/** Build the fields. prefix keeps ids apart when two forms share a page.
 * onRecord: the student is already in the school, so they may also be an old student. login: ask for a password too. */
export function buildFields(prefix, { onRecord = false, login = false } = {}) {
  const inputs = {}, labels = {};
  const make = (f) => {
    if (onRecord && f.name === "kind") f = { ...f, hint: "" }; // the grade level rule is for registering only
    const id = `${prefix}-${f.name}`, required = !!f.required;
    const input = f.options
      ? el("select", { id, required }, el("option", { value: "" }, "Choose"), ...f.options.map((o) => el("option", { value: o }, o)))
      : el("input", { id, type: f.type ?? "text", maxlength: f.max, inputmode: f.inputmode, autocomplete: f.type === "password" ? "new-password" : "off", required });
    input.addEventListener("input", () => input.removeAttribute("aria-invalid"));
    if (f.hint) input.setAttribute("aria-describedby", `${id}-hint`);
    inputs[f.name] = input;
    // "optional" is written out, so nobody has to guess what an asterisk means
    const label = (labels[f.name] = el("label", { for: id, class: f.wide ? "wide" : null }, el("span", {}, f.label, required ? "" : el("small", {}, " (optional)")), input, f.hint ? el("small", { class: "hint", id: `${id}-hint` }, f.hint) : ""));
    if (f.type === "password") addPasswordEye(input);
    return label;
  };
  const kindHint = GROUPS[0][1][0].hint;
  const groups = (login ? [...GROUPS, LOGIN] : GROUPS).map(([title, fields]) => el("fieldset", { class: "ef-group" }, el("legend", {}, title), el("div", { class: "ef-grid" }, ...fields.map(make))));
  let returning = false; // sent by an old student who was signed in: they stay an old student whatever the grade level
  // Registering: only the choices that fit the grade level stay in the list, and the first is chosen unless they picked Old student. A student on record: all three.
  const syncKind = (grade, changed) => {
    const fresh = [...(!grade ? ["New student", "Transferee"] : [NEW_STUDENT_GRADES.includes(grade) ? "New student" : "Transferee"]), OLD];
    const allowed = returning ? [OLD] : onRecord ? ["New student", "Transferee", OLD] : fresh;
    for (const o of inputs.kind.options) if (o.value) o.hidden = o.disabled = !allowed.includes(o.value);
    if (!allowed.includes(inputs.kind.value)) inputs.kind.value = onRecord ? (changed ? OLD : "") : returning || grade ? allowed[0] : ""; // nothing chosen yet, or it no longer fits
    const hint = labels.kind.querySelector(".hint");
    if (hint) hint.textContent = inputs.kind.value === OLD && !returning ? "Already studies at this school. If the student has a log in here, log in and register from the student page instead." : kindHint;
  };
  const sync = (grade = inputs.grade?.value, changed = false) => {
    syncKind(grade, changed);
    labels.strand.hidden = !isSenior(grade);
    if (labels.strand.hidden) inputs.strand.value = "";
    const moved = inputs.kind.value === "Transferee";
    inputs.previous_school.required = moved;
    labels.previous_school.querySelector("small").hidden = moved;
    inputs.lrn.required = !NO_LRN_GRADES.includes(grade);
    labels.lrn.querySelector("small").hidden = inputs.lrn.required;
  };
  inputs.grade?.addEventListener("change", () => sync(undefined, true));
  inputs.kind.addEventListener("change", () => sync());
  sync();
  return {
    groups, inputs, sync,
    set(data, grade) {
      returning = !onRecord && !!data?.student;
      for (const o of inputs.kind.options) o.disabled = false; // a disabled choice cannot be set
      for (const [k, i] of Object.entries(inputs)) i.value = data?.[k] ?? "";
      sync(grade);
    },
    get() {
      const out = {};
      for (const [k, i] of Object.entries(inputs)) out[k] = k === "password" ? i.value : i.value.trim();
      delete out.password2;
      if (!out.birth_date) out.birth_date = null;
      return out;
    },
    /** The first problem, or null. Marks the field and moves the cursor to it. number: a school number that is not an LRN but may stay. */
    check(number = null) {
      const bad = Object.entries(inputs).find(([k, i]) => (i.required && !i.value.trim()) || !i.validity.valid || (k === "lrn" && i.value.trim() && i.value.trim() !== number && !/^\d{12}$/.test(i.value.trim())));
      if (!bad && login && inputs.password.value.length < 8) { this.point("password"); return "Use a password of at least 8 characters."; }
      if (!bad && login && inputs.password.value !== inputs.password2.value) { this.point("password2"); return "The two passwords do not match. Type the same password in both boxes."; }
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

/** The words of the privacy agreement. A minor's parent or guardian agrees for them. */
export function consentWords(born, school) {
  const [y, m, d] = born.split("-").map(Number), now = new Date(`${today()}T00:00`);
  const minor = !born || now.getFullYear() - y - (now.getMonth() + 1 < m || (now.getMonth() + 1 === m && now.getDate() < d) ? 1 : 0) < 18;
  return minor
    ? { label: "Full name of the parent or guardian who agrees", text: `I am the student's parent or guardian. I agree that ${school} may collect and use the information in this form to process this registration.` }
    : { label: "Your full name", text: `I agree that ${school} may collect and use the information in this form to process my registration.` };
}

export const documentBoxes = (prefix) => {
  const boxes = DOCUMENTS.map((d) => el("input", { type: "checkbox", id: `${prefix}-doc-${DOCUMENTS.indexOf(d)}`, value: d }));
  return {
    node: el("fieldset", { class: "ef-group" }, el("legend", {}, "Documents received"), el("div", { class: "ef-docs" }, ...boxes.map((b) => el("label", {}, b, el("span", {}, b.value))))),
    set: (list) => boxes.forEach((b) => { b.checked = !!list?.includes(b.value); }),
    get: () => boxes.filter((b) => b.checked).map((b) => b.value),
  };
};
