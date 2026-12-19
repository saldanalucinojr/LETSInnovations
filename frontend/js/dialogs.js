// Floating dialogs stay open until the user chooses Cancel or Close: no Escape key, no click outside.
export function lockDialog(d) {
  d.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => d.close()));
  d.addEventListener("cancel", (e) => e.preventDefault());
}
