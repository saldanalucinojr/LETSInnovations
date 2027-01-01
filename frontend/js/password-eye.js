// Puts a show/hide eye button inside every password field on the page.
const EYE = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3l18 18M10.6 5.1A10.5 10.5 0 0112 5c6.4 0 10 7 10 7a17 17 0 01-3.2 4.1M6.5 6.6C3.7 8.4 2 12 2 12s3.6 7 10 7c1.7 0 3.2-.4 4.5-1M9.9 9.9a3 3 0 004.2 4.2"/></svg>';

export function addPasswordEye(input) {
  if (input.closest(".pw-field")) return;
  const wrap = document.createElement("span");
  wrap.className = "pw-field";
  input.before(wrap);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "pw-eye";
  button.innerHTML = EYE;
  const set = (show) => {
    input.type = show ? "text" : "password";
    button.innerHTML = show ? EYE_OFF : EYE;
    button.setAttribute("aria-pressed", String(show));
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
  };
  button.addEventListener("click", () => { set(input.type === "password"); input.focus(); });
  wrap.append(input, button);
  set(false);
}

export const NO_MATCH = "The two passwords do not match. Type the same password in both boxes.";

/** Adds a second box under a password field, so a typing mistake is caught before it is saved. It has no name, so it is never sent. Returns the second box. */
export function addRetype(input) {
  const label = document.createElement("label"), again = document.createElement("input");
  Object.assign(again, { type: "password", autocomplete: "new-password", maxLength: 256 });
  label.append("Type the password again", again);
  input.closest("label").after(label);
  addPasswordEye(again);
  // Forms the browser checks stop here. The others compare the two values themselves.
  const check = () => again.setCustomValidity(again.value === input.value ? "" : NO_MATCH);
  for (const i of [input, again]) i.addEventListener("input", check);
  return again;
}

document.querySelectorAll('input[type="password"]').forEach(addPasswordEye);
