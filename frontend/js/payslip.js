// A payslip of the Accounting System: on screen and printed, for the office and for the employee.
import { day, el, money, plain } from "./accounting-kit.js";
import { inOrder } from "./names.js";

const add = (...values) => values.reduce((t, v) => t + Math.round(Number(v) * 100), 0) / 100;
export const totalOf = (slips, ...fields) => add(...slips.flatMap((s) => fields.map((f) => s[f])));
export const GOVERNMENT = ["sss", "philhealth", "pagibig", "tax"];
/** Loans, other one-time amounts and the repeating deductions. */
export const restOf = (slips) => add(totalOf(slips, "loans", "other_deductions"), ...slips.flatMap((s) => (s.deductions ?? []).map((d) => d.amount)));
export const period = (p) => `${day(p.start)} to ${day(p.end)}`;

/** Where the pay goes, as one bar and its key: what is taken home, what goes to the government, and loans and the rest. */
export function payStrip(slips) {
  const parts = [["Take-home pay", totalOf(slips, "net"), "take"], ["Government", totalOf(slips, ...GOVERNMENT), "gov"], ["Loans and other", restOf(slips), "rest"]].filter(([, v]) => v > 0);
  return [el("div", { class: "pay-strip", "aria-hidden": "true" }, parts.map(([, v, cls]) => el("i", { class: cls, style: `flex-grow:${v}` }))),
    el("ul", { class: "pay-key" }, parts.map(([label, v, cls]) => el("li", { class: cls }, label, el("strong", {}, money(v)))))];
}

const given = (rows) => rows.filter(([, v, always]) => always || Number(v));
const earnings = (s) => given([[`Basic pay, from ${plain(s.monthly_salary)} a month`, s.basic, true], ["Absences and late", -s.absences], ["Overtime and other extra pay", s.overtime], ["Allowance, not taxed", s.allowance]]);
const deductions = (s) => given([["SSS", s.sss, true], ["PhilHealth", s.philhealth, true], ["Pag-IBIG", s.pagibig, true], [`Withholding tax${s.minimum_wage ? ", none for a minimum wage earner" : ""}`, s.tax, true], ["Loans and cash advances", s.loans], ["Other deductions", s.other_deductions]])
  .concat((s.deductions ?? []).map((d) => [d.balance === null ? d.name : `${d.name}, ${plain(d.balance)} still owed`, d.amount]));
const taken = (s) => add(totalOf([s], ...GOVERNMENT), restOf([s]));
const schoolPays = (s) => `The school also pays ${money(s.sss_employer)} to SSS, ${money(s.philhealth_employer)} to PhilHealth and ${money(s.pagibig_employer)} to Pag-IBIG on top of this salary.`;

export function payslipView(s) {
  const list = (title, rows, last, sum) => el("section", {}, el("h3", {}, title), el("dl", { class: "own-items" }, rows.map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, plain(v)))), el("div", { class: "sum" }, el("dt", {}, last), el("dd", {}, plain(sum)))));
  return [payStrip([s]), el("div", { class: "pay-lists" }, list("Pay", earnings(s), "Total pay", s.gross), list("Taken out", deductions(s), "Total taken out", taken(s))),
    s.note && el("p", {}, `Note: ${s.note}`), el("p", { class: "acc-note" }, schoolPays(s))];
}

/** For printReport and the downloads. p has the number, dates and pay date: a payroll, or the employee's own payslip. */
export const payslipDoc = (school, p, s) => ({
  title: `Payslip ${p.number}`,
  lines: [school.name, school.address, `${inOrder(s.name)}, ${s.code}, ${s.position}`, `For ${period(p)}`, `Pay date ${day(p.pay_date)}`, s.note && `Note: ${s.note}`].filter(Boolean),
  summary: [["Total pay", plain(s.gross)], ["Total taken out", plain(taken(s))], ["Take-home pay", plain(s.net)]],
  tables: [["Pay", earnings(s)], ["Taken out", deductions(s)], ["Paid by the school on top of the salary", [["SSS", s.sss_employer], ["PhilHealth", s.philhealth_employer], ["Pag-IBIG", s.pagibig_employer]]]]
    .map(([heading, rows]) => ({ heading, head: ["Item", "Amount"], right: [1], rows: rows.map(([k, v]) => [k, Number(v)]) })),
});

export const payrollDoc = (school, p) => ({
  title: `Payroll ${p.number}${p.status === "Final" ? "" : ` (${p.status.toLowerCase()})`}`, landscape: true,
  lines: [school.name, `For ${period(p)}`, `Pay date ${day(p.pay_date)}`, `Prepared by ${inOrder(p.prepared_by)}${p.finalized_by ? `, approved by ${inOrder(p.finalized_by)}` : ""}`],
  summary: [["Employees", String(p.payslips.length)], ["Total pay", plain(p.gross)], ["Take-home pay", plain(p.net)]],
  tables: [
    { heading: "Employees", head: ["Employee", "Basic", "Absences", "Overtime", "Allowance", "Total pay", "SSS", "PhilHealth", "Pag-IBIG", "Tax", "Loans", "Other", "Take-home"], right: Array.from({ length: 12 }, (_, i) => i + 1),
      rows: p.payslips.map((s) => [s.name, ...["basic", "absences", "overtime", "allowance", "gross", ...GOVERNMENT, "loans"].map((f) => Number(s[f])), restOf([s]) - Number(s.loans), Number(s.net)]) },
    { heading: "To send to the government", head: ["Agency", "From employees", "From the school", "Total"], right: [1, 2, 3], rows: p.government.map((g) => [g.agency, Number(g.employees), Number(g.school), Number(g.total)]) },
  ],
});
