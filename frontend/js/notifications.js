// The top bar bell: the announcements from LETS Innovations, and how many applications (SIS), online registrations (Accounting System) or new clients (super admin) wait for a decision, with the newest of them.
import { api } from "./api.js";
import { openNotice, strips } from "./notices.js";
import { ago, el, plural } from "./portal-kit.js";

const EVERY = 15000;

/** open(id): show that one. open(): show the whole list. load() gives {count, latest: [{id, name, grade, transaction_no, created_at}]};
    a line, if an item has one, is shown in place of the grade and number.
    Without a word nothing waits for this person: their bell has announcements only. The super admin writes the announcements, so theirs has none.
    Returns refresh(), for right after a decision. */
export function startBell({ open, word = "application", waiting = (n) => `${plural(n, word)} waiting for approval`, load = () => api("GET", "/applications/pending/"), notices = true }) {
  const bell = document.getElementById("bell");
  const badge = el("span", { class: "bell-count", "aria-hidden": "true", hidden: true });
  const news = el("ul"), newsNote = el("p", { class: "bell-note" });
  const list = el("ul");
  const note = el("p", { class: "bell-note" });
  const choose = (id) => () => { toggle(false); open(id); };
  const all = word ? el("button", { class: "bell-all", type: "button", onclick: choose() }, `See all ${word}s`) : "";
  const panel = el("div", { class: "bell-panel", id: "bell-panel", role: "region", "aria-label": "Notifications", hidden: true },
    ...(notices ? [el("h2", {}, "Announcements"), newsNote, news] : []),
    ...(word ? [el("h2", {}, notices ? `${word[0].toUpperCase()}${word.slice(1)}s` : "Notifications"), note, list, all] : []));
  const wrap = el("div", { class: "bell-wrap" });
  bell.replaceWith(wrap);
  bell.append(badge);
  bell.setAttribute("aria-expanded", "false"); // also tells rail.js this bell opens its own panel
  bell.setAttribute("aria-controls", "bell-panel");
  bell.setAttribute("aria-label", "Notifications");
  wrap.append(bell, panel);

  const counts = { waiting: 0, unread: 0 };
  function number() {
    const count = counts.waiting + counts.unread;
    badge.hidden = !count;
    badge.textContent = count > 99 ? "99+" : String(count);
    bell.setAttribute("aria-label", ["Notifications", counts.unread && plural(counts.unread, "new announcement"), counts.waiting && plural(counts.waiting, `pending ${word}`)].filter(Boolean).join(", "));
  }
  // Redrawing would take the keyboard focus out of the list, so a list that says the same is left alone.
  const drawn = {};
  const same = (which, said) => { const state = JSON.stringify(said); return state === drawn[which] || (drawn[which] = state, false); };
  const row = (onclick, name, line, at, unread = false) => el("li", {}, el("button", { type: "button", class: unread ? "unread" : "", onclick },
    el("strong", {}, name), el("span", {}, line), at ? el("time", { datetime: at }, ago(Date.parse(at))) : ""));

  function draw({ count, latest }) {
    if (same("list", [count, latest, latest.map((a) => ago(Date.parse(a.created_at)))])) return;
    counts.waiting = count;
    number();
    note.textContent = count ? waiting(count) : `No new ${word}s`;
    list.replaceChildren(...latest.map((a) => row(choose(a.id), a.name, a.line ?? `${a.grade}, no. ${a.transaction_no}`, a.created_at)));
  }
  const drawStrips = notices && strips(() => refresh());
  function drawNews(found) {
    if (same("news", [found, found.map((a) => ago(Date.parse(a.posted_at)))])) return;
    counts.unread = found.filter((a) => !a.read).length;
    number();
    newsNote.textContent = counts.unread ? `${counts.unread} not read yet` : found.length ? "You have read them all" : "No announcements";
    news.replaceChildren(...found.map((a) => row(() => { toggle(false); openNotice(a, () => refresh()); }, a.title, a.message, a.posted_at, !a.read)));
    drawStrips(found);
  }
  // A failed check keeps the last number; the next one tries again.
  const refresh = () => Promise.all([word && load().then(draw).catch(() => {}), notices && api("GET", "/notices/").then(drawNews).catch(() => {})]);

  function toggle(on) {
    panel.hidden = !on;
    bell.setAttribute("aria-expanded", String(on));
    if (on) refresh();
  }
  bell.addEventListener("click", () => toggle(panel.hidden));
  document.addEventListener("click", (e) => { if (!wrap.contains(e.target)) toggle(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) { toggle(false); bell.focus(); } });
  wrap.addEventListener("focusout", (e) => { if (e.relatedTarget && !wrap.contains(e.relatedTarget)) toggle(false); });

  // Only while the tab is being looked at, and again as soon as it is.
  setInterval(() => { if (!document.hidden) refresh(); }, EVERY);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  refresh();
  return refresh;
}
