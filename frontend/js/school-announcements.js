// The School admin's Announcements: a notice for the groups they choose in their own school.
import { today } from "./time.js";
import { check, daysLater, formWindow, input, kindSelect, makeBoard, untilInput } from "./announcement-board.js";
import { letsNews } from "./notices.js";
import { el } from "./portal-kit.js";

const GROUPS = { for_teachers: "Teachers", for_office: "Registrar and Cashier", for_students: "Students", for_parents: "Parents" };
let board, refreshBell;
const lets = el("div"); // what LETS Innovations announced, above the school's own

/** kit: { ask, toast } of school.js. onRead: counts the bell again. */
export function startAnnouncements({ onRead, ...kit }) {
  const root = document.getElementById("view-announcements");
  refreshBell = onRead;
  board = makeBoard({ ...kit, root, path: "/school/announcements/", readers, openForm,
    none: "Nothing is showing. Choose New announcement to tell your school something.",
    leaves: "It leaves everyone's bell now. They can still read it under Past announcements.",
    gone: "It is deleted forever, with its read counts. Nobody in your school can read it again." });
  root.firstChild.after(lets); // under the error line
  document.getElementById("add-announcement").addEventListener("click", () => openForm());
}
export function renderAnnouncements() {
  letsNews(refreshBell).then((news) => lets.replaceChildren(news)).catch(() => {}); // still in the bell; the board says when the server is away
  return board.render();
}

const readers = (a) => el("div", { class: "an-schools an-groups" }, el("p", { class: "an-dates" }, "Read by, of the people who have a log in:"),
  el("ul", {}, ...a.readers.map((g) => el("li", { class: g.people && !g.read ? "none-read" : "" },
    el("span", {}, g.name), el("meter", { min: 0, max: g.people || 1, value: g.read, "aria-hidden": "true" }), el("strong", {}, `${g.read} of ${g.people}`)))));

const HINTS = { event: "The day and time of the event.", no_classes: "For one day, choose the same day twice." };

function openForm(a) {
  const kind = kindSelect(["general", "event", "no_classes", "reminder"]);
  const title = input({ maxlength: 120, autocomplete: "off" }), message = el("textarea", { required: true, rows: 5, maxlength: 2000 });
  const first = input({ type: "date" }), last = input({ type: "date" }), starts = input({ type: "time" }), ends = el("input", { type: "time" });
  const until = untilInput(), important = el("input", { type: "checkbox" });
  const groups = Object.fromEntries(Object.keys(GROUPS).map((g) => [g, el("input", { type: "checkbox", checked: a ? a[g] : true })]));
  const hours = el("div", { class: "an-times" }, el("label", {}, "Starts at", starts), el("label", {}, el("span", {}, "Ends at ", el("small", { class: "opt" }, "(optional)")), ends));
  const days = el("fieldset", { class: "an-days" }, el("legend", {}, "When"), el("div", { class: "an-times" }, el("label", {}, "First day", first), el("label", {}, "Last day", last)), hours, el("small", { class: "hint" }));

  // The last day of the event, and the last day to show, follow the first day until they are typed over.
  let untilTyped = !!a, lastTyped = !!a;
  function fill() {
    const event = kind.value === "event", dated = event || kind.value === "no_classes";
    days.hidden = !dated;
    hours.hidden = !event;
    first.required = last.required = dated; // a hidden box must not stop the form
    starts.required = event;
    days.lastChild.textContent = HINTS[kind.value] ?? "";
    last.min = first.value;
    if (!lastTyped || last.value < first.value) last.value = first.value;
    if (!untilTyped) until.value = dated && last.value ? (last.value > today() ? last.value : today()) : daysLater(today(), 7);
  }
  if (a) {
    kind.value = a.kind;
    title.value = a.title; message.value = a.message; until.value = a.show_until; important.checked = a.important;
    first.value = a.first_day ?? ""; last.value = a.last_day ?? ""; starts.value = a.start_time?.slice(0, 5) ?? ""; ends.value = a.end_time?.slice(0, 5) ?? "";
  }
  kind.addEventListener("change", () => { important.checked = kind.value === "no_classes"; fill(); });
  first.addEventListener("change", fill);
  last.addEventListener("change", () => { lastTyped = true; fill(); });
  until.addEventListener("input", () => { untilTyped = true; });
  fill();

  formWindow({ a, board, post: "Post", posted: "Announcement posted.",
    hint: "Shows right away to the people you tick, in your school only.",
    fields: [el("label", {}, "Type", kind), days, el("label", {}, "Title", title), el("label", {}, "Message", message),
      el("fieldset", { class: "an-who" }, el("legend", {}, "Who gets it"), ...Object.entries(GROUPS).map(([g, name]) => check(groups[g], name))),
      el("label", {}, "Last day to show", until), check(important, "Important", "Also shows at the top of every page until each person closes it.")],
    values: () => {
      const event = kind.value === "event", dated = event || kind.value === "no_classes";
      return { kind: kind.value, title: title.value.trim(), message: message.value.trim(), important: important.checked, show_until: until.value,
        ...Object.fromEntries(Object.entries(groups).map(([g, box]) => [g, box.checked])),
        first_day: dated ? first.value : null, last_day: dated ? last.value : null, start_time: event ? starts.value : null, end_time: (event && ends.value) || null };
    } });
}
