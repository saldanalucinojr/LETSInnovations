// Announcements as people read them, from LETS Innovations and from their own school: the window with the full text, the strip an
// important one shows on every page, and the Announcements page.
import { ZONE } from "./time.js";
import { api } from "./api.js";
import { icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { ago, el, plural, when } from "./portal-kit.js";

export const KINDS = {
  maintenance: ["Maintenance", "gear"], feature: ["New feature", "star"], general: ["General", "bell"],
  event: ["Event", "calendar"], no_classes: ["No classes", "home"], reminder: ["Reminder", "clock"],
};
export const SCHOOL = "/school-notices/", LETS = "/notices/"; // where each comes from

/** "Jan 5, 2027", from a day without a time. */
export const dayOf = (date, parts = { dateStyle: "medium" }) => new Date(`${date}T00:00:00Z`).toLocaleDateString("en-US", { ...parts, timeZone: "UTC" });

/** "Jan 5, 10:00 PM to 11:30 PM", or with both days when there are two. Nothing for an announcement without a time. */
export function timeOf(a) {
  if (a.first_day) {
    const day = (d) => dayOf(d, { weekday: "short", month: "short", day: "numeric" });
    const hour = (t) => new Date(`2000-01-01T${t}Z`).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "UTC" });
    const days = a.first_day === a.last_day ? day(a.first_day) : `${day(a.first_day)} to ${day(a.last_day)}`;
    return a.start_time ? `${days}, ${hour(a.start_time)}${a.end_time ? ` to ${hour(a.end_time)}` : ""}` : days;
  }
  if (!a.starts_at) return "";
  const day = (iso) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: ZONE });
  const hour = (iso) => new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: ZONE });
  const [from, to] = [day(a.starts_at), day(a.ends_at)];
  return `${from}, ${hour(a.starts_at)} to ${from === to ? "" : `${to}, `}${hour(a.ends_at)}`;
}

/** One announcement in a list. more: what comes under the message. side: its buttons. */
export const card = (a, more, side = "") => el("li", { class: "an-item" },
  el("span", { class: "an-icon", "data-kind": a.kind }, icon(KINDS[a.kind][1], 24)),
  el("div", { class: "an-what" },
    el("h3", {}, a.title, el("span", { class: "tag" }, KINDS[a.kind][0]), a.important ? el("span", { class: "tag an-important" }, "Important") : "", a.showing && a.read === false ? el("span", { class: "tag an-new" }, "New") : ""),
    timeOf(a) ? el("p", { class: "notice-time" }, icon("calendar", 18), timeOf(a)) : "",
    el("p", { class: "notice-text" }, a.message), ...more), side);

/** Opening it is reading it. from: SCHOOL or LETS. */
export function openNotice(from, a, onRead) {
  const dialog = el("dialog", { class: "notice-window", "aria-labelledby": "notice-h", onclose: () => dialog.remove() }, el("form", { method: "dialog" },
    el("p", { class: "notice-kind" }, icon(KINDS[a.kind][1], 20), `${KINDS[a.kind][0]}, from ${from === LETS ? "LETS Innovations" : "your school"}`),
    el("h2", { id: "notice-h" }, a.title),
    timeOf(a) ? el("p", { class: "notice-time" }, icon("calendar", 20), timeOf(a)) : "",
    el("p", { class: "notice-text" }, a.message),
    el("p", { class: "notice-posted" }, `Posted ${when(a.posted_at)}`),
    el("div", { class: "dlg-actions" }, el("button", { class: "btn", type: "submit" }, "Close"))));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
  if (!a.read) markRead(from, a).then(onRead);
}

const markRead = (from, a) => api("POST", `${from}${a.id}/read/`).catch(() => {}); // unread stays unread, and can be opened again

/** The strips of the important ones this person has not read. Takes [from, announcement] pairs. */
export function strips(onRead) {
  const box = el("div", { class: "notice-strips", role: "region", "aria-label": "Important announcements" });
  const bar = document.querySelector("main .topbar");
  if (bar) bar.after(box); else document.querySelector("main").prepend(box);
  return (pairs) => box.replaceChildren(...pairs.filter(([, a]) => a.important && !a.read).map(([from, a]) => el("div", { class: "notice-strip" },
    icon(KINDS[a.kind][1], 24),
    el("p", {}, el("strong", {}, a.title), el("span", {}, timeOf(a) || a.message)),
    el("button", { class: "btn btn-sm", type: "button", "aria-label": `Read ${a.title}`, onclick: () => openNotice(from, a, onRead) }, "Read"),
    el("button", { class: "notice-close", type: "button", "aria-label": `Close ${a.title}`, title: "Close", onclick: () => markRead(from, a).then(onRead) }, icon("x", 20)))));
}

const section = (title, rows, none) => el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, title), el("span", { class: "panel-note" }, plural(rows.length, "announcement"))),
  rows.length ? el("ul", { class: "an-list" }, ...rows.map((a) => card(a, [el("p", { class: "an-dates" }, `Posted ${ago(Date.parse(a.posted_at)).toLowerCase()}`)]))) : el("p", { class: "an-none" }, none));

function readAll(from, rows, onRead) {
  const unread = rows.filter((a) => !a.read);
  if (unread.length) Promise.all(unread.map((a) => markRead(from, a))).then(onRead);
}

/** What LETS Innovations tells the staff now, in full, so showing it reads it. Nothing when there is none. */
export async function letsNews(onRead) {
  const rows = (await api("GET", LETS)).map((a) => ({ ...a, showing: true })); // this address lists only what shows now
  readAll(LETS, rows, onRead);
  return rows.length ? section("From LETS Innovations", rows) : "";
}

/** The Announcements page of staff, students and parents. It shows every message in full, so opening it reads them.
    staff: also what LETS Innovations announced. Students and parents do not get that. */
export async function noticesPage(onRead, staff = false) {
  const [all, lets] = await Promise.all([api("GET", `${SCHOOL}?past`), staff ? letsNews(onRead) : ""]);
  const now = all.filter((a) => a.showing), past = all.filter((a) => !a.showing);
  readAll(SCHOOL, now, onRead);
  return [lets, section(staff ? "From your school" : "Now", now, "No announcements from your school right now."), past.length ? section("Past announcements", past) : ""];
}
