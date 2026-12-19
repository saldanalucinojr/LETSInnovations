import { api, ApiError } from "./api.js";
const $ = (id) => document.getElementById(id);
const money = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmt = (cents) => money.format(cents / 100);
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

// ---- Payment entry: debit (cash) always equals credit (tuition + uniform), worked in whole cents ----
let receiptNo = 1042;
let current = null; // { tuition, uniform, total } in cents, or null when the inputs are invalid
const posted = [];

function cents(id) { const v = parseFloat($(id).value); return v >= 0 ? Math.round(v * 100) : NaN; }

function renderPayment() {
  const tuition = $("tuition").value === "" ? 0 : cents("tuition");
  const uniform = $("uniform").value === "" ? 0 : cents("uniform");
  const result = $("result");
  current = null;
  if (tuition >= 0 && uniform >= 0 && tuition + uniform > 0) current = { tuition, uniform, total: tuition + uniform };
  $("post").disabled = !current;
  ["d-cash", "c-tuition", "c-uniform", "t-debit", "t-credit", "i-tuition", "i-uniform", "i-total"].forEach((id) => ($(id).textContent = ""));
  $("i-student").textContent = $("student").value.trim() || "Not entered";
  if (!current) {
    result.textContent = "Enter at least one amount above 0.";
    result.classList.add("warn");
    return;
  }
  $("d-cash").textContent = $("t-debit").textContent = $("t-credit").textContent = $("i-total").textContent = fmt(current.total);
  $("c-tuition").textContent = $("i-tuition").textContent = fmt(current.tuition);
  $("c-uniform").textContent = $("i-uniform").textContent = fmt(current.uniform);
  result.textContent = "Debits equal credits. This entry balances.";
  result.classList.remove("warn");
}

function renderLedger() {
  const n = posted.length;
  $("posted-count").textContent = `${n} posted`;
  $("accounts-tab").textContent = n ? `Accounts copy (${n})` : "Accounts copy";
  $("ledger-empty").hidden = n > 0;
  $("ledger").hidden = n === 0;
  const total = posted.reduce((sum, p) => sum + p.total, 0);
  // Rows are built with textContent so a student name can never inject markup.
  // Show the five latest entries; totals cover all of them.
  $("ledger-rows").replaceChildren(...posted.slice(-5).map((p) => {
    const tr = document.createElement("tr");
    [`${p.no} ${p.student}`, fmt(p.total), fmt(p.total)].forEach((text) => { const td = document.createElement("td"); td.textContent = text; tr.append(td); });
    return tr;
  }));
  $("l-debit").textContent = $("l-credit").textContent = fmt(total);
}

$("sale").addEventListener("input", renderPayment);
$("sale").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!current) return;
  const no = receiptNo++;
  posted.push({ no, student: $("student").value.trim() || "Student not entered", total: current.total });
  document.querySelectorAll(".inv-no").forEach((el) => (el.textContent = receiptNo));
  renderLedger();
  renderPayment();
  $("result").textContent = `Receipt ${no} posted to the accounts copy.`;
  const stamp = $("stamp");
  stamp.classList.remove("show");
  void stamp.offsetWidth; // restart the animation
  stamp.classList.add("show");
});

// ---- Slip stack: select a copy's edge to bring it to the front ----
const slips = [...document.querySelectorAll(".slip")];
let order = slips.map((s) => s.dataset.copy);
function layout() {
  slips.forEach((s) => {
    const pos = order.indexOf(s.dataset.copy);
    s.dataset.pos = pos;
    s.querySelector(".slip-body").inert = pos !== 0;
    const tab = s.querySelector(".tab");
    tab.disabled = pos === 0;
    tab.setAttribute("aria-label", pos === 0 ? `${tab.textContent} (showing)` : `Show ${tab.textContent}`);
  });
}
document.querySelectorAll(".tab").forEach((tab) =>
  tab.addEventListener("click", () => {
    order = [tab.dataset.show, ...order.filter((c) => c !== tab.dataset.show)];
    layout();
  })
);
// The copies fan out the first time the stack scrolls into view.
new IntersectionObserver((entries, obs) => {
  if (entries.some((e) => e.isIntersecting)) { $("stack").classList.remove("pre"); obs.disconnect(); }
}, { threshold: 0.4 }).observe($("stack"));

// ---- Log in dialog ----
const dialog = $("login");
const status = $("login-status");
document.querySelectorAll("[data-open-login]").forEach((b) => b.addEventListener("click", () => dialog.showModal()));
dialog.querySelector("[data-close-login]").addEventListener("click", () => dialog.close());
// A click on the backdrop lands on the dialog element itself.
dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
dialog.addEventListener("close", () => { status.textContent = ""; });
$("show-pw").addEventListener("change", (e) => { $("password").type = e.target.checked ? "text" : "password"; });
$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  status.style.color = "inherit";
  status.textContent = "Signing in…";
  try {
    const me = await api("POST", "/auth/login/", { email: $("email").value.trim(), password: $("password").value });
    if (me.must_change_password) { location.href = "change-password.html"; return; }
    location.href = me.is_super_admin ? "admin.html" : me.role === "Cashier" ? "cashier.html" : "school.html";
  } catch (err) {
    status.style.color = "#b3261e";
    status.textContent = err instanceof ApiError ? err.message : "Could not reach the server. Check your connection and try again.";
  }
});

layout();
renderPayment();
renderLedger();
