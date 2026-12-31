// The super admin's Announcements: write one notice for the staff of every school, change it, end it, and see how many have read it.
import { ZONE, today } from "./time.js";
import { api, ApiError } from "./api.js";
import { icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { KINDS, timeOf } from "./notices.js";
import { ago, el, plural } from "./portal-kit.js";

const $ = (id) => document.getElementById(id);
const SYSTEM = { SIS: "School Information System", Accounting: "Accounting System" };
let ask, toast, changed;
let all = [];

const day = (iso) => new Date(`${iso.slice(0, 10)}T00:00:00+08:00`).toLocaleDateString("en-US", { dateStyle: "medium", timeZone: ZONE });
const says = (e) => (e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
// A date and time box holds "2027-01-05T22:00", always Philippine time.
const toBox = (iso) => new Date(iso).toLocaleString("sv-SE", { dateStyle: "short", timeStyle: "short", timeZone: ZONE }).replace(" ", "T");
const fromBox = (value) => `${value}:00+08:00`;
const later = (date, days) => new Date(Date.parse(`${date}T00:00:00Z`) + days * 864e5).toISOString().slice(0, 10);

/** kit: { ask, toast, changed } of admin.js. */
export function startAnnouncements(kit) {
  ({ ask, toast, changed } = kit);
  $("add-announcement").addEventListener("click", () => openForm());
}

export async function renderAnnouncements() {
  try { all = await api("GET", "/announcements/"); $("an-error").textContent = ""; }
  catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    $("an-error").textContent = says(e);
    return;
  }
  draw();
}

function draw() {
  const showing = all.filter((a) => a.showing), ended = all.filter((a) => !a.showing);
  const section = (title, rows, none) => el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, title), el("span", { class: "panel-note" }, plural(rows.length, "announcement"))),
    rows.length ? el("ul", { class: "an-list" }, ...rows.map(item)) : el("p", { class: "an-none" }, none));
  $("an-body").replaceChildren(section("Showing now", showing, "Nothing is showing. Choose New announcement to tell every school something."), ended.length ? section("Ended", ended, "") : "");
}

function item(a) {
  const button = (word, mark, onclick) => el("button", { class: "btn btn-outline btn-sm with-ico", type: "button", "aria-label": `${word}: ${a.title}`, onclick }, icon(mark, 18), word);
  return el("li", { class: "an-item" },
    el("span", { class: "an-icon", "data-kind": a.kind }, icon(KINDS[a.kind][1], 24)),
    el("div", { class: "an-what" },
      el("h3", {}, a.title, el("span", { class: "tag" }, KINDS[a.kind][0]), a.important ? el("span", { class: "tag an-important" }, "Important") : ""),
      timeOf(a) ? el("p", { class: "notice-time" }, icon("calendar", 18), timeOf(a)) : "",
      el("p", { class: "notice-text" }, a.message),
      el("p", { class: "an-dates" }, `Posted ${ago(Date.parse(a.posted_at)).toLowerCase()}. ${a.showing ? `Shows until ${day(a.show_until)}.` : a.ended_at ? `You ended it on ${day(new Date(a.ended_at).toLocaleDateString("en-CA", { timeZone: ZONE }))}.` : `Ended after ${day(a.show_until)}.`}`),
      readers(a)),
    el("div", { class: "an-actions" }, ...(a.showing ? [button("Edit", "edit", () => openForm(a)), button("End now", "pause", () => end(a))] : []), button("Delete", "trash", () => remove(a))));
}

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

async function save(method, path, body, done) {
  all = await api(method, path, body);
  draw();
  toast(done);
  changed();
}
const act = (...what) => save(...what).catch((e) => { toast(says(e)); renderAnnouncements(); });

async function end(a) {
  if (await ask(`End ${a.title}?`, "It leaves the bell of every school now. It stays in your list under Ended.", "End now", "pause")) act("POST", `/announcements/${a.id}/end/`, undefined, "Announcement ended.");
}
async function remove(a) {
  if (await ask(`Delete ${a.title}?`, "It is deleted forever, with its read counts. No school can open it again.", "Delete", "trash")) act("DELETE", `/announcements/${a.id}/`, undefined, "Announcement deleted.");
}

const READY = {
  title: "System maintenance",
  message: (a) => `LETS Innovations will be unavailable ${a ? `from ${timeOf(a)}` : "during the maintenance"}. Please save your work and log out before it starts. Your records are safe.`,
};

function openForm(a) {
  const input = (props) => el("input", { required: true, ...props });
  const kind = el("select", {}, ...Object.entries(KINDS).map(([value, [name]]) => el("option", { value }, name)));
  const starts = input({ type: "datetime-local" }), ends = input({ type: "datetime-local" });
  const title = input({ maxlength: 120, autocomplete: "off" }), message = el("textarea", { required: true, rows: 5, maxlength: 2000 });
  const until = input({ type: "date", min: today() });
  const important = el("input", { type: "checkbox" }), again = el("input", { type: "checkbox" });
  const times = el("div", { class: "an-times" }, el("label", {}, "Starts", starts), el("label", {}, "Ends", ends));
  const error = el("p", { class: "form-error", role: "alert" });
  const check = (box, text, hint) => el("label", { class: "an-check" }, box, el("span", {}, text, el("small", { class: "hint" }, hint)));
  const send = el("button", { class: "btn", type: "submit" }, a ? "Save changes" : "Post to all schools");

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
    if (!untilTyped) until.value = maintenance && ends.value ? ends.value.slice(0, 10) : later(today(), 7);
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

  const dialog = el("dialog", { class: "staff an-form", "aria-labelledby": "an-form-h", onclose: () => dialog.remove() }, el("form", { onsubmit: async (e) => {
    e.preventDefault();
    error.textContent = "";
    const body = { kind: kind.value, title: title.value.trim(), message: message.value.trim(), important: important.checked, show_until: until.value };
    if (kind.value === "maintenance") Object.assign(body, { starts_at: fromBox(starts.value), ends_at: fromBox(ends.value) });
    if (a) body.notify_again = again.checked;
    send.disabled = true;
    try {
      await save(a ? "PUT" : "POST", a ? `/announcements/${a.id}/` : "/announcements/", body, a ? "Announcement saved." : "Announcement posted to all schools.");
      dialog.close();
    } catch (x) { error.textContent = says(x); send.disabled = false; }
  } },
    el("h2", { id: "an-form-h" }, a ? "Edit announcement" : "New announcement"),
    el("p", { class: "hint" }, "Goes to the staff of every school, in both systems. Students, parents, payers and employees do not see it."),
    el("label", {}, "Type", kind), times, el("label", {}, "Title", title), el("label", {}, "Message", message),
    el("label", {}, "Last day to show", until),
    check(important, "Important", "Also shows at the top of every page until each person closes it."),
    a ? check(again, "Notify again", "Marks it unread for everyone, for a change they must see.") : "",
    error,
    el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, "Cancel"), send)));
  fill();
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}
