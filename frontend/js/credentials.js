// Shows a log in username and a one-time password for the admin to pass on by hand. The API returns the password once;
// after this dialog closes it cannot be seen again.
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
  dlg.querySelector(".cred-note").textContent = note ?? "Send these to the user yourself. The password is shown only now. At their first log in they choose their own.";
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
