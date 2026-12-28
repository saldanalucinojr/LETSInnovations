// Floating dialogs stay open until the user chooses Cancel or Close: no Escape key, no click outside.
export function lockDialog(d) {
  d.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => d.close()));
  d.addEventListener("cancel", (e) => e.preventDefault());
}

// Every window can be dragged by its title. It stays on screen and opens centred again next time.
document.addEventListener("pointerdown", (e) => {
  const title = e.target.closest?.("dialog h2");
  if (!title || e.button) return;
  e.preventDefault(); // no text selection while dragging
  const dialog = title.closest("dialog"), box = dialog.getBoundingClientRect(), page = document.documentElement;
  const [x = 0, y = 0] = dialog.style.translate.split(" ").map((v) => parseFloat(v) || 0);
  const clamp = (v, low, high) => Math.min(Math.max(v, low), Math.max(low, high));
  const move = (m) => {
    dialog.style.translate = `${x + clamp(m.clientX - e.clientX, -box.left, page.clientWidth - box.right)}px ${y + clamp(m.clientY - e.clientY, -box.top, page.clientHeight - box.bottom)}px`;
  };
  const stop = () => { title.removeEventListener("pointermove", move); title.removeEventListener("lostpointercapture", stop); };
  title.setPointerCapture(e.pointerId);
  title.addEventListener("pointermove", move);
  title.addEventListener("lostpointercapture", stop);
});
const centre = (d) => { d.style.translate = ""; };
document.addEventListener("close", (e) => { if (e.target.matches("dialog")) centre(e.target); }, true); // close does not bubble
window.addEventListener("resize", () => document.querySelectorAll("dialog").forEach(centre));
