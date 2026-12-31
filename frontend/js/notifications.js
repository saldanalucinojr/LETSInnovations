// The top bar bell: how many applications (SIS), online registrations (Accounting System) or new clients (super admin) wait for a decision, and the newest of them.
import { api } from "./api.js";
import { ago, el, plural } from "./portal-kit.js";

const EVERY = 15000;

/** open(id): show that one. open(): show the whole list. load() gives {count, latest: [{id, name, grade, transaction_no, created_at}]};
    a line, if an item has one, is shown in place of the grade and number.
    Returns refresh(), for right after a decision. */
export function startBell({ open, word = "application", waiting = (n) => `${plural(n, word)} waiting for approval`, load = () => api("GET", "/applications/pending/") }) {
  const bell = document.getElementById("bell");
  const badge = el("span", { class: "bell-count", "aria-hidden": "true", hidden: true });
  const list = el("ul");
  const note = el("p", { class: "bell-note" });
  const choose = (id) => () => { toggle(false); open(id); };
  const all = el("button", { class: "bell-all", type: "button", onclick: choose() }, `See all ${word}s`);
  const panel = el("div", { class: "bell-panel", id: "bell-panel", role: "region", "aria-label": "Notifications", hidden: true },
    el("h2", {}, "Notifications"), note, list, all);
  const wrap = el("div", { class: "bell-wrap" });
  bell.replaceWith(wrap);
  bell.append(badge);
  bell.setAttribute("aria-expanded", "false"); // also tells rail.js this bell opens its own panel
  bell.setAttribute("aria-controls", "bell-panel");
  bell.setAttribute("aria-label", "Notifications");
  wrap.append(bell, panel);

  let drawn = "";
  function draw({ count, latest }) {
    const state = JSON.stringify([count, latest, latest.map((a) => ago(Date.parse(a.created_at)))]);
    if (state === drawn) return; // redrawing would take the keyboard focus out of the list
    drawn = state;
    badge.hidden = !count;
    badge.textContent = count > 99 ? "99+" : String(count);
    bell.setAttribute("aria-label", count ? `Notifications, ${plural(count, `pending ${word}`)}` : "Notifications");
    note.textContent = count ? waiting(count) : `No new ${word}s`;
    list.replaceChildren(...latest.map((a) => el("li", {}, el("button", { type: "button", onclick: choose(a.id) },
      el("strong", {}, a.name), el("span", {}, a.line ?? `${a.grade}, no. ${a.transaction_no}`), a.created_at ? el("time", { datetime: a.created_at }, ago(Date.parse(a.created_at))) : ""))));
  }
  // A failed check keeps the last number; the next one tries again.
  const refresh = () => load().then(draw).catch(() => {});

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
