// The top bar bell: new messages in the Chat Box, the announcements from the school and from LETS Innovations, and how many applications (SIS), online registrations (Accounting System) or new clients (super admin) wait for a decision, with the newest of them.
import { api } from "./api.js";
import { LETS, openNotice, SCHOOL, strips } from "./notices.js";
import { inOrder } from "./names.js";
import { ago, el, plural } from "./portal-kit.js";

const EVERY = 15000;
const TITLES = { [SCHOOL]: "From your school", [LETS]: "From LETS Innovations" };

/** open(id): show that one. open(): show the whole list. load() gives {count, latest: [{id, name, grade, transaction_no, created_at}]};
    a line, if an item has one, is shown in place of the grade and number.
    Without a word nothing waits for this person: their bell has announcements only.
    chat(id): show the Chat Box, read up to message id. Only people who have one.
    notices: whose announcements this person gets. every: how often it looks, in milliseconds.
    Returns refresh(), for right after a decision. */
export function startBell({ open, word = "application", waiting = (n) => `${plural(n, word)} waiting for approval`, load = () => api("GET", "/applications/pending/"), notices = [LETS], every = EVERY, chat = null }) {
  const bell = document.getElementById("bell");
  const badge = el("span", { class: "bell-count", "aria-hidden": "true", hidden: true });
  const news = notices.map((from) => ({ from, found: [], list: el("ul"), note: el("p", { class: "bell-note" }) }));
  const list = el("ul");
  const note = el("p", { class: "bell-note" });
  const chatList = el("ul");
  const chatNote = el("p", { class: "bell-note" });
  const choose = (id) => () => { toggle(false); open(id); };
  const all = word ? el("button", { class: "bell-all", type: "button", onclick: choose() }, `See all ${word}s`) : "";
  const panel = el("div", { class: "bell-panel", id: "bell-panel", role: "region", "aria-label": "Notifications", hidden: true },
    ...(chat ? [el("h2", {}, "Chat Box"), chatNote, chatList] : []),
    ...news.flatMap((n) => [el("h2", {}, news.length > 1 ? TITLES[n.from] : "Announcements"), n.note, n.list]),
    ...(word ? [el("h2", {}, news.length ? `${word[0].toUpperCase()}${word.slice(1)}s` : "Notifications"), note, list, all] : []));
  const wrap = el("div", { class: "bell-wrap" });
  bell.replaceWith(wrap);
  bell.append(badge);
  bell.setAttribute("aria-expanded", "false");
  bell.setAttribute("aria-controls", "bell-panel");
  bell.setAttribute("aria-label", "Notifications");
  wrap.append(bell, panel);

  const counts = { waiting: 0, unread: 0, chat: 0 };
  function number() {
    const count = counts.waiting + counts.unread + counts.chat;
    badge.hidden = !count;
    badge.textContent = count > 99 ? "99+" : String(count);
    bell.setAttribute("aria-label", ["Notifications", counts.chat && plural(counts.chat, "new message"), counts.unread && plural(counts.unread, "new announcement"), counts.waiting && plural(counts.waiting, `pending ${word}`)].filter(Boolean).join(", "));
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
  function drawChat({ count, latest }) {
    if (same("chat", [count, latest, latest.map((m) => ago(Date.parse(m.created_at)))])) return;
    counts.chat = count;
    number();
    chatNote.textContent = count ? plural(count, "new message") : "No new messages";
    chatList.replaceChildren(...latest.map((m) => row(() => { toggle(false); chat(latest[0].id); }, inOrder(m.author_name), m.text, m.created_at, true)));
  }
  const drawStrips = news.length && strips(() => refresh());
  function drawNews(n, found) {
    if (same(n.from, [found, found.map((a) => ago(Date.parse(a.posted_at)))])) return;
    n.found = found;
    counts.unread = news.flatMap((x) => x.found).filter((a) => !a.read).length;
    number();
    const unread = found.filter((a) => !a.read).length;
    n.note.textContent = unread ? `${unread} not read yet` : found.length ? "You have read them all" : "No announcements";
    n.list.replaceChildren(...found.map((a) => row(() => { toggle(false); openNotice(n.from, a, () => refresh()); }, a.title, a.message, a.posted_at, !a.read)));
    drawStrips(news.flatMap((x) => x.found.map((a) => [x.from, a])));
  }
  // A failed check keeps the last number; the next one tries again.
  const refresh = () => Promise.all([chat && api("GET", "/chat/unread/").then(drawChat).catch(() => {}), word && load().then(draw).catch(() => {}), ...news.map((n) => api("GET", n.from).then((found) => drawNews(n, found)).catch(() => {}))]);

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
  setInterval(() => { if (!document.hidden) refresh(); }, every);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  refresh();
  return refresh;
}
