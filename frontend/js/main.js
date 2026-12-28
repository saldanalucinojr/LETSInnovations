import { api, ApiError } from "./api.js";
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
function resetSignup() {
  $("signup-status").textContent = "";
  $("signup-form").reset();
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
$("signup-form").addEventListener("reset", () => setTimeout(showStrength)); // values clear after the event

$("signup-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const say = $("signup-status");
  if ($("su-password").value !== $("su-password2").value) {
    say.className = "status";
    say.textContent = "The two passwords do not match. Type the same password in both boxes.";
    $("su-password2").focus();
    return;
  }
  say.className = "status ok";
  say.textContent = "Sending your application…";
  try {
    await api("POST", "/auth/signup/", { first_name: $("su-first").value.trim(), middle_name: $("su-middle").value.trim(), last_name: $("su-last").value.trim(), school_name: $("su-school").value.trim(), school_email: $("su-school-email").value.trim(), school_phone: $("su-phone").value.trim(), email: $("su-email").value.trim(), password: $("su-password").value });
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
