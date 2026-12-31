// The list of announcements their writer works with, for the super admin and for a School admin: what shows now, what ended, and the buttons of each.
import { ZONE, today } from "./time.js";
import { api, ApiError } from "./api.js";
import { icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { card, dayOf, KINDS } from "./notices.js";
import { ago, el, plural } from "./portal-kit.js";

export const says = (e) => (e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
export const daysLater = (date, days) => new Date(Date.parse(`${date}T00:00:00Z`) + days * 864e5).toISOString().slice(0, 10);

/** root: where the list goes. path: its API address. readers(a): how many have read it. openForm(a): the form that changes it.
    none, leaves and gone are what an empty list, End now and Delete say. ask, toast and changed come from the page.
    Returns { render, save }. */
export function makeBoard({ root, path, readers, openForm, none, leaves, gone, ask, toast, changed }) {
  const error = el("p", { class: "form-error", role: "alert" }), body = el("div");
  let all = [];
  root.append(error, body);

  async function render() {
    try { all = await api("GET", path); error.textContent = ""; }
    catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
      error.textContent = says(e);
      return;
    }
    draw();
  }
  function draw() {
    const showing = all.filter((a) => a.showing), ended = all.filter((a) => !a.showing);
    const section = (title, rows) => el("section", { class: "panel" }, el("div", { class: "panel-head" }, el("h2", {}, title), el("span", { class: "panel-note" }, plural(rows.length, "announcement"))),
      rows.length ? el("ul", { class: "an-list" }, ...rows.map(item)) : el("p", { class: "an-none" }, none));
    body.replaceChildren(section("Showing now", showing), ended.length ? section("Ended", ended) : "");
  }
  function item(a) {
    const button = (word, mark, onclick) => el("button", { class: "btn btn-outline btn-sm with-ico", type: "button", "aria-label": `${word}: ${a.title}`, onclick }, icon(mark, 18), word);
    const until = a.showing ? `Shows until ${dayOf(a.show_until)}.`
      : a.ended_at ? `Ended early on ${dayOf(new Date(a.ended_at).toLocaleDateString("en-CA", { timeZone: ZONE }))}.` : `Ended after ${dayOf(a.show_until)}.`;
    return card(a, [el("p", { class: "an-dates" }, `Posted ${ago(Date.parse(a.posted_at)).toLowerCase()}. ${until}`), readers(a)],
      el("div", { class: "an-actions" }, ...(a.showing ? [button("Edit", "edit", () => openForm(a)), button("End now", "pause", () => end(a))] : []), button("Delete", "trash", () => remove(a))));
  }
  async function save(method, id, fields, done) {
    all = await api(method, `${path}${id}`, fields);
    draw();
    toast(done);
    changed?.();
  }
  const act = (...what) => save(...what).catch((e) => { toast(says(e)); render(); });
  async function end(a) {
    if (await ask(`End ${a.title}?`, leaves, "End now", "pause")) act("POST", `${a.id}/end/`, undefined, "Announcement ended.");
  }
  async function remove(a) {
    if (await ask(`Delete ${a.title}?`, gone, "Delete", "trash")) act("DELETE", `${a.id}/`, undefined, "Announcement deleted.");
  }
  return { render, save };
}

/** The window both forms open in. fields: what is inside. values(): what to send. a: the announcement being changed, if any. */
export function formWindow({ a, hint, fields, values, board, post, posted }) {
  const again = el("input", { type: "checkbox" });
  const error = el("p", { class: "form-error", role: "alert" });
  const send = el("button", { class: "btn", type: "submit" }, a ? "Save changes" : post);
  const dialog = el("dialog", { class: "staff an-form", "aria-labelledby": "an-form-h", onclose: () => dialog.remove() }, el("form", { onsubmit: async (e) => {
    e.preventDefault();
    error.textContent = "";
    send.disabled = true;
    try {
      if (a) await board.save("PUT", `${a.id}/`, { ...values(), notify_again: again.checked }, "Announcement saved.");
      else await board.save("POST", "", values(), posted);
      dialog.close();
    } catch (x) { error.textContent = says(x); send.disabled = false; }
  } },
    el("h2", { id: "an-form-h" }, a ? "Edit announcement" : "New announcement"), el("p", { class: "hint" }, hint), ...fields,
    a ? check(again, "Notify again", "Marks it unread for everyone, for a change they must see.") : "", error,
    el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, "Cancel"), send)));
  lockDialog(dialog);
  document.body.append(dialog);
  dialog.showModal();
}

export const input = (props) => el("input", { required: true, ...props });
export const check = (box, text, hint = "") => el("label", { class: "an-check" }, box, el("span", {}, text, hint && el("small", { class: "hint" }, hint)));
export const kindSelect = (kinds) => el("select", {}, ...kinds.map((k) => el("option", { value: k }, KINDS[k][0])));
export const untilInput = () => input({ type: "date", min: today() });
