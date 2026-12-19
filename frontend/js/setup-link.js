import { api, ApiError } from "./api.js";

// Ask the API for a one-time password setup link for an invited user and show it so the admin can copy it to them.
// There is no email service yet, so the admin passes the link on.
export async function showSetupLink(path, user, toast) {
  let url;
  try {
    ({ url } = await api("POST", path));
  } catch (e) {
    toast(e instanceof ApiError ? e.message : "Could not reach the server. Try again.");
    return;
  }
  const dlg = document.createElement("dialog");
  dlg.setAttribute("aria-label", "Password setup link");
  dlg.innerHTML = `<form method="dialog">
    <h2></h2>
    <p>Send this link to the user. It works once and expires in 3 days.</p>
    <label>Setup link <input readonly></label>
    <p class="form-error" role="status"></p>
    <div class="dlg-actions"><button class="btn btn-outline" value="close">Close</button><button class="btn" type="button">Copy link</button></div>
  </form>`;
  dlg.querySelector("h2").textContent = `Setup link for ${user.name}`;
  const input = dlg.querySelector("input");
  const note = dlg.querySelector(".form-error");
  input.value = url;
  dlg.querySelector("button[type=button]").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(url); note.style.color = "var(--ok)"; note.textContent = "Link copied."; }
    catch { input.select(); note.style.color = "var(--ink-soft)"; note.textContent = "Press Ctrl+C to copy the selected link."; }
  });
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  input.select();
}
