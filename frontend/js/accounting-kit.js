// What the office pages of the Accounting System and the page of a student or other payer share.
import { idName } from "./accounting-till.js";
import { inOrder } from "./names.js";
import { ZONE } from "./time.js";

// Text always goes in through append, never innerHTML.
export function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false && k !== ""));
  return node;
}
export const plain = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const money = (v) => `${Number(v) < 0 ? "-" : ""}₱${plain(Math.abs(v))}`;
export const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
export const when = (iso) => new Date(iso).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: ZONE });
export const day = (iso) => new Date(`${iso}T00:00`).toLocaleDateString("en-US", { dateStyle: "medium" });
export const status = (text) => el("span", { class: `st st-${text.toLowerCase().split(" ")[0]}` }, text);
export const methodName = (m) => (m === "Bank" ? "Bank transfer" : m);

/** What a receipt's reference holds: who handed over the cash, or the reference number of any other payment. */
export const referenceName = (r) => (r.method === "Cash" ? "Paid by" : "Reference no.");

/** The same 80mm slip as the school cashier's receipt. */
export function buildSlip(business, r) {
  const list = (rows) => el("dl", {}, rows.map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v)))), rule = () => el("hr", { class: "receipt-rule" });
  return el("div", { class: "receipt thermal" }, el("p", { class: "receipt-school" }, business.name),
    [business.address, business.phone, business.tin && `TIN ${business.tin}`].filter(Boolean).map((t) => el("p", { class: "receipt-sub" }, t)),
    el("h2", {}, `Receipt ${r.number}`), r.voided && el("p", { class: "receipt-status" }, `Void${r.void_reason ? `: ${r.void_reason}` : ""}`), rule(),
    list([["Date", when(r.created_at)], [r.customer?.kind === "Student" ? "Student" : "Received from", r.payer], ...(r.customer ? [[idName(r.customer), r.customer.code]] : [])]), rule(),
    el("dl", {}, (r.lines.length ? r.lines : [r]).map((l) => el("div", { class: "item" }, el("dt", {}, l.description), el("dd", {}, plain(l.amount))))), rule(),
    el("p", { class: "receipt-total" }, el("span", {}, "TOTAL"), el("span", {}, plain(r.amount))), rule(),
    list([["Received by", inOrder(r.received_by)], ["Mode of payment", methodName(r.method)], ...(r.reference ? [[referenceName(r), r.reference]] : [])]),
    el("p", { class: "receipt-foot" }, "Thank you.", el("br"), "Please keep this receipt."));
}
