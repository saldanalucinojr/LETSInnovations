// What the pages of a payer and of an employee share: the top bar, the log in check, and the school's name and logo.
import "./rowicons.js";
import { api, apiFile } from "./api.js";
import "./guard.js";
import "./theme.js";
import { icon } from "./charts.js";
import { homeFor } from "./home.js";
import { inOrder } from "./names.js";

const $ = (id) => document.getElementById(id);
$("signout").append(icon("logout"));
$("password").append(icon("key"));
$("signout").addEventListener("click", async () => {
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});

/** page: this file, for people whose page is another one. load() draws it. */
export async function ownPage(page, load) {
  try {
    const me = await api("GET", "/auth/me/");
    if (homeFor(me) !== page) location.replace(homeFor(me));
    else {
      $("business").textContent = me.school_name;
      $("password").hidden = me.is_demo; // a visitor never had one
      const name = inOrder(me.name);
      $("avatar").textContent = name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
      $("avatar").setAttribute("aria-label", name);
      const [logo] = await Promise.all([apiFile("/accounting/logo/").catch(() => null), load()]);
      if (logo?.size) { $("logo").src = URL.createObjectURL(logo); $("logo").hidden = false; }
      document.body.hidden = false;
    }
  } catch {
    location.replace("index.html");
  }
}
