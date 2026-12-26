// A pressed button that is waiting for the server: it takes no second press, and after a moment it shows a spinner.
// api.js calls hold() around each request, so no button has to do anything itself.
let pressedAt = -Infinity; // a request that starts within a second of a press was caused by it
let pressed = []; // the latest buttons pressed, newest first
const waiting = new Map(); // button -> requests still running

addEventListener("click", (e) => {
  const button = e.target.closest?.("button");
  if (!button) return;
  if (waiting.has(button)) { e.preventDefault(); e.stopImmediatePropagation(); return; }
  pressed = [button, ...pressed.filter((b) => b !== button)].slice(0, 3);
  pressedAt = performance.now();
}, true);

/** Call when a request starts; call the returned function when it ends. */
export function hold() {
  // A "Yes, delete" button closes with its dialog, so the spinner goes to the button still on screen: the one that asked.
  // A request that follows another one (save, then reload the list) stays with the button already waiting.
  const button = performance.now() - pressedAt < 1000 ? pressed.find((b) => b.getClientRects().length) : [...waiting.keys()].at(-1);
  if (!button) return () => {};
  if (!waiting.has(button)) {
    waiting.set(button, 0);
    button.setAttribute("aria-busy", "true");
    setTimeout(() => { if (waiting.has(button)) button.classList.add("is-spinning"); }, 300);
  }
  waiting.set(button, waiting.get(button) + 1);
  // Freed on the next turn, so a request made straight after this one keeps the same spinner.
  return () => setTimeout(() => {
    const left = waiting.get(button) - 1;
    if (left) return waiting.set(button, left);
    waiting.delete(button);
    button.removeAttribute("aria-busy");
    button.classList.remove("is-spinning");
  });
}
