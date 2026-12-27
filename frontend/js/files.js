// The school's shared file library: the same screen on the school admin, registrar, cashier and teacher dashboards.
// The API returns only this school's files and says which ones this person may remove.
import { api, apiFile, ApiError } from "./api.js";
import { lockDialog } from "./dialogs.js";
import { el, plural, when } from "./portal-kit.js";

const CATEGORIES = ["Forms", "Memos", "Reports", "Others"];
const TYPES = ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv,.jpg,.jpeg,.png";
const failed = (e) => (e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");
const size = (n) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);
const options = (first) => [first, ...CATEGORIES].map((c, i) => el("option", { value: i ? c : "" }, c));

/** say: shows a short message. Returns {root, reload}. */
export function makeFiles({ say }) {
  let data = { files: [], used_bytes: 0, max_bytes: 1, max_file_bytes: 0 }, removing = null;

  const file = el("input", { type: "file", accept: TYPES, id: "fl-file" });
  const category = el("select", { id: "fl-category" }, ...options("Choose a category"));
  const send = el("button", { class: "btn", type: "submit" }, "Upload file");
  const error = el("p", { class: "form-error", role: "alert" });
  const meter = el("meter", { min: 0, max: 1, low: 0.75, high: 0.9, optimum: 0, "aria-labelledby": "fl-space" });
  const space = el("span", { class: "panel-note", id: "fl-space" });
  const upload = el("form", { class: "fl-upload", novalidate: true, onsubmit: (e) => { e.preventDefault(); add(); } },
    el("label", {}, "File", file), el("label", {}, "Category", category), send);

  const query = el("input", { type: "search", placeholder: "File or uploader name", autocomplete: "off", oninput: () => draw() });
  const filter = el("select", { onchange: () => draw() }, ...options("All categories"));
  const list = el("div"), found = el("p", { class: "sr", role: "status" });

  const gone = el("p"), goneError = el("p", { class: "form-error", role: "alert" });
  const dialog = el("dialog", { "aria-labelledby": "fl-remove-h" },
    el("form", { onsubmit: (e) => { e.preventDefault(); remove(e.submitter); } }, el("h2", { id: "fl-remove-h" }, "Remove this file?"), gone, goneError,
      el("div", { class: "dlg-actions" }, el("button", { class: "btn btn-outline", type: "button", autofocus: true, onclick: () => dialog.close() }, "Keep file"),
        el("button", { class: "btn btn-danger", type: "submit" }, "Remove file"))));
  document.body.append(dialog);
  lockDialog(dialog);

  const root = el("div", {},
    el("section", { class: "panel", "aria-labelledby": "fl-add-h" }, el("div", { class: "panel-head" }, el("h2", { id: "fl-add-h" }, "Upload a file"), space),
      meter, upload, el("p", { class: "read-note" }, "PDF, Word, Excel, PowerPoint, text, CSV, JPG or PNG, up to 5 MB. All school staff can see and download what you upload."), error),
    el("section", { class: "panel", "aria-labelledby": "fl-list-h" }, el("div", { class: "panel-head" }, el("h2", { id: "fl-list-h" }, "School files")),
      el("div", { class: "toolbar" }, el("label", {}, "Search files", query), el("label", {}, "Category", filter)), found, list));

  async function add() {
    const chosen = file.files[0];
    error.textContent = !chosen ? "Choose a file." : !category.value ? "Choose a category."
      : chosen.size > data.max_file_bytes ? "The file is larger than 5 MB." : "";
    if (error.textContent) return;
    const body = new FormData();
    body.append("file", chosen);
    body.append("category", category.value);
    send.disabled = true;
    try {
      await api("POST", "/files/", body);
      upload.reset();
      say(`${chosen.name} uploaded`);
      await reload();
    } catch (e) { error.textContent = failed(e); }
    finally { send.disabled = false; }
  }

  async function download(f, button) {
    button.disabled = true;
    try {
      const url = URL.createObjectURL(await apiFile(`/files/${f.id}/download/`));
      el("a", { href: url, download: f.name }).click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) { say(failed(e)); await reload(); }
    finally { button.disabled = false; }
  }

  async function remove(button) {
    button.disabled = true;
    try {
      await api("DELETE", `/files/${removing.id}/`);
      dialog.close();
      say(`${removing.name} removed`);
      await reload();
    } catch (e) { goneError.textContent = failed(e); }
    finally { button.disabled = false; }
  }

  function row(f) {
    const act = (label, cls, run) => el("button", { class: `btn btn-sm ${cls}`, type: "button", "aria-label": `${label} ${f.name}`, onclick: (e) => run(e.currentTarget) }, label);
    return el("tr", {},
      el("td", {}, el("span", { class: "u-name fl-name" }, f.name), el("span", { class: "u-email" }, size(f.size))),
      el("td", { "data-label": "Category" }, f.category),
      el("td", { "data-label": "Uploaded by" }, f.mine ? "You" : f.uploader_name, el("span", { class: "u-email" }, f.uploader_role)),
      el("td", { "data-label": "Uploaded" }, when(f.created_at)),
      el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, act("Download", "btn-outline", (b) => download(f, b)),
        f.removable ? act("Remove", "btn-danger", () => { removing = f; gone.textContent = `${f.name} will be deleted for everyone. This cannot be undone.`; goneError.textContent = ""; dialog.showModal(); }) : "")));
  }

  function draw() {
    const needle = query.value.trim().toLowerCase();
    const shown = data.files.filter((f) => (!filter.value || f.category === filter.value) && `${f.name} ${f.uploader_name}`.toLowerCase().includes(needle));
    const narrowed = needle || filter.value;
    found.textContent = narrowed ? `${plural(shown.length, "file")} found` : "";
    meter.value = data.used_bytes / data.max_bytes;
    space.textContent = `${data.used_bytes ? size(data.used_bytes) : "0 KB"} of ${Math.round(data.max_bytes / 1024 / 1024)} MB used`;
    list.replaceChildren(shown.length
      ? el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, "School files"),
        el("thead", {}, el("tr", {}, ...["File", "Category", "Uploaded by", "Uploaded", ""].map((h) => el("th", { scope: "col" }, h || el("span", { class: "sr" }, "Actions"))))),
        el("tbody", {}, ...shown.map(row))))
      : el("p", {}, narrowed ? "No file matches. Check the name or choose All categories." : "No files yet. Upload the first one above."));
  }

  async function reload() {
    try { data = await api("GET", "/files/"); }
    catch (e) { say(failed(e)); return; }
    draw();
  }

  return { root, reload };
}
