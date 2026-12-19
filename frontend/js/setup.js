import { api, ApiError } from "./api.js";

const $ = (id) => document.getElementById(id);
// The link is setup.html#uid=...&token=... ; the fragment is never sent to a server until this call.
const params = new URLSearchParams(location.hash.slice(1));
const uid = params.get("uid");
const token = params.get("token");
history.replaceState(null, "", location.pathname); // keep the token out of history and screenshots

const show = (id) => { for (const s of ["setup-form-wrap", "setup-done", "setup-bad"]) $(s).hidden = s !== id; };
if (!uid || !token) show("setup-bad");

$("show").addEventListener("change", (e) => { $("pw1").type = $("pw2").type = e.target.checked ? "text" : "password"; });

$("setup-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("setup-error");
  const pw = $("pw1").value;
  if (pw.length < 10) { err.textContent = "Use at least 10 characters."; $("pw1").focus(); return; }
  if (pw !== $("pw2").value) { err.textContent = "The two passwords do not match."; $("pw2").focus(); return; }
  err.textContent = "";
  $("setup-submit").disabled = true;
  try {
    await api("POST", "/auth/password/setup/", { uid, token, password: pw });
    show("setup-done");
  } catch (ex) {
    if (ex instanceof ApiError && ex.body?.detail) show("setup-bad"); // invalid or expired link
    else err.textContent = ex instanceof ApiError ? ex.message : "Could not reach the server. Check your connection and try again.";
  } finally {
    $("setup-submit").disabled = false;
  }
});
