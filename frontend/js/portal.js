// One page for Teacher, Registrar, Student and Parent. Each role has its own module; the API only returns that person's records.
import { api, ApiError } from "./api.js";
import "./guard.js";
import { homeFor } from "./home.js";
import { setSchoolName } from "./brand.js";

const START = {
  Teacher: () => import("./teacher.js").then((m) => m.startTeacher),
  Registrar: () => import("./registrar.js").then((m) => m.startRegistrar),
  Student: () => import("./student.js").then((m) => m.startStudent),
  Parent: () => import("./parent.js").then((m) => m.startParent),
};

document.getElementById("signout").addEventListener("click", async (e) => {
  e.preventDefault();
  try { await api("POST", "/auth/logout/"); } catch { /* cookies already gone or expired */ }
  location.href = "index.html";
});

(async () => {
  try {
    const me = await api("GET", "/auth/me/");
    setSchoolName(me.school_name);
    if (me.is_super_admin || !START[me.role]) return location.replace(homeFor(me));
    await (await START[me.role]())(me);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    const box = document.getElementById("load-error");
    box.textContent = "Could not load your dashboard. Check the server is running, then reload.";
    box.hidden = false;
  }
  document.body.hidden = false;
})();
