// The Reports page of the Accounting System.
import { downloadDocx, downloadPdf, downloadXlsx } from "./export.js";
import { lockDialog } from "./dialogs.js";
import { idOf } from "./accounting-till.js";
import { inOrder } from "./names.js";
import { printReport } from "./slip.js";
import { today } from "./time.js";

/** kit: the helpers of accounting.js. Returns pages shaped like the ones there. */
export function deskPages({ el, call, table, button, status, money, plain, count, when, day, note, methodName, business, logo, toast }) {
  const person = (r) => [el("span", { class: "u-name" }, r.payer), el("span", { class: "u-email" }, r.customer ? idOf(r.customer) : "Walk-in")];
  const amount = (r) => el("span", { class: r.voided && "struck" }, money(r.amount));
  const receiptState = (r) => status(r.voided ? "Void" : "Posted");

  /* ---------- reports ---------- */
  const period = (r) => (r.start === r.end ? day(r.start) : `${day(r.start)} to ${day(r.end)}`);
  // One description of the report feeds the printout and the three files.
  const listed = (r) => (r.receipts.length < r.count + r.voided || r.expenses.length < r.spent_count + r.spent_voided) && `Only the first ${Math.max(r.receipts.length, r.expenses.length).toLocaleString("en-US")} of each list are shown. The totals count all of them.`;
  const counted = (r) => [r.state !== "Void" && count(r.count, "receipt"), r.voided > 0 && `${count(r.voided, "voided receipt")} not counted`].filter(Boolean).join(". ") || "No voided receipts";
  const spentCounted = (r) => [r.state !== "Void" && count(r.spent_count, "payment"), r.spent_voided > 0 && `${count(r.spent_voided, "voided payment")} not counted`].filter(Boolean).join(". ") || "No voided payments";
  const byPerson = (r) => (r.collector || r.state === "Void" ? [] : r.people.filter((p) => p.count).map((p) => ({ ...p, label: inOrder(p.label) })));
  const reportDoc = (r) => ({
    title: "Collections and expenses report", lines: [business().name, period(r), r.collector && `Person: ${r.collector}`, r.state && `Status: ${r.state}`, listed(r)].filter(Boolean),
    summary: [["Total collected", plain(r.total)], ["Total expenses", plain(r.spent)], ["Collected less expenses", plain(r.net)], ["Receipts", String(r.count)], ["Voided receipts", String(r.voided)]],
    tables: [
      ...[["By mode of payment", "Mode of payment", r.methods], ["By type of payment", "Type", r.kinds], ["By person", "Collected by", byPerson(r)], ["Expenses by category", "Category", r.categories]].filter(([, , rows]) => rows.length).map(([heading, first, rows]) =>
        ({ heading, head: [first, first === "Category" ? "Payments" : "Receipts", "Amount"], right: [1, 2], rows: rows.map((m) => [methodName(m.label), String(m.count), Number(m.amount)]) })),
      { heading: "Receipts", head: ["Receipt", "From", "ID or LRN", "Date and time", "Mode of payment", "Collected by", "Status", "Amount"], right: [7],
        rows: r.receipts.map((p) => [p.number, p.payer, p.customer?.code ?? "", when(p.created_at), methodName(p.method), inOrder(p.received_by), p.voided ? "Void" : "Posted", Number(p.amount)]) },
      { heading: "Expenses", head: ["Expense", "For", "Paid to", "Date and time", "Mode of payment", "Paid by", "Status", "Amount"], right: [7],
        rows: r.expenses.map((x) => [x.number, x.description, x.supplier, when(x.created_at), methodName(x.method), inOrder(x.paid_by), x.voided ? "Void" : "Posted", Number(x.amount)]) },
    ],
  });
  function downloadDialog(r) {
    const file = `Collections and expenses ${r.start}${r.start === r.end ? "" : ` to ${r.end}`}`;
    const type = (letter, color, name, save) => el("button", { type: "button", class: "btn btn-outline", onclick: () => { save(reportDoc(r), file); dialog.close(); toast(`${name} downloaded`); } }, el("b", { class: "mark", style: `background:${color}`, "aria-hidden": "true" }, letter), name);
    const dialog = el("dialog", { id: "download-dialog", "aria-labelledby": "dlg-title", onclose: () => dialog.remove() }, el("div", { class: "dl-body" }, el("h2", { id: "dlg-title" }, "Download as"), el("p", { class: "acc-note" }, period(r)),
      el("div", { class: "dl-types" }, type("W", "#1d5fb4", "Word file", downloadDocx), type("X", "#1e7a46", "Excel file", downloadXlsx), type("P", "#c2301f", "PDF file", downloadPdf))),
    el("div", { class: "dlg-actions receipt-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Cancel")));
    lockDialog(dialog);
    document.body.append(dialog);
    dialog.showModal();
  }

  async function reports() {
    const start = el("input", { type: "date", value: today(), required: true }), end = el("input", { type: "date", value: today(), required: true });
    const who = el("select", {}, el("option", { value: "" }, "Everyone"));
    const state = el("select", {}, el("option", { value: "" }, "All"), el("option", {}, "Posted"), el("option", {}, "Void"));
    const error = el("p", { class: "form-error", role: "alert" }), result = el("div", {}, note("Choose the dates, then select View to see the details."));
    let report = null;
    // Download and Print use the report on screen. If the choices changed since View, they fetch the new period first.
    async function ready(again) {
      error.textContent = "";
      if (!start.value || !end.value) { error.textContent = "Choose a start and an end date."; return null; }
      if (!again && report?.start === start.value && report.end === end.value && report.who === who.value && report.state === state.value) return report;
      const asked = who.value, kept = state.value;
      try { report = await call("GET", `report/?start=${start.value}&end=${end.value}${asked && `&received_by=${asked}`}${kept && `&status=${kept}`}`); } catch (err) { error.textContent = err.status ? err.message : "Could not load the report. Check your connection and try again."; return null; }
      const chosen = who.selectedOptions[0]; // stays in the list, also when they collected nothing in these dates
      Object.assign(report, { who: asked, state: kept, collector: asked && chosen.textContent });
      who.replaceChildren(el("option", { value: "" }, "Everyone"), ...report.people.filter((p) => String(p.id) !== asked).map((p) => el("option", { value: p.id }, inOrder(p.label))), ...(asked ? [chosen] : []));
      who.value = asked;
      const r = report;
      result.replaceChildren(el("div", { class: "report-head" }, el("h2", { class: "report-period" }, period(r), r.collector && `, ${r.collector}`),
        el("div", { class: "report-totals" }, [["", "Total collected", r.total, counted(r)], [" out", "Total expenses", r.spent, spentCounted(r)], [" net", "Collected less expenses", r.net, Number(r.net) < 0 ? "More spent than collected" : Number(r.net) > 0 ? "More collected than spent" : "Nothing left over"]].map(([kind, label, value, small]) =>
          el("p", { class: `report-total${kind}` }, el("span", {}, label), el("strong", {}, money(value)), el("small", {}, small))))),
      listed(r) ? note(listed(r)) : "", el("section", { class: "acc-block" }, el("h2", {}, "Collections"), table([["Receipt", (p) => el("span", { class: "u-name" }, p.number)], ["From", person], ["Date and time", (p) => when(p.created_at)], ["Mode of payment", (p) => methodName(p.method)], ["Collected by", (p) => inOrder(p.received_by)], ["Status", receiptState], ["Amount", amount, true]], r.receipts, r.state === "Void" ? "No voided receipts in this period." : "No receipts in this period.")),
      el("section", { class: "acc-block" }, el("h2", {}, "Expenses"), table([["Expense", (x) => el("span", { class: "u-name" }, x.number)], ["For", (x) => [el("span", { class: "u-name" }, x.description), el("span", { class: "u-email" }, x.supplier || x.category)]], ["Date and time", (x) => when(x.created_at)], ["Mode of payment", (x) => methodName(x.method)], ["Paid by", (x) => inOrder(x.paid_by)], ["Status", receiptState], ["Amount", amount, true]], r.expenses, r.state === "Void" ? "No voided expense payments in this period." : "No expenses were paid in this period.")));
      return report;
    }
    const then = (use) => async () => { const r = await ready(); if (r) use(r); };
    await ready(true); // names the people to choose from
    return { subtitle: "Money collected and expenses paid. Pick the dates, then print or download.", actions: [], body: [
      el("form", { class: "acc-filters report", novalidate: true, onsubmit: (e) => { e.preventDefault(); ready(true); } }, el("label", {}, "From", start), el("label", {}, "To", end), el("label", {}, "Person", who), el("label", {}, "Status", state),
        el("div", { class: "acc-export", role: "group", "aria-label": "View, download or print this report" }, el("button", { type: "submit", class: "btn" }, "View"), button("Download", then(downloadDialog), "btn btn-outline"), button("Print", then((r) => printReport({ ...reportDoc(r), logo: logo() }, plain)), "btn btn-outline"))),
      error, result] };
  }

  return { reports };
}
