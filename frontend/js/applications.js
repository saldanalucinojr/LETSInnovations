// Student applications: the list and the review dialog, shared by the school admin and the registrar.
// The API only returns this school's applications.
import { ZONE } from "./time.js";
import { api, ApiError } from "./api.js";
import { withIcon } from "./charts.js";
import { TOO_SHORT } from "./credentials.js";
import { lockDialog } from "./dialogs.js";
import { buildFields, documentBoxes, OLD } from "./enroll-fields.js";
import { addPasswordEye, addRetype, NO_MATCH } from "./password-eye.js";
import { el, plural } from "./portal-kit.js";
import { setSection } from "./sections.js";

const date = (iso) => new Date(iso).toLocaleDateString("en-US", { dateStyle: "medium", timeZone: ZONE });
const failed = (e) => (e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.");

/** say: shows a short message. sections: async () => this school's sections, only for the school admin, who alone may choose one. */
export function makeApplications({ say, sections = null, onApproved = () => {}, onChange = () => {} }) {
  let list = [], open = null;
  // The search box stays outside the lists that get redrawn, so typing never loses the cursor.
  const query = el("input", { type: "search", placeholder: "Transaction no., name, guardian, phone or LRN", autocomplete: "off", oninput: () => draw() });
  const search = el("div", { class: "toolbar one", hidden: true }, el("label", {}, "Search applications", query));
  const lists = el("div"), found = el("p", { class: "sr", role: "status" });
  const root = el("div", {}, search, found, lists);
  const fields = buildFields("ap"), docs = documentBoxes("ap");
  const title = el("h2", { id: "ap-title" }), notes = el("div"), consent = el("p", { class: "read-note" }), error = el("p", { class: "form-error", role: "alert" });
  const number = el("input", { id: "ap-no", readonly: true }), section = el("select", { id: "ap-section" });
  // The log in of a new student: their LRN, and the password they chose on the form unless staff type another.
  const username = el("input", { id: "ap-username", readonly: true, "aria-describedby": "ap-username-hint" }), usernameHint = el("small", { class: "hint", id: "ap-username-hint" });
  const password = el("input", { id: "ap-password", type: "password", maxlength: 256, autocomplete: "new-password", "aria-describedby": "ap-password-hint" });
  const passwordHint = el("small", { class: "hint", id: "ap-password-hint" });
  const login = [el("label", { for: "ap-username" }, "Username", username, usernameHint), el("label", { for: "ap-password" }, el("span", {}, "Password"), password, passwordHint)];
  addPasswordEye(password);
  const passwordAgain = addRetype(password);
  login.push(passwordAgain.closest("label"));
  const showUsername = () => { // open.username: chosen on the form before the LRN became the username
    const lrn = fields.inputs.lrn.value.trim();
    username.value = open.username || lrn || open.transaction_no;
    usernameHint.textContent = open.username ? "They chose it on the form" : lrn ? "The student's LRN" : "The transaction number, until you add the LRN";
  };
  fields.inputs.lrn.addEventListener("input", showUsername);
  const reason = el("textarea", { id: "ap-reason", rows: 2, maxlength: 300 });
  const button = (label, cls, run) => el("button", { class: `btn ${cls}`, type: "button", onclick: run }, label);
  const approveBtn = withIcon("check", el("button", { class: "btn", type: "submit" }, "Approve"));
  const saveBtn = button("Save changes", "btn-outline", () => run(async () => { await save(); await reload(); return `Saved changes to ${open.name}`; }));
  const rejectBtn = withIcon("x", button("Reject", "btn-danger", () => {
    if (rejectBox.hidden) { rejectBox.hidden = false; reason.focus(); return; }
    if (!reason.value.trim()) { error.textContent = "Enter the reason for rejecting."; reason.focus(); return; }
    run(async () => { await api("POST", `/applications/${open.id}/reject/`, { reason: reason.value.trim() }); await reload(); return `Rejected ${open.name}`; });
  }));
  const rejectBox = el("label", { hidden: true }, "Reason for rejecting", reason, el("small", { class: "hint" }, "Only staff see this. The application is deleted after 7 days. Select Reject again to confirm."));
  const dialog = el("dialog", { class: "enroll", "aria-labelledby": "ap-title" },
    el("form", { novalidate: true, onsubmit: (e) => { e.preventDefault(); approve(); } }, title, notes, ...fields.groups, docs.node,
      el("fieldset", { class: "ef-group" }, el("legend", {}, "Approval"), el("div", { class: "ef-grid" },
        el("label", {}, "Enrollment Transaction No.", number, el("small", { class: "hint" }, "Given to the family when they sent the form.")),
        sections ? el("label", {}, "Section", section) : "", ...login)),
      consent, rejectBox, error,
      el("div", { class: "dlg-actions" }, button("Close", "btn-outline", () => dialog.close()), rejectBtn, saveBtn, approveBtn)));
  document.body.append(dialog);
  lockDialog(dialog);

  // One request at a time, so a double click cannot approve twice. On success the dialog closes.
  async function run(action) {
    error.textContent = "";
    const buttons = [approveBtn, saveBtn, rejectBtn];
    buttons.forEach((b) => { b.disabled = true; });
    try {
      const message = await action();
      if (message) { dialog.close(); say(message); }
    } catch (e) {
      error.textContent = failed(e);
      if (e instanceof ApiError) { const name = Object.keys(e.body ?? {})[0]; (({ password })[name] ?? { focus: () => fields.point(name) }).focus(); }
    } finally { buttons.forEach((b) => { b.disabled = false; }); }
  }
  async function save() {
    const problem = fields.check();
    if (problem) throw new ApiError(400, { detail: problem });
    await api("PATCH", `/applications/${open.id}/`, { ...fields.get(), documents: docs.get() });
  }
  async function approve() {
    await run(async () => {
      if (open.kind !== OLD && password.value.length < 8 && (password.value || !open.has_password)) { password.focus(); throw new ApiError(400, { detail: TOO_SHORT }); }
      if (open.kind !== OLD && password.value !== passwordAgain.value) { passwordAgain.focus(); throw new ApiError(400, { detail: NO_MATCH }); }
      await save();
      const made = await api("POST", `/applications/${open.id}/approve/`, { ...(sections && { section: section.value ? Number(section.value) : null }), ...(password.value && { password: password.value }) });
      await Promise.all([reload(), onApproved()]).catch(() => {}); // the student exists now, whatever a refresh does
      return `Approved ${made.name}. They log in as ${made.login}`;
    });
  }

  async function review(id) {
    let all;
    try { [open, all] = await Promise.all([api("GET", `/applications/${id}/`), sections?.()]); }
    catch (e) { say(failed(e)); return reload().catch(() => {}); }
    title.textContent = open.name;
    notes.replaceChildren(...open.duplicates.map((d) => el("p", { class: "notice" }, `Possible duplicate: ${d}`)));
    if (open.active_elsewhere) notes.append(el("p", { class: "notice" }, "This LRN is still active at another school. You can approve this student after that school sets them to Inactive. If the LRN is wrong, correct it below."));
    const old = open.kind === OLD, { kind } = fields.inputs;
    if (old) notes.prepend(el("p", { class: "notice" }, `Old student, now in ${open.current_grade || "no grade"}. When you approve, they move to ${open.grade} and keep the same log in.`));
    kind.disabled = old;
    fields.set(open);
    docs.set(open.documents);
    number.value = open.transaction_no;
    login.forEach((l) => { l.hidden = old; }); // an old student keeps the log in they have
    showUsername(); password.value = passwordAgain.value = "";
    passwordHint.textContent = open.has_password ? "They chose one on the form. Leave this blank to keep it" : "They chose none. Type at least 8 characters, not only numbers, and tell it to them";
    if (sections) setSection(fields.inputs.grade, section, all);
    consent.textContent = `Sent ${date(open.created_at)}. ${open.consent_name} (${open.consent_role.toLowerCase()}) agreed to the privacy notice.`;
    rejectBox.hidden = true; reason.value = ""; error.textContent = "";
    dialog.showModal();
    dialog.scrollTop = 0;
    title.tabIndex = -1; title.focus();
  }

  const table = (caption, heads, rows) => el("div", { class: "table-wrap" }, el("table", { class: "single" }, el("caption", { class: "sr" }, caption),
    el("thead", {}, el("tr", {}, ...heads.map((h) => el("th", { scope: "col" }, h || el("span", { class: "sr" }, "Actions"))))), el("tbody", {}, ...rows)));
  // Every word typed must match, in any order: "lia reyes" finds "Reyes, Lia". Phones also match when typed without spaces.
  const matches = (a, words) => {
    const text = [a.transaction_no, a.name, a.guardian_name, a.guardian_phone, a.contact_number, a.lrn, ...[a.guardian_phone, a.contact_number].map((p) => p.replace(/\D/g, ""))].join(" ").toLowerCase();
    return words.every((w) => text.includes(w));
  };
  function draw() {
    const words = query.value.toLowerCase().split(/[\s,]+/).filter(Boolean);
    const exact = list.filter((a) => a.transaction_no === words[0]); // a whole transaction number shows only that application, not phones that contain it
    const shown = words.length === 1 && exact.length ? exact : list.filter((a) => matches(a, words));
    const of = (status) => [shown, list].map((l) => l.filter((a) => a.status === status));
    const [pending, allPending] = of("Pending"), [rejected, allRejected] = of("Rejected");
    const count = (some, all) => (words.length ? `${some.length} of ${all.length}` : `${all.length}`);
    search.hidden = !list.length;
    found.textContent = words.length ? `${plural(shown.length, "application")} found` : "";
    lists.replaceChildren(
      el("section", { class: "panel", "aria-labelledby": "ap-pending" }, el("div", { class: "panel-head" }, el("h2", { id: "ap-pending" }, "Online applications"), el("span", { class: "panel-note" }, `${count(pending, allPending)} pending`)),
        pending.length ? table("Pending applications", ["Student", "Transaction no.", "Grade", "Guardian", "Sent", ""], pending.map((a) => el("tr", {},
          el("td", {}, el("span", { class: "u-name" }, a.name), el("span", { class: "u-email" }, a.kind)),
          el("td", { "data-label": "Transaction no." }, a.transaction_no),
          el("td", { "data-label": "Grade" }, a.grade), el("td", { "data-label": "Guardian" }, [a.guardian_name, a.guardian_phone].filter(Boolean).join(", ")), el("td", { "data-label": "Sent" }, date(a.created_at)),
          el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Review ${a.name}`, onclick: () => review(a.id) }, "Review"))))))
          : el("p", {}, allPending.length ? "No pending application matches. Check what you typed. If it was already approved, look for the student by name or LRN in the student list." : "No applications are waiting. They appear here when someone sends your school's registration form.")),
      rejected.length ? el("section", { class: "panel", "aria-labelledby": "ap-rejected" }, el("div", { class: "panel-head" }, el("h2", { id: "ap-rejected" }, "Rejected"), el("span", { class: "panel-note" }, `${words.length ? count(rejected, allRejected) : plural(allRejected.length, "application")}, deleted after 7 days`)),
        table("Rejected applications", ["Student", "Transaction no.", "Grade", "Reason", "Rejected"], rejected.map((a) => el("tr", {},
          el("td", {}, el("span", { class: "u-name" }, a.name), el("span", { class: "u-email" }, a.guardian_phone || a.contact_number)), el("td", { "data-label": "Transaction no." }, a.transaction_no), el("td", { "data-label": "Grade" }, a.grade), el("td", { "data-label": "Reason" }, a.reason),
          el("td", { "data-label": "Rejected" }, date(a.decided_at), el("span", { class: "u-email" }, a.decided_by)))))) : "");
  }
  async function reload() { list = await api("GET", "/applications/"); draw(); onChange(); }
  return { root, reload, review };
}
