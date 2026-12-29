import { api, ApiError } from "./api.js";
import { addressSuggestions } from "./address.js";
import "./password-eye.js";
import "./dialogs.js"; // draggable windows
import { strength } from "./strength.js";
import { homeFor } from "./home.js";
import { hideLoader, showLoader } from "./loader.js";
const $ = (id) => document.getElementById(id);
const money = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmt = (cents) => money.format(cents / 100);

// Phones ignore Gmail's web compose link; mailto opens their mail app instead.
if (matchMedia("(pointer: coarse)").matches) $("contact-mail").href = "mailto:saldanalucinojr@gmail.com";

// ---- Cashier counter demo: money is worked in whole cents ----
let receiptNo = 1042;
let justPosted = false; // the receipt on screen is posted; the next tap starts a new one
let collected = 0;
let count = 0;
const counter = $("counter");
const picked = () => [...counter.querySelectorAll('input[name="item"]:checked')];

function render() {
  const items = picked();
  const total = items.reduce((sum, i) => sum + Number(i.dataset.cents), 0);
  $("r-no").textContent = justPosted ? receiptNo - 1 : receiptNo;
  $("r-student").textContent = counter.querySelector('input[name="student"]:checked').value;
  // Built with textContent, never innerHTML.
  $("r-lines").replaceChildren(...items.map((i) => {
    const li = document.createElement("li");
    const name = document.createElement("span");
    const amount = document.createElement("span");
    name.textContent = i.value;
    amount.textContent = fmt(Number(i.dataset.cents));
    li.append(name, amount);
    return li;
  }));
  $("r-none").hidden = items.length > 0;
  $("r-total").textContent = fmt(total);
  $("receipt").classList.toggle("done", justPosted);
  $("post").disabled = !items.length || justPosted;
  $("post").textContent = justPosted ? "Posted" : "Post payment";
  $("today-total").textContent = fmt(collected);
  $("today").textContent = count ? `From ${count} ${count === 1 ? "receipt" : "receipts"}.` : "Nothing posted yet today.";
}

counter.addEventListener("change", (e) => {
  if (justPosted) {
    // Starting the next payment: keep only the item just tapped.
    justPosted = false;
    picked().forEach((i) => { if (i !== e.target) i.checked = false; });
  }
  render();
});
counter.addEventListener("submit", (e) => {
  e.preventDefault();
  const items = picked();
  if (!items.length || justPosted) return;
  collected += items.reduce((sum, i) => sum + Number(i.dataset.cents), 0);
  count++;
  receiptNo++;
  justPosted = true;
  render();
  const receipt = $("receipt");
  receipt.classList.remove("print");
  void receipt.offsetWidth; // restart the animation
  receipt.classList.add("print");
});
render();

// ---- Log in / Create account dialog ----
const dialog = $("login");
const status = $("login-status");
const tabs = { login: $("tab-login"), signup: $("tab-signup") };
const NO_SERVER = "Could not reach the server. Check your connection and try again.";
function showTab(name) {
  const registering = name === "signup";
  $("auth-headline").textContent = registering ? "Watch your school take shape" : "Your whole school, on one record";
  $("auth-lead").textContent = registering ? "What you type appears on your dashboard." : "Staff, students and parents each log in to their own dashboard.";
  for (const [key, tab] of Object.entries(tabs)) {
    const on = key === name;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    $(`panel-${key}`).hidden = !on;
  }
}
Object.entries(tabs).forEach(([key, tab]) => tab.addEventListener("click", () => showTab(key)));
$("tabs").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
  const next = e.key === "ArrowRight" ? "signup" : "login";
  showTab(next);
  tabs[next].focus();
});
document.querySelectorAll("[data-open-login]").forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); showTab(b.dataset.openLogin || "login"); dialog.showModal(); }));
dialog.querySelector("[data-close-login]").addEventListener("click", () => dialog.close());
// The form stays open until the close button is used: no Escape key, no click outside.
dialog.addEventListener("cancel", (e) => e.preventDefault());
// Registering is three steps of one form: the school, the account, then a last look before sending.
const steps = [...$("signup-form").querySelectorAll("[data-step]")];
let step = 0;
const adminName = () => [$("su-first").value.trim(), $("su-last").value.trim()].filter(Boolean).join(" ");
function paintCard() {
  $("mini-school").textContent = $("su-school").value.trim() || "Your school";
  $("mini-admin").textContent = adminName() || "Your name appears here";
}
function goStep(n) {
  step = n;
  steps.forEach((s, i) => { s.hidden = i !== n; });
  [...$("su-steps").children].forEach((li, i) => {
    li.className = i < n ? "done" : "";
    if (i === n) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });
  if (n === 2) {
    $("su-review").replaceChildren(...[["School", $("su-school").value], ["TIN No.", $("su-tin").value], ["Address", ["su-address", "su-barangay", "su-city", "su-province"].map((id) => $(id).value.trim()).filter(Boolean).join(", ")], ["School email", $("su-school-email").value], ["Telephone number", $("su-phone").value], ["School admin", adminName()], ["Log in with", $("su-email").value]].flatMap(([label, value]) => {
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = label;
      dd.textContent = value.trim();
      return [dt, dd];
    }));
  }
}
/** Show the step and put the cursor in it. */
function openStep(n) {
  $("signup-status").textContent = "";
  goStep(n);
  (steps[n].querySelector("input") ?? steps[n]).focus();
}
$("signup-form").addEventListener("input", paintCard);

// A Philippine landline: 02 and 8 digits in Metro Manila, the first naming the carrier; elsewhere a 3-digit area code and 7 digits.
const CARRIERS = { 3: "Bayantel", 5: "Eastern", 6: "ABS-CBN Convergence", 7: "Globe", 8: "PLDT" };
const PHONE_HELP = "Landline with area code: (02) 8 digits in Metro Manila, or (0XX) 7 digits in the provinces.";
function checkPhone() {
  const typed = $("su-phone").value.trim();
  const digits = typed.replace(/[ ()-]/g, "").replace(/^\+63/, "0");
  const ok = /^0(2\d{8}|[3-8]\d{8})$/.test(digits);
  $("su-phone").setCustomValidity(!typed || ok ? "" : PHONE_HELP);
  const carrier = digits.startsWith("02") && CARRIERS[digits[2]];
  $("su-phone-hint").textContent = !ok ? PHONE_HELP : carrier ? `Metro Manila, ${carrier}` : digits.startsWith("02") ? "Metro Manila" : `Provincial, area code ${digits.slice(0, 3)}`;
}
addressSuggestions($("su-address"), { barangay: $("su-barangay"), city: $("su-city"), province: $("su-province") });
$("su-phone").addEventListener("input", checkPhone);
checkPhone();
$("signup-form").querySelectorAll("[data-back]").forEach((b) => b.addEventListener("click", () => openStep(Number(b.dataset.back))));
function resetSignup() {
  $("signup-status").textContent = "";
  $("signup-form").reset();
  goStep(0);
  $("signup-form").hidden = $("signup-intro").hidden = false;
  $("signup-done").hidden = true;
}
dialog.addEventListener("close", () => { status.textContent = ""; resetSignup(); showTab("login"); });
$("forgot").addEventListener("click", () => {
  const open = $("forgot-note").hidden;
  $("forgot-note").hidden = !open;
  $("forgot").setAttribute("aria-expanded", String(open));
});

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  status.textContent = "";
  showLoader("Signing you in");
  try {
    const me = await api("POST", "/auth/login/", { email: $("email").value.trim(), password: $("password").value });
    if (me.must_change_password) { location.href = "change-password.html"; return; }
    location.href = homeFor(me);
  } catch (err) {
    hideLoader();
    status.className = "status";
    status.textContent = err instanceof ApiError ? err.message : NO_SERVER;
  }
});

function showStrength() {
  const level = strength($("su-password").value);
  $("su-health").dataset.level = $("su-pw-level").value = level;
}
$("su-password").addEventListener("input", showStrength);
$("signup-form").addEventListener("reset", () => setTimeout(() => { showStrength(); paintCard(); checkPhone(); })); // values clear after the event

$("signup-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const say = $("signup-status");
  // Only the step on screen is checked; the earlier ones passed to get here.
  if (![...steps[step].querySelectorAll("input")].every((i) => i.reportValidity())) return;
  if (step === 1 && $("su-password").value !== $("su-password2").value) {
    say.className = "status";
    say.textContent = "The two passwords do not match. Type the same password in both boxes.";
    $("su-password2").focus();
    return;
  }
  if (step < 2) return openStep(step + 1);
  say.className = "status ok";
  say.textContent = "Sending your application…";
  try {
    await api("POST", "/auth/signup/", { first_name: $("su-first").value.trim(), middle_name: $("su-middle").value.trim(), last_name: $("su-last").value.trim(), school_name: $("su-school").value.trim(), school_email: $("su-school-email").value.trim(), school_phone: $("su-phone").value.trim(), school_tin: $("su-tin").value.trim(), school_address: $("su-address").value.trim(), school_barangay: $("su-barangay").value.trim(), school_city: $("su-city").value.trim(), school_province: $("su-province").value.trim(), email: $("su-email").value.trim(), password: $("su-password").value });
    $("signup-form").hidden = $("signup-intro").hidden = true;
    $("signup-done").hidden = false;
    $("signup-form").reset();
    say.textContent = "";
    $("back-to-login").focus();
  } catch (err) {
    say.className = "status";
    say.textContent = err instanceof ApiError ? (err.status === 429 ? "Too many applications from this device. Try again in an hour." : err.message) : NO_SERVER;
  }
});
$("back-to-login").addEventListener("click", () => { resetSignup(); showTab("login"); $("email").focus(); });

/* light / dark: the same saved choice the dashboards use */
const root = document.documentElement, toggle = $("theme-toggle");
const labelTheme = () => toggle.setAttribute("aria-label", root.dataset.theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
toggle.addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("lets-theme", root.dataset.theme);
  labelTheme();
});
labelTheme();
