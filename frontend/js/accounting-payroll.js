// The Payroll and Employees pages of the Accounting System.
// The server works out every deduction and decides who may prepare or approve. This page only shows and sends what was typed.
import { withIcon } from "./charts.js";
import { downloadXlsx } from "./export.js";
import { lockDialog } from "./dialogs.js";
import { inOrder } from "./names.js";
import { GOVERNMENT, payrollDoc, payslipDoc, payslipView, payStrip, period, totalOf } from "./payslip.js";
import { printReport } from "./slip.js";
import { today } from "./time.js";

/** kit: the helpers of accounting.js. Returns pages shaped like the ones there, and what the bell opens. */
export function payrollPages({ el, call, table, button, link, iconLink, status, money, plain, count, when, day, has, field, select, methods, formDialog, problem, done, decided, toast, note, isAdmin, business, logo, qrButton, route, staffForm, passwordForm, passwordField, nameFields, RESET, setStatus, suspendForm }) {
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
  const loginFields = (username, required = false) => {
    const pair = el("div", { class: "two-up" }, field("Username", { name: "username", maxlength: 254, value: username, autocomplete: "off", autocapitalize: "none", spellcheck: "false", placeholder: "Such as ana.reyes" }), passwordField());
    if (required) pair.querySelectorAll("input").forEach((i) => { i.required = true; });
    return pair;
  };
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
  const NEW_LOGIN = "Tell them the username and password. At the first log in they choose their own password. If they will not log in, leave both blank. A finance officer needs both.";
  const employeeForm = (e) => formDialog(e ? `Edit ${inOrder(e.name)}` : "Add employee", [
    e && note("A new salary changes the payrolls that are still drafts. Approved payslips stay as they are."), employeeFields(e, !e && [loginFields(), note(NEW_LOGIN)]),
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
    employeeFields(w, w.has_password ? [field("Username", { name: "username", required: true, maxlength: 254, value: w.username, autocomplete: "off", autocapitalize: "none", spellcheck: "false" }), note("They chose their own password on the form. They can log in once you add them.")]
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
    loginFields(e.login, true), !e.login && note("Tell them the username and password. At the first log in they choose their own password."),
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
    return { subtitle: "Everyone who works at the school, their position, and what their log in opens.", actions: [qrButton(), button("Add employee", () => employeeForm())],
      body: [el("section", { class: "acc-block acc-waiting", "aria-label": "Employee registrations" }, el("div", { class: "acc-waiting-head" }, el("h2", {}, waiting.length ? `${count(waiting.length, "employee registration")} to check` : "No employee registrations to check"), link("Look for new ones", route)),
        !!waiting.length && table([
          ["No.", (w) => el("strong", {}, w.number)], ["Name", (w) => el("span", { class: "u-name" }, w.name)], ["Position", (w) => w.position], ["Phone", (w) => w.phone], ["Sent", (w) => when(w.created_at)],
          ["", (w) => el("div", { class: "row-actions" }, iconLink("check", "Check and add", () => checkEmployee(w), w.name), iconLink("trash", "Remove", () => dropRegistration(w), w.name, true))],
        ], waiting, "")),
        el("div", { class: "acc-filters" }, el("label", {}, "Show", which), el("label", { class: "search" }, "Search", find)), el("section", { class: "acc-block" }, list),
        isAdmin() && el("section", { class: "acc-block acc-log" }, el("h2", {}, "Recent activity"), events.length ? el("ul", { class: "acc-todo" }, events.map((e) => el("li", {}, e.text, el("small", {}, when(e.created_at))))) : note("Voids and employee changes show here."))] };
  }

  /* ---------- payroll ---------- */
  let openId = null; // the payroll being looked at, or null for the list
  const state = (p) => status(p.status === "Final" ? "Approved" : p.status);
  const show = async (id) => { openId = id; scrollTo(0, 0); await route(); };

  const lastDay = (first) => new Date(Date.UTC(Number(first.slice(0, 4)), Number(first.slice(5, 7)), 0)).toISOString().slice(0, 10);
  function newPayroll(last) {
    const [y, m] = today().split("-").map(Number), months = Array.from({ length: 13 }, (_, i) => new Date(Date.UTC(y, m - i, 1)).toISOString().slice(0, 10)); // next month, then a year back
    const month = el("select", { name: "month" }, months.map((d, i) => el("option", { value: d, selected: i === 1 }, new Date(`${d}T00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" }))));
    const usual = last?.part === "Whole month" ? "Whole month" : Number(today().slice(8)) > 15 ? "Second half" : "First half";
    const part = el("select", { name: "part" }, [["First half", "1st to 15th"], ["Second half", "16th to the end of the month"], ["Whole month", "The whole month"]].map(([v, t]) => el("option", { value: v, selected: v === usual }, t)));
    const pay = el("input", { name: "pay_date", type: "date", required: true });
    const fill = () => { pay.value = part.value === "First half" ? `${month.value.slice(0, 8)}15` : lastDay(month.value); };
    month.addEventListener("change", fill); part.addEventListener("change", fill);
    fill();
    formDialog("New payroll", [el("div", { class: "two-up" }, el("label", {}, "Month", month), el("label", {}, "Days covered", part)), el("label", {}, "Pay date", pay),
      note("This makes a draft with every employee who is not yet paid for these days. On a payroll of half a month, half of the monthly contributions is taken out.")],
    "Make draft", async (values) => { const made = await call("POST", "payrolls/", values); await show(made.id); toast(`${made.number} is ready to check`); });
  }

  async function payrollList() {
    const rows = await call("GET", "payrolls/");
    return { subtitle: "Salaries, with SSS, PhilHealth, Pag-IBIG and tax taken out for you.", actions: isAdmin() ? [] : [button("New payroll", () => newPayroll(rows[0]))],
      body: el("section", { class: "acc-block" }, table([
        ["Payroll", (p) => el("span", { class: "u-name" }, p.number)], ["For", period], ["Pay date", (p) => day(p.pay_date)], ["Employees", (p) => String(p.people), true], ["Total pay", (p) => money(p.gross), true], ["Take-home pay", (p) => money(p.net), true],
        ["Status", state], ["", (p) => el("div", { class: "row-actions" }, link("Open", () => show(p.id), p.number))],
      ], rows, isAdmin() ? "No payrolls yet. Your finance officer makes them, then you check and approve them here." : "No payrolls yet. Add your employees first, then make the first payroll.")) };
  }

  const amount = (label, name, s) => field(label, { name, type: "number", step: "0.01", min: "0", required: true, inputmode: "decimal", value: Number(s[name]) ? s[name] : "0" });
  const editSlip = (s) => formDialog(`Pay of ${inOrder(s.name)}`, [
    el("p", {}, `Basic pay for these days is ${money(s.basic)}. SSS, PhilHealth, Pag-IBIG and tax are worked out when you save.`),
    el("div", { class: "two-up" }, amount("Overtime and extra pay", "overtime", s), amount("Allowance, not taxed", "allowance", s)),
    el("div", { class: "two-up" }, amount("Absences and late", "absences", s), amount("Loans and cash advances", "loans", s)),
    amount("Other deductions", "other_deductions", s), field("Note on the payslip (optional)", { name: "note", maxlength: 200, value: s.note }),
  ], "Save", async (values) => { await call("PATCH", `payslips/${s.id}/`, values); await done(`Pay of ${inOrder(s.name)} saved`); });
  const takeOut = (p, s) => formDialog(`Take ${inOrder(s.name)} out of ${p.number}?`, [el("p", {}, "They get no pay from this payroll. What you typed for them here is lost. They stay on your list of employees.")], "Take out", async () => {
    await call("DELETE", `payslips/${s.id}/`); await done(`${inOrder(s.name)} is out of ${p.number}`);
  }, { danger: true });

  function openSlip(p, s) {
    const dialog = el("dialog", { class: "wide", "aria-labelledby": "dlg-title", onclose: () => dialog.remove() }, el("form", { method: "dialog" },
      el("h2", { id: "dlg-title" }, `Payslip of ${inOrder(s.name)}`), note(`${s.code}, ${s.position}. ${p.number}, ${period(p)}.`), payslipView(s),
      el("div", { class: "dlg-actions" }, el("button", { type: "button", class: "btn btn-outline", "data-close": true }, "Close"), p.status === "Final" && button("Print payslip", () => printReport({ ...payslipDoc(business(), p, s), logo: logo() }, plain), "btn"))));
    lockDialog(dialog);
    document.body.append(dialog);
    dialog.showModal();
  }

  const sent = (p) => p.government.reduce((t, g) => t + Math.round(Number(g.total) * 100), 0) / 100;
  const finalizeForm = (p) => formDialog(`Approve ${p.number}?`, [
    el("p", {}, `${people(p.payslips.length)} will receive ${money(p.net)} in all for ${period(p)}.`),
    el("ul", { class: "acc-list" }, el("li", {}, "The payroll is locked. To correct it later, you void it and your finance officer makes a new one."), el("li", {}, "Employees with a log in can see their payslips."),
      el("li", {}, `Two expenses are recorded: ${money(p.net)} for salaries, and ${money(sent(p))} for SSS, PhilHealth, Pag-IBIG and tax, which you mark as paid on the Expenses page.`)),
    select("Salaries", "paid_with", [["", "Not paid yet"], ...methods.map((m) => [m, `Paid now by ${m}`])]),
  ], "Approve payroll", async (values) => { await call("POST", `payrolls/${p.id}/finalize/`, { ...values, seen: p.updated_at }); await done(`${p.number} is approved`); }, { mark: "check" });
  const voidForm = (p) => formDialog(`Void ${p.number}?`, [el("p", {}, "Its two expenses and any payments recorded on them become void too, and employees no longer see these payslips. It stays in your records, marked void. This cannot be undone."),
    el("p", {}, "Your finance officer can then make a new payroll for the same days.")], "Void payroll", async () => { await call("POST", `payrolls/${p.id}/void/`); await done(`${p.number} is void`); }, { danger: true });
  const deleteForm = (p) => formDialog(`Delete the draft ${p.number}?`, [el("p", {}, "Everything typed in it is lost. This cannot be undone. Your employees stay on file.")], "Delete draft", async () => {
    await call("DELETE", `payrolls/${p.id}/`); openId = null; await done(`${p.number} deleted`);
  }, { danger: true });

  async function payrollDetail(id) {
    const p = await call("GET", `payrolls/${id}/`), draft = p.status === "Draft", editable = draft && !isAdmin(), extra = (s) => totalOf([s], "overtime", "allowance"), file = `Payroll ${p.number} ${p.start} to ${p.end}`;
    return { subtitle: `${p.number}, for ${period(p)}`, actions: [button("All payrolls", () => show(null), "btn btn-outline"), draft && isAdmin() && withIcon("check", button("Approve payroll", () => finalizeForm(p)))].filter(Boolean),
      body: [
        el("section", { class: "acc-block pay-top" }, el("div", { class: "det-top" }, el("h2", { class: "no" }, `${money(p.net)} take-home pay`, state(p)),
          el("div", { class: "head-actions" }, editable && link("Delete draft", () => deleteForm(p), p.number, true), p.status === "Final" && isAdmin() && link("Void", () => voidForm(p), p.number, true),
            button("Excel file", () => { downloadXlsx(payrollDoc(business(), p), file); toast("Excel file downloaded"); }, "btn btn-outline"), button("Print", () => printReport({ ...payrollDoc(business(), p), logo: logo() }, plain), "btn btn-outline"))),
        note(`${people(p.payslips.length)}. Total pay ${money(p.gross)}. Pay date ${day(p.pay_date)}. ${p.finalized_by ? `Approved by ${inOrder(p.finalized_by)} on ${when(p.finalized_at)}.` : `Prepared by ${inOrder(p.prepared_by)}.`}`),
        payStrip(p.payslips), draft && el("p", { class: "acc-warn" }, isAdmin() ? "This payroll waits for your approval. If something is wrong, ask your finance officer to correct it." : "This is a draft. Your accounting admin checks and approves it.")),
        el("section", { class: "acc-block pay-people" }, el("h2", {}, "Employees"), table([
          ["Name", (s) => [el("span", { class: "u-name" }, s.name), el("span", { class: "u-email" }, `${s.code}, ${s.position}`)]], ["Basic pay", (s) => plain(s.basic), true], ["Extra pay", (s) => plain(extra(s)), true], ["Absences", (s) => plain(s.absences), true],
          ["Government", (s) => plain(totalOf([s], ...GOVERNMENT)), true], ["Loans, other", (s) => plain(totalOf([s], "loans", "other_deductions")), true], ["Take-home", (s) => el("strong", { class: Number(s.net) < 0 && "late" }, plain(s.net)), true],
          ["", (s) => el("div", { class: "row-actions" }, iconLink("receipt", "See payslip", () => openSlip(p, s), `of ${s.name}`), editable && [iconLink("edit", "Edit pay", () => editSlip(s), `of ${s.name}`), p.payslips.length > 1 && iconLink("trash", "Take out", () => takeOut(p, s), s.name, true)])],
        ], p.payslips, "")),
        el("section", { class: "acc-block" }, el("h2", {}, "To send to the government"), note("Pay each agency before its own deadline. SSS includes the Employees' Compensation that only the school pays."), table([
          ["Agency", (g) => el("span", { class: "u-name" }, g.agency)], ["From employees", (g) => plain(g.employees), true], ["From the school", (g) => plain(g.school), true], ["Total", (g) => el("strong", {}, plain(g.total)), true],
        ], p.government, ""), el("p", { class: "acc-sumline" }, "Total to send: ", el("strong", {}, money(sent(p))))),
      ] };
  }
  async function payroll() {
    if (!openId) return payrollList();
    try { return await payrollDetail(openId); } catch (err) { if (err.status !== 404) throw err; openId = null; return payrollList(); } // someone else deleted the draft
  }

  return { employees, payroll, checkEmployee };
}
