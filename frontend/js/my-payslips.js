// The page of an employee in the Accounting System: their payslips, with every deduction. It only reads.
import { api } from "./api.js";
import { day, el, money, plain } from "./accounting-kit.js";
import { downloadPdf } from "./export.js";
import { inOrder } from "./names.js";
import { ownPage } from "./own-page.js";
import { payslipDoc, payslipView, period, totalOf } from "./payslip.js";
import { printReport } from "./slip.js";

const $ = (id) => document.getElementById(id);
let account = null, openId = null;

const facts = (rows) => el("dl", { class: "own-items" }, rows.map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v))));

function draw() {
  const { school, employee: e, payslips: slips } = account, s = slips.find((p) => p.id === openId) ?? slips[0];
  const year = s?.pay_date.slice(0, 4), thisYear = slips.filter((p) => p.pay_date.startsWith(year)), contact = [school.phone, school.email].filter(Boolean).join(" or ");
  const doc = s && payslipDoc(school, s, s);
  const row = (p) => el("li", {}, el("button", { type: "button", class: "own-pay", "aria-current": p === s && "true", onclick: () => {
    openId = p.id; draw();
    const at = document.querySelector(".own-pay[aria-current]");
    if (matchMedia("(max-width: 820px)").matches) { $("own-slip").focus(); $("main").scrollIntoView(); } else at.focus({ preventScroll: true }); // the payslip is above the list there
  } }, el("strong", {}, period(p)), el("span", { class: "num" }, money(p.net)), el("small", {}, `Paid ${day(p.pay_date)}`), el("small", { class: "num" }, p.number)));
  $("main").replaceChildren(
    el("header", { class: "own-head" }, el("p", { class: "own-who" }, el("strong", {}, inOrder(e.name)), [e.code, e.position].map((t) => el("span", {}, t))),
      el("h1", {}, s ? `${money(s.net)} take-home pay` : "No payslips yet"),
      el("p", {}, s ? `For ${period(s)}. Pay date ${day(s.pay_date)}.` : "Your payslip shows here as soon as the school finalizes a payroll.")),
    el("div", { class: "own-cols" },
      s && el("section", { class: "acc-block pay-top", "aria-labelledby": "own-slip" }, el("div", { class: "det-top" }, el("h2", { id: "own-slip", tabindex: "-1" }, `Payslip ${s.number}`),
        el("div", { class: "head-actions" }, el("button", { type: "button", class: "btn btn-outline", onclick: () => downloadPdf(doc, `Payslip ${s.number} ${s.start} to ${s.end}`) }, "PDF file"), el("button", { type: "button", class: "btn btn-outline", onclick: () => printReport(doc, plain) }, "Print"))), payslipView(s)),
      el("div", { class: "own-side" },
        slips.length > 0 && el("section", { class: "acc-block", "aria-labelledby": "own-all" }, el("h2", { id: "own-all" }, "All payslips"), el("ul", { class: "own-list" }, slips.map(row))),
        slips.length > 0 && el("section", { class: "acc-block", "aria-labelledby": "own-year" }, el("h2", { id: "own-year" }, `Paid in ${year}`), facts([["Total pay", plain(totalOf(thisYear, "gross"))], ["SSS", plain(totalOf(thisYear, "sss"))], ["PhilHealth", plain(totalOf(thisYear, "philhealth"))],
          ["Pag-IBIG", plain(totalOf(thisYear, "pagibig"))], ["Withholding tax", plain(totalOf(thisYear, "tax"))], ["Take-home pay", plain(totalOf(thisYear, "net"))]])),
        el("section", { class: "acc-block", "aria-labelledby": "own-file" }, el("h2", { id: "own-file" }, "On file at the school"), facts([["Monthly salary", plain(e.monthly_salary)], ["SSS number", e.sss_no || "None"], ["PhilHealth number", e.philhealth_no || "None"], ["Pag-IBIG number", e.pagibig_no || "None"], ["TIN", e.tin || "None"]])))),
    el("p", { class: "own-help" }, "Is something wrong or missing? Tell the school's office", contact && `, or contact ${contact}`, ". ", el("a", { href: "terms.html#privacy" }, "Privacy notice")));
  document.title = `My payslips, ${school.name}`;
}

async function load() {
  try { account = await api("GET", "/accounting/my-payslips/"); draw(); } catch (err) {
    if (err.status === 401) return location.replace("index.html");
    $("main").replaceChildren(el("section", { class: "acc-block" }, el("h1", {}, "Your payslips did not load"),
      el("p", { role: "alert" }, err.status === 404 ? "This log in is not tied to an employee. Ask the school's office to check it." : "Check your connection and try again."),
      err.status !== 404 && el("button", { type: "button", class: "btn", onclick: load }, "Try again")));
  }
}

ownPage("my-payslips.html", load);
