// The school's shared files: the same screen on the school admin, registrar, cashier and teacher dashboards.
// The API says which folders this person may open, returns only the files in those, and says which ones they may move or remove.
import { api, apiFile, ApiError } from "./api.js";
import { icon } from "./charts.js";
import { lockDialog } from "./dialogs.js";
import { el, plural, when } from "./portal-kit.js";
import { ZONE, now, today } from "./time.js";

const TONES = { Academic: "edit", "Student Records": "add", HR: "hold", Accounting: "file" };
const KINDS = { PDF: ["pdf"], Word: ["doc", "docx"], Excel: ["xls", "xlsx", "csv"], PowerPoint: ["ppt", "pptx"], Picture: ["jpg", "jpeg", "png"], Text: ["txt"] };
const TYPES = Object.values(KINDS).flat().map((e) => `.${e}`).join(",");
const RECENT = 5;
const failed = (e) => (e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
const size = (n) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);
const ending = (name) => name.split(".").pop().toLowerCase();
const month = (iso) => new Intl.DateTimeFormat("en-CA", { timeZone: ZONE, year: "numeric", month: "2-digit" }).format(new Date(iso));
const select = (...options) => el("select", {}, ...options.map(([value, words]) => el("option", { value }, words)));

/** say: shows a short message. Returns {root, reload}. */
export function makeFiles({ say }) {
  let data = { files: [], folders: [], year_started: null, used_bytes: 0, max_bytes: 1, max_file_bytes: 0 };
  let folder = "", chosen = null; // the folder being looked at, and the file a window is about

  // search and filter
  const query = el("input", { type: "search", autocomplete: "off", oninput: () => draw() });
  const kind = select(["", "All types"], ...Object.keys(KINDS).map((k) => [k, k]));
  const by = select(["", "Anyone"], ["mine", "Only me"], ...["School admin", "Registrar", "Cashier", "Teacher"].map((r) => [r, r]));
  const date = select(["", "Any time"], ["week", "Last 7 days"], ["month", "This month"], ["year", "This school year"]);
  const filters = [kind, by, date];
  filters.forEach((f) => f.addEventListener("change", () => draw()));
  const filterButton = el("button", { class: "btn btn-outline", type: "button", "aria-expanded": "false", "aria-controls": "fl-filters",
    onclick: () => { panel.hidden = !panel.hidden; filterButton.setAttribute("aria-expanded", String(!panel.hidden)); } }, "Filter");
  const clear = el("button", { class: "btn btn-outline", type: "button", onclick: () => { filters.forEach((f) => { f.value = ""; }); draw(); kind.focus(); } }, "Clear filters");
  const panel = el("div", { class: "toolbar fl-filters", id: "fl-filters", hidden: true },
    el("label", {}, "File type", kind), el("label", {}, "Uploaded by", by), el("label", {}, "Date uploaded", date), clear);

  const cards = el("div", { class: "fl-folders" }), head = el("div", { class: "fl-head" }), list = el("div"), found = el("p", { class: "sr", role: "status" });
  const meter = el("meter", { min: 0, max: 1, low: 0.75, high: 0.9, optimum: 0, "aria-labelledby": "fl-space" }), space = el("p", { class: "panel-note", id: "fl-space" });

  /** One window with a form. run() gets the work done and returns the message to show. */
  function windowFor(id, title, body, words, danger, run) {
    const error = el("p", { class: "form-error", role: "alert" }), ok = el("button", { class: `btn ${danger ? "btn-danger" : ""}`, type: "submit" }, words);
    const dialog = el("dialog", { "aria-labelledby": id }, el("form", { novalidate: true, onsubmit: async (e) => {
      e.preventDefault();
      error.textContent = "";
      ok.disabled = true;
      try { const message = await run(); dialog.close(); say(message); await reload(); }
      catch (x) { error.textContent = x.name === "Check" ? x.message : failed(x); }
      finally { ok.disabled = false; }
    } }, el("h2", { id }, title), ...body, error,
      el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", "data-close": true }, danger ? "Keep file" : "Cancel"), ok)));
    document.body.append(dialog);
    lockDialog(dialog);
    return { open() { error.textContent = ""; dialog.showModal(); } };
  }
  const check = (ok, message, input) => { if (!ok) { input.focus(); throw Object.assign(new Error(message), { name: "Check" }); } };
  /** Only the folders this person can open are offered. */
  const places = (into, picked, without) => into.replaceChildren(el("option", { value: "" }, "Choose a folder"),
    ...data.folders.filter((f) => f.open && f.name !== without).map((f) => el("option", { value: f.name, selected: f.name === picked }, f.name)));

  const file = el("input", { type: "file", accept: TYPES }), place = el("select"), newPlace = el("select"), moving = el("p"), gone = el("p");
  const upload = windowFor("fl-add-h", "Upload a file", [
    el("label", {}, "File", file), el("label", {}, "Folder", place),
    el("p", { class: "read-note" }, "PDF, Word, Excel, PowerPoint, text, CSV, JPG or PNG, up to 5 MB. Everyone who can open the folder can see and download the file."),
  ], "Upload file", false, async () => {
    const picked = file.files[0], body = new FormData();
    check(picked, "Choose a file.", file);
    check(place.value, "Choose a folder.", place);
    check(picked.size <= data.max_file_bytes, "The file is larger than 5 MB.", file);
    body.append("file", picked);
    body.append("category", place.value);
    await api("POST", "/files/", body);
    return `${picked.name} uploaded to ${place.value}`;
  });
  const mover = windowFor("fl-move-h", "Move this file", [moving, el("label", {}, "New folder", newPlace)], "Move file", false, async () => {
    check(newPlace.value, "Choose a folder.", newPlace);
    await api("PATCH", `/files/${chosen.id}/`, { category: newPlace.value });
    return `${chosen.name} moved to ${newPlace.value}`;
  });
  const remover = windowFor("fl-remove-h", "Remove this file?", [gone], "Remove file", true, async () => {
    await api("DELETE", `/files/${chosen.id}/`);
    return `${chosen.name} removed`;
  });

  const uploadButton = el("button", { class: "btn btn-big", type: "button", onclick: () => { file.value = ""; places(place, folder); upload.open(); } }, "Upload file");
  const root = el("section", { class: "panel fl", "aria-label": "School files" },
    el("div", { class: "toolbar fl-bar" }, el("label", {}, el("span", { class: "sr" }, "Search files"), query), filterButton), panel,
    cards, head, found, list, el("div", { class: "fl-foot" }, meter, space), uploadButton);

  async function download(f, button) {
    button.disabled = true;
    try {
      const url = URL.createObjectURL(await apiFile(`/files/${f.id}/download/`));
      el("a", { href: url, download: f.name }).click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) { say(failed(e)); await reload(); }
    finally { button.disabled = false; }
  }

  function go(name) {
    folder = name;
    query.value = "";
    draw();
    (name ? head.querySelector("h2") : cards.querySelector("button"))?.focus();
  }

  function card({ name, open }) {
    const count = data.files.filter((f) => f.category === name).length;
    const inside = [icon(open ? "folder" : "lock", 26), el("strong", {}, name), el("span", {}, open ? plural(count, "file") : "Locked for your role")];
    return open ? el("button", { type: "button", class: "fl-folder", "data-tone": TONES[name], onclick: () => go(name) }, ...inside)
      : el("div", { class: "fl-folder is-locked" }, ...inside);
  }

  function row(f) {
    const act = (label, cls, run) => el("button", { class: `btn btn-sm ${cls}`, type: "button", "aria-label": `${label} ${f.name}`, onclick: (e) => run(e.currentTarget) }, label);
    const canMove = f.changeable && data.folders.filter((x) => x.open).length > 1;
    return el("li", {}, el("span", { class: "fl-mark", "data-tone": TONES[f.category] }, icon("file", 24)),
      el("div", { class: "fl-what" }, el("strong", {}, f.name), el("span", {}, `${folder ? "" : `${f.category}, `}${when(f.created_at)}`), el("span", {}, `${f.mine ? "You" : `${f.uploader_name} (${f.uploader_role})`}, ${size(f.size)}`)),
      el("span", { class: "fl-type" }, ending(f.name).toUpperCase()),
      el("div", { class: "row-actions" }, act("Download", "btn-outline", (b) => download(f, b)),
        canMove ? act("Move", "btn-outline", () => { chosen = f; moving.textContent = `${f.name} is in ${f.category}. Only people who can open the new folder will see it.`; places(newPlace, "", f.category); mover.open(); }) : "",
        f.changeable ? act("Remove", "btn-danger", () => { chosen = f; gone.textContent = `${f.name} will be deleted for everyone. This cannot be undone.`; remover.open(); }) : ""));
  }

  const since = { week: (f) => now() - Date.parse(f.created_at) < 7 * 864e5, month: (f) => month(f.created_at) === today().slice(0, 7),
    year: (f) => !data.year_started || f.created_at >= data.year_started };

  function draw() {
    const needle = query.value.trim().toLowerCase(), used = filters.filter((f) => f.value).length, narrowed = needle || used;
    const inFolder = data.files.filter((f) => !folder || f.category === folder);
    const match = inFolder.filter((f) => `${f.name} ${f.uploader_name}`.toLowerCase().includes(needle) && (!kind.value || KINDS[kind.value].includes(ending(f.name)))
      && (!by.value || (by.value === "mine" ? f.mine : f.uploader_role === by.value)) && (!date.value || since[date.value](f)));
    const shown = folder || narrowed ? match : match.slice(0, RECENT);
    query.placeholder = folder ? `Search in ${folder}` : "Search files or people";
    filterButton.textContent = used ? `Filter (${used})` : "Filter";
    clear.hidden = !used;
    cards.hidden = Boolean(folder);
    cards.replaceChildren(...data.folders.map(card));
    head.replaceChildren(folder ? el("button", { class: "btn btn-outline", type: "button", onclick: () => go("") }, "Back to all folders") : "",
      el("h2", { tabindex: "-1" }, folder || (narrowed ? "Files found" : "Recently uploaded")), el("span", { class: "panel-note" }, folder || narrowed ? plural(shown.length, "file") : ""));
    found.textContent = narrowed ? `${plural(shown.length, "file")} found` : "";
    list.replaceChildren(shown.length ? el("ul", { class: "fl-list" }, ...shown.map(row))
      : el("p", { class: "fl-none" }, narrowed ? "No file matches. Check the name or clear the filters." : folder ? `${folder} has no files yet. Upload the first one below.` : "No files yet. Upload the first one below."));
    meter.value = data.used_bytes / data.max_bytes;
    space.textContent = `${data.used_bytes ? size(data.used_bytes) : "0 KB"} of ${Math.round(data.max_bytes / 1024 / 1024)} MB used by your school`;
  }

  async function reload() {
    try { data = await api("GET", "/files/"); }
    catch (e) { say(failed(e)); return; }
    draw();
  }

  return { root, reload };
}
