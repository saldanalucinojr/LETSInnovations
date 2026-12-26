// The loading screen: one face of the LETS cube powering on. A modal dialog, so it sits above the log in dialog and blocks a second click.
const box = document.createElement("dialog");
box.className = "loader";
box.setAttribute("aria-labelledby", "loader-text");
const face = document.createElement("div");
face.className = "loader-face";
face.setAttribute("aria-hidden", "true");
face.append(...[..."LETS"].map((letter) => Object.assign(document.createElement("b"), { textContent: letter })));
const text = Object.assign(document.createElement("p"), { id: "loader-text", tabIndex: -1, autofocus: true });
const slow = Object.assign(document.createElement("p"), { className: "loader-slow", role: "status" });
box.append(face, text, slow);
box.addEventListener("cancel", (e) => e.preventDefault()); // Escape must not uncover a half-loaded page
document.documentElement.append(box); // outside <body>, which dashboards keep hidden until the session is confirmed

let timer;
export function showLoader(message) {
  text.textContent = message;
  slow.textContent = "";
  clearTimeout(timer);
  timer = setTimeout(() => { slow.textContent = "Still working. The first visit can take a few seconds longer."; }, 6000);
  if (!box.open) box.showModal();
}
export function hideLoader() {
  clearTimeout(timer);
  box.close();
}

// A dashboard starts with its body hidden and shows it once it is ready. The loading screen covers that wait.
if (document.body.hidden) {
  showLoader("Opening your dashboard");
  new MutationObserver((_, watch) => {
    if (document.body.hidden) return;
    watch.disconnect();
    hideLoader();
  }).observe(document.body, { attributeFilter: ["hidden"] });
}
