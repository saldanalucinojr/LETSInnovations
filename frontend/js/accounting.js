// The Accounting System: the pages of the business owner, the finance officer and the cashier.
// The server decides what each role may read or change. Hiding a page or a button here is only for clarity.
import { api } from "./api.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { ZONE, today } from "./time.js";
import { area, bars, icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { inOrder } from "./names.js";
import { showCredentials } from "./credentials.js";

const $ = (id) => document.getElementById(id);
const METHODS = ["Cash", "GCash", "Maya", "Bank", "Check"];
const CATEGORIES = ["Stock for resale", "Salaries", "Supplies", "Rent", "Utilities", "Transport", "Repairs", "Taxes and fees", "Other"];
const OWNER = "Business owner", FINANCE = "Finance officer", CASHIER = "Accounting cashier";
const DUTIES = { [CASHIER]: "Cashier: takes payments and prints receipts", [FINANCE]: "Finance officer: invoices, payments and expenses" };
let me = null;
const call = (method, path, body) => api(method, `/accounting/${path}`, body);

/* ---------- small helpers ---------- */
// Text always goes in through append, never innerHTML.
function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false && k !== ""));
  return node;
}
const plain = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = (v) => `${Number(v) < 0 ? "-" : ""}₱${plain(Math.abs(v))}`;
const cents = (v) => Math.round(Number(v) * 100);
const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const when = (iso) => new Date(iso).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: ZONE });
const day = (iso) => new Date(`${iso}T00:00`).toLocaleDateString("en-US", { dateStyle: "medium" });
const month = (iso, style = "short") => new Date(`${iso}T00:00`).toLocaleDateString("en-US", { month: style });
const status = (text) => el("span", { class: `st st-${text.toLowerCase().split(" ")[0]}` }, text);
const link = (label, onclick, name, bad) => el("button", { type: "button", class: `link${bad ? " bad" : ""}`, onclick, "aria-label": name && `${label} ${name}` }, label);
const button = (label, onclick, cls = "btn btn-coral") => el("button", { type: "button", class: cls, onclick }, label);
const initials = (name) => name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
const mark = (name) => { const s = icon(name, 24); s.classList.add("mark"); return s; };
const has = (text, ...fields) => fields.some((f) => String(f ?? "").toLowerCase().includes(text.trim().toLowerCase()));

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 3500);
}

/** columns: [heading, row => content, isNumber]. On a phone the rows become blocks (admin.css). */
function table(columns, rows, empty) {
  if (!rows.length) return el("div", { class: "empty" }, el("p", {}, empty));
  return el("div", { class: "table-wrap" }, el("table", {},
    el("thead", {}, el("tr", {}, columns.map(([h, , num]) => el("th", { class: num && "num", scope: "col" }, h || el("span", { class: "sr" }, "Actions"))))),
    el("tbody", {}, rows.map((r) => el("tr", {}, columns.map(([h, cell, num]) => el("td", { "data-label": h || null, class: h ? num && "num" : "cell-actions" }, cell(r))))))));
}

/* ---------- forms ---------- */
const field = (label, attrs) => el("label", {}, label, el("input", attrs));
const select = (label, name, options, attrs = {}) => el("label", {}, label, el("select", { name, ...attrs }, options.map(([value, text]) => el("option", { value }, text))));
const amountField = (value) => field("Amount", { name: "amount", type: "number", step: "0.01", min: "0.01", max: value, required: true, value, inputmode: "decimal" });
const methodField = () => select("Paid by", "method", METHODS.map((m) => [m, m]));
const referenceField = () => field("Reference no. (optional)", { name: "reference", maxlength: 60 });

/** save(values) may throw: the message is shown and the window stays open, with everything typed still in it. */
function formDialog(title, fields, saveLabel, save, { wide = false, danger = false } = {}) {
  const error = el("p", { class: "form-error", role: "alert" });
  const dialog = el("dialog", { class: wide && "wide", "aria-labelledby": "dlg-title", onclose: () => dialog.remove() },
    el("form", { onsubmit: async (e) => {
      e.preventDefault();
      error.textContent = "";
      try { await save(Object.fromEntries(new FormData(e.target))); dialog.close(); } catch (err) { error.textContent = problem(err); }
    } },
    el("h2", { id: "dlg-title" }, title), fields, error,
    el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Cancel"),
      el("button", { type: "submit", class: `btn${danger ? " btn-danger" : ""}` }, saveLabel))));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
const problem = (err) => (err.status ? err.message : "Could not reach the server. Check your connection and try again.");
const done = async (text) => { await route(); toast(text); };

async function invoiceForm() {
  const customers = await call("GET", "customers/");
  if (!customers.length) return contactForm("customer", null, "An invoice is billed to a customer. Add your first one, then make the invoice.", invoiceForm);
  const rows = el("div", { class: "lines" });
  const total = el("output", {}, money(0));
  const read = (row) => { const [d, q, p] = row.querySelectorAll("input"); return { description: d.value, quantity: q.value, unit_price: p.value }; };
  const sum = () => { total.textContent = money([...rows.children].map(read).reduce((t, l) => t + cents(l.quantity * l.unit_price), 0) / 100); };
  const addLine = (focus) => {
    const remove = el("button", { type: "button", "aria-label": "Remove this item", title: "Remove this item", onclick: () => { if (rows.children.length > 1) { row.remove(); sum(); } } }, icon("trash", 20));
    const row = el("div", { class: "line", oninput: sum },
      el("input", { "aria-label": "Item or service", placeholder: "Item or service", maxlength: 200, required: true }),
      el("input", { "aria-label": "Quantity", type: "number", step: "0.01", min: "0.01", value: "1", required: true, inputmode: "decimal" }),
      el("input", { "aria-label": "Price each", type: "number", step: "0.01", min: "0", placeholder: "Price each", required: true, inputmode: "decimal" }), remove);
    rows.append(row);
    if (focus) row.firstChild.focus();
  };
  addLine();
  formDialog("New invoice", [
    select("Customer", "customer_id", customers.map((c) => [c.id, c.name])),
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
  formDialog(invoice ? `Payment for ${invoice.number}` : "Record a sale", [
    invoice ? el("p", {}, `${invoice.customer.name} still owes ${money(invoice.balance)}.`)
      : [field("Received from", { name: "payer", required: true, maxlength: 150 }), field("What it is for", { name: "description", required: true, maxlength: 200 })],
    amountField(invoice?.balance), methodField(), referenceField(),
  ], "Save payment", async (values) => {
    const paid = await call("POST", "receipts/", { ...values, invoice_id: invoice?.id ?? null });
    await done(`Receipt ${paid.number} saved`);
    receiptReady(paid);
  });
}

/** The customer is still at the counter: offer the receipt at once. */
function receiptReady(r) {
  const dialog = el("dialog", { "aria-labelledby": "dlg-title", onclose: () => dialog.remove() }, el("form", { method: "dialog" },
    el("h2", { id: "dlg-title" }, "Payment saved"), el("p", {}, `${r.number}: ${money(r.amount)} from ${r.payer}, ${paidBy(r)}.`),
    el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Close"), button("Print receipt", () => printReceipt(r), "btn"))));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}

/* the name, contact and role of someone who works here */
function staffForm(u) {
  formDialog(u ? `Edit ${inOrder(u.name)}` : "Add staff", [
    el("div", { class: "two-up" }, field("First name", { name: "first_name", required: true, maxlength: 70, value: u?.first_name }), field("Last name", { name: "last_name", required: true, maxlength: 70, value: u?.last_name })),
    field("Middle name (optional)", { name: "middle_name", maxlength: 70, value: u?.middle_name }),
    select("Role", "role", Object.entries(DUTIES).map(([role, text]) => [role, text])),
    field("Email or username to log in with", { name: "email", required: true, maxlength: 254, value: u?.email, autocomplete: "off", autocapitalize: "none" }),
    field("Contact number (optional)", { name: "contact_number", type: "tel", maxlength: 40, value: u?.contact_number }),
  ], u ? "Save" : "Add staff", async (values) => {
    const saved = await call(u ? "PATCH" : "POST", u ? `staff/${u.id}/` : "staff/", values);
    await done(`${inOrder(saved.name)} saved`);
    if (!u) showCredentials({ title: `${inOrder(saved.name)} was added`, user: saved, password: saved.temporary_password });
  });
  if (u) document.querySelector("dialog[open] select").value = u.role;
}
const passwordForm = (u) => formDialog(`Reset password for ${inOrder(u.name)}?`, [el("p", {}, "They are logged out everywhere and get a new temporary password. Their old one stops working.")], "Reset password", async () => {
  const { temporary_password: password } = await call("POST", `staff/${u.id}/password/`);
  await done(`New password for ${inOrder(u.name)}`);
  showCredentials({ title: `New password for ${inOrder(u.name)}`, user: u, password });
});
const setStatus = async (u, status) => { await call("PATCH", `staff/${u.id}/`, { status }); await done(`${inOrder(u.name)} ${status === "Suspended" ? "is suspended" : "can log in again"}`); };
const suspendForm = (u) => formDialog(`Suspend ${inOrder(u.name)}?`, [el("p", {}, "They cannot log in until you reactivate them. Their receipts and records stay.")], "Suspend", () => setStatus(u, "Suspended"), { danger: true });

async function expenseForm() {
  const suppliers = await call("GET", "suppliers/");
  formDialog("New expense", [
    field("What it is for", { name: "description", required: true, maxlength: 200 }),
    el("div", { class: "two-up" }, amountField(), select("Category", "category", CATEGORIES.map((c) => [c, c]))),
    select("Supplier (optional)", "supplier_id", [["", "No supplier"], ...suppliers.map((s) => [s.id, s.name])]),
    el("div", { class: "two-up" }, field("Bill date", { name: "bill_date", type: "date", required: true, value: today() }), field("Due date", { name: "due_date", type: "date", required: true, value: today() })),
    select("Payment", "paid_with", [["", "Not paid yet"], ...METHODS.map((m) => [m, `Paid now by ${m}`])]),
    field("Supplier's receipt or invoice no. (optional)", { name: "reference", maxlength: 60 }),
  ], "Save expense", async (values) => {
    const made = await call("POST", "expenses/", { ...values, supplier_id: values.supplier_id || null });
    await done(`${made.number} saved`);
  });
}

const payExpenseForm = (x) => formDialog(`Pay ${x.number}`, [
  el("p", {}, `${money(x.balance)} is owed${x.supplier ? ` to ${x.supplier}` : ""} for ${x.description}.`),
  amountField(x.balance), methodField(), referenceField(),
], "Save payment", async (values) => { await call("POST", `expenses/${x.id}/payments/`, values); await done(`Payment on ${x.number} saved`); });

/* customers and suppliers are both a name with contact details */
function contactForm(kind, c, note, next) {
  formDialog(`${c ? "Edit" : "Add"} ${kind}`, [
    note && el("p", {}, note),
    field("Name", { name: "name", required: true, maxlength: 150, value: c?.name }),
    el("div", { class: "two-up" }, field("Phone (optional)", { name: "phone", maxlength: 30, value: c?.phone, type: "tel" }), field("TIN (optional)", { name: "tin", maxlength: 20, value: c?.tin })),
    field("Email (optional)", { name: "email", type: "email", maxlength: 254, value: c?.email }),
    field("Address (optional)", { name: "address", maxlength: 300, value: c?.address }),
  ], "Save", async (values) => {
    await call(c ? "PATCH" : "POST", c ? `${kind}s/${c.id}/` : `${kind}s/`, values);
    await done(`${values.name} saved`);
    next?.();
  });
}

const voidForm = (title, text, label, path, said, reason) => formDialog(title, [
  el("p", {}, text), reason && field("Reason", { name: "reason", required: true, maxlength: 150 }),
], label, async (values) => { await call("POST", path, values); await done(said); }, { danger: true });
const STAYS = "It stays in your records, marked void. This cannot be undone.";
const voidInvoice = (i) => voidForm(`Void ${i.number}?`, STAYS, "Void invoice", `invoices/${i.id}/void/`, `${i.number} is void`);
const voidReceipt = (r) => voidForm(`Void ${r.number}?`, `${money(r.amount)} from ${r.payer} is taken out of your totals. ${STAYS}`, "Void receipt", `receipts/${r.id}/void/`, `${r.number} is void`, true);
const voidExpense = (x) => voidForm(`Void ${x.number}?`, STAYS, "Void expense", `expenses/${x.id}/void/`, `${x.number} is void`);
const voidExpensePayment = (x, p) => voidForm("Void this payment?", `${money(p.amount)} by ${p.method} will be owed again on ${x.number}. This cannot be undone.`, "Void payment", `expense-payments/${p.id}/void/`, "Payment is void");

/* ---------- printing ---------- */
async function print(title, facts, body, sum) {
  const b = await call("GET", "business/");
  $("print").replaceChildren(el("h1", {}, b.name), ...[b.address, [b.phone, b.email].filter(Boolean).join(", "), b.tin && `TIN ${b.tin}`].filter(Boolean).map((t) => el("p", {}, t)),
    el("h2", {}, title), el("dl", {}, facts.filter(([, v]) => v).map(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])), ...(body ? [body] : []), el("p", { class: "sum" }, sum));
  window.print();
}
const paidBy = (p) => (p.reference ? `${p.method}, ref. ${p.reference}` : p.method);
const printReceipt = (r) => print(`Receipt ${r.number}${r.voided ? " (VOID)" : ""}`,
  [["Date", when(r.created_at)], ["Received from", r.payer], ["For", r.description], ["Paid by", paidBy(r)], ["Received by", inOrder(r.received_by)]], null, `Amount: ${money(r.amount)}`);
const lineTable = (i) => table([["Item", (l) => l.description], ["Qty", (l) => String(Number(l.quantity)), true], ["Price each", (l) => plain(l.unit_price), true], ["Amount", (l) => plain(l.amount), true]], i.lines, "");
const printInvoice = (i) => print(`Invoice ${i.number}${i.status === "Void" ? " (VOID)" : ""}`,
  [["Billed to", i.customer.name], ["Address", i.customer.address], ["TIN", i.customer.tin], ["Invoice date", day(i.issue_date)], ["Due date", day(i.due_date)], ["Total", money(i.total)], ["Paid", money(i.paid)], ["Notes", i.notes]],
  lineTable(i), `Amount due: ${money(i.balance)}`);

/* ---------- charts ---------- */
/** Six months side by side. series: [{key, label}]; the second one is money going out. */
function columns(months, series) {
  const top = Math.max(1, ...months.flatMap((m) => series.map((s) => Number(m[s.key]))));
  return el("div", { class: "cols", role: "img", "aria-label": months.map((m) => `${month(m.month, "long")}: ${series.map((s) => `${s.label} ${money(m[s.key])}`).join(", ")}`).join(". ") },
    months.map((m) => el("div", { class: series.length > 1 ? "two" : "single" },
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
    o.invoices ? el("ul", {}, el("li", {}, icon("receipt", 20), count(o.invoices, "invoice")), el("li", {}, icon("users", 20), count(o.customers, "customer"))) : note("Nobody is late. Every invoice is paid or not yet due."), plant());
}

/* ---------- pages ---------- */
const OFFICE = [OWNER, FINANCE], ALL = [OWNER, FINANCE, CASHIER];
const byMethod = (receipts) => { // [method, total], the largest first
  const sums = new Map();
  for (const r of receipts) if (!r.voided) sums.set(r.method, (sums.get(r.method) ?? 0) + cents(r.amount));
  return [...sums].map(([m, c]) => [m, c / 100]).sort((a, b) => b[1] - a[1]);
};
const sumOf = (receipts) => receipts.reduce((t, r) => t + (r.voided ? 0 : cents(r.amount)), 0) / 100;
const ways = (rows) => rows.length > 0 && el("ul", { class: "ways" }, rows.map(([m, v]) => el("li", {}, el("span", {}, m), el("strong", {}, money(v)))));

// key: [title, icon, load, roles]
const PAGES = {
  collect: ["Collect", "cash", async () => {
    const [invoices, mine] = await Promise.all([call("GET", "invoices/"), call("GET", `receipts/?start=${today()}&end=${today()}`)]);
    const list = el("div"), find = el("input", { type: "search", placeholder: "Invoice no., customer or item" });
    const show = () => list.replaceChildren(table([
      ["Invoice", (i) => el("span", { class: "u-name" }, i.number)], ["Customer", (i) => i.customer.name], ["For", (i) => i.lines.map((l) => l.description).join(", ")], ["Due", (i) => day(i.due_date)], ["Status", (i) => status(i.status)],
      ["Still owed", (i) => el("strong", {}, money(i.balance)), true], ["", (i) => el("div", { class: "row-actions" }, el("button", { type: "button", class: "btn collect", onclick: () => payForm(i), "aria-label": `Collect payment for ${i.number}` }, "Collect"))],
    ], invoices.filter((i) => has(find.value, i.number, i.customer.name, ...i.lines.map((l) => l.description))), invoices.length ? "No invoice matches your search." : "Every invoice is paid. Use Record a sale for a walk-in customer."));
    find.addEventListener("input", show);
    show();
    const live = mine.filter((r) => !r.voided);
    return { subtitle: "Find the invoice, take the payment, print the receipt.", actions: [button("Record a sale", () => payForm())], body: [
      el("section", { class: "acc-card acc-till" }, el("h2", {}, "You collected today"), mark("wallet"), big(money(sumOf(mine))), note(count(live.length, "receipt")), ways(byMethod(mine))),
      el("div", { class: "acc-filters" }, el("label", { class: "search" }, "Search unpaid invoices", find)), el("section", { class: "acc-block" }, list)] };
  }, [CASHIER]],
  overview: ["Overview", "home", async () => {
    const [s, invoices] = await Promise.all([call("GET", "summary/"), call("GET", "invoices/")]);
    const now = s.months.at(-1), name = month(now.month, "long");
    const spending = el("div"), left = (cents(now.received) - cents(now.spent)) / 100;
    bars(spending, s.categories.map((c) => ({ label: c.label, value: Number(c.amount) })), money);
    const waiting = invoices.filter((i) => Number(i.balance) > 0).sort((a, b) => a.due_date.localeCompare(b.due_date)).slice(0, 5);
    return {
      subtitle: `What came in, what went out, and who still owes you. ${name} so far.`,
      actions: [button("Record a sale", () => payForm(), "btn btn-outline"), button("New invoice", invoiceForm)],
      body: el("div", { class: "acc-cards" },
        el("section", { class: "acc-card w4" }, el("h2", {}, `Money in, ${name}`), mark("up"), big(money(now.received)), note(`${money(s.today)} of it today`)),
        el("section", { class: "acc-card w4" }, el("h2", {}, `Money out, ${name}`), mark("down"), big(money(now.spent)), note(lastMonth(s.months, "spent"))),
        el("section", { class: "acc-card w4" }, el("h2", {}, `Left over, ${name}`), mark("wallet"), big(money(left)), note(left < 0 ? "You paid out more than you received" : "Money in, less money out")),
        el("section", { class: "acc-card w7" }, el("h2", {}, "Money in and out"), columns(s.months, [{ key: "received", label: "In" }, { key: "spent", label: "Out" }]), el("p", { class: "key" }, el("span", {}, "Money in"), el("span", { class: "out" }, "Money out"))),
        el("section", { class: "acc-card w5" }, el("h2", {}, `Where the money went, ${name}`), spending),
        el("section", { class: "acc-card w7" }, el("h2", {}, "Customers owe you"), big(money(s.receivable)),
          waiting.length ? el("ul", { class: "acc-todo" }, waiting.map((i) => el("li", {}, el("a", { href: "#invoices", onclick: () => { openId = i.id; Object.assign(filter, { status: "All", customer: "", months: "", text: "" }); } },
            el("strong", {}, i.customer.name), el("span", { class: "num" }, money(i.balance)), el("small", { class: i.status === "Overdue" && "late" }, `${i.number}, ${i.status === "Overdue" ? "was due" : "due"} ${day(i.due_date)}`))))) : note("No unpaid invoices.")),
        el("section", { class: "acc-card w5" }, el("h2", {}, "You owe suppliers"), mark("cart"), big(money(s.payable)), note("Expenses you recorded but have not fully paid."), el("p", {}, el("a", { class: "link", href: "#expenses" }, "See expenses")))),
    };
  }, OFFICE],
  invoices: ["Invoices", "receipt", async () => {
    const [s, all] = await Promise.all([call("GET", "summary/"), call("GET", "invoices/")]);
    const now = s.months.at(-1), pace = el("div"), known = s.months.filter((m) => m.days_to_pay !== null);
    if (known.length > 1) area(pace, known.map((m) => month(m.month)), known.map((m) => m.days_to_pay), (v) => count(v, "day"));
    return {
      subtitle: "Bill your customers and see who has paid.",
      actions: [button("New invoice", invoiceForm)],
      body: [el("div", { class: "acc-cards" }, lateCard(s),
        el("section", { class: "acc-card" }, el("h2", {}, "Money received this month"), mark("chart"), big(money(now.received)), note(lastMonth(s.months, "received")), columns(s.months, [{ key: "received", label: "Received" }])),
        el("section", { class: "acc-card" }, el("h2", {}, "How long customers take to pay"), mark("clock"),
          known.length ? big(String(known.at(-1).days_to_pay), known.at(-1).days_to_pay === 1 ? "day" : "days") : note("This fills in after your first invoice is fully paid."), known.length > 0 && note(`Average for invoices paid in ${month(known.at(-1).month, "long")}`), pace),
        el("section", { class: "acc-card" }, el("h2", {}, "How customers paid this month"), mark("wallet"), big(money(now.received)),
          s.methods.length ? el("ul", { class: "ways" }, s.methods.map((m) => el("li", {}, el("span", {}, m.label), el("strong", {}, money(m.amount))))) : note("No payments yet this month."))),
      invoiceBrowser(all)],
    };
  }, OFFICE],
  payments: ["Payments", "cash", async () => {
    const list = el("div"), start = el("input", { type: "date", value: `${today().slice(0, 8)}01` }), end = el("input", { type: "date", value: today() }), find = el("input", { type: "search", placeholder: "Receipt no., name or purpose" });
    let rows = [];
    const show = () => {
      const seen = rows.filter((r) => has(find.value, r.number, r.payer, r.description, r.reference));
      list.replaceChildren(el("p", { class: "acc-sumline" }, "Received: ", el("strong", {}, money(sumOf(seen)))), ways(byMethod(seen)) || "", table([
        ["Receipt", (r) => el("span", { class: "u-name" }, r.number, r.voided && [" ", status("Void")])], ["Date", (r) => when(r.created_at)], ["From", (r) => r.payer], ["For", (r) => [r.description, r.void_reason && el("span", { class: "u-email" }, `Void: ${r.void_reason}`)]], ["Paid by", paidBy], ...(me.role === CASHIER ? [] : [["Received by", (r) => inOrder(r.received_by)]]),
        ["Amount", (r) => el("span", { class: r.voided && "struck" }, money(r.amount)), true],
        ["", (r) => el("div", { class: "row-actions" }, link("Print", () => printReceipt(r), r.number), me.role !== CASHIER && !r.voided && link("Void", () => voidReceipt(r), r.number, true))],
      ], seen, "No payments in these dates."));
    };
    const load = async () => { rows = await call("GET", `receipts/?${new URLSearchParams(Object.entries({ start: start.value, end: end.value }).filter(([, v]) => v))}`); show(); };
    const reload = () => load().catch((err) => list.replaceChildren(el("p", { class: "form-error", role: "alert" }, problem(err))));
    start.addEventListener("change", reload); end.addEventListener("change", reload); find.addEventListener("input", show);
    await load();
    return { subtitle: me.role === CASHIER ? "The receipts you made. For a wrong one, ask the owner or a finance officer to void it." : "Every peso received, with its receipt.", actions: [button("Record a sale", () => payForm())],
      body: [el("div", { class: "acc-filters" }, el("label", {}, "From", start), el("label", {}, "To", end), el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list)] };
  }, ALL],
  expenses: ["Expenses", "cart", async () => {
    const rows = await call("GET", "expenses/"), list = el("div");
    const find = el("input", { type: "search", placeholder: "Expense no., supplier or purpose" });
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
  customers: ["Customers", "users", contactPage("customer", "The people and companies you bill.", "No customers yet. Add the people and companies you bill."), OFFICE],
  suppliers: ["Suppliers", "bag", contactPage("supplier", "The people and companies you buy from.", "No suppliers yet. Add the people and companies you buy from."), OFFICE],
  staff: ["Staff", "userplus", async () => {
    const [staff, events] = await Promise.all([call("GET", "staff/"), call("GET", "activity/")]);
    return { subtitle: "Your cashiers and finance officers. Each has their own log in.", actions: [button("Add staff", () => staffForm())], body: [
      el("section", { class: "acc-block" }, table([
        ["Name", (u) => el("span", { class: "u-name" }, inOrder(u.name))], ["Role", (u) => DUTIES[u.role].split(":")[0]], ["Log in", (u) => u.email], ["Contact number", (u) => u.contact_number || "None"],
        ["Status", (u) => el("span", { class: `st st-${{ Active: "paid", Suspended: "overdue", Invited: "unpaid" }[u.status]}` }, u.status === "Invited" ? "Not logged in yet" : u.status)],
        ["", (u) => el("div", { class: "row-actions" }, link("Edit", () => staffForm(u), inOrder(u.name)), link("Reset password", () => passwordForm(u), `for ${inOrder(u.name)}`),
          u.status === "Suspended" ? link("Reactivate", () => setStatus(u, "Active").catch((err) => toast(problem(err))), inOrder(u.name)) : link("Suspend", () => suspendForm(u), inOrder(u.name), true))],
      ], staff, "No staff yet. Add a cashier to take payments, or a finance officer to handle the books.")),
      el("section", { class: "acc-block acc-log" }, el("h2", {}, "Recent activity"), events.length ? el("ul", { class: "acc-todo" }, events.map((e) => el("li", {}, e.text, el("small", {}, when(e.created_at))))) : note("Voids and staff changes show here."))] };
  }, [OWNER]],
};

function contactPage(kind, subtitle, empty) {
  return async () => {
    const rows = await call("GET", `${kind}s/`), list = el("div"), find = el("input", { type: "search", placeholder: "Name, phone or email" });
    const show = () => list.replaceChildren(table([
      ["Name", (c) => el("span", { class: "u-name" }, c.name)], ["Phone", (c) => c.phone || "None"], ["Email", (c) => c.email || "None"], ["Address", (c) => c.address || "None"], ["TIN", (c) => c.tin || "None"],
      ["", (c) => el("div", { class: "row-actions" }, link("Edit", () => contactForm(kind, c), c.name))],
    ], rows.filter((c) => has(find.value, c.name, c.phone, c.email)), rows.length ? `No ${kind} matches your search.` : empty));
    find.addEventListener("input", show);
    show();
    return { subtitle, actions: [button(`Add ${kind}`, () => contactForm(kind))], body: [el("div", { class: "acc-filters" }, el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list)] };
  };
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
  const who = el("select", {}, el("option", { value: "" }, "All customers"), [...names].sort((a, b) => a[1].localeCompare(b[1])).map(([id, name]) => el("option", { value: id }, name)));
  const span = el("select", {}, [["", "Any date"], ["1", "Last month"], ["6", "Last 6 months"], ["12", "Last 12 months"]].map(([v, t]) => el("option", { value: v }, t)));
  const find = el("input", { type: "search", placeholder: "Invoice no., customer or item", value: filter.text });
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
    detail.replaceChildren(...(open ? invoiceDetail(open) : [el("div", { class: "empty" }, el("p", {}, all.length ? "Change the filters to see an invoice here." : "Create an invoice to bill a customer. It opens here."), !all.length && button("New invoice", invoiceForm))]));
  }
  who.addEventListener("change", () => { filter.customer = who.value; show(); });
  span.addEventListener("change", () => { filter.months = span.value; show(); });
  find.addEventListener("input", () => { filter.text = find.value; show(); });
  show();
  return [el("div", { class: "acc-filters" }, el("label", {}, "Customer", who), el("label", {}, "Invoice date", span), el("label", { class: "search" }, "Search", find)), tabs, el("div", { class: "inv" }, list, detail)];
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
    el("dl", { class: "det-facts" }, el("div", {}, el("dt", {}, "Billed to"), el("dd", {}, i.customer.name, el("small", {}, i.customer.email || i.customer.phone))),
      el("div", {}, el("dt", {}, "Invoice date"), el("dd", {}, day(i.issue_date))), el("div", {}, el("dt", {}, "Due date"), el("dd", { class: late && "late" }, day(i.due_date)))),
    lineTable(i),
    el("dl", { class: "det-sum" }, el("dt", {}, "Total"), el("dd", {}, money(i.total)), el("dt", {}, "Paid"), el("dd", {}, money(i.paid)), el("dt", { class: "due" }, "Amount due"), el("dd", { class: "due" }, money(i.balance))),
    i.notes && el("p", { class: "det-note" }, `Notes: ${i.notes}`),
    el("h2", { style: "margin-top:1.4rem" }, "Payment activity"),
    el("ol", { class: "trail" }, trail.map((t) => el("li", { class: t.wait && "wait" }, el("span", {}, t.text, t.at && [el("br"), el("small", {}, t.at)]), t.act && el("div", {}, t.act)))),
  ].filter(Boolean);
}

/* ---------- moving between pages ---------- */
const allowed = () => Object.keys(PAGES).filter((key) => PAGES[key][3].includes(me.role)); // the first one is the home page
// On a phone the menu can be wider than the screen.
function showCurrent() {
  const nav = $("nav"), at = nav.querySelector("[aria-current]");
  nav.scrollLeft = at.offsetLeft - (nav.clientWidth - at.offsetWidth) / 2;
}
let asked = 0;
async function route() {
  const name = allowed().includes(location.hash.slice(1)) ? location.hash.slice(1) : allowed()[0];
  const [title, , load] = PAGES[name], mine = ++asked;
  $("nav").querySelectorAll("a").forEach((a) => (a.hash === `#${name}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  showCurrent();
  try {
    const page = await load();
    if (mine !== asked) return; // the user has moved on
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
  const shown = name === "payments" && me.role === CASHIER ? "My receipts" : title;
  $("title").textContent = shown;
  document.title = `${shown} — ${$("business").textContent}`;
}

const root = document.documentElement;
const nameTheme = () => $("theme-toggle").setAttribute("aria-label", root.dataset.theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
$("theme-toggle").addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("lets-theme", root.dataset.theme);
  nameTheme();
});
nameTheme();
$("signout").append(icon("logout"));
$("signout").addEventListener("click", async () => {
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});

try {
  me = await api("GET", "/auth/me/");
  if (me.must_change_password) location.replace("change-password.html");
  else if (homeFor(me) !== "accounting.html") location.replace(homeFor(me)); // a school account has no place here
  else {
    $("business").textContent = me.school_name;
    $("avatar").textContent = initials(inOrder(me.name));
    $("avatar").setAttribute("aria-label", `${inOrder(me.name)}, ${me.role}`);
    $("avatar").title = `${inOrder(me.name)}, ${me.role}`;
    $("nav").append(...allowed().map((key) => el("a", { href: `#${key}` }, icon(key === "payments" && me.role === CASHIER ? "receipt" : PAGES[key][1], 19), key === "payments" && me.role === CASHIER ? "My receipts" : PAGES[key][0])));
    addEventListener("hashchange", () => { scrollTo(0, 0); route(); });
    await route();
    document.body.hidden = false;
    showCurrent(); // a hidden page cannot scroll
  }
} catch {
  location.replace("index.html");
}
