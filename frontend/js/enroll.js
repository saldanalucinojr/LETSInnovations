// A school's public registration form. The school is the one named in the link; the server decides what it belongs to.
import { today } from "./time.js";
import { api, ApiError } from "./api.js";
import { buildFields, consentWords, DOCUMENTS } from "./enroll-fields.js";
import { $, el } from "./portal-kit.js";
import { addCancel, message, sendProblem, loginLink } from "./enroll-page.js";
import "./dialogs.js"; // draggable windows

const query = new URLSearchParams(location.search), slug = query.get("school") ?? "";
// ?walkin=school or ?walkin=portal: signed-in staff register a family at the office, for their own school. The value is the dashboard to return to.
const walkIn = query.has("walkin"), home = `${query.get("walkin") === "school" ? "school" : "portal"}.html#enrollment`;
const path = walkIn ? "/applications/" : `/enroll/${encodeURIComponent(slug)}/`;
const fields = buildFields("en", { login: true });
let school = "";

function drawConsent() {
  const { label, text } = consentWords(fields.inputs.birth_date.value, school);
  $("en-consent-label").textContent = label;
  $("en-consent-text").textContent = text;
}

function start() {
  document.title = `Student registration, ${school}`;
  $("en-school").textContent = school;
  $("en-fields").replaceChildren(...fields.groups);
  $("en-bring").replaceChildren(...DOCUMENTS.map((d) => el("li", {}, d)));
  fields.inputs.birth_date.max = today();
  fields.inputs.birth_date.addEventListener("input", drawConsent);
  drawConsent();
  addCancel(walkIn ? home : "index.html");
  $("en-form").hidden = false;
}

$("en-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("en-error"), button = $("en-submit"), name = $("en-consent-name"), agree = $("en-agree");
  err.textContent = fields.check() ?? "";
  if (err.textContent) return;
  if (!name.value.trim()) { err.textContent = "Enter the full name of the person who agrees to the privacy notice."; name.focus(); return; }
  if (!agree.checked) { err.textContent = "Tick the box to agree to the privacy notice."; agree.focus(); return; }
  button.disabled = true;
  button.textContent = "Sending";
  let sent;
  try {
    sent = await api("POST", path, { ...fields.get(), consent: true, consent_name: name.value.trim(), website: $("en-website").value });
  } catch (x) {
    button.disabled = false;
    button.textContent = "Send registration";
    err.textContent = sendProblem(x);
    if (x instanceof ApiError) fields.point(Object.keys(x.body ?? {})[0]);
    return;
  }
  const number = sent.transaction_no, copied = el("span", { role: "status" });
  const copy = el("button", { class: "btn btn-outline", type: "button", onclick: async () => {
    try { await navigator.clipboard.writeText(number); copied.textContent = "Number copied"; }
    catch { copied.textContent = "Could not copy. Write the number down."; }
  } }, "Copy number");
  message("Registration sent",
    el("dl", { class: "en-slip" }, el("dt", {}, "Enrollment Transaction No."), el("dd", { class: "en-number" }, number),
      el("dt", {}, "Student"), el("dd", {}, [fields.inputs.first_name.value, fields.inputs.last_name.value].join(" ")), el("dt", {}, "School"), el("dd", {}, school)),
    el("p", { class: "en-copy" }, walkIn ? el("a", { class: "btn", href: home }, "Back to Enrollment") : loginLink(), copy, copied),
    walkIn ? "Write the number down for the family. The registration now waits for review under Online applications." : "Take a screenshot or write the number down. Give it to the school admin or registrar so they can find your registration.",
    `Once ${school} approves, the student logs in with ${fields.inputs.lrn.value.trim() ? `their LRN, ${fields.inputs.lrn.value.trim()},` : `the number ${number}`} and the password you typed. Remember both.${fields.inputs.lrn.value.trim() ? "" : " When the school adds the LRN, the LRN replaces that number."}`,
    `${school} will check the details and contact you at the numbers you gave.`, "Bring these documents when the school asks for them:", el("ul", {}, ...DOCUMENTS.map((d) => el("li", {}, d))));
});

(async () => {
  if (walkIn) {
    try { school = (await api("GET", "/applications/link/")).school; }
    catch (x) {
      if (x instanceof ApiError && x.status === 401) return message("Sign in first", "Only the school admin and the registrar can register a walk-in.", el("p", {}, el("a", { class: "btn", href: "index.html" }, "Go to sign in")));
      return x instanceof ApiError && x.status === 403 ? message("This page is for the school admin and the registrar", "Families use the school's registration link instead.") : message("The form could not load", "Check your connection, then reload this page.");
    }
    return start();
  }
  if (!/^[\w-]+$/.test(slug)) return message("This link is not complete", "Ask your school for its registration link, then open it again.");
  let info;
  try { info = await api("GET", path); }
  catch (x) {
    return x instanceof ApiError && x.status === 404
      ? message("No school uses this link", "Check the link, or ask your school to send it again.")
      : message("The form could not load", "Check your connection, then reload this page.");
  }
  school = info.school;
  if (!info.open) return message(`${school} is not taking online registrations`, "Contact the school to ask how to enroll.");
  start();
})();
