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
rail.addEventListener("click", (e) => { if (e.target.closest(".school-btn")) setOpen(false); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && rail.classList.contains("open")) { setOpen(false); toggle.focus(); } });
narrow.addEventListener("change", () => setOpen(false));
