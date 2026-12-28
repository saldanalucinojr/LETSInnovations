// An old student registers for a higher grade level from their own dashboard. The API finds the student from who is signed in,
// and keeps the name and the other locked fields as the school has them, whatever this page sends.
import { api, ApiError } from "./api.js";
import { buildFields, consentWords, DOCUMENTS } from "./enroll-fields.js";
import { el, when } from "./portal-kit.js";

const NAME = ["last_name", "first_name", "middle_name", "name_extension"];
const card = (title, ...text) => el("section", { class: "panel soon-card" }, el("h2", {}, title), ...text.map((t) => el("p", {}, t)));

/** school: its name. redraw: called after sending, to show the new state. Resolves to the nodes of the page. */
export async function returningView(school, redraw) {
  let info;
  try { info = await api("GET", "/portal/student/enrollment/"); }
  catch (e) { return [card("Enrollment could not load", e instanceof ApiError ? e.message : "Check your connection, then reload this page.")]; }
  const { last } = info;
  if (last?.status === "Pending") {
    return [el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, "Registration sent")),
      el("dl", { class: "en-slip" }, el("dt", {}, "Enrollment Transaction No."), el("dd", { class: "en-number" }, last.transaction_no), el("dt", {}, "Grade level to enter"), el("dd", {}, last.grade), el("dt", {}, "Sent"), el("dd", {}, when(last.created_at))),
      el("p", {}, `${school} is checking it. When it is approved, your grade level changes here and your log in stays the same.`),
      el("p", {}, "Bring these documents when the school asks for them:"), el("ul", {}, ...DOCUMENTS.map((d) => el("li", {}, d))))];
  }
  if (!info.grade) return [card("You have no grade level on record", "Ask your school office to set your current grade level. Then you can register here.")];
  if (!info.grades.length) return [card(`${info.grade} is the last grade level`, "There is no higher grade level to register for.")];
  if (!info.open) return [card("Enrollment is closed", `${school} is not taking registrations now. This page opens when the school does.`)];

  const fields = buildFields("er"), { inputs } = fields;
  inputs.grade.replaceChildren(el("option", { value: "" }, "Choose"), ...info.grades.map((g) => el("option", { value: g }, g)));
  fields.set(info.record);
  for (const name of [...NAME, "kind", ...info.locked]) {
    const input = inputs[name];
    input.required = false;
    if (input.tagName === "SELECT") input.disabled = true; else input.readOnly = true;
    if (!input.value) input.closest("label").hidden = true; // the school has none on record
  }
  const consentLabel = el("span"), consentText = el("span"), consentName = el("input", { id: "er-consent-name", required: true, maxlength: 150, autocomplete: "off" }), agree = el("input", { type: "checkbox", id: "er-agree", required: true });
  const drawConsent = () => { const w = consentWords(inputs.birth_date.value, school); consentLabel.textContent = w.label; consentText.textContent = w.text; };
  inputs.birth_date.addEventListener("input", drawConsent);
  drawConsent();
  const error = el("p", { class: "form-error", role: "alert" }), send = el("button", { class: "btn", type: "submit" }, "Send registration");

  const form = el("form", { class: "er-form", novalidate: true, onsubmit: async (e) => {
    e.preventDefault();
    error.textContent = fields.check() ?? "";
    if (error.textContent) return;
    if (!consentName.value.trim()) { error.textContent = "Enter the full name of the person who agrees to the privacy notice."; consentName.focus(); return; }
    if (!agree.checked) { error.textContent = "Tick the box to agree to the privacy notice."; agree.focus(); return; }
    send.disabled = true;
    send.textContent = "Sending";
    try { await api("POST", "/portal/student/enrollment/", { ...fields.get(), consent: true, consent_name: consentName.value.trim() }); }
    catch (x) {
      send.disabled = false;
      send.textContent = "Send registration";
      error.textContent = x instanceof ApiError ? x.message : "The form was not sent. Check your connection and try again.";
      if (x instanceof ApiError) fields.point(Object.keys(x.body ?? {})[0]);
      return;
    }
    await redraw();
    scrollTo(0, 0);
  } }, ...fields.groups,
    el("fieldset", { class: "ef-group" }, el("legend", {}, "Privacy"),
      el("p", {}, "Read the ", el("a", { href: "terms.html#privacy", target: "_blank", rel: "noopener" }, "privacy notice"), " (opens in a new tab) before you agree."),
      el("div", { class: "ef-grid" }, el("label", { class: "wide", for: "er-consent-name" }, consentLabel, consentName)),
      el("label", { class: "en-agree" }, agree, consentText)),
    error, send);
  return [
    last?.status === "Rejected" ? el("p", { class: "notice er-notice", role: "status" }, `The school did not accept your registration for ${last.grade}. Ask the school office why. You can send a new one.`) : "",
    el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, `Register for the next grade level`), el("span", { class: "panel-note" }, `Now in ${info.grade}`)),
      el("p", {}, `Choose your new grade level, check your details, then send. If your name, LRN or birth date is wrong, tell the school office.`), form)];
}
