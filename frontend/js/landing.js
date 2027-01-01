// The landing page under the hero: a student record that fills in, sample books, and each role's page. All made up, nothing is sent.
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };

/* the student record: each step writes its part, and it plays through once by itself */
const steps = [...$("steps").children], sheet = $("sheet");
function writeTo(at) {
  sheet.dataset.at = at;
  steps.forEach((s, i) => {
    s.classList.toggle("now", i === at - 1);
    s.firstElementChild.setAttribute("aria-expanded", String(i === at - 1));
  });
  for (const row of sheet.querySelectorAll("[data-from]")) {
    row.classList.toggle("in", Number(row.dataset.from) <= at);
    row.classList.toggle("new", Number(row.dataset.from) === at);
  }
}
writeTo(1);
let timer;
const stop = () => { clearInterval(timer); seen.disconnect(); };
const seen = new IntersectionObserver(([e]) => {
  if (!e.isIntersecting) return;
  seen.disconnect();
  timer = setInterval(() => { const at = Number(sheet.dataset.at) + 1; writeTo(at); if (at === steps.length) stop(); }, 1800);
}, { threshold: .6 });
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) seen.observe(sheet);
steps.forEach((s, i) => s.firstElementChild.addEventListener("click", () => { stop(); writeTo(i + 1); })); // the visitor takes over

/* the books */
const ENTRIES = [
  { name: "Tuition payment", amount: 12500 },
  { name: "Sell a PE uniform", amount: 850, stock: -1 },
  { name: "Electric bill", amount: -3200 },
  { name: "Approve payroll", amount: -18400 },
];
const money = (n) => (n < 0 ? "-" : "") + Math.abs(n).toLocaleString("en-US");
let tape;
function books(added) {
  const sum = (test) => tape.filter(test).reduce((t, e) => t + e.amount, 0);
  const got = sum((e) => e.amount > 0), spent = -sum((e) => e.amount < 0), most = Math.max(got, spent, 1);
  const stock = 24 + tape.reduce((t, e) => t + (e.stock ?? 0), 0);
  $("book-left").textContent = money(got - spent);
  $("book-in").textContent = money(got);
  $("book-out").textContent = money(spent);
  $("book-stock").textContent = stock;
  document.querySelector(".book-bar.in").style.setProperty("--w", got / most);
  document.querySelector(".book-bar.out").style.setProperty("--w", spent / most);
  $("book-tape").replaceChildren(...tape.slice(-6).reverse().map((e, i) => el("li", { className: added && !i ? "just" : "" }, el("span", { textContent: e.name }), el("b", { textContent: money(e.amount) }))));
  $("book-entries").children[1].disabled = stock < 1;
}
$("book-entries").append(...ENTRIES.map((e) => el("button", { type: "button", onclick: () => { tape.push(e); books(true); } }, el("span", { textContent: e.name }), el("span", { textContent: (e.amount > 0 ? "+" : "") + money(e.amount) }))));
const startOver = () => { tape = [ENTRIES[0], ENTRIES[0], ENTRIES[2]]; books(); };
$("book-reset").addEventListener("click", startOver);
startOver();

/* roles: [what they do, menu, title of the sample, its rows] */
const OFFICE = ["Overview", "Payment Collection", "Invoices", "Payments", "Expenses", "Payroll", "Employees", "Students", "Supplies", "Reports"];
const ROLES = {
  "School Information System": {
    "School admin": ["Runs the whole school, from opening the school year to closing it.", ["Students", "Teachers & Staff", "Academics", "Accounting & Finance", "Enrollment", "Reports", "File Management", "Settings"], "Students", [["Emma Parker", "Grade 7, active"], ["Jack Miller", "Grade 9, active"], ["Lily Carter", "Grade 4, inactive"]]],
    "Registrar": ["Reviews applications, registers walk-ins and keeps student records up to date.", ["Enrollment", "Student Records", "Teachers & Staff", "File Management"], "Waiting for review", [["Emma Parker, Grade 7", "New student"], ["Noah Reed, Grade 2", "Transferee"], ["Jack Miller, Grade 9", "Old student"]]],
    "School cashier": ["Takes payments, prints receipts, and voids one only with a reason.", ["Payment Collection", "Payment History", "Receipts", "Student Accounts", "Reports", "File Management"], "Receipt 1042", [["Tuition fee", "1,200.00"], ["PE uniform", "85.00"], ["Books", "140.00"], ["Total", "1,425.00"]]],
    "Teacher": ["Sees the classes and students assigned to them, and enters their grades.", ["My Classes", "My Students", "Grades", "Class Schedule", "File Management"], "Math, Quarter 1", [["Emma Parker", "91"], ["Jack Miller", "88"], ["Lily Carter", "95"]]],
    "Student": ["Checks subjects, grades, schedule and payments, and enrolls for the next year.", ["My Subjects", "My Grades", "Class Schedule", "My Payments", "Enrollment"], "My subjects", [["Math", "Ms. Reyes"], ["Science", "Mr. Cruz"], ["English", "Mr. Cruz"]]],
    "Parent": ["Follows every child's schedule and payments from one log in.", ["My Children", "Class Schedule", "Payments & Fees"], "My children", [["Emma Parker", "Grade 7"], ["Noah Parker", "Grade 2"]]],
  },
  "Accounting System": {
    "Accounting admin": ["Sees every peso, approves the payroll and adds the staff.", [...OFFICE, "School details"], "This month", [["Money in", "25,000.00"], ["Money out", "3,200.00"], ["Payroll", "Waiting for approval"]]],
    "Finance officer": ["Collects payments, sends invoices, records expenses and prepares the payroll.", OFFICE, "Invoices", [["Emma Parker", "Paid"], ["Jack Miller", "Partly paid"], ["Lily Carter", "Overdue"]]],
    "Student or payer": ["Reads and prints their own bills and payments, and nothing else.", ["My payments"], "My payments", [["Tuition fee", "Paid"], ["ID holder", "Paid"], ["Textbooks", "Unpaid"]]],
    "Employee": ["Opens and downloads their own payslips.", ["My payslips"], "Payslip", [["Basic pay", "Added"], ["SSS, PhilHealth, Pag-IBIG", "Taken out"], ["Tax", "Taken out"]]],
  },
};
function openDesk(product, role) {
  const [does, menu, title, rows] = ROLES[product][role];
  $("desk").classList.toggle("acc", product === "Accounting System");
  $("desk-role").textContent = role;
  $("desk-does").textContent = does;
  $("desk-title").textContent = title;
  $("desk-menu").replaceChildren(...menu.map((m) => el("li", { textContent: m })));
  $("desk-rows").replaceChildren(...rows.map(([a, b], i) => {
    const row = el("li", {}, el("span", { textContent: a }), el("b", { textContent: b }));
    row.style.setProperty("--i", i);
    return row;
  }));
}
$("who-pick").append(...Object.entries(ROLES).map(([product, roles], p) => el("fieldset", { className: p ? "acc" : "" }, el("legend", { textContent: product }),
  ...Object.keys(roles).map((role, i) => el("label", {}, el("input", { type: "radio", name: "role", checked: !p && !i, onchange: () => openDesk(product, role) }), role)))));
openDesk("School Information System", "School admin");

$("year").textContent = new Date().getFullYear();

/* the floating button: up once the visitor has scrolled down, down while they are at the top */
const jump = $("jump");
function aim() {
  const up = scrollY > innerHeight / 2;
  jump.classList.toggle("up", up);
  jump.title = up ? "Go to the top" : "Go to the bottom";
  jump.setAttribute("aria-label", jump.title);
}
addEventListener("scroll", aim, { passive: true });
jump.addEventListener("click", () => scrollTo({ top: jump.classList.contains("up") ? 0 : document.documentElement.scrollHeight })); // smooth or not is set on <html>
aim();
