// Small helpers shared by the registrar and parent dashboards.
import { ZONE, now } from "./time.js";
import { icon } from "./charts.js";

export const $ = (id) => document.getElementById(id);
export const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v === true) n.setAttribute(k, "");
    else if (v !== false && v != null) n.setAttribute(k, v);
  }
  n.append(...kids);
  return n;
};
export const money = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: ZONE });
export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
/** "5 min ago", from a time in milliseconds. */
export function ago(ts) {
  if (ts == null) return "Never";
  const m = Math.floor((now() - ts) / 60000);
  if (m < 1) return "Just now";
  if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.floor(m / 60)} h ago`;
  if (m < 43200) return `${Math.floor(m / 1440)} days ago`;
  return `${Math.floor(m / 43200)} months ago`;
}
export const kv = (pairs) => el("dl", { class: "kv" }, ...pairs.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v || "None")]));

/** For My Profile: the page where anyone changes their own password, and who to ask for the rest. */
export const passwordLink = () => [el("p", { class: "pw-line" }, el("a", { class: "btn btn-outline", href: "change-password.html" }, "Change password")),
  el("p", { class: "read-note" }, "Forgot your password, or want another username? Ask your school admin.")];

/** views: {name: {title, sub, icon, soon?, own?}}. Own views go below the divider next to Logout. */
export function drawNav(views, current) {
  const item = (name, v, withSub) => el("a", { class: "nav-item", href: `#${name}`, "aria-current": current === name ? "page" : null },
    icon(v.icon, 22), el("span", { class: "nav-title" }, v.title), v.soon ? el("span", { class: "nav-soon" }, "Soon") : "", withSub ? el("span", { class: "nav-sub" }, v.sub) : "");
  $("nav-list").replaceChildren(...Object.entries(views).filter(([, v]) => !v.own).map(([n, v]) => el("li", {}, item(n, v, true))));
  const own = Object.entries(views).find(([, v]) => v.own);
  if (own) $("nav-profile").replaceChildren(item(own[0], own[1], false));
}

export const soonCard = (v) => [el("section", { class: "panel soon-card" },
  el("h2", {}, `${v.title} is coming`), el("p", {}, v.soon), el("a", { class: "btn btn-outline", href: "#dashboard" }, "Back to the dashboard"))];

/** A short message at the bottom of a portal page. */
export function announce(msg) {
  let t = $("portal-toast");
  if (!t) { t = el("div", { class: "toast", id: "portal-toast", role: "status", "aria-live": "polite" }); document.body.append(t); }
  t.textContent = msg; t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 3500);
}

export function setHead(title, sub) {
  $("title").textContent = title;
  $("subtitle").textContent = sub;
  document.title = title;
}

/** Online or Offline, with when they were last on. */
export const presence = (p) => [el("span", { class: `presence${p.online ? " is-online" : ""}` }, p.online ? "Online" : "Offline"),
  p.online ? "" : el("span", { class: "u-email" }, p.last_active ? `Last active ${ago(Date.parse(p.last_active))}` : "Never logged in")];
