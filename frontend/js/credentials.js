import { api, ApiError } from "./api.js";
import { lockDialog } from "./dialogs.js";
import { addPasswordEye, addRetype, NO_MATCH } from "./password-eye.js";

export const TOO_SHORT = "Use a password of at least 8 characters.";

/** An admin types a new password for someone. save(password, fail) returns true when it is saved, or calls fail(message). */
export function resetPasswordDialog(name, save) {
  const dlg = document.createElement("dialog");
  dlg.setAttribute("aria-labelledby", "np-title");
  dlg.innerHTML = `<form novalidate>
    <h2 id="np-title"></h2>
    <p class="cred-note">Type the password they want. They are signed out everywhere, and log in with the new one. Tell it to them privately.</p>
    <label>New password <input type="password" autocomplete="new-password" maxlength="256" aria-describedby="np-hint"><small class="hint" id="np-hint">At least 8 characters, not only numbers</small></label>
    <p class="form-error" role="alert"></p>
    <div class="dlg-actions"><button class="btn btn-outline" type="button" data-close>Cancel</button><button class="btn" type="submit">Reset password</button></div>
  </form>`;
  dlg.querySelector("h2").textContent = `Reset password for ${name}`;
  const input = dlg.querySelector("input"), error = dlg.querySelector(".form-error"), ok = dlg.querySelector("[type=submit]");
  const fail = (message, box = input) => { error.textContent = message; box.focus(); };
  dlg.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    if (input.value.length < 8) return fail(TOO_SHORT);
    if (input.value !== again.value) return fail(NO_MATCH, again);
    ok.disabled = true;
    if (await save(input.value, fail)) dlg.close();
    ok.disabled = false;
  });
  lockDialog(dlg);
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  addPasswordEye(input);
  const again = addRetype(input);
  dlg.showModal();
  input.focus();
}

// Shows the log in of the admin of a restored school. The API returns the password once; after this dialog closes it cannot be seen again.
export function showCredentials({ title, user, password, note }) {
  const dlg = document.createElement("dialog");
  dlg.setAttribute("aria-label", title);
  dlg.innerHTML = `<form method="dialog">
    <h2></h2>
    <p class="cred-note"></p>
    <label>Log in username <input data-f="login" readonly></label>
    <label>Temporary password <input data-f="pw" readonly class="cred-pw"></label>
    <p class="form-error" role="status"></p>
    <div class="dlg-actions"><button class="btn btn-outline" value="close">Close</button><button class="btn" type="button" data-copy>Copy both</button></div>
  </form>`;
  dlg.querySelector("h2").textContent = title;
  dlg.querySelector(".cred-note").textContent = note;
  const login = dlg.querySelector("[data-f=login]");
  const pw = dlg.querySelector("[data-f=pw]");
  const msg = dlg.querySelector(".form-error");
  login.value = user.email;
  pw.value = password;
  dlg.querySelector("[data-copy]").addEventListener("click", async () => {
    const text = `Log in username: ${user.email}\nTemporary password: ${password}`;
    try { await navigator.clipboard.writeText(text); msg.style.color = "var(--ok)"; msg.textContent = "Copied."; }
    catch { pw.select(); msg.style.color = "var(--ink-soft)"; msg.textContent = "Press Ctrl+C to copy the selected password."; }
  });
  dlg.addEventListener("cancel", (e) => e.preventDefault());
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();

}

/** The system makes a student's password and shows it once. s: a student of the school admin's or the registrar's list. */
export function studentPassword(s, done) {
  const word = s.has_password ? "Reset password" : "Give password";
  const dlg = document.createElement("dialog");
  dlg.setAttribute("aria-labelledby", "sp-title");
  dlg.innerHTML = `<form novalidate>
    <h2 id="sp-title"></h2>
    <p class="cred-note"></p>
    <p class="form-error" role="alert"></p>
    <div class="dlg-actions"><button class="btn btn-outline" type="button" data-close>Cancel</button><button class="btn" type="submit"></button></div>
  </form>`;
  dlg.querySelector("h2").textContent = `${word} ${s.has_password ? "for" : "to"} ${s.name}`;
  dlg.querySelector(".cred-note").textContent = s.has_password
    ? "The system makes a new password. The old one stops working and the student is signed out everywhere."
    : "The system makes a password so this student can log in. Check first that it is really the student who is asking.";
  const ok = dlg.querySelector("[type=submit]"), error = dlg.querySelector(".form-error");
  ok.textContent = word;
  dlg.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    ok.disabled = true;
    try {
      const { login, password } = await api("POST", `/students/${s.id}/password/`);
      dlg.close();
      showCredentials({ title: `Password for ${s.name}`, user: { email: login }, password,
        note: "Give this to the student now. It is not shown again. Ask them to change it after they log in, because others can guess it." });
      await done();
    } catch (x) {
      ok.disabled = false;
      error.textContent = x instanceof ApiError ? x.message : "Could not reach the server. Check your connection and try again.";
    }
  });
  lockDialog(dlg);
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
}
