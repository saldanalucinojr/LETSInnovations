import "./rowicons.js";
// Sidebar: a fixed column on wide screens, a Menu button that opens and closes it on narrow ones.
const rail = document.querySelector(".rail");
const toggle = document.getElementById("rail-toggle");
const narrow = matchMedia("(max-width: 900px)");

function setOpen(open) {
  rail.classList.toggle("open", open);
  toggle.setAttribute("aria-expanded", String(open));
  toggle.textContent = open ? "Close" : "Menu";
}
toggle.addEventListener("click", () => setOpen(!rail.classList.contains("open")));
// Choosing a school or role closes the menu so the list is visible straight away.
rail.addEventListener("click", (e) => { if (e.target.closest(".school-btn, .nav-item")) setOpen(false); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && rail.classList.contains("open")) { setOpen(false); toggle.focus(); } });
narrow.addEventListener("change", () => setOpen(false));

// ---- Top bar: who is signed in, search that feeds the page's own search box, and the activity bell ----
import { api } from "./api.js";

const top = document.getElementById("top-search");
api("GET", "/auth/me/").then((me) => {
  document.getElementById("me-name").textContent = me.name;
  document.getElementById("me-role").textContent = me.is_super_admin ? "Super admin" : me.role;
  document.getElementById("me-avatar").textContent = me.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
}).catch(() => { /* the page's own start-up handles an expired session */ });

top.addEventListener("input", () => {
  const target = [...document.querySelectorAll("main input[type=search]")].find((i) => i !== top && i.offsetParent !== null && !i.closest("dialog"));
  if (target) { target.value = top.value; target.dispatchEvent(new Event("input", { bubbles: true })); }
  else document.dispatchEvent(new CustomEvent("topsearch", { detail: top.value }));
});
document.getElementById("bell").addEventListener("click", () => document.dispatchEvent(new CustomEvent("bell")));
document.addEventListener("bell", () => document.getElementById("c1-h")?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));

// ---- Dark mode: follows the system until the user picks one; the choice is kept on this device ----
const root = document.documentElement;
const dark = matchMedia("(prefers-color-scheme: dark)");
const saved = () => localStorage.getItem("lets-theme");
function applyTheme() {
  const isDark = (saved() ?? (dark.matches ? "dark" : "light")) === "dark";
  root.dataset.theme = isDark ? "dark" : "light";
  document.getElementById("theme-toggle").setAttribute("aria-label", isDark ? "Switch to light mode" : "Switch to dark mode");
}
document.getElementById("theme-toggle").addEventListener("click", () => {
  localStorage.setItem("lets-theme", root.dataset.theme === "dark" ? "light" : "dark");
  applyTheme();
});
dark.addEventListener("change", applyTheme);
applyTheme();
