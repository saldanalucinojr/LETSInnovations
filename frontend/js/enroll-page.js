// What the public forms share (enroll.html and register.html): full-page messages, Cancel, and why a form was not sent.
import { ApiError } from "./api.js";
import { $, el } from "./portal-kit.js";

export const message = (title, ...text) => {
  $("enroll").replaceChildren(el("section", { class: "en-message", tabindex: "-1" }, el("h1", {}, title), ...text.map((t) => (typeof t === "string" ? el("p", {}, t) : t))));
  $("enroll").firstChild.focus();
};

// Asked only when something was typed. Built here so it looks like the rest of the site, not like the browser's own box.
function confirmLeave(leave) {
  const stay = el("button", { class: "btn btn-outline", type: "button", autofocus: true, onclick: () => dialog.close() }, "Keep filling in");
  const dialog = el("dialog", { class: "en-leave", "aria-labelledby": "en-leave-title", onclose: () => dialog.remove() }, el("form", { method: "dialog" },
    el("h2", { id: "en-leave-title" }, "Leave this registration?"),
    el("p", {}, "You have not sent it yet. The details you typed will be lost."),
    el("div", { class: "dlg-actions" }, stay, el("button", { class: "btn btn-danger", type: "button", onclick: () => { dialog.close(); leave(); } }, "Leave and discard"))));
  document.body.append(dialog);
  dialog.showModal();
}

// Offered once a form is sent: the home page is where people log in.
export const loginLink = () => el("a", { class: "btn", href: "index.html" }, "Go to log in page");

// The form can be given up: back to the page the person came from. Opened directly, they go to backTo.
export function addCancel(backTo) {
  let typed = false;
  $("en-form").addEventListener("input", () => { typed = true; });
  const leave = () => { if (history.length > 1) history.back(); else location.assign(backTo); };
  const cancel = el("button", { class: "btn btn-outline", type: "button", onclick: () => (typed ? confirmLeave(leave) : leave()) }, "Cancel");
  const submit = $("en-submit"), actions = el("div", { class: "en-actions" });
  submit.replaceWith(actions);
  actions.append(submit, cancel);
}

export const sendProblem = (x) => (!(x instanceof ApiError) ? "The form was not sent. Check your connection and try again."
  : x.status === 429 ? "Too many forms were sent from this network. Wait an hour, then try again." : x.message);
