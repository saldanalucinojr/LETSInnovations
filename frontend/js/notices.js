// Announcements from LETS Innovations, for the staff of every school: the window with the full text, and the strip an important one shows on every page.
import { ZONE } from "./time.js";
import { api } from "./api.js";
import { icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { el, when } from "./portal-kit.js";

export const KINDS = { maintenance: ["Maintenance", "gear"], feature: ["New feature", "star"], general: ["General", "bell"] };

/** "Jan 5, 10:00 PM to 11:30 PM", or with both days when it passes midnight. Nothing for an announcement without a time. */
export function timeOf(a) {
  if (!a.starts_at) return "";
  const day = (iso) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: ZONE });
  const hour = (iso) => new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: ZONE });
  const [from, to] = [day(a.starts_at), day(a.ends_at)];
  return `${from}, ${hour(a.starts_at)} to ${from === to ? "" : `${to}, `}${hour(a.ends_at)}`;
}

/** Opening it is reading it. */
export function openNotice(a, onRead) {
  const dialog = el("dialog", { class: "notice-window", "aria-labelledby": "notice-h", onclose: () => dialog.remove() }, el("form", { method: "dialog" },
    el("p", { class: "notice-kind" }, icon(KINDS[a.kind][1], 20), `${KINDS[a.kind][0]}, from LETS Innovations`),
    el("h2", { id: "notice-h" }, a.title),
    timeOf(a) ? el("p", { class: "notice-time" }, icon("calendar", 20), timeOf(a)) : "",
    el("p", { class: "notice-text" }, a.message),
    el("p", { class: "notice-posted" }, `Posted ${when(a.posted_at)}`),
    el("div", { class: "dlg-actions" }, el("button", { class: "btn", type: "submit" }, "Close"))));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
  if (!a.read) markRead(a, onRead);
}

const markRead = (a, onRead) => api("POST", `/notices/${a.id}/read/`).then(onRead).catch(() => {}); // unread stays unread, and can be opened again

/** The strips of the important ones this person has not read. */
export function strips(onRead) {
  const box = el("div", { class: "notice-strips", role: "region", "aria-label": "Important announcements" });
  const bar = document.querySelector("main .topbar");
  if (bar) bar.after(box); else document.querySelector("main").prepend(box);
  return (list) => box.replaceChildren(...list.filter((a) => a.important && !a.read).map((a) => el("div", { class: "notice-strip" },
    icon(KINDS[a.kind][1], 24),
    el("p", {}, el("strong", {}, a.title), el("span", {}, timeOf(a) || a.message)),
    el("button", { class: "btn btn-sm", type: "button", "aria-label": `Read ${a.title}`, onclick: () => openNotice(a, onRead) }, "Read"),
    el("button", { class: "notice-close", type: "button", "aria-label": `Close ${a.title}`, title: "Close", onclick: () => markRead(a, onRead) }, icon("x", 20)))));
}
