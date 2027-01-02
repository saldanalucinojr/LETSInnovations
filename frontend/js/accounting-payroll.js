// The Payroll and Employees pages of the Accounting System.
// The server works out every deduction and decides who may prepare or approve. This page only shows and sends what was typed.
import { employeeUploadForm } from "./accounting-import.js";
import { downloadXlsx } from "./export.js";
import { inOrder } from "./names.js";
import { GOVERNMENT, payrollDoc, payslipDoc, payslipView, sheet, totalOf } from "./payslip.js";
import { printReport } from "./slip.js";
import { today } from "./time.js";

/** kit: the helpers of accounting.js. Returns pages shaped like the ones there, and what the bell opens. */
export function payrollPages({ el, call, table, button, link, iconLink, status, money, plain, count, when, day, has, field, select, methods, formDialog, problem, done, decided, toast, note, isAdmin, business, logo, qrButton, route, staffForm, passwordForm, loginFields, nameFields, RESET, setStatus, suspendForm }) {
  const people = (n) => (n === 1 ? "1 employee" : `${n} employees`);

  /* ---------- employees ---------- */
  const OFFICER = "Finance officer"; // the one position whose log in opens the Accounting System. The server checks it too.
  const POSITIONS = ["School head", "Principal", "Teacher", "Registrar", "Guidance counselor", "Librarian", "Nurse", "Office staff", "IT staff", "Driver", "Security guard", "Utility worker"];
  /** A list, and a box for a position that is not on it. Only the admin is offered Finance officer. */
  function positionField(now = "") {
    const known = [OFFICER, ...POSITIONS].find((p) => p.toLowerCase() === now.toLowerCase()), chosen = known ?? now;
    const option = (p) => el("option", { value: p, selected: p === chosen }, p);
    const typed = el("input", { name: "position", maxlength: 80, value: chosen }), other = el("label", { hidden: true }, "Type the position", typed);
    const says = el("small", { class: "hint", id: "position-says", "aria-live": "polite" });
    const list = el("select", { required: true, "aria-describedby": "position-says" }, el("option", { value: "" }, "Choose a position"),
      (isAdmin() || known === OFFICER) && el("optgroup", { label: "Log in opens the Accounting System" }, option(OFFICER)),
      el("optgroup", { label: "Log in shows their own payslips only" }, chosen && !known && option(chosen), POSITIONS.map(option), el("option", { value: "other" }, "Other position")));
    const show = () => {
      other.hidden = list.value !== "other";
      typed.required = !other.hidden;
      says.textContent = !list.value ? "" : list.value === OFFICER ? "Takes payments and handles the books." : "Sees only their own payslips.";
    };
    list.addEventListener("change", () => { typed.value = list.value === "other" ? "" : list.value; show(); if (!other.hidden) typed.focus(); });
    show();
    return el("div", {}, el("label", {}, "Position", list, says), other);
  }
  /** login: what to show for their username and password, under the position. */
  const employeeFields = (e = {}, login = false) => [
    nameFields(e.staff ?? (e.name ? e : null)),
    el("div", { class: "two-up" }, e.staff ? field("Position", { name: "position", value: OFFICER, readonly: true }) : positionField(e.position), field("Monthly salary", { name: "monthly_salary", type: "number", step: "0.01", min: "1", required: true, inputmode: "decimal", value: e.monthly_salary })),
    login,
    el("label", { class: "acc-check" }, el("input", { type: "checkbox", name: "minimum_wage", checked: e.minimum_wage }), "Minimum wage earner, so no tax is taken from the salary"),
    el("div", { class: "two-up" }, field("SSS number (optional)", { name: "sss_no", maxlength: 20, value: e.sss_no, inputmode: "numeric" }), field("PhilHealth number (optional)", { name: "philhealth_no", maxlength: 20, value: e.philhealth_no, inputmode: "numeric" })),
    el("div", { class: "two-up" }, field("Pag-IBIG number (optional)", { name: "pagibig_no", maxlength: 20, value: e.pagibig_no, inputmode: "numeric" }), field("TIN (optional)", { name: "tin", maxlength: 20, value: e.tin, inputmode: "numeric" })),
    el("div", { class: "two-up" }, field("Phone (optional)", { name: "phone", type: "tel", maxlength: 30, value: e.phone }), field("Email (optional)", { name: "email", type: "email", maxlength: 254, value: e.email })),
    field("Address (optional)", { name: "address", maxlength: 300, value: e.address }),
  ];
  const typed = (values) => ({ ...values, minimum_wage: "minimum_wage" in values }); // an empty box is not in the form data
  const NEW_LOGIN = "Type the username and password they want, and tell them privately. If they will not log in, leave both blank. A finance officer needs both.";
  const employeeForm = (e) => formDialog(e ? `Edit ${inOrder(e.name)}` : "Add employee", [
    e && note("A new salary changes the payrolls that are not approved yet. Approved payslips stay as they are."), employeeFields(e, !e && [loginFields(), note(NEW_LOGIN)]),
  ], e ? "Save" : "Add employee", async (values) => {
    const saved = await call(e ? "PATCH" : "POST", e ? `employees/${e.id}/` : "employees/", typed(values));
    await done(`${inOrder(saved.name)} saved`);
    if (e && !e.login && saved.position === OFFICER && e.position !== OFFICER) loginForm(saved); // cannot work without one
  }, { wide: true });
  /** Puts a finance officer who only has a log in on the payroll. They keep that log in. */
  const salaryForm = (u) => formDialog(`Add a salary for ${inOrder(u.name)}`, [note("They join the next payroll and keep the log in they have."), employeeFields({ staff: u, phone: u.contact_number })], "Add salary", async (values) => {
    const saved = await call("POST", "employees/", { ...typed(values), staff_id: u.id });
    await done(`${inOrder(saved.name)} saved`);
  }, { wide: true });
  /** The details as the employee typed them. The office checks them and sets the salary. */
  const checkEmployee = (w) => formDialog(`Employee registration ${w.number}`, [
    w.on_file && el("p", { class: "acc-warn" }, `An employee with this name is already on file, ${w.on_file}. Add this one only if it is another person.`),
    el("p", {}, "Check the details with the employee, then type the monthly salary."),
    employeeFields(w, w.has_password ? [loginFields(w.username, { chosen: true }), note("They chose their own password on the form. They can log in once you add them.")]
      : [loginFields(w.username), note(NEW_LOGIN)]),
    note(`${w.consent_name} agreed to the privacy notice on ${when(w.created_at)}.`),
  ], "Add employee", async (values) => {
    const added = await call("POST", `employee-registrations/${w.id}/approve/`, typed(values));
    await decided(`${inOrder(added.name)} added as ${added.code}`);
  }, { wide: true, mark: "check" });
  const dropRegistration = (w) => formDialog(`Remove registration ${w.number}?`, [el("p", {}, `${w.name} is not added, and what they sent is deleted. This cannot be undone. They can register again.`)], "Remove", async () => {
    await call("POST", `employee-registrations/${w.id}/remove/`);
    await decided(`Registration ${w.number} removed`);
  }, { danger: true, mark: "trash" });
  /** Whether their log in opens, or would open, the whole system. */
  const opens = (e) => (e.login ? e.login_role : e.position) === OFFICER;
  const loginForm = (e) => formDialog(e.login ? `Reset password for ${inOrder(e.name)}` : `Give ${inOrder(e.name)} a log in`, [
    el("p", {}, e.login ? RESET : opens(e) ? "They can then take payments and handle the books: everything in the Accounting System except approving payrolls, finance officers and the school details."
      : "They can then see their own payslips, with their salary and every deduction. They see nothing else and cannot change anything."),
    loginFields(e.login, { required: true }), !e.login && note("Type the username and password they want, and tell them privately."),
  ], e.login ? "Reset password" : "Give log in", async (values) => {
    await call("POST", `employees/${e.id}/login/`, values);
    await done(e.login ? `New password for ${inOrder(e.name)} saved` : `${inOrder(e.name)} can log in`);
  });
  const removeForm = (e) => formDialog(`Remove ${inOrder(e.name)}?`, [
    e.has_payslips ? [el("p", {}, "They become inactive and are left out of new payrolls. Their payslips stay in your records."), el("p", {}, "They stay in any payroll that is still a draft until you take them out. To make them active again, set Show to Inactive.")]
      : el("p", {}, opens(e) ? "Their details and log in are deleted. This cannot be undone. If receipts or other records carry their name, they become inactive instead and can no longer log in." : "They have no payslips, so their details are deleted. This cannot be undone."),
    e.login && (e.has_payslips || !opens(e)) && el("p", {}, opens(e) ? "They can no longer log in." : "Their log in is deleted too, so give them a copy of their payslips first."),
  ], "Remove", async () => { const { kept } = await call("DELETE", `employees/${e.id}/`); await done(`${inOrder(e.name)} ${kept ? "is now inactive" : "removed"}`); }, { danger: true });
  const bringBack = async (e) => {
    try { await call("POST", `employees/${e.id}/restore/`); await done(`${inOrder(e.name)} is active again`); } catch (err) { toast(problem(err)); }
  };
  const missing = (e) => [["SSS", e.sss_no], ["PhilHealth", e.philhealth_no], ["Pag-IBIG", e.pagibig_no], ["TIN", e.tin]].filter(([, v]) => !v).map(([k]) => k);

  const shown = { which: "", text: "" }; // kept while moving between pages
  async function employees() {
    const [rows, gone, waiting] = await Promise.all([call("GET", "employees/"), call("GET", "employees/?removed=1"), call("GET", "employee-registrations/")]), list = el("div");
    const [staff, events] = isAdmin() ? await Promise.all([call("GET", "staff/"), call("GET", "activity/")]) : [[], []]; // for the admin only
    const onFile = new Set([...rows, ...gone].map((e) => e.login_id));
    const active = [...rows, ...staff.filter((u) => !onFile.has(u.id)).map((u) => ({ staff: u, name: u.name, position: OFFICER, phone: u.contact_number, login: u.email, login_id: u.id, login_role: OFFICER, login_status: u.status }))]
      .sort((a, b) => a.name.localeCompare(b.name));
    const suspend = (e) => (e.login_status === "Suspended" ? iconLink("play", "Reactivate", () => setStatus({ id: e.login_id, name: e.name }, "Active").catch((err) => toast(problem(err))), e.name)
      : iconLink("ban", "Suspend log in", () => suspendForm({ id: e.login_id, name: e.name }), e.name, true));
    const acts = (e) => (e.staff ? [iconLink("edit", "Edit", () => staffForm(e.staff), e.name), iconLink("wallet", "Add salary", () => salaryForm(e.staff), e.name), iconLink("key", "Reset password", () => passwordForm(e.staff), `for ${e.name}`), suspend(e)]
      : [iconLink("edit", "Edit", () => employeeForm(e), e.name), ...(opens(e) && !isAdmin() ? [] : [ // only the admin decides about a finance officer
        iconLink(e.login ? "key" : "userplus", e.login ? "Reset password" : "Give log in", () => loginForm(e), `${e.login ? "for" : "to"} ${e.name}`), e.login && opens(e) && suspend(e), iconLink("trash", "Remove", () => removeForm(e), e.name, true)])]);
    const access = (e) => (!e.login ? "None" : [opens(e) ? "Accounting System" : "Own payslips", el("span", { class: "u-email" }, [!e.staff && e.login, e.login_status === "Suspended" ? "Suspended" : e.login_status === "Invited" && "Not logged in yet"].filter(Boolean).join(", "))]);
    const which = el("select", {}, [["", "Active"], ["Inactive", "Inactive"]].map(([v, t]) => el("option", { value: v, selected: shown.which === v }, t)));
    const find = el("input", { type: "search", placeholder: "Name, ID, position or phone", value: shown.text });
    const show = () => {
      Object.assign(shown, { which: which.value, text: find.value });
      const removed = !!which.value, from = removed ? gone : active;
      list.replaceChildren(table([
        ["Name", (e) => [el("span", { class: "u-name" }, e.name), el("span", { class: "u-email" }, e.code ?? e.login)]], ["Position", (e) => e.position], ["Log in opens", access],
        ["Phone", (e) => e.phone || "None"], ["Government numbers", (e) => (e.staff ? "Not on the payroll" : missing(e).length ? `Missing ${missing(e).join(", ")}` : "Complete")],
        ["Monthly salary", (e) => e.staff ? "Not set" : [money(e.monthly_salary), e.minimum_wage && el("span", { class: "u-email" }, "Minimum wage")], true],
        ["", (e) => el("div", { class: "row-actions" }, removed ? (isAdmin() || !opens(e)) && link("Make active", () => bringBack(e), e.name) : acts(e))],
      ], from.filter((e) => has(find.value, e.name, e.code, e.position, e.phone, e.email)), from.length ? "Nobody matches your search." : removed ? "No inactive employees. Someone you remove who has payslips is listed here." : "No active employees. Show the QR code so they register themselves, or add them one by one."));
    };
    which.addEventListener("change", show); find.addEventListener("input", show);
    show();
    return { subtitle: "Everyone who works at the school, their position, and what their log in opens.", actions: [qrButton(), button("Upload employees", () => employeeUploadForm({ el, call, table, link, count, problem, done }, rows), "btn btn-outline"), button("Add employee", () => employeeForm())],
      body: [el("section", { class: "acc-block acc-waiting", "aria-label": "Employee registrations" }, el("div", { class: "acc-waiting-head" }, el("h2", {}, waiting.length ? `${count(waiting.length, "employee registration")} to check` : "No employee registrations to check"), link("Look for new ones", route)),
        !!waiting.length && table([
          ["No.", (w) => el("strong", {}, w.number)], ["Name", (w) => el("span", { class: "u-name" }, w.name)], ["Position", (w) => w.position], ["Phone", (w) => w.phone], ["Sent", (w) => when(w.created_at)],
          ["", (w) => el("div", { class: "row-actions" }, iconLink("check", "Check and add", () => checkEmployee(w), w.name), iconLink("trash", "Remove", () => dropRegistration(w), w.name, true))],
        ], waiting, "")),
        el("div", { class: "acc-filters" }, el("label", {}, "Show", which), el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list),
        isAdmin() && el("section", { class: "acc-block acc-log" }, el("h2", {}, "Recent activity"), events.length ? el("ul", { class: "acc-todo" }, events.map((e) => el("li", {}, e.text, el("small", {}, when(e.created_at))))) : note("Voids and employee changes show here."))] };
  }

  /* ---------- payroll: one cut-off in five steps ---------- */
  const STEPS = ["Employees", "Hours", "Review", "Approve", "Payslip"];
  let step = null, openId = null, slipId = null; // the step, payroll and employee being looked at. No payroll: the newest
  let saveHours = null; // set while hours can be typed: saves them, and says whether that worked
  const stateOf = (p) => ({ Final: "Approved", Waiting: "Waiting for approval" })[p.status] ?? p.status;
  /** Jan 1–15, 2027. A payroll never crosses a month. */
  const cutoff = (p) => `${new Date(`${p.start}T00:00`).toLocaleDateString("en-US", { month: "short" })} ${Number(p.start.slice(8))}–${Number(p.end.slice(8))}, ${p.start.slice(0, 4)}`;
  async function go(to, id = openId) {
    if (saveHours && !(await saveHours())) return;
    step = to; openId = id;
    scrollTo(0, 0);
    await route();
    document.querySelector(".pay-steps [aria-current]")?.focus({ preventScroll: true });
  }

  const lastDay = (first) => new Date(Date.UTC(Number(first.slice(0, 4)), Number(first.slice(5, 7)), 0)).toISOString().slice(0, 10);
  const monthAt = (first, by) => new Date(Date.UTC(Number(first.slice(0, 4)), Number(first.slice(5, 7)) - 1 + by, 1)).toISOString().slice(0, 10);
  const datesOf = ({ month, part }) => ({ start: part === "Second half" ? `${month.slice(0, 8)}16` : month, end: part === "First half" ? `${month.slice(0, 8)}15` : lastDay(month) });
  const months = () => Array.from({ length: 13 }, (_, i) => monthAt(today(), 1 - i)); // next month, then a year back
  /** The cut-off after the latest payroll, or the one of today. */
  function nextCutoff(rows) {
    const last = rows.filter((p) => p.status !== "Void").sort((a, b) => b.end.localeCompare(a.end))[0], now = { month: monthAt(today(), 0), part: Number(today().slice(8)) > 15 ? "Second half" : "First half" };
    if (!last) return now;
    const month = monthAt(last.start, last.part === "First half" ? 0 : 1);
    return months().includes(month) ? { month, part: last.part === "First half" ? "Second half" : last.part === "Second half" ? "First half" : last.part } : now;
  }
  function startPayroll(next) {
    const month = el("select", { name: "month" }, months().map((d) => el("option", { value: d, selected: d === next.month }, new Date(`${d}T00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" }))));
    const part = el("select", { name: "part" }, [["First half", "1st to 15th"], ["Second half", "16th to the end of the month"], ["Whole month", "The whole month"]].map(([v, t]) => el("option", { value: v, selected: v === next.part }, t)));
    const pay = el("input", { name: "pay_date", type: "date", required: true });
    const fill = () => { pay.value = datesOf({ month: month.value, part: part.value }).end; };
    month.addEventListener("change", fill); part.addEventListener("change", fill);
    fill();
    formDialog("Start payroll", [el("div", { class: "two-up" }, el("label", {}, "Month", month), el("label", {}, "Cut-off", part)), el("label", {}, "Pay date", pay),
      note("Everyone who is not yet paid for these days is included. Half a month takes half of the monthly contributions.")],
    "Start payroll", async (values) => { const made = await call("POST", "payrolls/", values); await go("Hours", made.id); });
  }

  const takeOut = (p, s) => formDialog(`Take ${inOrder(s.name)} out of this payroll?`, [el("p", {}, `They get no pay for ${cutoff(p)}. They stay on your list of employees.`)], "Take out", async () => {
    await call("DELETE", `payslips/${s.id}/`); await done(`${inOrder(s.name)} is out of this payroll`);
  }, { danger: true });
  const deleteForm = (p) => formDialog(`Delete the draft for ${cutoff(p)}?`, [el("p", {}, "The hours typed in it are lost. This cannot be undone. Your employees stay on file.")], "Delete draft", async () => {
    await call("DELETE", `payrolls/${p.id}/`); openId = null; step = "Employees"; await done(`${p.number} deleted`);
  }, { danger: true });
  const sent = (p) => totalOf(p.government, "total");
  const approveForm = (p) => formDialog(`Approve payroll, ${cutoff(p)}?`, [
    el("p", {}, `${people(p.payslips.length)} will receive ${money(p.net)} in all.`),
    el("ul", { class: "acc-list" }, el("li", {}, "The payroll is locked. To undo it, you void it and your finance officer makes a new one."), el("li", {}, "Employees with a log in can see their payslips."),
      el("li", {}, `Two expenses are recorded: ${money(p.net)} for salaries, and ${money(sent(p))} for SSS, PhilHealth, Pag-IBIG and tax, which you mark as paid on the Expenses page.`)),
    select("Salaries", "paid_with", [["", "Not paid yet"], ...methods.map((m) => [m, `Paid now by ${m}`])]),
  ], "Approve and release pay", async (values) => { await call("POST", `payrolls/${p.id}/finalize/`, { ...values, seen: p.updated_at }); step = "Payslip"; await done(`${p.number} is approved`); }, { mark: "check" });
  const returnForm = (p) => formDialog("Return for correction", [el("p", {}, "Your finance officer sees this reason, corrects the hours and sends the payroll again."), field("What must be corrected?", { name: "reason", required: true, maxlength: 200 })], "Return payroll", async (values) => {
    await call("POST", `payrolls/${p.id}/return/`, values); await done(`${p.number} is returned`);
  });
  const voidForm = (p) => formDialog(`Void payroll, ${cutoff(p)}?`, [el("p", {}, "Its two expenses and any payments recorded on them become void too, and employees no longer see these payslips. It stays in your records, marked void. This cannot be undone."),
    el("p", {}, "Your finance officer can then make a new payroll for the same days.")], "Void payroll", async () => { await call("POST", `payrolls/${p.id}/void/`); await done(`${p.number} is void`); }, { danger: true });
  async function sendForApproval(p) {
    try { await call("POST", `payrolls/${p.id}/send/`); await go("Approve", p.id); toast(`${p.number} is sent for approval`); } catch (err) { toast(problem(err)); }
  }

  /** What every step returns: [heading, line under it, buttons, the rest of the page]. */
  async function employeesStep(rows) {
    const list = await call("GET", "employees/"), total = totalOf(list, "monthly_salary"), next = nextCutoff(rows);
    return ["Employees", [`${list.length} active. Salaries are set on the `, el("a", { href: "#employees" }, "Employees page"), "."],
      !isAdmin() && list.length > 0 && button(`Start payroll, ${cutoff(datesOf(next))}`, () => startPayroll(next)),
      list.length ? sheet([["ID", (e) => e.code], ["Name", (e) => e.name, false, true], ["Position", (e) => e.position], ["Monthly salary", (e) => money(e.monthly_salary), true], ["Per cut-off", (e) => money(e.monthly_salary / 2), true]],
        list, ["", "Total", "", money(total), money(total / 2)]) : el("div", { class: "empty" }, el("p", {}, "No employees yet. Add them on the Employees page first."))];
  }

  function hoursStep(p) {
    const open = p.status === "Draft" && !isAdmin(), sum = { overtime_hours: el("span"), absent_days: el("span") };
    const lines = p.payslips.map((s) => {
      const effect = el("span", { class: "pay-effect" });
      const box = (key, label, max) => el("input", { type: "number", min: "0", max, step: "any", inputmode: "decimal", required: true, value: Number(s[key]), "aria-label": `${label}, ${inOrder(s.name)}`, oninput: () => show() });
      const inputs = { overtime_hours: box("overtime_hours", "Overtime hours", "300"), absent_days: box("absent_days", "Absent days", "31") };
      const show = () => {
        const [h, d] = Object.values(inputs).map((i) => { i.classList.toggle("typed", Number(i.value) > 0); return Number(i.value); });
        effect.textContent = [h > 0 && `${h} h overtime`, d > 0 && `${count(d, "day")} unpaid`].filter(Boolean).join(", ") || "Full attendance";
        effect.classList.toggle("changed", h > 0 || d > 0);
        for (const key of Object.keys(sum)) sum[key].textContent = String(Math.round(lines.reduce((t, l) => t + Number(l.inputs[key].value), 0) * 100) / 100);
      };
      return { s, inputs, effect, show };
    });
    lines.forEach((l) => l.show());
    if (open) saveHours = async () => {
      const typed = lines.flatMap((l) => Object.entries(l.inputs).map(([key, input]) => ({ input, same: input.value !== "" && Number(input.value) === Number(l.s[key]) })));
      if (typed.some(({ input }) => !input.reportValidity())) return false;
      if (typed.every(({ same }) => same)) return true;
      try {
        await call("PUT", `payrolls/${p.id}/hours/`, { rows: lines.map(({ s, inputs }) => ({ id: s.id, overtime_hours: inputs.overtime_hours.value, absent_days: inputs.absent_days.value })) });
        return true;
      } catch (err) { toast(problem(err)); return false; }
    };
    const cell = (key) => (l) => (open ? l.inputs[key] : String(Number(l.s[key])));
    const columns = [["Name", (l) => l.s.name, false, true], ["Position", (l) => l.s.position], ["Overtime hours", cell("overtime_hours"), true], ["Absent days", cell("absent_days"), true], ["Effect on pay", (l) => l.effect]];
    if (open && lines.length > 1) columns.push(["", (l) => el("div", { class: "row-actions" }, iconLink("trash", "Take out", async () => { if (await saveHours()) takeOut(p, l.s); }, l.s.name, true))]);
    return [`Hours, ${cutoff(p)}`, open ? "Enter overtime and unpaid absences. Everyone else gets full cut-off pay." : p.status === "Draft" ? "Your finance officer enters the overtime and unpaid absences." : "The hours are locked.",
      open && button("Calculate pay", () => go("Review")),
      [p.return_reason && el("p", { class: "acc-warn" }, el("strong", {}, "Returned for correction: "), p.return_reason),
        sheet(columns, lines, ["Total", "", sum.overtime_hours, sum.absent_days, "", ""]),
        el("div", { class: "pay-foot" }, note(`Daily rate = monthly salary × 12 ÷ ${p.work_days}. Ordinary overtime = hourly rate × 125%.`), open && link("Delete draft", () => deleteForm(p), p.number, true))]];
  }

  function reviewStep(p) {
    const open = p.status === "Draft" && !isAdmin(), whole = p.part === "Whole month", col = (head, key) => [head, (s) => money(s[key]), true], file = `Payroll ${p.number} ${p.start} to ${p.end}`;
    return [`Review pay, ${cutoff(p)}`, open ? "Check each line before sending the payroll for approval." : `This payroll is ${p.status === "Draft" ? "still a draft" : stateOf(p).toLowerCase()}.`,
      open && [button("Edit hours", () => go("Hours"), "btn btn-outline"), button("Send for approval", () => sendForApproval(p))],
      [sheet([["Name", (s) => s.name, false, true], col("Gross pay", "gross"), col("SSS", "sss"), col("PhilHealth", "philhealth"), col("Pag-IBIG", "pagibig"), col("Tax", "tax"), ["Net pay", (s) => el("strong", { class: Number(s.net) < 0 && "late" }, money(s.net)), true]],
        p.payslips, ["Total", ...["gross", ...GOVERNMENT, "net"].map((f) => money(totalOf(p.payslips, f)))]),
      el("div", { class: "pay-foot" }, note(`SSS 5%, PhilHealth 2.5% and Pag-IBIG 2% of up to ₱10,000 a month${whole ? "" : ", split over two cut-offs"}. Tax uses the BIR ${whole ? "monthly" : "semi-monthly"} table.`),
        el("div", { class: "head-actions" }, button("Excel file", () => { downloadXlsx(payrollDoc(business(), p), file); toast("Excel file downloaded"); }, "btn btn-outline"), button("Print payroll", () => printReport({ ...payrollDoc(business(), p), logo: logo() }, plain), "btn btn-outline")))]];
  }

  function approveStep(p) {
    const deciding = p.status === "Waiting" && isAdmin(), taken = totalOf(p.payslips, ...GOVERNMENT), fact = (label, value) => el("div", {}, el("dt", {}, label), el("dd", {}, value));
    const changes = p.payslips.flatMap((s) => [Number(s.overtime) > 0 && `${inOrder(s.name)}: ${Number(s.overtime_hours) ? `${Number(s.overtime_hours)} h ` : ""}overtime, +${money(s.overtime)}`,
      Number(s.absences) > 0 && `${inOrder(s.name)}: ${Number(s.absent_days) ? `${count(Number(s.absent_days), "day")} ` : ""}unpaid, −${money(s.absences)}`].filter(Boolean));
    const ledger = [["Salaries expense", p.gross], ["Net pay payable", null, p.net], ...[["SSS", "sss"], ["PhilHealth", "philhealth"], ["Pag-IBIG", "pagibig"], ["Withholding tax", "tax"]].map(([name, f]) => [`${name} payable`, null, totalOf(p.payslips, f)])];
    return [`Approve payroll, ${cutoff(p)}`, `Prepared by ${inOrder(p.prepared_by)}. ${{ Draft: "Not sent for approval yet.", Waiting: "Waiting for the accounting admin.", Final: `Approved by ${inOrder(p.finalized_by)} on ${when(p.finalized_at)}.`, Void: "This payroll is void." }[p.status]}`,
      deciding && [button("Return for correction", () => returnForm(p), "btn btn-outline"), button("Approve and release pay", () => approveForm(p))],
      [el("dl", { class: "pay-band pay-totals" }, fact(`Net pay to ${people(p.payslips.length)}`, money(p.net)), fact("Gross pay", money(p.gross)), fact("Deductions", money(taken)), fact("Pay date", day(p.pay_date))),
        el("div", { class: "pay-cols" },
          el("section", {}, el("h3", {}, "Ledger entry on approval"), sheet([["Account", (r) => r[0], false, true], ["Debit", (r) => r[1] && money(r[1]), true], ["Credit", (r) => r[2] != null && money(r[2]), true]], ledger, ["Total", money(p.gross), money(totalOf(p.payslips, "net", ...GOVERNMENT))], { narrow: true }),
            note("Employee shares only. On the Expenses page this is recorded as two expenses: the net pay, and everything in the table below."),
            el("h3", {}, "To send to the government"), sheet([["Agency", (g) => g.agency, false, true], ["From employees", (g) => money(g.employees), true], ["From the school", (g) => money(g.school), true], ["Total", (g) => money(g.total), true]],
              p.government, ["Total", ...["employees", "school", "total"].map((f) => money(totalOf(p.government, f)))]), note("Pay each agency before its own deadline. SSS includes the Employees' Compensation that only the school pays.")),
          el("section", {}, el("h3", {}, "What changed this cut-off"), changes.length ? el("ul", { class: "pay-changes" }, changes.map((t) => el("li", {}, t))) : el("p", {}, "No overtime or absences."),
            note("Approval locks the payroll. Small corrections go into the next cut-off."), p.status === "Final" && isAdmin() && link("Void payroll", () => voidForm(p), p.number, true)))]];
  }

  function payslipStep(p) {
    const s = p.payslips.find((x) => x.id === slipId) ?? p.payslips[0], final = p.status === "Final";
    const who = el("select", { onchange: () => { slipId = Number(who.value); route(); } }, p.payslips.map((x) => el("option", { value: x.id, selected: x === s }, x.name)));
    const printOf = (slips) => printReport(slips.map((x) => ({ ...payslipDoc(business(), p, x), logo: logo() })), plain);
    const one = button("Print payslip", () => printOf([s]), "btn btn-outline"), all = button(`Print all payslips (${p.payslips.length})`, () => printOf(p.payslips));
    one.disabled = all.disabled = !final; // an unapproved payslip on paper would pass for a real one
    return [`Payslips, ${cutoff(p)}`, final ? "Pay released. Each employee sees only their own payslip." : p.status === "Void" ? "This payroll is void. Employees do not see these payslips." : "Not released yet. You can print, and employees can see their payslip, after approval.",
      [el("label", { class: "pay-pick" }, "Employee", who), p.status !== "Void" && [one, all]],
      el("article", { class: "pay-slip" }, el("div", { class: "pay-slip-head" }, el("div", {}, el("h3", {}, inOrder(s.name)), el("p", {}, `${s.position}, ${s.code}`), el("p", {}, `Monthly salary ${money(s.monthly_salary)}`)),
        el("div", {}, el("strong", {}, business().name), el("p", {}, `Cut-off ${cutoff(p)}`), el("p", {}, `${final ? "Paid" : "Pay date"} ${day(p.pay_date)}`))), payslipView(s))];
  }

  async function payroll() {
    saveHours = null;
    const rows = await call("GET", "payrolls/"), shown = rows.find((p) => p.id === openId) ?? rows[0]; // the open one may have been deleted by someone else
    step ??= isAdmin() && shown?.status === "Waiting" ? "Approve" : "Employees";
    if (!shown) step = "Employees";
    const view = step === "Employees" ? await employeesStep(rows) : { Hours: hoursStep, Review: reviewStep, Approve: approveStep, Payslip: payslipStep }[step](await call("GET", `payrolls/${shown.id}/`));
    const [title, line, actions, body] = view;
    const pick = el("select", { onchange: async () => { await go(step, Number(pick.value)); pick.value = shown.id; } }, rows.map((p) => el("option", { value: p.id, selected: p === shown }, `${cutoff(p)} (${p.number}, ${stateOf(p)})`)));
    return { subtitle: "", actions: [], body: [
      el("nav", { class: "pay-band pay-steps", "aria-label": "Payroll steps" }, STEPS.map((name, i) => el("button", { type: "button", "aria-current": name === step && "step", disabled: i > 0 && !shown, onclick: () => go(name) }, name))),
      el("div", { class: "pay-head" }, el("div", {}, el("h2", {}, title), el("p", {}, line)), el("div", { class: "pay-actions" }, step !== "Employees" && el("label", { class: "pay-pick" }, "Cut-off", pick), actions)),
      body] };
  }

  return { employees, payroll, checkEmployee };
}
