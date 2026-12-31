// The dark and light mode button of every page. The choice is kept on this device; each page's <head> applies it before anything is drawn.
const root = document.documentElement, toggle = document.getElementById("theme-toggle");
const label = () => toggle.setAttribute("aria-label", root.dataset.theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
const flip = () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("lets-theme", root.dataset.theme);
  label();
};
toggle.addEventListener("click", () => {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return flip();
  const at = toggle.getBoundingClientRect(); // the new colours spread out from the button: theme-wipe in loader.css
  root.style.setProperty("--wipe-x", `${at.x + at.width / 2}px`);
  root.style.setProperty("--wipe-y", `${at.y + at.height / 2}px`);
  document.startViewTransition(flip);
});
label();
