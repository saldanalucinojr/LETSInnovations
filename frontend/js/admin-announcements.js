// The super admin's Announcements: one notice for the staff of every school, in both systems.
import { ZONE, today } from "./time.js";
import { api } from "./api.js";
import { check, daysLater, formWindow, input, kindSelect, makeBoard, says, untilInput } from "./announcement-board.js";
import { timeOf } from "./notices.js";
import { el } from "./portal-kit.js";

const SYSTEM = { SIS: "School Information System", Accounting: "Accounting System" };
let board;

// A date and time box holds "2027-01-05T22:00", always Philippine time.
const toBox = (iso) => new Date(iso).toLocaleString("sv-SE", { dateStyle: "short", timeStyle: "short", timeZone: ZONE }).replace(" ", "T");
const fromBox = (value) => `${value}:00+08:00`;

/** kit: { ask, toast, changed } of admin.js. */
export function startAnnouncements(kit) {
  board = makeBoard({ ...kit, root: document.getElementById("view-announcements"), path: "/announcements/", readers, openForm,
    none: "Nothing is showing. Choose New announcement to tell every school something.",
    leaves: "It leaves the bell of every school now. It stays in your list under Ended.",
    gone: "It is deleted forever, with its read counts. No school can open it again." });
  document.getElementById("add-announcement").addEventListener("click", () => openForm());
}
export const renderAnnouncements = () => board.render();

/** How many have read it. Opening it asks for the count of each school. */
function readers(a) {
  const box = el("div", { class: "an-schools" });
  const details = el("details", { class: "an-readers" }, el("summary", {}, `Read by ${a.read_count} of ${a.staff_count} staff`), box);
  details.addEventListener("toggle", async () => {
    if (!details.open) return;
    try {
      const rows = await api("GET", `/announcements/${a.id}/readers/`);
      box.replaceChildren(rows.length ? el("ul", {}, ...rows.map((r) => el("li", { class: r.read ? "" : "none-read" },
        el("span", {}, r.name, el("small", {}, SYSTEM[r.product])), el("meter", { min: 0, max: r.staff, value: r.read, "aria-hidden": "true" }), el("strong", {}, `${r.read} of ${r.staff}`))))
        : el("p", {}, "No school has staff yet."));
    } catch (e) { box.replaceChildren(el("p", { class: "form-error" }, says(e))); }
  });
  return details;
}

const READY = {
  title: "System maintenance",
  message: (a) => `LETS Innovations will be unavailable ${a ? `from ${timeOf(a)}` : "during the maintenance"}. Please save your work and log out before it starts. Your records are safe.`,
};

function openForm(a) {
  const kind = kindSelect(["maintenance", "feature", "general"]);
  const starts = input({ type: "datetime-local" }), ends = input({ type: "datetime-local" });
  const title = input({ maxlength: 120, autocomplete: "off" }), message = el("textarea", { required: true, rows: 5, maxlength: 2000 });
  const until = untilInput(), important = el("input", { type: "checkbox" });
  const times = el("div", { class: "an-times" }, el("label", {}, "Starts", starts), el("label", {}, "Ends", ends));

  // The ready words and the last day follow the maintenance time until they are typed over.
  let ready = { title: "", message: "" }, untilTyped = !!a;
  function fill() {
    const maintenance = kind.value === "maintenance";
    times.hidden = !maintenance;
    starts.required = ends.required = maintenance; // a hidden box must not stop the form
    const both = starts.value && ends.value && ends.value > starts.value ? { starts_at: fromBox(starts.value), ends_at: fromBox(ends.value) } : null;
    const next = maintenance ? { title: READY.title, message: READY.message(both) } : { title: "", message: "" };
    if (title.value === ready.title) title.value = next.title;
    if (message.value === ready.message) message.value = next.message;
    ready = next;
    if (!untilTyped) until.value = maintenance && ends.value ? ends.value.slice(0, 10) : daysLater(today(), 7);
  }
  if (a) {
    kind.value = a.kind;
    if (a.starts_at) { starts.value = toBox(a.starts_at); ends.value = toBox(a.ends_at); }
    ready = a.starts_at ? { title: READY.title, message: READY.message(a) } : ready;
    title.value = a.title; message.value = a.message; until.value = a.show_until; important.checked = a.important;
  } else important.checked = true; // it opens on Maintenance
  kind.addEventListener("change", () => { important.checked = kind.value === "maintenance"; fill(); });
  starts.addEventListener("change", () => {
    if (starts.value && !ends.value) ends.value = toBox(new Date(Date.parse(fromBox(starts.value)) + 2 * 3600e3).toISOString()); // two hours, to be changed
    fill();
  });
  ends.addEventListener("change", fill);
  until.addEventListener("input", () => { untilTyped = true; });
  fill();

  formWindow({ a, board, post: "Post to all schools", posted: "Announcement posted to all schools.",
    hint: "Goes to the staff of every school, in both systems. Students, parents, payers and employees do not see it.",
    fields: [el("label", {}, "Type", kind), times, el("label", {}, "Title", title), el("label", {}, "Message", message), el("label", {}, "Last day to show", until),
      check(important, "Important", "Also shows at the top of every page until each person closes it.")],
    values: () => ({ kind: kind.value, title: title.value.trim(), message: message.value.trim(), important: important.checked, show_until: until.value,
      ...(kind.value === "maintenance" && { starts_at: fromBox(starts.value), ends_at: fromBox(ends.value) }) }) });
}
