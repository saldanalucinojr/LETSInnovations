// The Reports page of the Accounting System, and the page that stands in for Fee Management.
import { bars } from "./charts.js";
import { downloadDocx, downloadPdf, downloadXlsx } from "./export.js";
import { lockDialog } from "./dialogs.js";
import { idOf } from "./accounting-till.js";
import { inOrder } from "./names.js";
import { printReport } from "./slip.js";
import { today } from "./time.js";

/** kit: the helpers of accounting.js. Returns pages shaped like the ones there. */
export function deskPages({ el, call, table, button, status, money, plain, count, when, day, mark, big, note, methodName, business, logo, toast }) {
  const card = (width, title, ...body) => el("section", { class: `acc-card ${width}` }, el("h2", {}, title), body);
  const person = (r) => [el("span", { class: "u-name" }, r.payer), el("span", { class: "u-email" }, r.customer ? idOf(r.customer) : "Walk-in")];
  const amount = (r) => el("span", { class: r.voided && "struck" }, money(r.amount));
  const receiptState = (r) => status(r.voided ? "Void" : "Posted");
  const slices = (rows) => rows.map((r) => ({ label: `${methodName(r.label)} (${r.count})`, value: Number(r.amount) }));

  const fees = async () => ({ subtitle: "View tuition fees and payment schedules.", actions: [], body: el("section", { class: "acc-block acc-soon" }, el("h2", {}, "Fee Management is coming"),
    el("p", {}, "It will hold your fees and payment schedules. Until then, enter the amount on Payment Collection."), button("Open Payment Collection", () => { location.hash = "collect"; }, "btn btn-outline")) });

  /* ---------- reports ---------- */
  const period = (r) => (r.start === r.end ? day(r.start) : `${day(r.start)} to ${day(r.end)}`);
  // One description of the report feeds the printout and the three files.
  const listed = (r) => r.receipts.length < r.count + r.voided && `Only the first ${r.receipts.length} receipts are listed. The totals count all of them.`;
  const byPerson = (r) => (r.collector ? [] : r.people.map((p) => ({ ...p, label: inOrder(p.label) })));
  const reportDoc = (r) => ({
    title: "Collection report", lines: [business().name, period(r), r.collector && `Collected by ${r.collector}`, listed(r)].filter(Boolean), summary: [["Collected", plain(r.total)], ["Receipts", String(r.count)], ["Voided", String(r.voided)]],
    tables: [
      ...[["By mode of payment", "Mode of payment", r.methods], ["By type of payment", "Type", r.kinds], ["By person", "Collected by", byPerson(r)]].filter(([, , rows]) => rows.length).map(([heading, first, rows]) =>
        ({ heading, head: [first, "Receipts", "Amount"], right: [1, 2], rows: rows.map((m) => [methodName(m.label), String(m.count), Number(m.amount)]) })),
      { heading: "Receipts", head: ["Receipt", "From", "ID or LRN", "Date and time", "Mode of payment", "Collected by", "Status", "Amount"], right: [7],
        rows: r.receipts.map((p) => [p.number, p.payer, p.customer?.code ?? "", when(p.created_at), methodName(p.method), inOrder(p.received_by), p.voided ? "Void" : "Posted", Number(p.amount)]) },
    ],
  });
  function downloadDialog(r) {
    const file = `Collection report ${r.start}${r.start === r.end ? "" : ` to ${r.end}`}`;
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
    const error = el("p", { class: "form-error", role: "alert" }), result = el("div", {}, note("Choose the dates, then select View to see the details."));
    let report = null;
    // Download and Print use the report on screen. If the choices changed since View, they fetch the new period first.
    async function ready(again) {
      error.textContent = "";
      if (!start.value || !end.value) { error.textContent = "Choose a start and an end date."; return null; }
      if (!again && report?.start === start.value && report.end === end.value && report.who === who.value) return report;
      const asked = who.value;
      try { report = await call("GET", `report/?start=${start.value}&end=${end.value}${asked && `&received_by=${asked}`}`); } catch (err) { error.textContent = err.status ? err.message : "Could not load the report. Check your connection and try again."; return null; }
      const chosen = who.selectedOptions[0]; // stays in the list, also when they collected nothing in these dates
      Object.assign(report, { who: asked, collector: asked && chosen.textContent });
      who.replaceChildren(el("option", { value: "" }, "Everyone"), ...report.people.filter((p) => String(p.id) !== asked).map((p) => el("option", { value: p.id }, inOrder(p.label))), ...(asked ? [chosen] : []));
      who.value = asked;
      const r = report, methods = el("div"), kinds = el("div"), persons = el("div"), drawer = r.methods.find((m) => m.label === "Cash")?.amount ?? 0;
      bars(methods, slices(r.methods), money); bars(kinds, slices(r.kinds), money); bars(persons, slices(byPerson(r)), money);
      result.replaceChildren(el("h2", { class: "report-period" }, period(r), r.collector && `, ${r.collector}`), el("div", { class: "acc-cards" },
        card("w4", "Collected", mark("wallet"), big(money(r.total)), note(count(r.count, "receipt"))), card("w4", "Cash received", mark("cash"), big(money(drawer)), note("Cash receipts only")),
        card("w4", "Voided", mark("ban"), big(String(r.voided)), note("Not in the totals")), card("", "By mode of payment", methods), card("", "By type of payment", kinds), r.people.length > 0 && !r.collector && card("", "By person", persons)),
      listed(r) ? note(listed(r)) : "", el("section", { class: "acc-block" }, table([["Receipt", (p) => el("span", { class: "u-name" }, p.number)], ["From", person], ["Date and time", (p) => when(p.created_at)], ["Mode of payment", (p) => methodName(p.method)], ["Collected by", (p) => inOrder(p.received_by)], ["Status", receiptState], ["Amount", amount, true]], r.receipts, "No receipts in this period.")));
      return report;
    }
    const then = (use) => async () => { const r = await ready(); if (r) use(r); };
    await ready(true); // names the people to choose from
    return { subtitle: "What each person collected. Pick the dates, then print or download.", actions: [], body: [
      el("form", { class: "acc-filters", novalidate: true, onsubmit: (e) => { e.preventDefault(); ready(true); } }, el("label", {}, "From", start), el("label", {}, "To", end), el("label", {}, "Collected by", who),
        el("div", { class: "acc-export", role: "group", "aria-label": "View, download or print this report" }, el("button", { type: "submit", class: "btn" }, "View"), button("Download", then(downloadDialog), "btn btn-outline"), button("Print", then((r) => printReport({ ...reportDoc(r), logo: logo() }, plain)), "btn btn-outline"))),
      error, result] };
  }

  return { fees, reports };
}
