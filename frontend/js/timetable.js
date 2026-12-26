// The week view every dashboard uses. Each role gets the same master timetable, cut down by the server to what they may see.
import { today } from "./time.js";
import { el } from "./portal-kit.js";

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

const hm = (t) => {
  const [h, m] = t.split(":").map(Number);
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};
export const span = (s) => `${hm(s.start_time)} to ${hm(s.end_time)}`;

/**
 * slots: what the API sent. line(slot) gives the second line of a card (teacher, section...).
 * onPick(slot): makes cards buttons, for the admin's edit. Saturday only shows when it has a class.
 */
export function weekGrid(slots, { line, onPick } = {}) {
  const weekday = (new Date(`${today()}T00:00`).getDay() + 6) % 7;
  const days = DAYS.map((name, i) => ({ name, i, rows: slots.filter((s) => s.day === i).sort((a, b) => a.start_time.localeCompare(b.start_time)) }))
    .filter((d) => d.i < 5 || d.rows.length);
  return el("div", { class: "week", role: "list" }, ...days.map((d) => el("section", { class: "week-day", role: "listitem", "aria-label": d.name },
    el("h3", {}, d.name, d.i === weekday ? el("small", {}, "Today") : ""),
    ...(d.rows.length ? d.rows.map((s) => {
      const inner = [el("strong", {}, s.subject_name), el("span", { class: "when" }, span(s)), el("span", { class: "meta" }, [line?.(s), s.room && `Room ${s.room}`].filter(Boolean).join(", "))];
      return onPick
        ? el("button", { class: "period", type: "button", "aria-label": `Edit ${s.subject_name}, ${d.name} ${span(s)}`, onclick: () => onPick(s) }, ...inner)
        : el("div", { class: "period" }, ...inner);
    }) : [el("p", { class: "free" }, "No classes")]))));
}

/** Re-run refresh while the schedule is on screen: when the tab comes back into view, and once a minute. */
export function keepFresh(isOpen, refresh) {
  const go = () => { if (!document.hidden && isOpen()) refresh(); };
  document.addEventListener("visibilitychange", go);
  setInterval(go, 60000);
}
