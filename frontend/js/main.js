import { api, ApiError } from "./api.js";
import "./password-eye.js";
import "./dialogs.js"; // draggable windows
import { strength } from "./strength.js";
import { homeFor } from "./home.js";
import { hideLoader, showLoader } from "./loader.js";
import "./theme.js";
const $ = (id) => document.getElementById(id);

// Phones ignore Gmail's web compose link; mailto opens their mail app instead.
if (matchMedia("(pointer: coarse)").matches) $("contact-mail").href = "mailto:saldanalucinojr@gmail.com";

// ---- One window, two forms: Log in, or Register for one of the two systems ----
const dialog = $("login");
const status = $("login-status");
const NO_SERVER = "Could not reach the server. Check your connection and try again.";
// Both systems share the registration form. data-acc holds the accounting wording, data-for marks what only one of them shows.
let product = "SIS";
const accounting = () => product === "Accounting";
function setProduct(name) {
  product = name;
  for (const n of dialog.querySelectorAll("[data-acc]")) { n.dataset.sis ??= n.textContent; n.textContent = accounting() ? n.dataset.acc : n.dataset.sis; }
  for (const n of dialog.querySelectorAll("[data-for]")) n.hidden = n.dataset.for !== product;
  paintCard();
}
function showForm(name) {
  const registering = name === "signup";
  $("auth-ads").hidden = registering;
  $("auth-mine").hidden = !registering;
  $("panel-login").hidden = registering;
  $("panel-signup").hidden = !registering;
  dialog.setAttribute("aria-label", registering ? "Register your school" : "Log in");
}
// The demo: a private sample school, no registration. The server makes it and logs the visitor in.
document.querySelectorAll("[data-demo]").forEach((b) => b.addEventListener("click", async () => {
  const say = b.closest("li, .start-side").querySelector(".demo-say");
  say.textContent = "";
  showLoader("Opening your demo school");
  try {
    await api("POST", "/auth/demo/", { role: b.dataset.demo });
    location.href = "accounting.html";
  } catch (err) {
    hideLoader();
    say.textContent = err.status === 429 ? "Too many demos from here. Try again in an hour." : err.status === 409 ? err.message : "The demo did not open. Try again.";
  }
}));
document.querySelectorAll("[data-open-login]").forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); setProduct(b.dataset.product ?? "SIS"); showForm(b.dataset.openLogin || "login"); dialog.showModal(); }));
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
// The school email and product a code was sent for. Changing either asks for a new code.
let codeFor = "";
const codeKey = () => `${product}|${$("su-school-email").value.trim().toLowerCase()}`;
/** Shows the typed digits in their boxes and marks the one the next digit goes in. */
function drawCode() {
  const typed = $("su-code").value;
  [...$("su-code-boxes").children].forEach((box, i) => {
    box.textContent = typed[i] ?? "";
    box.classList.toggle("now", i === Math.min(typed.length, 5));
  });
}
// "368 939" pasted from an email is taken as 368939.
$("su-code").addEventListener("input", (e) => { e.target.value = e.target.value.replace(/\D/g, "").slice(0, 6); drawCode(); });
// Typing always adds at the end, which is the box marked.
for (const type of ["focus", "click", "keyup"]) $("su-code").addEventListener(type, (e) => e.target.setSelectionRange(6, 6));
function paintCode() {
  const sent = codeFor === codeKey();
  $("su-code-box").hidden = !sent;
  $("su-code").required = sent;
  if (!sent) $("su-code").value = "";
  drawCode();
  $("su-code-to").textContent = $("su-school-email").value.trim();
  $("su-send").textContent = !sent ? "Send code to school email" : accounting() ? "Create account" : "Send application";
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
    paintCode();
    $("su-review").replaceChildren(...[["Registering for", accounting() ? "Accounting System" : "School Information System"], ["School", $("su-school").value], ["TIN No.", $("su-tin").value], ["Address", ["su-address", "su-barangay", "su-city", "su-province"].map((id) => $(id).value.trim()).filter(Boolean).join(", ")], ["School email", $("su-school-email").value], ["Telephone number", $("su-phone").value], [accounting() ? "Accounting admin" : "School admin", adminName()], ["Log in with", $("su-email").value]].flatMap(([label, value]) => {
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
$("su-phone").addEventListener("input", checkPhone);
checkPhone();
$("signup-form").querySelectorAll("[data-back]").forEach((b) => b.addEventListener("click", () => openStep(Number(b.dataset.back))));
function resetSignup() {
  codeFor = "";
  $("signup-status").textContent = "";
  $("signup-form").reset();
  goStep(0);
  $("signup-form").hidden = $("signup-intro").hidden = false;
  $("signup-done").hidden = true;
}
dialog.addEventListener("close", () => { status.textContent = ""; loginCube.classList.remove("wrong"); resetSignup(); }); // opening picks the form
$("forgot").addEventListener("click", () => {
  const open = $("forgot-note").hidden;
  $("forgot-note").hidden = !open;
  $("forgot").setAttribute("aria-expanded", String(open));
});

// The cube powers up as the form is filled: L and E with the email, T and S with the password.
// It turns to follow the typing, and flashes red when the log in is refused.
const loginCube = $("login-cube");
function powerCube() {
  const name = $("email").value.trim().length, pass = $("password").value.length;
  const lit = (n) => Math.min(2, Math.ceil(n / 3)); // one letter on the first character, both from the fourth
  loginCube.dataset.lit = lit(name) + lit(pass);
  $("login-form").classList.toggle("ready", name > 0 && pass > 0);
  const onPassword = document.activeElement === $("password");
  loginCube.style.setProperty("--turn", `${(onPassword ? 90 : 0) + Math.min(onPassword ? pass : name, 20) * 2}deg`);
}
$("login-form").addEventListener("input", () => { loginCube.classList.remove("wrong"); powerCube(); });
$("login-form").addEventListener("focusin", powerCube);
$("login-form").addEventListener("change", powerCube); // a password manager filling the boxes

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  status.textContent = "";
  showLoader("Signing you in");
  try {
    const me = await api("POST", "/auth/login/", { email: $("email").value.trim(), password: $("password").value });
    location.href = homeFor(me);
  } catch (err) {
    hideLoader();
    loginCube.classList.add("wrong");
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
  await sendSignup(codeFor === codeKey() ? $("su-code").value.trim() : "");
});
$("su-again").addEventListener("click", () => sendSignup(""));

/** Without a code the server emails one; with it, the account or application is made. */
async function sendSignup(emailCode) {
  const say = $("signup-status"), key = codeKey();
  say.className = "status ok";
  say.textContent = !emailCode ? "Sending the code…" : accounting() ? "Creating your account…" : "Sending your application…";
  $("su-send").disabled = $("su-again").disabled = true;
  try {
    const answer = await api("POST", "/auth/signup/", { email_code: emailCode, product, first_name: $("su-first").value.trim(), middle_name: $("su-middle").value.trim(), last_name: $("su-last").value.trim(), school_name: $("su-school").value.trim(), school_email: $("su-school-email").value.trim(), school_phone: $("su-phone").value.trim(), school_tin: $("su-tin").value.trim(), school_address: $("su-address").value.trim(), school_barangay: $("su-barangay").value.trim(), school_city: $("su-city").value.trim(), school_province: $("su-province").value.trim(), email: $("su-email").value.trim(), password: $("su-password").value });
    if (answer?.code_sent) {
      codeFor = key;
      paintCode();
      say.textContent = answer.detail;
      $("su-code").value = "";
      drawCode();
      $("su-code").focus();
      return;
    }
    $("signup-form").hidden = $("signup-intro").hidden = true;
    $("signup-done").hidden = false;
    $("signup-form").reset();
    say.textContent = "";
    $("back-to-login").focus();
  } catch (err) {
    say.className = "status";
    say.textContent = err instanceof ApiError ? err.message : NO_SERVER;
  } finally {
    $("su-send").disabled = $("su-again").disabled = false;
  }
}
$("back-to-login").addEventListener("click", () => { resetSignup(); showForm("login"); $("email").focus(); });

// The demo's "Get yours now!" lands here.
if (location.hash === "#register-accounting") document.querySelector('.badge[data-product="Accounting"]').click();
