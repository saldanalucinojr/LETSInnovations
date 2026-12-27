// School admin > Academics: school years, sections (with an adviser) and subjects (with a teacher in each section).
import { api } from "./api.js";
import { GRADES } from "./grades.js";
import { DAYS, span, weekGrid } from "./timetable.js";
import { today } from "./time.js";

const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** `h` gives the page helpers: $, el, commit(action, fail), ask(title, text, ok), toast(msg), teachers() */
export function makeAcademics(h) {
  const { $, el, commit, ask, toast } = h;
  let data = { years: [], sections: [], subjects: [], slots: [] };
  let ttFilter = ""; // "s:<section id>" or "t:<teacher id>"
  let yearId = null;
  let openSection = null; // id of the section whose subjects dialog is open

  const year = () => data.years.find((y) => y.id === yearId);
  const teacherOptions = (none) => [["", none], ...h.teachers().map((t) => [String(t.id), t.name])];
  const toId = (v) => (v === "" ? null : Number(v));
  const failToast = (m) => toast(m);

  async function load() {
    data = await api("GET", "/school/academics/");
    // The server sorts grade levels as text ("Grade 10" before "Grade 2"); show them in school order, K-1 to Grade 12.
    data.sections.sort((a, b) => GRADES.indexOf(a.grade_level) - GRADES.indexOf(b.grade_level) || a.name.localeCompare(b.name, undefined, { numeric: true }));
    if (!data.years.some((y) => y.id === yearId)) yearId = (data.years.find((y) => y.is_current) ?? data.years[0])?.id ?? null;
  }

  /* ---------- one small form dialog for years, sections and subjects ---------- */
  function openForm({ title, submit, fields, save, remove }) {
    $("ac-title").textContent = title;
    $("ac-submit").textContent = submit;
    $("ac-error").textContent = "";
    $("ac-remove").hidden = !remove;
    $("ac-remove").onclick = async () => { if (await commit(remove, (m) => { $("ac-error").textContent = m; })) $("ac-dialog").close(); };
    const inputs = fields.map((f) => {
      if (f.type === "days") {
        const input = el("fieldset", { class: "days" }, el("legend", {}, f.label),
          ...DAYS.map((d, i) => el("label", {}, el("input", { type: "checkbox", value: String(i) }), d)));
        return { f, input };
      }
      const input = f.type === "select"
        ? el("select", {}, ...f.options.map(([v, t, off]) => el("option", { value: v, disabled: !!off }, t)))
        : el("input", f.type === "check" ? { type: "checkbox" } : { type: f.type === "time" ? "time" : "text", autocomplete: "off", placeholder: f.placeholder ?? null });
      if (f.type === "check") input.checked = !!f.value; else input.value = f.value ?? "";
      return { f, input };
    });
    $("ac-fields").replaceChildren(...inputs.map(({ f, input }) => f.type === "check"
      ? el("label", { class: "check" }, input, f.label)
      : f.type === "days" ? input : el("label", {}, f.label, input)));
    $("ac-form").onsubmit = async (e) => {
      e.preventDefault();
      const values = Object.fromEntries(inputs.map(({ f, input }) => [f.key, f.type === "check" ? input.checked
        : f.type === "days" ? [...input.querySelectorAll(":checked")].map((c) => Number(c.value)) : input.value.trim()]));
      const missing = inputs.find(({ f }) => f.required && !values[f.key].length);
      if (missing) {
        $("ac-error").textContent = missing.f.type === "days" ? "Tick at least one day." : `Enter ${missing.f.what}.`;
        (missing.f.type === "days" ? missing.input.querySelector("input") : missing.input).focus();
        return;
      }
      if (await commit(() => save(values), (m) => { $("ac-error").textContent = m; })) $("ac-dialog").close();
    };
    $("ac-dialog").showModal();
    inputs[0].input.focus();
  }

  // The school years to pick from: this year's and the five after it, minus those already added. The server refuses past ones.
  const yearOptions = (own) => {
    const first = Number(today().slice(0, 4)), taken = new Set(data.years.map((y) => y.name));
    const names = Array.from({ length: 6 }, (_, i) => `${first + i}-${first + i + 1}`).filter((n) => !taken.has(n));
    return [...new Set(own ? [own, ...names] : names)].sort().map((n) => [n, n]);
  };

  const addYear = () => openForm({
    title: "Add school year", submit: "Add school year",
    fields: [{ key: "name", label: "School year", what: "the school year", type: "select", options: yearOptions(), value: yearOptions()[0]?.[0], required: true },
      { key: "is_current", label: "Make this the current school year", type: "check", value: !data.years.length }],
    save: async (v) => { const y = await api("POST", "/school/academics/years/", v); yearId = y.id; toast(`School year ${y.name} added`); },
  });
  const editYear = (y) => openForm({
    title: "Edit school year", submit: "Save changes",
    fields: [{ key: "name", label: "School year", what: "the school year", type: "select", options: yearOptions(y.name), value: y.name, required: true },
      { key: "is_current", label: "Make this the current school year", type: "check", value: y.is_current }],
    save: async (v) => { await api("PATCH", `/school/academics/years/${y.id}/`, v); toast("School year saved"); },
  });
  const removeYear = async (y) => {
    if (!(await ask(`Remove school year ${y.name}?`, "A school year with sections cannot be removed. Remove its sections first.", "Remove school year"))) return;
    if (await commit(() => api("DELETE", `/school/academics/years/${y.id}/`), failToast)) toast(`School year ${y.name} removed`);
  };

  // A teacher advises one section per school year, so teachers already advising another section are shown but cannot be picked.
  const adviserOptions = (s) => {
    const busy = new Map(yearSections().filter((x) => x.adviser && x.id !== s?.id).map((x) => [x.adviser, secLabel(x)]));
    return [["", "No adviser yet"], ...h.teachers().map((t) => [String(t.id), busy.has(t.id) ? `${t.name} (adviser of ${busy.get(t.id)})` : t.name, busy.has(t.id)])];
  };
  const sectionForm = (s) => openForm({
    title: s ? "Edit section" : "Add section", submit: s ? "Save changes" : "Add section",
    fields: [
      { key: "grade_level", label: "Grade level", what: "the grade level", type: "select", options: [["", "Select grade"], ...GRADES.map((g) => [g, g])], value: s?.grade_level, required: true },
      { key: "name", label: "Section name", what: "the section name, for example Rose", placeholder: "Rose", value: s?.name, required: true },
      { key: "adviser", label: "Adviser", type: "select", options: adviserOptions(s), value: s?.adviser ? String(s.adviser) : "" },
    ],
    save: async (v) => {
      const body = { grade_level: v.grade_level, name: v.name, adviser: toId(v.adviser) };
      if (s) await api("PATCH", `/school/academics/sections/${s.id}/`, body);
      else await api("POST", "/school/academics/sections/", { ...body, school_year: yearId });
      toast(s ? "Section saved" : `Section ${v.grade_level} ${v.name} added`);
    },
  });
  const removeSection = async (s) => {
    if (!(await ask(`Remove ${s.grade_level} ${s.name}?`, "The section, its subject teachers and its timetable periods are removed. Students and subjects stay. A section with recorded grades cannot be removed.", "Remove section"))) return;
    if (await commit(() => api("DELETE", `/school/academics/sections/${s.id}/`), failToast)) toast("Section removed");
  };

  const subjectForm = (s) => openForm({
    title: s ? "Edit subject" : "Add subject", submit: s ? "Save changes" : "Add subject",
    fields: [{ key: "name", label: "Subject name", what: "the subject name, for example Mathematics", placeholder: "Mathematics", value: s?.name, required: true }],
    save: async (v) => { await api(s ? "PATCH" : "POST", `/school/academics/subjects/${s ? s.id + "/" : ""}`, v); toast(s ? "Subject saved" : `${v.name} added`); },
  });
  const removeSubject = async (s) => {
    if (!(await ask(`Remove ${s.name}?`, "It is removed from every section that has it. A subject with recorded grades cannot be removed.", "Remove subject"))) return;
    if (await commit(() => api("DELETE", `/school/academics/subjects/${s.id}/`), failToast)) toast(`${s.name} removed`);
  };

  /* ---------- the master timetable ---------- */
  const secLabel = (s) => `${s.grade_level} ${s.name}`;
  const yearSections = () => data.sections.filter((s) => s.school_year === yearId);
  const yearSlots = () => { const ids = new Set(yearSections().map((s) => s.id)); return data.slots.filter((p) => ids.has(p.section)); };
  const inFilter = (p) => !ttFilter || (ttFilter[0] === "s" ? p.section === Number(ttFilter.slice(2)) : p.teacher === Number(ttFilter.slice(2)));

  function periodForm(p) {
    const sectionOnly = ttFilter.startsWith("s:") ? Number(ttFilter.slice(2)) : null;
    const links = yearSections().filter((s) => !sectionOnly || s.id === sectionOnly || p?.section === s.id)
      .flatMap((s) => s.subjects.map((l) => [String(l.id), `${secLabel(s)}: ${l.subject_name}${l.teacher_name ? ` (${l.teacher_name})` : ""}`]));
    if (!links.length) return toast("Put a subject in a section first, from the Subjects button on a section.");
    openForm({
      title: p ? "Edit period" : "Add period", submit: p ? "Save changes" : "Add period",
      fields: [
        { key: "section_subject", label: "Subject and section", what: "the subject", type: "select", options: p ? links : [["", "Choose a subject"], ...links], value: p ? String(p.section_subject) : "", required: true },
        p ? { key: "day", label: "Day", type: "select", options: DAYS.map((d, i) => [String(i), d]), value: String(p.day) }
          : { key: "days", label: "Days", type: "days", required: true },
        { key: "start_time", label: "Starts", what: "the start time", type: "time", value: p?.start_time ?? "", required: true },
        { key: "end_time", label: "Ends", what: "the end time", type: "time", value: p?.end_time ?? "", required: true },
        { key: "room", label: "Room (optional)", placeholder: "Room 101", value: p?.room ?? "" },
      ],
      save: async (v) => {
        const body = { section_subject: Number(v.section_subject), ...(p ? { day: Number(v.day) } : { days: v.days }), start_time: v.start_time, end_time: v.end_time, room: v.room };
        await api(p ? "PATCH" : "POST", `/school/academics/slots/${p ? p.id + "/" : ""}`, body);
        toast(p ? "Period saved" : v.days.length > 1 ? `${v.days.length} periods added` : "Period added");
      },
      remove: p ? async () => { await api("DELETE", `/school/academics/slots/${p.id}/`); toast("Period removed"); } : null,
    });
  }

  function renderTimetable() {
    const secs = yearSections();
    const teachers = h.teachers().filter((t) => secs.some((s) => s.subjects.some((l) => l.teacher === t.id)));
    const sel = $("ac-tt-filter");
    const opts = [el("option", { value: "" }, "Whole school"),
      ...(secs.length ? [el("optgroup", { label: "One section" }, ...secs.map((s) => el("option", { value: `s:${s.id}` }, secLabel(s))))] : []),
      ...(teachers.length ? [el("optgroup", { label: "One teacher" }, ...teachers.map((t) => el("option", { value: `t:${t.id}` }, t.name)))] : [])];
    sel.replaceChildren(...opts);
    if (![...sel.options].some((o) => o.value === ttFilter)) ttFilter = "";
    sel.value = ttFilter;
    const rows = yearSlots().filter(inFilter);
    $("ac-tt-note").textContent = plural(rows.length, "period");
    $("ac-tt-grid").replaceChildren(rows.length
      ? weekGrid(rows, { line: (s) => (ttFilter.startsWith("s:") ? s.teacher_name ?? "No teacher yet" : ttFilter ? s.section_name : `${s.section_name}, ${s.teacher_name ?? "no teacher"}`), onPick: periodForm })
      : el("p", { class: "muted" }, secs.length ? "No periods yet. Select Add period, then choose a subject, a day and the times." : "Add a section first. Periods belong to the subjects of a section."));
  }

  /* ---------- the subjects of one section, each with its teacher ---------- */
  function renderSectionSubjects() {
    const s = data.sections.find((x) => x.id === openSection);
    if (!s) return $("ac-sub-dialog").close();
    $("ac-sub-title").textContent = `Subjects in ${s.grade_level} ${s.name}`;
    const taken = new Set(s.subjects.map((l) => l.subject));
    const free = data.subjects.filter((x) => !taken.has(x.id));
    const act = (fn) => async () => { if (await commit(fn, failToast)) renderSectionSubjects(); };
    $("ac-sub-list").replaceChildren(...(s.subjects.length ? s.subjects.map((l) => {
      const sel = el("select", { "aria-label": `Teacher for ${l.subject_name}` }, ...teacherOptions("No teacher yet").map(([v, t]) => el("option", { value: v }, t)));
      sel.value = l.teacher ? String(l.teacher) : "";
      sel.addEventListener("change", act(() => api("PATCH", `/school/academics/section-subjects/${l.id}/`, { teacher: toId(sel.value) })));
      return el("li", {}, el("strong", {}, l.subject_name), sel,
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Remove ${l.subject_name}`, onclick: act(() => api("DELETE", `/school/academics/section-subjects/${l.id}/`)) }, "Remove"));
    }) : [el("li", { class: "none" }, "No subjects in this section yet.")]));
    const pick = el("select", { "aria-label": "Subject to add" }, ...[["", free.length ? "Choose a subject" : "No subjects left to add"], ...free.map((x) => [String(x.id), x.name])].map(([v, t]) => el("option", { value: v }, t)));
    const teacher = el("select", { "aria-label": "Teacher for the new subject" }, ...teacherOptions("No teacher yet").map(([v, t]) => el("option", { value: v }, t)));
    $("ac-sub-add").replaceChildren(pick, teacher, el("button", { class: "btn", type: "button", disabled: !free.length, onclick: () => {
      if (!pick.value) { $("ac-sub-error").textContent = "Choose a subject to add."; return; }
      $("ac-sub-error").textContent = "";
      act(() => api("POST", "/school/academics/section-subjects/", { section: s.id, subject: Number(pick.value), teacher: toId(teacher.value) }))();
    } }, "Add subject"));
  }
  const manageSubjects = (s) => { openSection = s.id; $("ac-sub-error").textContent = ""; renderSectionSubjects(); $("ac-sub-dialog").showModal(); };

  /* ---------- the screen ---------- */
  const actions = (...btns) => el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, ...btns));
  const btn = (label, aria, fn) => el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": aria, onclick: fn }, label);

  function render() {
    const y = year();
    $("ac-year").replaceChildren(...(data.years.length ? data.years.map((x) => el("option", { value: x.id }, x.is_current ? `${x.name} (current)` : x.name)) : [el("option", { value: "" }, "No school year yet")]));
    $("ac-year").value = y ? String(y.id) : "";
    $("ac-year-actions").replaceChildren(...(y ? [
      ...(y.is_current ? [] : [el("button", { class: "btn btn-outline btn-sm", type: "button", onclick: async () => { if (await commit(() => api("PATCH", `/school/academics/years/${y.id}/`, { is_current: true }), failToast)) toast(`${y.name} is now the current school year`); } }, "Make current")]),
      btn("Edit", `Edit school year ${y.name}`, () => editYear(y)), btn("Remove", `Remove school year ${y.name}`, () => removeYear(y))] : []));
    $("ac-empty-year").hidden = !!y;
    $("ac-main").hidden = !y;
    if (!y) return;
    const rows = data.sections.filter((s) => s.school_year === y.id);
    $("ac-sections").replaceChildren(...rows.map((s) => el("tr", {},
      el("td", { "data-label": "Grade level" }, s.grade_level),
      el("td", { "data-label": "Section" }, el("strong", {}, s.name)),
      el("td", { "data-label": "Adviser" }, s.adviser_name ?? el("span", { class: "muted" }, "No adviser yet")),
      el("td", { "data-label": "Subjects" }, s.subjects.length
        ? el("span", { class: "sub-chips" }, ...s.subjects.map((l) => el("span", { class: "sub-chip", title: l.teacher_name ?? "No teacher yet" }, l.subject_name, el("small", {}, l.teacher_name ?? "no teacher"))))
        : el("span", { class: "muted" }, "None yet")),
      actions(el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Subjects and teachers of ${s.grade_level} ${s.name}`, onclick: () => manageSubjects(s) }, "Subjects"),
        btn("Edit", `Edit ${s.grade_level} ${s.name}`, () => sectionForm(s)), btn("Remove", `Remove ${s.grade_level} ${s.name}`, () => removeSection(s))))));
    $("ac-sections-empty").hidden = rows.length > 0;
    $("ac-sections-note").textContent = plural(rows.length, "section");
    const used = new Map();
    data.sections.forEach((s) => s.subjects.forEach((l) => used.set(l.subject, (used.get(l.subject) ?? 0) + 1)));
    $("ac-subjects").replaceChildren(...data.subjects.map((s) => el("tr", {},
      el("td", { "data-label": "Subject" }, el("strong", {}, s.name)),
      el("td", { "data-label": "Taught in" }, plural(used.get(s.id) ?? 0, "section")),
      actions(btn("Edit", `Edit ${s.name}`, () => subjectForm(s)), btn("Remove", `Remove ${s.name}`, () => removeSubject(s))))));
    $("ac-subjects-empty").hidden = data.subjects.length > 0;
    renderTimetable();
    if ($("ac-sub-dialog").open) renderSectionSubjects();
  }

  $("ac-year").addEventListener("change", () => { yearId = Number($("ac-year").value); render(); });
  $("ac-empty-add").addEventListener("click", addYear);
  $("ac-add-period").addEventListener("click", () => periodForm(null));
  $("ac-tt-filter").addEventListener("change", () => { ttFilter = $("ac-tt-filter").value; renderTimetable(); });
  return { load, render, addYear, addSection: () => (year() ? sectionForm(null) : toast("Add a school year first.")), addSubject: () => subjectForm(null) };
}
