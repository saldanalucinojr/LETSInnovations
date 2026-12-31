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
// On narrow screens the top bar sticks right under the Menu bar, whose height follows the school's name.
const railTop = rail.querySelector(".rail-top");
new ResizeObserver(() => document.documentElement.style.setProperty("--rail-h", `${railTop.offsetHeight}px`)).observe(railTop);

// ---- Icons only: a button (where the page has one) narrows the rail on wide screens; the choice is kept on this device ----
const collapse = document.getElementById("rail-collapse");
if (collapse) {
  const shell = document.querySelector(".shell");
  const setMini = (mini) => {
    shell.classList.toggle("rail-mini", mini);
    collapse.setAttribute("aria-pressed", String(mini));
    collapse.title = mini ? "Show names" : "Show icons only";
    if (!mini) rail.querySelectorAll(".nav-item").forEach((item) => item.removeAttribute("title"));
  };
  collapse.addEventListener("click", () => {
    const mini = !shell.classList.contains("rail-mini");
    localStorage.setItem("lets-rail", mini ? "mini" : "full");
    setMini(mini);
  });
  // With the names hidden, hovering or focusing an icon shows its name.
  const name = (e) => {
    const item = e.target.closest(".nav-item");
    if (item && shell.classList.contains("rail-mini")) item.title = item.querySelector(".nav-title").textContent;
  };
  rail.addEventListener("mouseover", name);
  rail.addEventListener("focusin", name);
  setMini(localStorage.getItem("lets-rail") === "mini");
}

// ---- Top bar: who is signed in, search that feeds the page's own search box, and the activity bell ----
import { api } from "./api.js";
import { inOrder } from "./names.js";

const top = document.getElementById("top-search");
api("GET", "/auth/me/").then((me) => {
  document.getElementById("me-name").textContent = me.name;
  document.getElementById("me-role").textContent = me.is_super_admin ? "Super admin" : me.role;
  document.getElementById("me-avatar").textContent = inOrder(me.name).split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
}).catch(() => { /* the page's own start-up handles an expired session */ });

top.addEventListener("input", () => {
  const target = [...document.querySelectorAll("main input[type=search]")].find((i) => i !== top && i.offsetParent !== null && !i.closest("dialog"));
  if (target) { target.value = top.value; target.dispatchEvent(new Event("input", { bubbles: true })); }
  else document.dispatchEvent(new CustomEvent("topsearch", { detail: top.value }));
});
const bell = document.getElementById("bell");
// The bell of the staff opens a list of its own (notifications.js); a student's and a parent's goes to their page.
bell.addEventListener("click", () => { if (!bell.hasAttribute("aria-expanded")) document.dispatchEvent(new CustomEvent("bell")); });
document.addEventListener("bell", () => document.getElementById("c1-h")?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));

// ---- Dark mode: dark, like the landing page, until the user picks light; the choice is kept on this device ----
const root = document.documentElement;
const saved = () => localStorage.getItem("lets-theme");
function applyTheme() {
  const isDark = (saved() ?? "dark") === "dark";
  root.dataset.theme = isDark ? "dark" : "light";
  document.getElementById("theme-toggle").setAttribute("aria-label", isDark ? "Switch to light mode" : "Switch to dark mode");
}
document.getElementById("theme-toggle").addEventListener("click", () => {
  localStorage.setItem("lets-theme", root.dataset.theme === "dark" ? "light" : "dark");
  applyTheme();
});
applyTheme();
