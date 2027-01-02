// A payslip of the Accounting System: on screen and printed, for the office and for the employee.
import { day, el, money, plain } from "./accounting-kit.js";
import { inOrder } from "./names.js";

export const totalOf = (slips, ...fields) => slips.flatMap((s) => fields.map((f) => s[f])).reduce((t, v) => t + Math.round(Number(v) * 100), 0) / 100;
export const GOVERNMENT = ["sss", "philhealth", "pagibig", "tax"];
export const period = (p) => `${day(p.start)} to ${day(p.end)}`;

/** A payroll table with a total row. columns: [heading, cell, is a number, names the row]. foot: one value for each column.
    narrow: few enough columns to stay a table on a phone. */
export function sheet(columns, rows, foot, { narrow = false } = {}) {
  const cell = ([head, , num, names], value) => el(names ? "th" : "td", { scope: names && "row", class: num && "num", "data-label": head }, value);
  return el("div", { class: `table-wrap pay-sheet${narrow ? " narrow" : ""}` }, el("table", {},
    el("thead", {}, el("tr", {}, columns.map(([head, , num]) => el("th", { scope: "col", class: num && "num" }, head || el("span", { class: "sr" }, "Actions"))))),
    el("tbody", {}, rows.map((r) => el("tr", {}, columns.map((c) => cell(c, c[1](r)))))),
    foot && el("tfoot", {}, el("tr", {}, columns.map((c, i) => cell(c, foot[i]))))));
}

const hours = (word, n, unit) => (Number(n) ? `${word}, ${Number(n)} ${unit}` : word);
const earnings = (s) => [["Basic pay", s.basic], [hours("Overtime", s.overtime_hours, "h"), s.overtime], [hours("Absence", s.absent_days, "d"), 0 - s.absences]]; // not -s.absences, which prints as -0.00
const deductions = (s) => [["SSS", s.sss], ["PhilHealth", s.philhealth], ["Pag-IBIG", s.pagibig], [`Withholding tax${s.minimum_wage ? ", none for a minimum wage earner" : ""}`, s.tax]];
const taken = (s) => totalOf([s], ...GOVERNMENT);

export function payslipView(s) {
  const list = (title, rows, last, sum) => sheet([[title, (r) => r[0], false, true], ["Amount", (r) => money(r[1]), true]], rows, [last, money(sum)], { narrow: true });
  return [el("div", { class: "pay-lists" }, list("Earnings", earnings(s), "Gross pay", s.gross), list("Deductions", deductions(s), "Total deductions", taken(s))),
    el("p", { class: "pay-band pay-net" }, "Net pay", el("strong", {}, money(s.net))), s.note && el("p", {}, `Note: ${s.note}`),
    el("p", { class: "acc-note" }, `The school also pays ${money(s.sss_employer)} to SSS, ${money(s.philhealth_employer)} to PhilHealth and ${money(s.pagibig_employer)} to Pag-IBIG on top of this salary.`)];
}

/** For printReport and the downloads. p has the number, dates and pay date: a payroll, or the employee's own payslip. */
export const payslipDoc = (school, p, s) => ({
  title: `Payslip ${p.number}`,
  lines: [school.name, school.address, `${inOrder(s.name)}, ${s.code}, ${s.position}`, `Monthly salary ${plain(s.monthly_salary)}`, `For ${period(p)}`, `Pay date ${day(p.pay_date)}`, s.note && `Note: ${s.note}`].filter(Boolean),
  summary: [["Gross pay", plain(s.gross)], ["Total deductions", plain(taken(s))], ["Net pay", plain(s.net)]],
  tables: [["Earnings", earnings(s)], ["Deductions", deductions(s)], ["Paid by the school on top of the salary", [["SSS", s.sss_employer], ["PhilHealth", s.philhealth_employer], ["Pag-IBIG", s.pagibig_employer]]]]
    .map(([heading, rows]) => ({ heading, head: ["Item", "Amount"], right: [1], rows: rows.map(([k, v]) => [k, Number(v)]) })),
});

export const payrollDoc = (school, p) => ({
  title: `Payroll ${p.number}${p.status === "Final" ? "" : ` (${p.status.toLowerCase()})`}`, landscape: true,
  lines: [school.name, `For ${period(p)}`, `Pay date ${day(p.pay_date)}`, `Prepared by ${inOrder(p.prepared_by)}${p.finalized_by ? `, approved by ${inOrder(p.finalized_by)}` : ""}`],
  summary: [["Employees", String(p.payslips.length)], ["Gross pay", plain(p.gross)], ["Net pay", plain(p.net)]],
  tables: [
    { heading: "Employees", head: ["Employee", "Basic", "Overtime hours", "Overtime", "Absent days", "Absences", "Gross pay", "SSS", "PhilHealth", "Pag-IBIG", "Tax", "Net pay"], right: Array.from({ length: 11 }, (_, i) => i + 1),
      rows: p.payslips.map((s) => [s.name, ...["basic", "overtime_hours", "overtime", "absent_days", "absences", "gross", ...GOVERNMENT, "net"].map((f) => Number(s[f]))]) },
    { heading: "To send to the government", head: ["Agency", "From employees", "From the school", "Total"], right: [1, 2, 3], rows: p.government.map((g) => [g.agency, Number(g.employees), Number(g.school), Number(g.total)]) },
  ],
});
