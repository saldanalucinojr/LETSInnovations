// A school's registration forms, opened from their QR code or link. Accounting System: register.html for students and
// register-employee.html for employees. School Information System: register-teacher.html for teachers.
// The server decides which school the link belongs to. Nothing is on file until that school's office adds it.
import { api, ApiError } from "./api.js";
import { addCancel, loginLink, message, sendProblem } from "./enroll-page.js";
import { GRADES } from "./grades.js";
import { addPasswordEye } from "./password-eye.js";
import { $, el } from "./portal-kit.js";
import "./dialogs.js"; // draggable windows

const slug = new URLSearchParams(location.search).get("school") ?? "";
const form = document.body.dataset.form ?? "student";
const path = `/${{ student: "accounting/register", employee: "accounting/register-employee", teacher: "register-teacher" }[form]}/${encodeURIComponent(slug)}/`;
const PASSWORDS = [
  { name: "password", label: "Password", type: "password", max: 256, required: true, hint: "At least 8 characters, not only numbers" },
  { name: "password2", label: "Type the password again", type: "password", max: 256, required: true },
];
const STUDENT = [
  ["Student", [
    { name: "last_name", label: "Last name", max: 70, required: true },
    { name: "first_name", label: "First name", max: 70, required: true },
    { name: "middle_name", label: "Middle name", max: 70 },
    { name: "grade", label: "Grade level", options: GRADES, required: true },
    { name: "section", label: "Section", max: 50, hint: "Leave it blank if you do not know it yet" },
    { name: "lrn", label: "Learner Reference Number (LRN)", max: 12, required: true, inputmode: "numeric", hint: "12 digits, shown on the report card (Form 138)" },
  ]],
  ["Parent or guardian", [
    { name: "guardian_name", label: "Full name", max: 150, required: true, wide: true },
    { name: "phone", label: "Phone", type: "tel", max: 30 },
    { name: "email", label: "Email", type: "email", max: 254 },
    { name: "address", label: "Home address", max: 300, wide: true },
  ]],
  ["Your log in", [
    { name: "username", label: "Username", max: 254, required: true, hint: "To see the bills and payments online. At least 3 letters or numbers, such as ana.reyes" },
    ...PASSWORDS,
  ]],
];
const GOVERNMENT = ["Government numbers", [
  { name: "sss_no", label: "SSS number", max: 20, inputmode: "numeric", hint: "10 digits" },
  { name: "philhealth_no", label: "PhilHealth number", max: 20, inputmode: "numeric", hint: "12 digits" },
  { name: "pagibig_no", label: "Pag-IBIG number", max: 20, inputmode: "numeric", hint: "12 digits" },
  { name: "tin", label: "TIN", max: 20, inputmode: "numeric", hint: "9 or 12 digits. Leave blank any number you do not have yet" },
]];
const EMPLOYEE = [
  ["About you", [
    { name: "last_name", label: "Last name", max: 70, required: true },
    { name: "first_name", label: "First name", max: 70, required: true },
    { name: "middle_name", label: "Middle name", max: 70 },
    { name: "position", label: "Position", max: 80, required: true, hint: "Your job at the school, such as Teacher or Guard" },
    { name: "phone", label: "Phone", type: "tel", max: 30, required: true },
    { name: "email", label: "Email", type: "email", max: 254 },
    { name: "address", label: "Home address", max: 300, required: true, wide: true },
  ]],
  ["Your log in", [
    { name: "username", label: "Username", max: 254, required: true, hint: "At least 3 letters or numbers, such as ana.reyes. Your email also works" },
    ...PASSWORDS,
  ]],
  GOVERNMENT,
];
// The same details as Add employee on the school admin's Teachers & Staff page, without the ones only the school knows.
const TEACHER = [
  ["About you", [
    { name: "last_name", label: "Last name", max: 70, required: true },
    { name: "first_name", label: "First name", max: 70, required: true },
    { name: "middle_name", label: "Middle name", max: 70 },
    { name: "birth_date", label: "Birth date", type: "date", required: true },
    { name: "sex", label: "Sex", options: ["Male", "Female"], required: true },
    { name: "civil_status", label: "Civil status", options: ["Single", "Married", "Widowed", "Separated"], required: true },
    { name: "contact_number", label: "Phone", type: "tel", max: 40 },
  ]],
  ["Your log in", [
    { name: "email", label: "Email or username", max: 254, required: true, hint: "Such as ana@gmail.com or ana.reyes" },
    ...PASSWORDS,
  ]],
  ["Home address", [
    { name: "province", label: "Province", max: 100, required: true, hint: "Metro Manila if you live in NCR" },
    { name: "city", label: "City/Town", max: 100, required: true },
    { name: "barangay", label: "Barangay", max: 100, required: true },
    { name: "address", label: "Purok/Street", max: 300, required: true, wide: true, hint: "Purok, house number and street" },
  ]],
  ["Education and teaching license", [
    { name: "education", label: "Highest education", max: 150, hint: "Such as Bachelor of Secondary Education" },
    { name: "prc_license_no", label: "PRC license number", max: 20, inputmode: "numeric" },
    { name: "prc_expiry", label: "License valid until", type: "date" },
  ]],
  GOVERNMENT,
  ["Emergency contact", [
    { name: "emergency_name", label: "Contact person", max: 150, required: true },
    { name: "emergency_relationship", label: "Relationship", max: 40, required: true, hint: "Such as spouse or parent" },
    { name: "emergency_phone", label: "Contact person's phone", type: "tel", max: 40, required: true },
  ]],
];
const ACCOUNT = ["last_name", "first_name", "middle_name", "contact_number", "email", "password"]; // the rest of a teacher's details go in their own group
const WORDS = form === "teacher" ? {
  title: "Teacher registration", who: "Teacher", again: "Register another teacher",
  consent: (school) => `I am the person named in this form. I agree that ${school} may collect and use the information in it for its employee records.`,
  sent: "Tell the school this number, or take a screenshot of it. Once the school adds you, log in with the email or username and the password you typed.", closed: "Ask the school's office. They can add you.",
} : form === "employee" ? {
  title: "Employee registration", who: "Employee", again: "Register another employee",
  consent: (school) => `I am the person named in this form. I agree that ${school} may collect and use the information in it for its employee and payroll records.`,
  sent: "Show this number at the school's office, or take a screenshot of it. The office uses it to find your registration. You can log in with the username and password you typed once the school adds you.", closed: "Go to the school's office. They can add you.",
} : {
  title: "Student registration", who: "Student", again: "Register another student",
  consent: (school) => `I am the student's parent or guardian, or the student and at least 18 years old. I agree that ${school} may collect and use the information in this form for its student and payment records.`,
  sent: "Show this number at the school's payment office, or take a screenshot of it. The office uses it to find your registration. Once it adds the student, log in with the username and password you typed.", closed: "Go to the school's payment office. They can add the student for you.",
};
const inputs = {}, labels = {};
let school = "";

function field(f) {
  const id = `en-${f.name}`, hint = f.hint && el("small", { class: "hint", id: `${id}-hint` }, f.hint);
  const input = f.options ? el("select", { id }, el("option", { value: "" }, "Choose"), ...f.options.map((o) => el("option", { value: o }, o)))
    : el("input", { id, type: f.type ?? "text", maxlength: f.max, inputmode: f.inputmode, autocomplete: f.type === "password" ? "new-password" : "off", autocapitalize: ["username", "email"].includes(f.name) ? "none" : null });
  input.required = !!f.required;
  if (hint) input.setAttribute("aria-describedby", hint.id);
  input.addEventListener("input", () => input.removeAttribute("aria-invalid"));
  inputs[f.name] = input;
  labels[f.name] = el("label", { for: id, class: f.wide ? "wide" : null }, el("span", {}, f.label, el("small", { hidden: input.required }, " (optional)")), input, hint || "");
  if (f.type === "password") addPasswordEye(input);
  return labels[f.name];
}

function point(name) {
  if (!inputs[name]) return;
  inputs[name].setAttribute("aria-invalid", "true");
  inputs[name].focus();
}

/** What the API gets. A teacher's details are sent in two groups, and a date left blank as null. */
function typed() {
  const all = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, k.startsWith("password") ? i.value : i.type === "date" ? i.value || null : i.value.trim()]));
  delete all.password2;
  if (form !== "teacher") return all;
  const pick = (own) => Object.fromEntries(Object.entries(all).filter(([k]) => ACCOUNT.includes(k) === own));
  return { ...pick(true), employee: pick(false) };
}

/** What is wrong with the first field that needs a correction, or "". */
function check() {
  if (inputs.lrn) inputs.lrn.value = inputs.lrn.value.replace(/[\s-]/g, ""); // often copied with spaces or dashes
  const wrong = ([k, i]) => (i.required && !i.value.trim()) || !i.validity.valid || (k === "lrn" && i.value && !/^\d{12}$/.test(i.value));
  const [name, input] = Object.entries(inputs).find(wrong) ?? [];
  if (!name) {
    if (inputs.password.value.length < 8) { point("password"); return "Use a password of at least 8 characters."; }
    if (inputs.password.value !== inputs.password2.value) { point("password2"); return "The two passwords do not match. Type the same password in both boxes."; }
    return "";
  }
  point(name);
  if (name === "lrn") return "Enter the LRN. It has 12 digits and is on the report card.";
  return `${input.value.trim() ? "Check" : "Fill in"} this field: ${name === "guardian_name" ? "Parent or guardian's full name" : labels[name].querySelector("span").firstChild.textContent}.`;
}

function start() {
  document.title = `${WORDS.title}, ${school}`;
  $("en-school").textContent = school;
  $("en-fields").replaceChildren(...({ student: STUDENT, employee: EMPLOYEE, teacher: TEACHER }[form]).map(([title, fields]) => el("fieldset", { class: "ef-group" }, el("legend", {}, title), el("div", { class: "ef-grid" }, ...fields.map(field)))));
  inputs.grade?.addEventListener("change", () => { // new kindergarten pupils may not have an LRN yet
    inputs.lrn.required = !["K-1", "K-2"].includes(inputs.grade.value);
    labels.lrn.querySelector("small").hidden = inputs.lrn.required;
  });
  $("en-consent-text").textContent = WORDS.consent(school);
  addCancel("index.html");
  $("en-form").hidden = false;
}

$("en-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("en-error"), button = $("en-submit"), name = $("en-consent-name"), agree = $("en-agree");
  err.textContent = check();
  if (err.textContent) return;
  if (name && !name.value.trim()) { err.textContent = "Enter the full name of the person who agrees to the privacy notice."; name.focus(); return; }
  if (!agree.checked) { err.textContent = "Tick the box to agree to the privacy notice."; agree.focus(); return; }
  button.disabled = true;
  button.textContent = "Sending";
  let sent;
  try {
    sent = await api("POST", path, { ...typed(), consent: true, consent_name: name?.value.trim(), website: $("en-website").value });
  } catch (x) {
    button.disabled = false;
    button.textContent = "Send registration";
    err.textContent = sendProblem(x);
    if (x instanceof ApiError) point(Object.keys({ ...x.body?.employee, ...x.body })[0]);
    return;
  }
  message("Registration sent",
    el("dl", { class: "en-slip" }, el("dt", {}, "Registration no."), el("dd", { class: "en-number" }, sent.number),
      el("dt", {}, WORDS.who), el("dd", {}, [inputs.first_name.value, inputs.last_name.value].join(" ")), el("dt", {}, "School"), el("dd", {}, school)),
    WORDS.sent,
    el("p", { class: "en-copy" }, loginLink(), el("button", { class: "btn btn-outline", type: "button", onclick: () => location.reload() }, WORDS.again)));
});

(async () => {
  if (!/^[\w-]+$/.test(slug)) return message("This link is not complete", "Ask your school for its registration link, then open it again.");
  let info;
  try { info = await api("GET", path); }
  catch (x) {
    return x instanceof ApiError && x.status === 404
      ? message("No school uses this link", "Check the link, or ask your school to send it again.")
      : message("The form could not load", "Check your connection, then reload this page.");
  }
  school = info.school;
  if (!info.open) return message(`${school} is not taking online registrations`, WORDS.closed);
  start();
})();
