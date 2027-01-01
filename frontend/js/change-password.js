import { api, ApiError } from "./api.js";
import "./guard.js";
import "./password-eye.js";
import "./rowicons.js";
import { homeFor } from "./home.js";

const $ = (id) => document.getElementById(id);
const saved = localStorage.getItem("lets-theme");
document.documentElement.dataset.theme = (saved ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
try {
  $("pw-back").href = homeFor(await api("GET", "/auth/me/"));
  document.body.hidden = false;
} catch {
  location.replace("index.html");
}

$("pw-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("pw-error");
  const pw = $("pw1").value;
  if (!$("pw0").value) { err.textContent = "Type your current password."; $("pw0").focus(); return; }
  if (pw.length < 8) { err.textContent = "Use a password of at least 8 characters."; $("pw1").focus(); return; }
  if (pw !== $("pw2").value) { err.textContent = "The two passwords do not match."; $("pw2").focus(); return; }
  err.textContent = "";
  $("pw-submit").disabled = true;
  try {
    await api("POST", "/auth/password/change/", { current_password: $("pw0").value, password: pw });
    $("pw-form").remove();
    $("pw-title").textContent = "Your password is changed";
    $("pw-text").textContent = "Use the new one the next time you log in.";
    $("pw-title").focus();
  } catch (ex) {
    err.textContent = ex instanceof ApiError ? ex.message : "Could not reach the server. Check your connection and try again.";
    $("pw-submit").disabled = false;
  }
});
