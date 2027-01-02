// The Accounting System: the pages of the accounting admin and the finance officer, who also takes the payments.
// The server decides what each role may read or change. Hiding a page or a button here is only for clarity.
import { api, apiFile } from "./api.js";
import "./guard.js";
import "./rowicons.js";
import { homeFor } from "./home.js";
import { today } from "./time.js";
import { area, icon, shares, withIcon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { inOrder } from "./names.js";
import { addPasswordEye, addRetype } from "./password-eye.js";
import { printSlip } from "./slip.js";
import { buildSlip as slipOf, count, day, el, methodName, money, plain, referenceName, status, when } from "./accounting-kit.js";
import { classOf, hasLrn, idName, idOf, startWith, till } from "./accounting-till.js";
import { uploadForm } from "./accounting-import.js";
import { GRADES, nameParts } from "./grades.js";
import { deskPages } from "./accounting-desk.js";
import { payrollPages } from "./accounting-payroll.js";
import { registrationLink } from "./registration-link.js";
import { startBell } from "./notifications.js";
import "./theme.js";

const $ = (id) => document.getElementById(id);
const METHODS = ["Cash", "GCash", "Maya", "Bank", "Check"];
const CATEGORIES = ["Stock for resale", "Salaries", "Supplies", "Rent", "Utilities", "Transport", "Repairs", "Taxes and fees", "Other"];
const ADMIN = "Accounting admin", FINANCE = "Finance officer";
let me = null, business = null, logoUrl = "";
const call = (method, path, body) => api(method, `/accounting/${path}`, body);

/* ---------- small helpers ---------- */
const cents = (v) => Math.round(Number(v) * 100);
const month = (iso, style = "short") => new Date(`${iso}T00:00`).toLocaleDateString("en-US", { month: style });
const link = (label, onclick, name, bad) => el("button", { type: "button", class: `link${bad ? " bad" : ""}`, onclick, "aria-label": name && `${label} ${name}` }, label);
/** The same, with its own drawing. rowicons.js makes them icons. */
const iconLink = (drawing, ...args) => { const b = link(...args); b.dataset.draw = drawing; return b; };
const button = (label, onclick, cls = "btn btn-coral") => el("button", { type: "button", class: cls, onclick }, label);
const initials = (name) => name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
const mark = (name) => { const s = icon(name, 24); s.classList.add("acc-mark"); return s; };
const has = (text, ...fields) => fields.some((f) => String(f ?? "").toLowerCase().includes(text.trim().toLowerCase()));

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 3500);
}

const SHOWN = 500; // rows drawn at once; searching looks through all of them
/** columns: [heading, row => content, isNumber]. On a phone the rows become blocks (admin.css). */
function table(columns, rows, empty) {
  if (!rows.length) return el("div", { class: "empty" }, el("p", {}, empty));
  return el("div", { class: "table-wrap" }, rows.length > SHOWN && el("p", { class: "acc-note" }, `The first ${SHOWN} of ${rows.length.toLocaleString("en-US")} are shown. Search or filter to find the rest.`), el("table", {},
    el("thead", {}, el("tr", {}, columns.map(([h, , num]) => el("th", { class: num && "num", scope: "col" }, h || el("span", { class: "sr" }, "Actions"))))),
    el("tbody", {}, rows.slice(0, SHOWN).map((r) => el("tr", {}, columns.map(([h, cell, num]) => el("td", { "data-label": h || null, class: h ? num && "num" : "cell-actions" }, cell(r))))))));
}

/* ---------- forms ---------- */
const field = (label, attrs) => el("label", {}, label, el("input", attrs));
const select = (label, name, options, attrs = {}) => el("label", {}, label, el("select", { name, ...attrs }, options.map(([value, text]) => el("option", { value }, text))));
const amountField = (value) => field("Amount", { name: "amount", type: "number", step: "0.01", min: "0.01", max: value, required: true, value, inputmode: "decimal" });
const methodField = () => select("Mode of payment", "method", METHODS.map((m) => [m, m]));
const referenceField = () => field("Reference no. (optional)", { name: "reference", maxlength: 60 });

/** save(values) may throw: the message is shown and the window stays open, with everything typed still in it. */
function formDialog(title, fields, saveLabel, save, { wide = false, danger = false, mark = "" } = {}) {
  const error = el("p", { class: "form-error", role: "alert" });
  const ok = el("button", { type: "submit", class: `btn${danger ? " btn-danger" : ""}` }, saveLabel);
  if (mark) withIcon(mark, ok);
  let warned = false; // the server said it looks like one already on file. The next click saves it, unless something is changed first.
  const warn = (on) => { warned = on; error.classList.toggle("acc-warn", on); if (!mark) ok.textContent = on ? "Save anyway" : saveLabel; };
  const dialog = el("dialog", { class: wide && "wide", "aria-labelledby": "dlg-title", onclose: () => dialog.remove() },
    el("form", { oninput: () => { if (warned) { warn(false); error.textContent = ""; } }, onsubmit: async (e) => {
      e.preventDefault();
      const anyway = warned;
      warn(false);
      error.textContent = "";
      try { await save({ ...Object.fromEntries(new FormData(e.target)), ...(anyway && { anyway }) }); dialog.close(); }
      catch (err) { warn(err.status === 409); error.textContent = problem(err); }
    } },
    el("h2", { id: "dlg-title" }, title), fields, error,
    el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Cancel"), ok)));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
const problem = (err) => (err.status ? err.message : "Could not reach the server. Check your connection and try again.");
const done = async (text) => { await route(); toast(text); };

async function invoiceForm() {
  const customers = await call("GET", "customers/");
  if (!customers.length) return contactForm(null, "An invoice is billed to a student / payer. Add the first one, then make the invoice.", invoiceForm);
  const rows = el("div", { class: "lines" });
  const total = el("output", {}, money(0));
  const read = (row) => { const [d, q, p] = row.querySelectorAll("input"); return { description: d.value, quantity: q.value, unit_price: p.value }; };
  const sum = () => { total.textContent = money([...rows.children].map(read).reduce((t, l) => t + cents(l.quantity * l.unit_price), 0) / 100); };
  const addLine = (focus) => {
    const remove = el("button", { type: "button", "aria-label": "Remove this item", title: "Remove this item", onclick: () => { if (rows.children.length > 1) { row.remove(); sum(); } } }, icon("trash", 20));
    const row = el("div", { class: "line", oninput: sum },
      el("input", { "aria-label": "Item", placeholder: "Item, such as Tuition", maxlength: 200, required: true }),
      el("input", { "aria-label": "Quantity", type: "number", step: "0.01", min: "0.01", value: "1", required: true, inputmode: "decimal" }),
      el("input", { "aria-label": "Price each", type: "number", step: "0.01", min: "0", placeholder: "Price each", required: true, inputmode: "decimal" }), remove);
    rows.append(row);
    if (focus) row.firstChild.focus();
  };
  addLine();
  const who = el("select", { name: "customer_id", required: true }), find = el("input", { type: "search", placeholder: "Name, LRN, grade or section" });
  const listPeople = () => who.replaceChildren(...customers.filter((c) => has(find.value, c.name, c.code, classOf(c))).map((c) => el("option", { value: c.id }, `${c.name} (${classOf(c) || idOf(c)})`)));
  find.addEventListener("input", listPeople);
  listPeople();
  formDialog("New invoice", [
    el("div", { class: "two-up" }, el("label", {}, "Search", find), el("label", {}, "Bill to", who)),
    el("div", { class: "two-up" }, field("Invoice date", { name: "issue_date", type: "date", required: true, value: today() }), field("Due date", { name: "due_date", type: "date", required: true, value: today() })),
    el("fieldset", { class: "lines" }, el("legend", {}, "Items: name, quantity, price each"), rows),
    el("div", { class: "line-foot" }, link("Add another item", () => addLine(true)), el("span", {}, "Total ", total)),
    field("Notes (optional)", { name: "notes", maxlength: 300 }),
  ], "Create invoice", async (values) => {
    const made = await call("POST", "invoices/", { ...values, lines: [...rows.children].map(read) });
    Object.assign(filter, { status: "All", customer: "", months: "", text: "" }); // whatever was filtered, the new one shows
    openId = made.id;
    if (location.hash === "#invoices") await route(); else location.hash = "invoices";
    toast(`${made.number} created`);
  }, { wide: true });
}

function payForm(invoice) {
  const method = methodField(), reference = el("input", { name: "reference", maxlength: 60 }), label = el("span");
  const drawMethod = () => { label.textContent = `${referenceName({ method: method.lastChild.value })} (optional)`; reference.value = ""; };
  method.addEventListener("change", drawMethod);
  drawMethod();
  formDialog(`Payment for ${invoice.number}`, [
    el("p", {}, `${invoice.customer.name} still owes ${money(invoice.balance)}.`), amountField(invoice.balance), method, el("label", {}, label, reference),
  ], "Save payment", async (values) => {
    const paid = await call("POST", "receipts/", { ...values, invoice_id: invoice.id });
    await done(`Receipt ${paid.number} saved`);
    receiptReady(paid);
  });
}

/** The payer is still at the counter: offer the receipt at once. */
function receiptReady(r) {
  const dialog = el("dialog", { "aria-labelledby": "dlg-title", onclose: () => dialog.remove() }, el("form", { method: "dialog" },
    el("h2", { id: "dlg-title" }, "Payment saved"), el("p", {}, `${r.number}: ${money(r.amount)} from ${r.payer}, ${paidBy(r)}.`),
    el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Close"), button("Print receipt", () => printReceipt(r), "btn"))));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}

/* a finance officer who has a log in but no salary yet, so is not on file as an employee */
function nameFields(person) {
  const [last, first, middle] = nameParts(person);
  return el("div", { class: "name-parts" }, field("Last name", { name: "last_name", required: true, maxlength: 70, value: last, autocomplete: "off" }),
    field("First name", { name: "first_name", required: true, maxlength: 70, value: first, autocomplete: "off" }), field("Middle name (optional)", { name: "middle_name", maxlength: 70, value: middle, autocomplete: "off" }));
}
function staffForm(u) {
  formDialog(`Edit ${inOrder(u.name)}`, [
    nameFields(u),
    field("Email or username to log in with", { name: "email", required: true, maxlength: 254, value: u.email, autocomplete: "off", autocapitalize: "none" }),
    field("Contact number (optional)", { name: "contact_number", type: "tel", maxlength: 40, value: u.contact_number }),
  ], "Save", async (values) => {
    const saved = await call("PATCH", `staff/${u.id}/`, { ...values, role: FINANCE });
    await done(`${inOrder(saved.name)} saved`);
  }, { wide: true });
}
/** chosen: they have a password already, from the online form, so this one is only to replace it. */
const passwordField = (chosen = false) => {
  const label = field(chosen ? "New password (optional)" : "Password", { name: "password", type: "password", minlength: 8, maxlength: 256, autocomplete: "new-password", placeholder: chosen ? "Blank keeps theirs" : "At least 8 characters" });
  const pair = el("div", { class: "two-up" }, label), input = label.querySelector("input");
  addPasswordEye(input);
  addRetype(input);
  return pair;
};
/** A username, and under it the password typed twice. */
const loginFields = (username, { required = false, chosen = false, label = "Username" } = {}) => {
  const user = field(label, { name: "username", maxlength: 254, value: username, autocomplete: "off", autocapitalize: "none", spellcheck: "false", placeholder: "Such as ana.reyes" }), pair = passwordField(chosen);
  user.querySelector("input").required = required || chosen;
  pair.querySelector("input").required = required;
  return [user, pair];
};
const RESET = "They are logged out everywhere and their old password stops working. Type the password they want, and tell it to them privately.";
const passwordForm = (u) => formDialog(`Reset password for ${inOrder(u.name)}`, [el("p", {}, RESET), passwordField()], "Reset password", async (values) => {
  await call("POST", `staff/${u.id}/password/`, values);
  await done(`New password for ${inOrder(u.name)} saved`);
});
const setStatus = async (u, status) => { await call("PATCH", `staff/${u.id}/`, { status }); await done(`${inOrder(u.name)} ${status === "Suspended" ? "is suspended" : "can log in again"}`); };
const suspendForm = (u) => formDialog(`Suspend ${inOrder(u.name)}?`, [el("p", {}, "They cannot log in until you reactivate them. Their receipts and records stay.")], "Suspend", () => setStatus(u, "Suspended"), { danger: true });

async function expenseForm() {
  formDialog("New expense", [
    field("What it is for", { name: "description", required: true, maxlength: 200 }),
    el("div", { class: "two-up" }, amountField(), select("Category", "category", CATEGORIES.map((c) => [c, c]))),
    el("div", { class: "two-up" }, field("Bill date", { name: "bill_date", type: "date", required: true, value: today() }), field("Due date", { name: "due_date", type: "date", required: true, value: today() })),
    select("Payment", "paid_with", [["", "Not paid yet"], ...METHODS.map((m) => [m, `Paid now by ${m}`])]),
    field("Receipt or invoice no. (optional)", { name: "reference", maxlength: 60 }),
  ], "Save expense", async (values) => {
    const made = await call("POST", "expenses/", values);
    await done(`${made.number} saved`);
  });
}

const payExpenseForm = (x) => formDialog(`Pay ${x.number}`, [
  el("p", {}, `${money(x.balance)} is owed${x.supplier ? ` to ${x.supplier}` : ""} for ${x.description}.`),
  amountField(x.balance), methodField(), referenceField(),
], "Save payment", async (values) => { await call("POST", `expenses/${x.id}/payments/`, values); await done(`Payment on ${x.number} saved`); });

/* ---------- students and other payers ---------- */
let sections = []; // those on file, suggested while typing
/** Who this is. A student has an LRN, a grade level and a guardian; another payer has only an ID number. */
function personFields(c = {}) {
  // A student's name is typed in three parts; another payer, such as a company, has one name. The hidden set is not sent.
  const parts = nameFields(c.name ? c : null), whole = field("Name", { name: "name", required: true, maxlength: 150, value: c.name });
  const kind = el("select", { name: "kind" }, [["Student", "Student"], ["Customer", "Other payer"]].map(([v, t]) => el("option", { value: v, selected: c.kind === v }, t)));
  const code = el("input", { name: "code", maxlength: 20, autocomplete: "off", value: c.kind === "Student" && !hasLrn(c) ? "" : c.code }), codeName = el("span"), phoneName = el("span");
  const grade = el("select", { name: "grade" }, el("option", { value: "" }, "Choose a grade level"), GRADES.map((g) => el("option", { selected: c.grade === g }, g)));
  const room = el("input", { name: "section", maxlength: 50, value: c.section, list: "sections", autocomplete: "off" }), guardian = el("input", { name: "guardian_name", maxlength: 150, value: c.guardian_name });
  const place = el("div", { class: "two-up" }, el("label", {}, "Grade level", grade), el("label", {}, "Section (optional)", room, el("datalist", { id: "sections" }, sections.map((s) => el("option", { value: s })))));
  const guardianBox = el("label", {}, "Guardian (optional)", guardian);
  const show = () => {
    const student = kind.value === "Student", kinder = grade.value === "K-1" || grade.value === "K-2";
    codeName.textContent = !student ? "ID number (optional)" : kinder ? "LRN (optional in K-1 and K-2)" : "LRN";
    phoneName.textContent = student ? "Guardian's phone (optional)" : "Phone (optional)";
    code.required = student && !kinder;
    code.inputMode = student ? "numeric" : "text";
    code.placeholder = student ? "12 digits" : "Blank gives the next number";
    grade.required = student;
    place.hidden = guardianBox.hidden = parts.hidden = !student;
    whole.hidden = student;
    for (const box of parts.querySelectorAll("input")) box.disabled = !student;
    whole.querySelector("input").disabled = student;
  };
  kind.addEventListener("change", show); grade.addEventListener("change", show);
  show();
  return [el("div", { class: "two-up" }, el("label", {}, "This is a", kind), el("label", {}, codeName, code)),
    parts, whole, place,
    guardianBox, el("label", {}, phoneName, el("input", { name: "phone", maxlength: 30, type: "tel", value: c.phone }))];
}
/** Only when someone is added. Later, "Give log in" on the Student / Payer page does it. */
const newLogin = () => [loginFields("", { label: "Username (optional)" }),
  el("p", { class: "acc-note" }, "They log in with these to see their own bills and payments. Leave both blank to give a log in later.")];
const personForm = (start, then) => formDialog("Add student / payer", [personFields({ name: start.name, code: start.code, kind: start.kind }), newLogin()], "Add", async (values) => then(await call("POST", "customers/", values)), { wide: true });

function contactForm(c, note, next) {
  const more = [field("Email (optional)", { name: "email", type: "email", maxlength: 254, value: c?.email }), field("TIN (optional)", { name: "tin", maxlength: 20, value: c?.tin })];
  formDialog(`${c ? "Edit" : "Add"} student / payer`, [
    note && el("p", {}, note),
    personFields(c ?? {}), !c && newLogin(),
    el("div", { class: "two-up" }, more),
    field("Address (optional)", { name: "address", maxlength: 300, value: c?.address }),
  ], "Save", async (values) => {
    const saved = await call(c ? "PATCH" : "POST", c ? `customers/${c.id}/` : "customers/", values);
    await done(`${saved.name} saved`);
    next?.();
  }, { wide: true });
}

/** An 80mm slip to hand over: who it is for, the log in, and how to use it. */
const loginSlip = (given) => el("div", { class: "receipt thermal" }, el("div", { class: "slip-login" },
  el("p", {}, "Username", el("strong", {}, given.username)), el("p", {}, "Password", el("strong", {}, given.password))));
/** The slip as it will print. The server keeps no readable password, so closing this is the last anyone sees of it. */
function openLoginSlip(title, given) {
  const dialog = el("dialog", { id: "receipt-dialog", class: "login-dialog", "aria-label": title, onclose: () => dialog.remove() },
    el("h2", {}, title), el("p", {}, `Print this and hand it to the student, their parent or the payer. The password is shown only now. They can change it after they log in.`),
    loginSlip(given), el("div", { class: "dlg-actions receipt-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Close"), button("Print", () => printSlip(loginSlip(given)), "btn")));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}

/** A student or other payer logs in to see their own bills and payments, and nothing else. */
const loginForm = (c) => formDialog(c.login ? `Reset password for ${inOrder(c.name)}?` : `Give ${inOrder(c.name)} a log in?`, [
  el("p", {}, c.login ? RESET
    : "They can then see their own bills, payments and what they still owe, on any phone or computer. They cannot change anything."),
  loginFields(c.login, { required: true }),
], c.login ? "Reset password" : "Give log in", async (given) => {
  await call("POST", `customers/${c.id}/login/`, given);
  await done(c.login ? `New password for ${inOrder(c.name)}` : `${inOrder(c.name)} can log in`);
  openLoginSlip(c.login ? `New password for ${inOrder(c.name)}` : `Log in for ${inOrder(c.name)}`, given);
});

/** What happens depends on whether they have records, so the window says which. */
const removePerson = (c) => formDialog(`Remove ${inOrder(c.name)}?`, [
  c.has_records ? [
    el("p", {}, "They leave your lists and can no longer be billed. Their bills and receipts stay in your records and reports."),
    Number(c.owes) > 0 && el("p", { class: "acc-warn" }, `They still owe ${money(c.owes)}. Those bills stay on the Invoices page until they are paid or voided.`),
    el("p", {}, "You can bring them back: set Show to Removed."),
  ] : el("p", {}, "They have no bills or payments, so their details are deleted. This cannot be undone."),
  c.login && el("p", {}, "Their log in is deleted too."),
], "Remove", async () => { await call("DELETE", `customers/${c.id}/`); await done(`${inOrder(c.name)} removed`); }, { danger: true });
const bringBack = async (c) => {
  try { await call("POST", `customers/${c.id}/restore/`); await done(`${inOrder(c.name)} is back on your list`); } catch (err) { toast(problem(err)); }
};

/* ---------- students and employees who register themselves ---------- */
const STUDENT_LINK = { path: "registrations/link/", page: "register.html", opened: "Students or their parents scan this code and fill in their own details. Each one then waits on the Student / Payer page until you check and add it." };
const EMPLOYEE_LINK = { path: "employee-registrations/link/", page: "register-employee.html", title: "Employee registration",
  opened: "Employees scan this code and fill in their own details. Each one then waits on the Employees page until you check it and type the salary." };
/** The school's QR code and link. Closing the window reloads the page behind it, to show who registered meanwhile. */
async function showQr({ path, page, title, opened }) {
  const said = el("p", { class: "acc-note", role: "status" }), say = (text) => { said.textContent = text; }; // the page's own messages are behind this window
  const panel = registrationLink({
    say, page, title, opened,
    closed: "The form is closed while the school's account is not active. People who scan the code are sent to your office.",
  });
  try { panel.set(await call("GET", path)); } catch (err) { return toast(problem(err)); }
  const dialog = el("dialog", { class: "wide", "aria-label": title ?? "Online registration", onclose: () => { dialog.remove(); route(); } }, panel.root);
  panel.root.append(said, el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Close")));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
const qrButton = (which = STUDENT_LINK) => el("button", { type: "button", class: "btn btn-outline", onclick: () => showQr(which) }, icon("qr", 20), "Registration QR code");

// The bell is on every page. After a decision only the pages that list students or employees are read again, so nothing half typed elsewhere is lost.
let refreshBell, refreshPage = null;
const decided = async (text) => {
  refreshBell();
  if (["#customers", "#employees"].includes(location.hash)) await route(); else await refreshPage?.().catch(() => {}); // it is saved; the old list only stays a little longer
  toast(text);
};
let registrations = [];
const bell = () => startBell({ word: "registration",
  load: async () => {
    const [students, employees] = await Promise.all([call("GET", "registrations/"), call("GET", "employee-registrations/")]);
    registrations = [...students.map((w) => ({ id: `s${w.id}`, page: "customers", check: () => checkForm(w), line: `${classOf(w)}, no. ${w.number}`, name: w.name, created_at: w.created_at })),
      ...employees.map((w) => ({ id: `e${w.id}`, page: "employees", check: () => pay.checkEmployee(w), line: `Employee, ${w.position}, no. ${w.number}`, name: w.name, created_at: w.created_at }))].sort((a, b) => a.created_at.localeCompare(b.created_at));
    return { count: registrations.length, latest: registrations.slice(-5).reverse() };
  },
  open: (id) => {
    const w = registrations.find((r) => r.id === id), page = registrations.at(-1)?.page ?? "customers"; // see all: the page of the newest
    if (w) w.check(); else if (location.hash === `#${page}`) { scrollTo(0, 0); route(); } else location.hash = page;
  } });

/** The details as the student typed them, for the office to correct before they go on file. */
function checkForm(w) {
  const known = w.on_file, same = !!known && !!w.code && known.code === w.code; // the same LRN is the same student
  const fields = personFields({ ...w, kind: "Student" });
  fields[0].querySelector("select").closest("label").hidden = true; // always a student
  formDialog(`Registration ${w.number}`, [
    known && el("p", { class: "acc-warn" }, same ? `This LRN is already on file for ${known.name}, ${classOf(known)}. Saving changes that student's details to the ones below.`
      : `${known.name}, ${idOf(known)}, ${classOf(known)} is already on file with this name. Add this one only if it is another student.`),
    fields,
    el("div", { class: "two-up" }, field("Email (optional)", { name: "email", type: "email", maxlength: 254, value: w.email }), field("Address (optional)", { name: "address", maxlength: 300, value: w.address })),
    loginFields(w.username, { chosen: w.has_password }),
    note(`${w.has_password ? "They chose their own username and password on the form. They can log in once you add them." : "They chose no password. Type one to give them a log in, or leave both blank."}${same ? " A student who already has a log in keeps that one." : ""}`),
    el("p", { class: "acc-note" }, w.consent_name ? `${w.consent_name} agreed to the privacy notice on ${when(w.created_at)}.` : `The privacy notice was agreed to on ${when(w.created_at)}.`),
  ], same ? "Update student" : "Add student", async (values) => {
    const student = await call("POST", `registrations/${w.id}/approve/`, { ...values, update: same && values.code === w.code });
    await decided(`${student.name} ${same ? "updated" : "added"}`);
  }, { wide: true, mark: "check" });
}
const removeForm = (w) => formDialog(`Remove registration ${w.number}?`, [el("p", {}, `${w.name} is not added, and what they sent is deleted. This cannot be undone. They can register again.`)], "Remove", async () => {
  await call("POST", `registrations/${w.id}/remove/`);
  await decided(`Registration ${w.number} removed`);
}, { danger: true, mark: "trash" });

const voidForm = (title, text, label, path, said, reason) => formDialog(title, [
  el("p", {}, text), reason && field("Reason", { name: "reason", required: true, maxlength: 150 }),
], label, async (values) => { await call("POST", path, values); await done(said); }, { danger: true });
const STAYS = "It stays in your records, marked void. This cannot be undone.";
const voidInvoice = (i) => voidForm(`Void ${i.number}?`, STAYS, "Void invoice", `invoices/${i.id}/void/`, `${i.number} is void`);
const voidReceipt = (r) => voidForm(`Void ${r.number}?`, `${money(r.amount)} from ${r.payer} is taken out of your totals. Supplies sold on it go back in stock. ${STAYS}`, "Void receipt", `receipts/${r.id}/void/`, `${r.number} is void`, true);
const voidExpense = (x) => voidForm(`Void ${x.number}?`, STAYS, "Void expense", `expenses/${x.id}/void/`, `${x.number} is void`);
const voidExpensePayment = (x, p) => voidForm("Void this payment?", `${money(p.amount)} by ${p.method} will be owed again on ${x.number}. This cannot be undone.`, "Void payment", `expense-payments/${p.id}/void/`, "Payment is void");

/* ---------- printing ---------- */
/** The school's logo as a new picture, or null. */
const logoPicture = () => (logoUrl ? el("img", { class: "print-logo", src: logoUrl, alt: "" }) : null);
async function showLogo() {
  const file = await apiFile("/accounting/logo/").catch(() => null);
  URL.revokeObjectURL(logoUrl);
  logoUrl = file?.size ? URL.createObjectURL(file) : "";
  $("logo").hidden = !logoUrl;
  if (logoUrl) $("logo").src = logoUrl;
  document.querySelector(".logo-now")?.replaceChildren(logoPicture() ?? note("No picture yet.")); // School details, when it is open
}
/** A file box that saves the chosen picture as the school's. The admin has one in the header and one on School details. */
function logoInput(say, attrs = {}) {
  const file = el("input", { type: "file", accept: "image/png,image/jpeg", ...attrs, onchange: async () => {
    const chosen = file.files[0], form = new FormData();
    file.value = "";
    if (!chosen) return;
    say("");
    if (chosen.size > 1024 * 1024) { say("The picture is larger than 1 MB."); return; }
    form.append("file", chosen);
    try { await call("POST", "logo/", form); await showLogo(); document.querySelector(".logo-now ~ .form-error")?.replaceChildren(); toast("School picture saved"); } catch (err) { say(problem(err)); }
  } });
  return file;
}
/** The picture beside the school's name becomes a button for the admin. */
// The same picture box in the header for everyone; only `editable` ones can be clicked to change it.
function logoSpot(editable) {
  const spot = editable ? el("label", { class: "logo-spot", title: "Change the school picture (PNG or JPG, up to 1 MB)" }) : el("span", { class: "logo-spot still" });
  const picture = $("logo");
  picture.replaceWith(spot);
  spot.append(picture, icon(editable ? "camera" : "cap", 20));
  if (editable) spot.append(logoInput((text) => text && toast(text), { "aria-label": "Change the school picture, PNG or JPG up to 1 MB" }));
}
async function print(title, facts, body, sum) {
  const b = business, logo = logoPicture();
  $("print").replaceChildren(...(logo ? [logo] : []), el("h1", {}, b.name), ...[b.address, [b.phone, b.email].filter(Boolean).join(", "), b.tin && `TIN ${b.tin}`].filter(Boolean).map((t) => el("p", {}, t)),
    el("h2", {}, title), el("dl", {}, facts.filter(([, v]) => v).map(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])), ...(body ? [body] : []), el("p", { class: "sum" }, sum));
  addEventListener("afterprint", () => $("print").replaceChildren(), { once: true }); // a filled one would print with the next receipt
  await logo?.decode().catch(() => {}); // a picture not loaded yet would print blank
  window.print();
}
// A receipt has a payer, a payment on an expense has none.
const paidBy = (p) => (p.reference ? `${p.method}, ${p.payer && p.method === "Cash" ? "paid by" : "ref."} ${p.reference}` : p.method);
const buildSlip = (r) => slipOf(business, r);
const printReceipt = (r) => printSlip(buildSlip(r));
function openReceipt(r) {
  const dialog = el("dialog", { id: "receipt-dialog", "aria-label": `Receipt ${r.number}`, onclose: () => dialog.remove() }, buildSlip(r),
    el("div", { class: "dlg-actions receipt-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Done"), button("Print receipt", () => printReceipt(r), "btn")));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
const lineTable = (i) => table([["Item", (l) => l.description], ["Qty", (l) => String(Number(l.quantity)), true], ["Price each", (l) => plain(l.unit_price), true], ["Amount", (l) => plain(l.amount), true]], i.lines, "");
const printInvoice = (i) => print(`Invoice ${i.number}${i.status === "Void" ? " (VOID)" : ""}`,
  [["Billed to", i.customer.name], [idName(i.customer), i.customer.code], ["Grade and section", classOf(i.customer)], ["Address", i.customer.address], ["TIN", i.customer.tin], ["Invoice date", day(i.issue_date)], ["Due date", day(i.due_date)], ["Total", money(i.total)], ["Paid", money(i.paid)], ["Notes", i.notes]],
  lineTable(i), `Amount due: ${money(i.balance)}`);

/* ---------- charts ---------- */
/** Six months side by side. series: [{key, label}]; the second one is money going out. */
function columns(months, series) {
  const top = Math.max(1, ...months.flatMap((m) => series.map((s) => Number(m[s.key]))));
  return el("div", { class: "cols", role: "img", "aria-label": months.map((m) => `${month(m.month, "long")}: ${series.map((s) => `${s.label} ${money(m[s.key])}`).join(", ")}`).join(". ") },
    months.map((m) => el("div", { class: series.length > 1 ? "pairs" : "single" },
      el("span", { class: "pair" }, series.map((s, n) => el("i", { class: n && "out", style: `height:${(Number(m[s.key]) / top) * 100}%` }))),
      month(m.month), el("span", { class: "tipbox" }, series.map((s) => el("div", {}, `${s.label} ${money(m[s.key])}`))))));
}
const big = (value, unit) => el("p", { class: "acc-big" }, value, unit && el("small", {}, ` ${unit}`));
const note = (text) => el("p", { class: "acc-note" }, text);
const lastMonth = (months, key) => `${month(months.at(-2).month, "long")}: ${money(months.at(-2)[key])}`;

const NS = "http://www.w3.org/2000/svg";
function plant() {
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of [["viewBox", "0 0 170 150"], ["class", "plant"], ["aria-hidden", "true"]]) svg.setAttribute(k, v);
  for (const [d, fill] of [
    ["M5 150a80 80 0 01160 0z", "rgba(255,150,120,.35)"],
    ["M14 138h82v12H14zM20 126h70v12H20z", "#c0694c"], ["M20 126h12v12H20zM14 138h12v12H14z", "#9d4f36"],
    ["M124 92c-4-26-26-34-42-30 6 20 24 32 42 30zM126 90c-6-28 2-48 18-56 8 20 2 44-18 56zM128 92c4-20 18-30 36-28-4 18-18 30-36 28zM122 88c-14-14-16-34-6-50 14 12 16 34 6 50z", "#2c7d5d"],
    ["M126 92c-2-18 4-36 12-46M122 90c-8-12-22-20-32-24M130 90c8-10 18-16 28-20", "none"],
    ["M100 92h50l-7 58h-36z", "#f7ede6"], ["M98 88h54v12H98z", "#fff8f3"],
  ]) {
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", d); p.setAttribute("fill", fill);
    if (fill === "none") { p.setAttribute("stroke", "#1d5f45"); p.setAttribute("stroke-width", "2"); }
    svg.append(p);
  }
  return svg;
}
function lateCard({ overdue: o }) {
  return el("section", { class: `acc-card acc-late${o.invoices ? "" : " clear"}` }, el("h2", {}, "Overdue invoices"), mark(o.invoices ? "clock" : "check"), big(money(o.amount)),
    o.invoices ? el("ul", {}, el("li", {}, icon("receipt", 20), count(o.invoices, "invoice")), el("li", {}, icon("users", 20), count(o.customers, "payer"))) : note("Nobody is late. Every invoice is paid or not yet due."), plant());
}

/* ---------- pages ---------- */
const OFFICE = [ADMIN, FINANCE];
const byMethod = (receipts) => { // [method, total], the largest first
  const sums = new Map();
  for (const r of receipts) if (!r.voided) sums.set(r.method, (sums.get(r.method) ?? 0) + cents(r.amount));
  return [...sums].map(([m, c]) => [m, c / 100]).sort((a, b) => b[1] - a[1]);
};
const sumOf = (receipts) => receipts.reduce((t, r) => t + (r.voided ? 0 : cents(r.amount)), 0) / 100;
const ways = (rows) => rows.length > 0 && el("ul", { class: "ways" }, rows.map(([m, v]) => el("li", {}, el("span", {}, m), el("strong", {}, money(v)))));

const desk = deskPages({ el, call, table, button, status, money, plain, count, when, day, mark, big, note, methodName, business: () => business, logo: logoPicture, toast });
const pay = payrollPages({ el, call, table, button, link, iconLink, status, money, plain, count, when, day, has, field, select, methods: METHODS, formDialog, problem, done, decided, toast, note, isAdmin: () => me.role === ADMIN,
  business: () => business, logo: logoPicture, qrButton: () => qrButton(EMPLOYEE_LINK), route,
  staffForm, passwordForm, loginFields, nameFields, RESET, setStatus, suspendForm });
const goCollect = () => { location.hash = "collect"; };
// key: [title, icon, load, roles, not built yet, opened from another page and not in the menu]. The menu keeps this order, and the first one is the home page.
const PAGES = {
  overview: ["Overview", "home", async () => {
    const [s, invoices] = await Promise.all([call("GET", "summary/"), call("GET", "invoices/")]);
    const now = s.months.at(-1), name = month(now.month, "long"), spent = el("div");
    shares(spent, s.categories.map((c) => ({ label: c.label, value: Number(c.amount) })), money);
    const left = (cents(now.received) - cents(now.spent)) / 100;
    const waiting = invoices.filter((i) => Number(i.balance) > 0).sort((a, b) => a.due_date.localeCompare(b.due_date)).slice(0, 5);
    return {
      subtitle: `What came in, what went out, and what is still unpaid. ${name} so far.`,
      actions: [],
      body: el("div", { class: "acc-cards" },
        el("section", { class: "acc-card w4" }, el("h2", {}, `Money in, ${name}`), mark("up"), big(money(now.received)), note(`${money(s.today)} of it today`)),
        el("section", { class: "acc-card w4" }, el("h2", {}, `Money out, ${name}`), mark("down"), big(money(now.spent)), note(lastMonth(s.months, "spent"))),
        el("section", { class: "acc-card w4" }, el("h2", {}, `Left over, ${name}`), mark("wallet"), big(money(left)), note(left < 0 ? "You paid out more than you received" : "Money in, less money out")),
        el("section", { class: "acc-card w7" }, el("h2", {}, "Money in and out"), columns(s.months, [{ key: "received", label: "In" }, { key: "spent", label: "Out" }]), el("p", { class: "key" }, el("span", {}, "Money in"), el("span", { class: "out" }, "Money out"))),
        el("section", { class: "acc-card w5" }, el("h2", {}, `Where the money went, ${name}`), spent),
        el("section", { class: "acc-card w7" }, el("h2", {}, "Still to be collected"), big(money(s.receivable)),
          waiting.length ? el("ul", { class: "acc-todo" }, waiting.map((i) => el("li", {}, el("a", { href: "#invoices", onclick: () => { openId = i.id; Object.assign(filter, { status: "All", customer: "", months: "", text: "" }); } },
            el("strong", {}, i.customer.name), el("span", { class: "num" }, money(i.balance)), el("small", { class: i.status === "Overdue" && "late" }, `${i.number}, ${i.status === "Overdue" ? "was due" : "due"} ${day(i.due_date)}`))))) : note("No unpaid invoices.")),
        el("section", { class: "acc-card w5" }, el("h2", {}, "Still to be paid"), mark("cart"), big(money(s.payable)), note("Expenses you recorded but have not fully paid."), el("p", {}, el("a", { class: "link", href: "#expenses" }, "See expenses")))),
    };
  }, OFFICE],
  collect: ["Payment Collection", "cash", async () => till({ el, call, money, plain, cents, count, day, sumOf, byMethod, buildSlip, print: printReceipt, openReceipt, addPerson: personForm, qrButton, problem, toast }), OFFICE],
  invoices: ["Invoices", "receipt", async () => {
    const [s, all] = await Promise.all([call("GET", "summary/"), call("GET", "invoices/")]);
    const now = s.months.at(-1), pace = el("div"), known = s.months.filter((m) => m.days_to_pay !== null);
    if (known.length > 1) area(pace, known.map((m) => month(m.month)), known.map((m) => m.days_to_pay), (v) => count(v, "day"));
    return {
      subtitle: "Bill students / payers, and see who has paid.",
      actions: [button("New invoice", invoiceForm)],
      body: [el("div", { class: "acc-cards" }, lateCard(s),
        el("section", { class: "acc-card" }, el("h2", {}, "Money received this month"), mark("chart"), big(money(now.received)), note(lastMonth(s.months, "received")), columns(s.months, [{ key: "received", label: "Received" }])),
        el("section", { class: "acc-card" }, el("h2", {}, "How long invoices take to be paid"), mark("clock"),
          known.length ? big(String(known.at(-1).days_to_pay), known.at(-1).days_to_pay === 1 ? "day" : "days") : note("This fills in after your first invoice is fully paid."), known.length > 0 && note(`Average for invoices paid in ${month(known.at(-1).month, "long")}`), pace),
        el("section", { class: "acc-card" }, el("h2", {}, "How people paid this month"), mark("wallet"), big(money(now.received)),
          s.methods.length ? el("ul", { class: "ways" }, s.methods.map((m) => el("li", {}, el("span", {}, m.label), el("strong", {}, money(m.amount))))) : note("No payments yet this month."))),
      invoiceBrowser(all)],
    };
  }, OFFICE],
  payments: ["Payments", "history", async () => {
    const list = el("div"), start = el("input", { type: "date", value: `${today().slice(0, 8)}01` }), end = el("input", { type: "date", value: today() }), find = el("input", { type: "search", placeholder: "Receipt no., name, LRN or purpose" });
    const state = el("select", {}, ["All", "Posted", "Void"].map((t) => el("option", {}, t)));
    let rows = [];
    const show = () => {
      const seen = rows.filter((r) => (state.selectedIndex === 0 || r.voided === (state.value === "Void")) && has(find.value, r.number, r.payer, r.customer?.code, r.description, r.reference));
      list.replaceChildren(el("p", { class: "acc-sumline" }, "Received: ", el("strong", {}, money(sumOf(seen)))), ways(byMethod(seen)) || "", table([
        ["Receipt", (r) => el("span", { class: "u-name" }, r.number, r.voided && [" ", status("Void")])], ["Date", (r) => when(r.created_at)], ["From", (r) => [el("span", { class: "u-name" }, r.payer), el("span", { class: "u-email" }, r.customer ? idOf(r.customer) : "Walk-in")]], ["For", (r) => [r.description, r.void_reason && el("span", { class: "u-email" }, `Void: ${r.void_reason}`)]], ["Paid by", paidBy], ["Received by", (r) => inOrder(r.received_by)],
        ["Amount", (r) => el("span", { class: r.voided && "struck" }, money(r.amount)), true],
        ["", (r) => el("div", { class: "row-actions" }, link("View and print", () => openReceipt(r), r.number), !r.voided && link("Void", () => voidReceipt(r), r.number, true))],
      ], seen, rows.length ? "No payment matches these filters." : "No payments in these dates."));
    };
    const load = async () => { rows = await call("GET", `receipts/?${new URLSearchParams(Object.entries({ start: start.value, end: end.value }).filter(([, v]) => v))}`); show(); };
    const reload = () => load().catch((err) => list.replaceChildren(el("p", { class: "form-error", role: "alert" }, problem(err))));
    start.addEventListener("change", reload); end.addEventListener("change", reload); find.addEventListener("input", show); state.addEventListener("change", show);
    await load();
    return { subtitle: "Every peso received. Open a receipt to print it again.", actions: [button("Take a payment", goCollect)],
      body: [el("div", { class: "acc-filters four" }, el("label", {}, "From", start), el("label", {}, "To", end), el("label", {}, "Status", state), el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list)] };
  }, OFFICE],
  expenses: ["Expenses", "cart", async () => {
    const rows = await call("GET", "expenses/"), list = el("div");
    const find = el("input", { type: "search", placeholder: "Expense no. or purpose" });
    const kind = el("select", {}, ["All categories", ...CATEGORIES].map((c) => el("option", {}, c))), state = el("select", {}, ["All statuses", "Paid", "Partly paid", "Unpaid", "Overdue", "Void"].map((c) => el("option", {}, c)));
    const show = () => list.replaceChildren(table([
      ["Expense", (x) => el("span", { class: "u-name" }, x.number)], ["Bill date", (x) => day(x.bill_date)], ["For", (x) => [x.description, el("span", { class: "u-email" }, [x.category, x.supplier].filter(Boolean).join(", "))]],
      ["Status", (x) => status(x.status)], ["Amount", (x) => money(x.amount), true], ["Still owed", (x) => money(x.balance), true],
      ["", (x) => el("div", { class: "row-actions" }, Number(x.balance) > 0 && link("Pay", () => payExpenseForm(x), x.number), x.payments.length > 0 && link("Payments", () => expensePayments(x), `on ${x.number}`),
        x.status !== "Void" && x.payments.every((p) => p.voided) && link("Void", () => voidExpense(x), x.number, true))],
    ], rows.filter((x) => (kind.selectedIndex === 0 || x.category === kind.value) && (state.selectedIndex === 0 || x.status === state.value) && has(find.value, x.number, x.supplier, x.description, x.reference)),
    rows.length ? "No expense matches these filters." : "No expenses yet. Record your bills and spending here."));
    kind.addEventListener("change", show); state.addEventListener("change", show); find.addEventListener("input", show);
    show();
    return { subtitle: "Bills to pay and money already spent.", actions: [button("New expense", expenseForm)],
      body: [el("div", { class: "acc-filters" }, el("label", {}, "Category", kind), el("label", {}, "Status", state), el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list)] };
  }, OFFICE],
  payroll: ["Payroll", "bank", pay.payroll, OFFICE],
  employees: ["Employees", "user", pay.employees, OFFICE],
  customers: ["Student / Payer", "users", studentsPage, OFFICE],
  supplies: ["Supplies", "bag", suppliesPage, OFFICE],
  report: ["Reports", "clipboard", desk.reports, OFFICE],
  school: ["School details", "school", schoolPage, [ADMIN]],
};

const shown = { kind: "Student", grade: "", section: "", text: "" }; // the filters, kept while moving between pages
async function studentsPage() {
  const [rows, gone, waiting] = await Promise.all([call("GET", "customers/"), call("GET", "customers/?removed=1"), call("GET", "registrations/")]), list = el("div");
  sections = [...new Set(rows.map((c) => c.section).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const pick = (options, value) => el("select", {}, options.map(([v, t]) => el("option", { value: v, selected: v === value }, t)));
  if (!sections.includes(shown.section)) shown.section = "";
  const kind = pick([["Student", "Students"], ["Customer", "Other payers"], ["", "Everyone"], ["Removed", "Removed"]], shown.kind), grade = pick([["", "All grade levels"], ...GRADES.map((g) => [g, g])], shown.grade);
  const section = pick([["", "All sections"], ...sections.map((s) => [s, s])], shown.section), find = el("input", { type: "search", placeholder: "Name, LRN, guardian or phone", value: shown.text });
  const show = () => {
    Object.assign(shown, { kind: kind.value, grade: grade.value, section: section.value, text: find.value });
    grade.disabled = section.disabled = kind.value === "Customer";
    const removed = kind.value === "Removed", from = removed ? gone : rows;
    const seen = from.filter((c) => (removed || !kind.value || c.kind === kind.value) && (grade.disabled || ((!grade.value || c.grade === grade.value) && (!section.value || c.section === section.value))) && has(find.value, c.name, c.code, c.guardian_name, c.phone, c.email));
    list.replaceChildren(el("p", { class: "acc-sumline" }, `${seen.length.toLocaleString("en-US")} of ${from.length.toLocaleString("en-US")} ${removed ? "removed" : "on file"}`), table([
      ["Name", (c) => [el("span", { class: "u-name" }, c.name), el("span", { class: "u-email" }, idOf(c))]], ["Grade and section", (c) => (c.kind === "Student" ? classOf(c) || "Not set" : "Other payer")],
      ["Guardian", (c) => [c.guardian_name || (c.phone ? "" : "None"), c.phone && el("span", { class: "u-email" }, c.phone)]], ["Total paid", (c) => money(c.total_paid), true], ["Still owes", (c) => money(c.owes), true],
      ["", (c) => el("div", { class: "row-actions" }, removed ? link("Bring back", () => bringBack(c), c.name) : [iconLink("cash", "Take payment", () => { startWith(c); goCollect(); }, `from ${c.name}`), iconLink("edit", "Edit", () => contactForm(c), c.name), iconLink(c.login ? "key" : "userplus", c.login ? "Reset password" : "Give log in", () => loginForm(c), `${c.login ? "for" : "to"} ${c.name}`), iconLink("trash", "Remove", () => removePerson(c), c.name, true)])],
    ], seen, removed && !gone.length ? "Nobody here. Someone you remove who has bills or payments is listed here." : from.length ? "Nobody matches these filters." : "No students yet. Show the QR code so they register themselves, upload your list, or add them one by one."));
  };
  for (const box of [kind, grade, section]) box.addEventListener("change", show);
  find.addEventListener("input", show);
  show();
  return { subtitle: "Your students / payers, with what each has paid and still owes.", actions: [qrButton(), button("Upload students", () => uploadForm({ el, call, table, button, link, count, problem, done }, rows), "btn btn-outline"), button("Add student / payer", () => contactForm())],
    body: [el("section", { class: "acc-block acc-waiting", "aria-label": "Online registrations" }, el("div", { class: "acc-waiting-head" }, el("h2", {}, waiting.length ? `${count(waiting.length, "online registration")} to check` : "No online registrations to check"), link("Look for new ones", route)),
      !!waiting.length && table([
        ["No.", (w) => el("strong", {}, w.number)], ["Name", (w) => [el("span", { class: "u-name" }, w.name), el("span", { class: "u-email" }, w.code ? `LRN ${w.code}` : "No LRN yet")]], ["Grade and section", classOf],
        ["Guardian", (w) => [w.guardian_name, el("span", { class: "u-email" }, w.phone)]], ["Sent", (w) => when(w.created_at)],
        ["", (w) => el("div", { class: "row-actions" }, iconLink("check", "Check and add", () => checkForm(w), w.name), iconLink("trash", "Remove", () => removeForm(w), w.name, true))],
      ], waiting, "")),
      el("div", { class: "acc-filters four" }, el("label", {}, "Show", kind), el("label", {}, "Grade level", grade), el("label", {}, "Section", section), el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list)] };
}

/* ---------- supplies: what the school sells at the counter, and how many are left ---------- */
const priceField = (value) => field("Price each", { name: "price", type: "number", step: "0.01", min: "0.01", required: true, value, inputmode: "decimal" });
const piecesField = (label, name, attrs) => field(label, { name, type: "number", step: "1", min: "1", max: "1000000", required: true, inputmode: "numeric", ...attrs });
const supplyForm = (s) => formDialog(s ? `Edit ${s.name}` : "Add supply", [
  field("Name", { name: "name", required: true, maxlength: 100, value: s?.name, placeholder: "ID sling, ID holder, PE uniform (Medium)" }),
  s ? [priceField(s.price), el("p", { class: "acc-note" }, "To change how many are left, use Add stock or Take out.")]
    : el("div", { class: "two-up" }, priceField(), piecesField("Quantity in stock", "quantity", { min: "0" })),
], s ? "Save" : "Add supply", async (values) => {
  const saved = await call(s ? "PATCH" : "POST", s ? `supplies/${s.id}/` : "supplies/", values);
  await done(`${saved.name} saved`);
});
const addStock = (s) => formDialog(`Add stock of ${s.name}`, [
  el("p", {}, `${s.quantity.toLocaleString("en-US")} in stock now.`), piecesField("How many are you adding?", "change"),
  el("p", { class: "acc-note" }, "This does not record what you paid for them. Enter the cost on the Expenses page."),
], "Add stock", async ({ change }) => { const now = await call("POST", `supplies/${s.id}/stock/`, { change }); await done(`${now.name}: ${now.quantity.toLocaleString("en-US")} in stock`); });
const takeOut = (s) => formDialog(`Take out ${s.name}`, [
  el("p", {}, `${s.quantity.toLocaleString("en-US")} in stock now. Use this for items that are lost, damaged or given away. A sale on Payment Collection takes them out by itself.`),
  piecesField("How many?", "pieces", { max: s.quantity }), field("Why", { name: "reason", required: true, maxlength: 100, placeholder: "Damaged" }),
], "Take out", async ({ pieces, reason }) => { const now = await call("POST", `supplies/${s.id}/stock/`, { change: -pieces, reason }); await done(`${now.name}: ${now.quantity.toLocaleString("en-US")} in stock`); });
const removeSupply = (s) => formDialog(`Remove ${s.name}?`, [
  s.quantity > 0 && el("p", { class: "acc-warn" }, `You still have ${s.quantity.toLocaleString("en-US")} in stock.`),
  el("p", {}, "It leaves this list and the counter, and its stock count is deleted. This cannot be undone. Receipts that sold it stay as they are."),
], "Remove", async () => { await call("DELETE", `supplies/${s.id}/`); await done(`${s.name} removed`); }, { danger: true });

async function suppliesPage() {
  const rows = await call("GET", "supplies/"), list = el("div"), find = el("input", { type: "search", placeholder: "Name of the item" });
  const show = () => list.replaceChildren(table([
    ["Item", (s) => el("span", { class: "u-name" }, s.name)], ["Price each", (s) => money(s.price), true],
    ["In stock", (s) => (s.quantity ? el("strong", { class: "stock" }, s.quantity.toLocaleString("en-US")) : el("span", { class: "st st-overdue" }, "None left")), true],
    ["", (s) => el("div", { class: "row-actions" }, link("Add stock", () => addStock(s), `of ${s.name}`), s.quantity > 0 && link("Take out", () => takeOut(s), s.name),
      iconLink("edit", "Edit", () => supplyForm(s), s.name), iconLink("trash", "Remove", () => removeSupply(s), s.name, true))],
  ], rows.filter((s) => has(find.value, s.name)), rows.length ? "No item matches your search." : "No supplies yet. Add what you sell, such as ID slings and ID holders, with the price and how many you have."));
  find.addEventListener("input", show);
  show();
  return { subtitle: "Items you sell. Each sale on Payment Collection takes them off the stock.", actions: [button("Add supply", () => supplyForm())],
    body: [el("div", { class: "acc-filters" }, el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list)] };
}

async function schoolPage() {
  const [b, { work_days: workDays }] = await Promise.all([call("GET", "business/"), call("GET", "payroll-days/")]);
  business = b;
  const error = el("p", { class: "form-error", role: "alert" }), logoError = el("p", { class: "form-error", role: "alert" }), daysError = el("p", { class: "form-error", role: "alert" });
  const box = (label, name, value, attrs) => field(label, { name, value, required: true, ...attrs });
  const picture = el("div", { class: "logo-now" }, logoPicture() ?? note("No picture yet."));
  return { subtitle: "Printed at the top of your invoices, receipts and reports.", actions: [], body: el("div", { class: "acc-cards" },
    el("form", { class: "acc-card w7 school-form", onsubmit: async (e) => {
      e.preventDefault();
      error.textContent = "";
      try { business = await call("PATCH", "business/", Object.fromEntries(new FormData(e.target))); toast("School details saved"); } catch (err) { error.textContent = problem(err); }
    } }, el("h2", {}, b.name), note("To change the name of the school, ask LETS Innovations."),
    el("div", { class: "two-up" }, box("TIN", "tin", b.tin, { maxlength: 20, placeholder: "123-456-789-000", inputmode: "numeric" }), box("Telephone number", "phone", b.phone, { maxlength: 30, type: "tel", placeholder: "(02) 8123 4567" })),
    box("Email", "email", b.email, { type: "email", maxlength: 254 }), box("Street address", "address", b.street, { maxlength: 255 }),
    el("div", { class: "two-up" }, box("Barangay", "barangay", b.barangay, { maxlength: 100 }), box("City or municipality", "city", b.city, { maxlength: 100 })),
    box("Province", "province", b.province, { maxlength: 100 }), error, el("button", { type: "submit", class: "btn" }, "Save school details")),
    el("section", { class: "acc-card w5 school-form" }, el("h2", {}, "School picture or logo"), picture, el("label", {}, "Choose a PNG or JPG, up to 1 MB", logoInput((text) => { logoError.textContent = text; })), logoError, note("It shows beside the school name and on printed invoices and reports, not on the small receipt.")),
    el("form", { class: "acc-card w7 school-form", onsubmit: async (e) => {
      e.preventDefault();
      daysError.textContent = "";
      try { await call("PUT", "payroll-days/", Object.fromEntries(new FormData(e.target))); toast("Work days saved"); } catch (err) { daysError.textContent = problem(err); }
    } }, el("h2", {}, "Work days for payroll"), el("label", {}, "Your employees work", el("select", { name: "work_days" }, [[261, "Monday to Friday, 261 days a year"], [313, "Monday to Saturday, 313 days a year"]].map(([v, t]) => el("option", { value: v, selected: v === workDays }, t)))),
    note("The daily rate is the monthly salary × 12 ÷ these days. It sets what an absent day takes and what overtime adds. Approved payrolls do not change."), daysError, el("button", { type: "submit", class: "btn" }, "Save work days"))) };
}

function expensePayments(x) {
  const dialog = el("dialog", { class: "wide", "aria-labelledby": "dlg-title", onclose: () => dialog.remove() }, el("form", { method: "dialog" }, el("h2", { id: "dlg-title" }, `Payments on ${x.number}`),
    table([["Date", (p) => when(p.created_at)], ["Paid by", paidBy], ["Amount", (p) => el("span", { class: p.voided && "struck" }, money(p.amount)), true],
      ["", (p) => el("div", { class: "row-actions" }, p.voided ? status("Void") : link("Void", () => { dialog.close(); voidExpensePayment(x, p); }, `payment of ${money(p.amount)}`, true))]], x.payments, ""),
    el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn", "data-close": true }, "Close"))));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}

/* ---------- invoices: filters, list, and the open one ---------- */
const filter = { status: "All", customer: "", months: "", text: "" }; // kept while moving between pages
let openId = null;

function invoiceBrowser(all) {
  const tabs = el("div", { class: "acc-tabs", role: "group", "aria-label": "Show invoices" }), list = el("section", { class: "inv-list", "aria-label": "Invoices" }), detail = el("section", { class: "acc-block", "aria-label": "Invoice details" });
  const inTab = { All: () => true, Paid: (i) => i.status === "Paid", Unpaid: (i) => i.status === "Unpaid" || i.status === "Partly paid", Overdue: (i) => i.status === "Overdue", Void: (i) => i.status === "Void" };
  const names = new Map(all.map((i) => [String(i.customer.id), i.customer.name]));
  const who = el("select", {}, el("option", { value: "" }, "Everyone"), [...names].sort((a, b) => a[1].localeCompare(b[1])).map(([id, name]) => el("option", { value: id }, name)));
  const span = el("select", {}, [["", "Any date"], ["1", "Last month"], ["6", "Last 6 months"], ["12", "Last 12 months"]].map(([v, t]) => el("option", { value: v }, t)));
  const find = el("input", { type: "search", placeholder: "Invoice no., name or item", value: filter.text });
  if (!names.has(filter.customer)) filter.customer = "";
  who.value = filter.customer; span.value = filter.months;

  function show() {
    const since = filter.months && (() => { const d = new Date(`${today()}T00:00Z`); d.setUTCMonth(d.getUTCMonth() - filter.months); return d.toISOString().slice(0, 10); })();
    const found = all.filter((i) => (!filter.customer || String(i.customer.id) === filter.customer) && (!since || i.issue_date >= since) && has(filter.text, i.number, i.customer.name, ...i.lines.map((l) => l.description)));
    tabs.replaceChildren(...Object.entries(inTab).map(([name, test]) => el("button", { type: "button", "aria-pressed": String(filter.status === name), onclick: () => { filter.status = name; show(); tabs.querySelector("[aria-pressed=true]").focus(); } }, name, el("b", {}, String(found.filter(test).length)))));
    const rows = found.filter(inTab[filter.status]);
    const open = rows.find((i) => i.id === openId) ?? rows[0];
    list.replaceChildren(el("h2", {}, "Newest first"), ...(rows.length ? rows.map((i) => el("button", { type: "button", class: "inv-row", "aria-current": i === open && "true", onclick: () => {
      openId = i.id; const at = list.scrollTop; show(); list.scrollTop = at; list.querySelector("[aria-current]").focus({ preventScroll: true });
      if (matchMedia("(max-width: 960px)").matches) detail.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); // the details are under the list there
    } }, el("span", { class: "av", "aria-hidden": "true" }, initials(i.customer.name)), el("strong", {}, i.number), el("span", { class: "amt" }, money(i.total)), el("span", { class: "who" }, i.customer.name), status(i.status)))
      : [el("p", { class: "inv-none" }, all.length ? "No invoice matches these filters." : "No invoices yet.")]));
    detail.hidden = !open; // nothing to show: the list takes the whole width and says why
    detail.replaceChildren(...(open ? invoiceDetail(open) : []));
  }
  who.addEventListener("change", () => { filter.customer = who.value; show(); });
  span.addEventListener("change", () => { filter.months = span.value; show(); });
  find.addEventListener("input", () => { filter.text = find.value; show(); });
  show();
  return [el("div", { class: "acc-filters" }, el("label", {}, "Billed to", who), el("label", {}, "Invoice date", span), el("label", { class: "search" }, "Search", find)), tabs, el("div", { class: "inv" }, list, detail)];
}

function invoiceDetail(i) {
  const live = i.status !== "Void", late = i.status === "Overdue";
  const trail = [
    { text: "Invoice created", at: when(i.created_at) },
    ...i.receipts.map((r) => ({ text: el("span", { class: r.voided && "struck" }, `${money(r.amount)} received by ${r.method}`), at: `${when(r.created_at)}, ${r.number}`, act: [link("Print", () => printReceipt(r), r.number), r.voided ? status("Void") : link("Void", () => voidReceipt(r), r.number, true)] })),
    live && (i.status === "Paid" ? { text: "Fully paid" } : { text: `${money(i.balance)} still to be paid`, at: `${late ? "Was due" : "Due"} ${day(i.due_date)}`, wait: true }),
    !live && { text: "Voided" },
  ].filter(Boolean);
  return [
    el("div", { class: "det-top" }, el("h2", { class: "no" }, i.number, status(i.status)),
      el("div", { class: "head-actions" }, live && !Number(i.paid) && link("Void", () => voidInvoice(i), i.number, true), button("Print", () => printInvoice(i), "btn btn-outline"), Number(i.balance) > 0 && button("Record payment", () => payForm(i), "btn"))),
    el("dl", { class: "det-facts" }, el("div", {}, el("dt", {}, "Billed to"), el("dd", {}, i.customer.name, el("small", {}, idOf(i.customer)))),
      el("div", {}, el("dt", {}, "Invoice date"), el("dd", {}, day(i.issue_date))), el("div", {}, el("dt", {}, "Due date"), el("dd", { class: late && "late" }, day(i.due_date)))),
    lineTable(i),
    el("dl", { class: "det-sum" }, el("dt", {}, "Total"), el("dd", {}, money(i.total)), el("dt", {}, "Paid"), el("dd", {}, money(i.paid)), el("dt", { class: "due" }, "Amount due"), el("dd", { class: "due" }, money(i.balance))),
    i.notes && el("p", { class: "det-note" }, `Notes: ${i.notes}`),
    el("h2", { style: "margin-top:1.4rem" }, "Payment activity"),
    el("ol", { class: "trail" }, trail.map((t) => el("li", { class: t.wait && "wait" }, el("span", {}, t.text, t.at && [el("br"), el("small", {}, t.at)]), t.act && el("div", {}, t.act)))),
  ].filter(Boolean);
}

/* ---------- moving between pages ---------- */
// One line under each name in the menu.
const HINTS = {
  collect: "Record tuition and other payments", report: "View, download or print by date",
  overview: "Money in, money out and what is left", invoices: "Bill students and see who has paid", payments: "Find, print or void a receipt", expenses: "Bills to pay and money spent",
  payroll: "Hours, pay, approval and payslips", employees: "Staff, positions, salaries and log ins",
  customers: "What each has paid and still owes", supplies: "Items you sell, and how many are left", school: "Address, TIN, telephone and school picture",
};
const OFF = []; // in the menu as "Soon" and cannot be opened. Empty this list to turn a page back on
const ofRole = () => Object.keys(PAGES).filter((key) => PAGES[key][3].includes(me.role));
const allowed = () => ofRole().filter((key) => !OFF.includes(key));
/* ---------- the Trial plan ---------- */
const locked = (key) => business.trial_over && key !== "overview"; // everything is open for the 30 days
async function requestStandard() {
  try {
    business = await call("POST", "upgrade-request/");
  } catch (err) { return toast(problem(err)); }
  paintPlan();
  toast("Request sent to LETS Innovations");
  if (locked(location.hash.slice(1))) await route();
}
const askStandard = (cls) => (business.upgrade_requested ? el("span", { class: "asked" }, "Standard plan requested. LETS Innovations will contact you.") : button("Request Standard plan", requestStandard, cls));
/** The demo's banner: the other view of the same sample school, and the way to a real account. */
function paintDemo(note) {
  const other = me.role === ADMIN ? { role: "finance", label: FINANCE } : { role: "admin", label: ADMIN };
  const change = async () => {
    try {
      await api("POST", "/auth/demo/", { role: other.role });
      location.hash = "";
      location.reload();
    } catch (err) { toast(err.status === 429 ? "Too many switches. Try again in an hour." : problem(err)); }
  };
  note.hidden = false;
  note.replaceChildren(el("p", {}, `This is a demo school with made-up records. It is deleted after 24 hours. Usernames you add here end in .demo-${me.school}.`),
    el("div", { class: "note-actions" }, button(`Switch to ${other.label}`, change, "btn btn-outline"), el("a", { class: "btn btn-coral", href: "index.html#register-accounting" }, "Get yours now!")));
}
function paintPlan() {
  const note = $("plan-note"), left = business.trial_days_left;
  if (me.is_demo) return paintDemo(note);
  note.hidden = !business.limited;
  if (!business.limited) return;
  note.classList.toggle("over", business.trial_over);
  note.replaceChildren(el("p", {}, business.trial_over ? "Your Trial has ended. Only Overview is open."
    : left === 0 ? "Today is the last day of your Trial." : left === null ? "You are on the Trial plan." : `Trial: ${count(left, "day")} left.`), askStandard("btn btn-outline"));
}
const lockedPage = (title) => ({ subtitle: "", actions: [], body: el("div", { class: "acc-block lock-page" }, icon("lock", 40),
  el("h2", {}, `${title} is in the Standard plan`), el("p", {}, "Your 30-day Trial has ended. Only Overview is open. Nothing has been deleted."), askStandard("btn btn-coral")) });
const menu = $("menu"), menuButton = $("menu-toggle");
function openMenu(open) {
  $("nav").hidden = !open;
  menuButton.setAttribute("aria-expanded", open);
}
menuButton.addEventListener("click", () => openMenu($("nav").hidden));
$("nav").addEventListener("click", (e) => { if (e.target.closest("a")) { openMenu(false); menuButton.focus({ preventScroll: true }); } });
menu.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("nav").hidden) { openMenu(false); menuButton.focus(); } });
menu.addEventListener("focusout", (e) => { if (e.relatedTarget && !menu.contains(e.relatedTarget)) openMenu(false); });
document.addEventListener("pointerdown", (e) => { if (!menu.contains(e.target)) openMenu(false); });
let asked = 0;
async function route() {
  const name = allowed().includes(location.hash.slice(1)) ? location.hash.slice(1) : allowed()[0];
  const [title, , load] = PAGES[name], mine = ++asked;
  $("nav").querySelectorAll("a").forEach((a) => (a.hash === `#${name}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  $("here").replaceChildren(icon(PAGES[name][1], 18), title);
  try {
    const page = locked(name) ? lockedPage(title) : await load();
    if (mine !== asked) return; // the user has moved on
    refreshPage = page.refresh;
    $("subtitle").textContent = page.subtitle;
    $("actions").replaceChildren(...page.actions);
    $("view").replaceChildren(...[page.body].flat(Infinity).filter(Boolean));
  } catch (err) {
    if (err.status === 401) return location.replace("index.html");
    if (mine !== asked) return;
    $("subtitle").textContent = "";
    $("actions").replaceChildren();
    $("view").replaceChildren(el("div", { class: "acc-block" }, el("p", { role: "alert" }, problem(err)), button("Try again", route, "btn")));
  }
  $("title").textContent = title;
  document.title = `${title} — ${$("business").textContent}`;
}

$("signout").append(icon("logout"));
$("password").append(icon("key"));
$("signout").addEventListener("click", async () => {
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});

try {
  me = await api("GET", "/auth/me/");
  if (homeFor(me) !== "accounting.html") location.replace(homeFor(me)); // a school account has no place here
  else {
    $("business").textContent = me.school_name;
    $("password").hidden = me.is_demo; // a visitor never had one
    business = await call("GET", "business/");
    logoSpot(me.role === ADMIN && !business.trial_over); // changing the picture is a School details setting
    await showLogo();
    paintPlan();
    $("avatar").textContent = initials(inOrder(me.name));
    $("me-name").textContent = inOrder(me.name);
    $("me-role").textContent = me.role;
    $("signed").textContent = `${inOrder(me.name)}, ${me.role}`;
    const listed = ofRole().filter((key) => !PAGES[key][4]); // Overview, the one page left after a Trial, is already first
    $("nav").append(...listed.map((key) => {
      const off = OFF.includes(key), shut = !off && locked(key);
      return el("a", off ? { class: "off", "aria-disabled": "true" } : { href: `#${key}`, class: shut && "locked" }, icon(PAGES[key][1], 22), el("strong", {}, PAGES[key][0], off ? el("small", { class: "soon" }, "Soon") : shut && icon("lock", 16)), el("span", {}, off ? "Not available yet" : shut ? "Standard plan" : HINTS[key]));
    }));
    addEventListener("hashchange", () => { scrollTo(0, 0); route(); });
    await route();
    refreshBell = business.trial_over ? startBell({ word: null }) : bell(); // the registrations it counts are locked after a Trial
    document.body.hidden = false;
  }
} catch {
  location.replace("index.html");
}
