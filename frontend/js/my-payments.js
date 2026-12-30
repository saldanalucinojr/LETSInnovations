// The page of a student or other payer of the Accounting System: their bills, what they paid and what is left. It only reads.
import { api, apiFile } from "./api.js";
import "./guard.js";
import { buildSlip, count, day, el, methodName, money, plain, status, when } from "./accounting-kit.js";
import { classOf, idOf } from "./accounting-till.js";
import { icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { homeFor } from "./home.js";
import { inOrder } from "./names.js";

const $ = (id) => document.getElementById(id);
const open = (i) => Number(i.balance) > 0;
let account = null;

function showReceipt(r) {
  const dialog = el("dialog", { id: "receipt-dialog", "aria-label": `Receipt ${r.number}`, onclose: () => dialog.remove() }, buildSlip(account.school, r),
    el("div", { class: "dlg-actions receipt-actions" }, el("button", { type: "button", class: "btn", "data-close": true }, "Close")));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}

const titleOf = ({ lines: [first, ...more] }) => first.description + (more.length ? ` and ${count(more.length, "other item")}` : "");

/** One bill as a strip: a block for each payment, as wide as its share, and an open end for what is left. */
function bill(i) {
  const paid = account.receipts.filter((r) => r.invoice_id === i.id && !r.voided).reverse();
  return el("li", { class: `own-bill${open(i) ? "" : " settled"}` },
    el("div", { class: "own-bill-head" }, el("h3", {}, titleOf(i)), status(i.status)),
    i.status === "Void" ? el("p", { class: "acc-note" }, "The school cancelled this bill. There is nothing to pay.") : [
      el("div", { class: "own-strip", "aria-hidden": "true" }, paid.map((r) => el("i", { style: `flex-grow:${r.amount}` })), open(i) && el("i", { class: "left", style: `flex-grow:${i.balance}` })),
      el("p", { class: "own-sums" }, el("span", {}, `${money(i.paid)} paid of ${money(i.total)}`),
        open(i) && el("strong", { class: i.status === "Overdue" && "late" }, `${money(i.balance)} left, ${i.status === "Overdue" ? "was due" : "due"} ${day(i.due_date)}`))],
    el("details", {}, el("summary", {}, `What is in bill ${i.number}`),
      el("dl", { class: "own-items" }, i.lines.map((l) => el("div", {}, el("dt", {}, l.description, Number(l.quantity) !== 1 && el("small", {}, `${Number(l.quantity)} at ${plain(l.unit_price)} each`)), el("dd", {}, plain(l.amount)))),
        el("div", { class: "sum" }, el("dt", {}, "Total"), el("dd", {}, plain(i.total)))),
      el("p", { class: "acc-note" }, `Billed on ${day(i.issue_date)}.`, i.notes && ` ${i.notes}`)));
}

const billOf = (r) => account.invoices.find((i) => i.id === r.invoice_id);
const payment = (r) => el("li", {}, el("button", { type: "button", class: "own-pay", onclick: () => showReceipt(r), "aria-label": `Open receipt ${r.number}, ${money(r.amount)}${r.voided ? ", void" : ""}` },
  el("strong", {}, billOf(r) ? titleOf(billOf(r)) : r.description), el("span", { class: `num${r.voided ? " struck" : ""}` }, money(r.amount)),
  el("small", {}, `${when(r.created_at)}, ${methodName(r.method)}`), r.voided ? status("Void") : el("small", { class: "num" }, r.number)));

function draw() {
  const { school, payer, invoices, receipts, owes, total_paid: paid } = account;
  const due = invoices.filter(open).sort((a, b) => a.due_date.localeCompare(b.due_date)), late = due.filter((i) => i.status === "Overdue"), next = due.find((i) => i.status !== "Overdue");
  const bills = [...due, ...invoices.filter((i) => !open(i))];
  const contact = [school.phone, school.email].filter(Boolean).join(" or ");
  $("main").replaceChildren(
    el("header", { class: "own-head" },
      el("p", { class: "own-who" }, el("strong", {}, inOrder(payer.name)), [classOf(payer), idOf(payer)].filter(Boolean).map((t) => el("span", {}, t))),
      el("h1", {}, due.length ? `${money(owes)} left to pay` : "Nothing left to pay"),
      late.length > 0 && el("p", { class: "late" }, `${count(late.length, "bill")} ${late.length === 1 ? "is" : "are"} past due. Please pay at the school's payment office.`),
      next && el("p", {}, `${late.length ? "The next bill" : "The first bill"}, ${money(next.balance)}, is due ${day(next.due_date)}.`),
      !due.length && el("p", {}, invoices.length ? "Every bill from the school is paid." : "The school has not sent you a bill yet. It shows here when it does.")),
    el("div", { class: "own-cols" },
      el("section", { class: "acc-block", "aria-labelledby": "own-bills" }, el("h2", { id: "own-bills" }, "Bills"),
        bills.length ? el("ul", { class: "own-list" }, bills.map(bill)) : el("p", { class: "acc-note" }, "No bills yet.")),
      el("section", { class: "acc-block", "aria-labelledby": "own-paid" }, el("h2", { id: "own-paid" }, "Payments"),
        receipts.length ? [el("p", { class: "acc-note" }, `${money(paid)} paid in all. Choose a payment to see its receipt.`), el("ul", { class: "own-list" }, receipts.map(payment))]
          : el("p", { class: "acc-note" }, "No payments yet. Each one shows here as soon as the office records it."))),
    el("p", { class: "own-help" }, "Is a payment missing or wrong? Bring your receipt to the payment office", contact && `, or contact ${contact}`, ". ", el("a", { href: "terms.html#privacy" }, "Privacy notice")));
  document.title = `My payments, ${school.name}`;
}

async function load() {
  try { account = await api("GET", "/accounting/my-account/"); draw(); } catch (err) {
    if (err.status === 401) return location.replace("index.html");
    $("main").replaceChildren(el("section", { class: "acc-block" }, el("h1", {}, "Your payments did not load"),
      el("p", { role: "alert" }, err.status === 404 ? "This log in is not tied to a student or payer. Ask the school's payment office to check it." : "Check your connection and try again."),
      err.status !== 404 && el("button", { type: "button", class: "btn", onclick: load }, "Try again")));
  }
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
  const me = await api("GET", "/auth/me/");
  if (me.must_change_password) location.replace("change-password.html");
  else if (homeFor(me) !== "my-payments.html") location.replace(homeFor(me));
  else {
    $("business").textContent = me.school_name;
    const name = inOrder(me.name);
    $("avatar").textContent = name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
    $("avatar").setAttribute("aria-label", name);
    const [logo] = await Promise.all([apiFile("/accounting/logo/").catch(() => null), load()]);
    if (logo?.size) { $("logo").src = URL.createObjectURL(logo); $("logo").hidden = false; }
    document.body.hidden = false;
  }
} catch {
  location.replace("index.html");
}
