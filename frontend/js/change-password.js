import { api, ApiError } from "./api.js";

const $ = (id) => document.getElementById(id);
const saved = localStorage.getItem("lets-theme");
document.documentElement.dataset.theme = (saved ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
const home = (me) => (me.is_super_admin ? "admin.html" : me.role === "Cashier" ? "cashier.html" : "school.html");

// Only a user who still has an admin-made password belongs here.
try {
  const me = await api("GET", "/auth/me/");
  if (!me.must_change_password) location.replace(home(me));
  else document.body.hidden = false;
} catch {
  location.replace("index.html");
}

$("show").addEventListener("change", (e) => { $("pw1").type = $("pw2").type = e.target.checked ? "text" : "password"; });
$("pw-signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } finally { location.href = "index.html"; }
});

$("pw-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("pw-error");
  const pw = $("pw1").value;
  if (pw.length < 10) { err.textContent = "Use at least 10 characters."; $("pw1").focus(); return; }
  if (pw !== $("pw2").value) { err.textContent = "The two passwords do not match."; $("pw2").focus(); return; }
  err.textContent = "";
  $("pw-submit").disabled = true;
  try {
    location.href = home(await api("POST", "/auth/password/change/", { password: pw }));
  } catch (ex) {
    err.textContent = ex instanceof ApiError ? ex.message : "Could not reach the server. Check your connection and try again.";
    $("pw-submit").disabled = false;
  }
});
