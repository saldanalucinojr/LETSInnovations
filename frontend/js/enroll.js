// A school's public registration form. The school is the one named in the link; the server decides what it belongs to.
import { today } from "./time.js";
import { api, ApiError } from "./api.js";
import { buildFields, DOCUMENTS } from "./enroll-fields.js";
import { $, el } from "./portal-kit.js";

const query = new URLSearchParams(location.search), slug = query.get("school") ?? "";
// ?walkin=school or ?walkin=portal: signed-in staff register a family at the office, for their own school. The value is the dashboard to return to.
const walkIn = query.has("walkin"), home = `${query.get("walkin") === "school" ? "school" : "portal"}.html#enrollment`;
const path = walkIn ? "/applications/" : `/enroll/${encodeURIComponent(slug)}/`;
const fields = buildFields("en");
let school = "";

const message = (title, ...text) => {
  $("enroll").replaceChildren(el("section", { class: "en-message", tabindex: "-1" }, el("h1", {}, title), ...text.map((t) => (typeof t === "string" ? el("p", {}, t) : t))));
  $("enroll").firstChild.focus();
};

function isMinor() {
  const born = fields.inputs.birth_date.value;
  if (!born) return true;
  const [y, m, d] = born.split("-").map(Number), now = new Date(`${today()}T00:00`);
  return now.getFullYear() - y - (now.getMonth() + 1 < m || (now.getMonth() + 1 === m && now.getDate() < d) ? 1 : 0) < 18;
}
function drawConsent() {
  const minor = isMinor();
  $("en-consent-label").textContent = minor ? "Full name of the parent or guardian who agrees" : "Your full name";
  $("en-consent-text").textContent = minor
    ? `I am the student's parent or guardian. I agree that ${school} may collect and use the information in this form to process this registration.`
    : `I agree that ${school} may collect and use the information in this form to process my registration.`;
}

// Asked only when something was typed. Built here so it looks like the rest of the site, not like the browser's own box.
function confirmLeave(leave) {
  const stay = el("button", { class: "btn btn-outline", type: "button", autofocus: true, onclick: () => dialog.close() }, "Keep filling in");
  const dialog = el("dialog", { class: "en-leave", "aria-labelledby": "en-leave-title", onclose: () => dialog.remove() }, el("form", { method: "dialog" },
    el("h2", { id: "en-leave-title" }, "Leave this registration?"),
    el("p", {}, "You have not sent it yet. The details you typed will be lost."),
    el("div", { class: "dlg-actions" }, stay, el("button", { class: "btn btn-danger", type: "button", onclick: () => { dialog.close(); leave(); } }, "Leave and discard"))));
  document.body.append(dialog);
  dialog.showModal();
}

// The form can be given up: back to the page the person came from. Opened directly, staff go to Enrollment and families to the home page.
function addCancel() {
  let typed = false;
  $("en-form").addEventListener("input", () => { typed = true; });
  const leave = () => { if (history.length > 1) history.back(); else location.assign(walkIn ? home : "index.html"); };
  const cancel = el("button", { class: "btn btn-outline", type: "button", onclick: () => (typed ? confirmLeave(leave) : leave()) }, "Cancel");
  const submit = $("en-submit"), actions = el("div", { class: "en-actions" });
  submit.replaceWith(actions);
  actions.append(submit, cancel);
}

function start() {
  document.title = `Student registration, ${school}`;
  $("en-school").textContent = school;
  $("en-fields").replaceChildren(...fields.groups);
  $("en-bring").replaceChildren(...DOCUMENTS.map((d) => el("li", {}, d)));
  fields.inputs.birth_date.max = today();
  fields.inputs.birth_date.addEventListener("input", drawConsent);
  drawConsent();
  addCancel();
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
    if (x instanceof ApiError && x.status === 429) err.textContent = "Too many forms were sent from this network. Wait an hour, then try again.";
    else err.textContent = x instanceof ApiError ? x.message : "The form was not sent. Check your connection and try again.";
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
    el("p", { class: "en-copy" }, walkIn ? el("a", { class: "btn", href: home }, "Back to Enrollment") : "", copy, copied),
    walkIn ? "Write the number down for the family. The registration now waits for review under Online applications." : "Take a screenshot or write the number down. Give it to the school admin or registrar so they can find your registration.",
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
