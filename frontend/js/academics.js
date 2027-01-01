// School admin > Academics: school years, sections (with an adviser) and subjects (with a teacher in each section).
import { api, ApiError } from "./api.js";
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
  // again(values): for adding, the dialog stays open and is filled afresh, until the admin cancels it. added: what was just added.
  function openForm({ title, submit, fields, save, remove, again, added = "" }) {
    $("ac-added").textContent = added;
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
      if (!(await commit(() => save(values), (m) => { $("ac-error").textContent = m; $("ac-added").textContent = ""; }))) return;
      if (again) again(values); else $("ac-dialog").close();
    };
    if (!$("ac-dialog").open) $("ac-dialog").showModal();
    (added ? inputs.find(({ f }) => f.key === "name") : inputs[0]).input.focus(); // the grade level stays, so the name is next
  }

  // The school years to pick from: the one that runs now (until July it is the one that started last year) and the five after it, minus those already added. The server refuses past ones.
  const yearOptions = () => {
    const [thisYear, month] = today().split("-").map(Number), first = thisYear - (month < 8 ? 1 : 0), taken = new Set(data.years.map((y) => y.name));
    const after = data.years.find((y) => y.is_current)?.name ?? ""; // only years after the one just closed
    const names = Array.from({ length: 6 }, (_, i) => `${first + i}-${first + i + 1}`).filter((n) => !taken.has(n) && n > after);
    return names.map((n) => [n, n]);
  };

  const addYear = () => openForm({
    title: "Add school year", submit: "Add school year",
    fields: [{ key: "name", label: "School year", what: "the school year", type: "select", options: yearOptions(), value: yearOptions()[0]?.[0], required: true }],
    save: async (v) => { const y = await api("POST", "/school/academics/years/", v); yearId = y.id; toast(`School year ${y.name} added`); },
  });
  const removeYear = async (y) => {
    if (!(await ask(`Remove school year ${y.name}?`, "A school year with sections cannot be removed. Remove its sections first.", "Remove school year"))) return;
    if (await commit(() => api("DELETE", `/school/academics/years/${y.id}/`), failToast)) toast(`School year ${y.name} removed`);
  };

  const closeYear = async (y) => {
    if (!(await ask(`Close SY ${y.name}?`, "Its records stay as they are and can still be edited. Closing lets you add the next school year. You can reopen it until then.", `Close SY ${y.name}`))) return;
    if (await commit(() => api("POST", `/school/academics/years/${y.id}/close/`), failToast)) toast(`SY ${y.name} closed`);
  };
  const reopenYear = async (y) => {
    if (await commit(() => api("DELETE", `/school/academics/years/${y.id}/close/`), failToast)) toast(`SY ${y.name} reopened`);
  };

  // The latest earlier year with sections, when it has one that the chosen year does not have yet.
  const copySource = (y) => {
    const of = (id) => data.sections.filter((s) => s.school_year === id);
    const from = data.years.filter((x) => x.name < y.name && of(x.id).length).sort((a, b) => b.name.localeCompare(a.name))[0];
    const have = new Set(of(y.id).map(secLabel));
    return from && of(from.id).some((s) => !have.has(secLabel(s))) ? from : null;
  };
  const copyYear = async (from, y) => {
    if (!(await ask(`Copy ${from.name} to ${y.name}?`, `The sections of ${from.name} are added to ${y.name}, with their advisers, subjects and subject teachers. Sections already in ${y.name} stay as they are. The timetable and students are not copied.`, "Copy sections and subjects", true))) return;
    let done;
    if (await commit(async () => { done = await api("POST", `/school/academics/years/${y.id}/copy/`); }, failToast)) toast(`Copied ${plural(done.sections, "section")} and ${plural(done.subjects, "subject")} from ${from.name}`);
  };

  // A teacher advises one section per school year, so teachers already advising another section are shown but cannot be picked.
  const adviserOptions = (s) => {
    const busy = new Map(yearSections().filter((x) => x.adviser && x.id !== s?.id).map((x) => [x.adviser, secLabel(x)]));
    return [["", "No adviser yet"], ...h.teachers().map((t) => [String(t.id), busy.has(t.id) ? `${t.name} (adviser of ${busy.get(t.id)})` : t.name, busy.has(t.id)])];
  };
  const sectionForm = (s, { grade, added } = {}) => openForm({
    title: s ? "Edit section" : "Add section", submit: s ? "Save changes" : "Add section",
    fields: [
      { key: "grade_level", label: "Grade level", what: "the grade level", type: "select", options: [["", "Select grade"], ...GRADES.map((g) => [g, g])], value: s?.grade_level ?? grade, required: true },
      { key: "name", label: "Section name", what: "the section name, for example Rose", placeholder: "Rose", value: s?.name, required: true },
      { key: "adviser", label: "Adviser", type: "select", options: adviserOptions(s), value: s?.adviser ? String(s.adviser) : "" },
    ],
    save: async (v) => {
      const body = { grade_level: v.grade_level, name: v.name, adviser: toId(v.adviser) };
      if (s) await api("PATCH", `/school/academics/sections/${s.id}/`, body);
      else await api("POST", "/school/academics/sections/", { ...body, school_year: yearId });
      toast(s ? "Section saved" : `Section ${v.grade_level} ${v.name} added`);
    },
    added, again: s ? null : (v) => sectionForm(null, { grade: v.grade_level, added: `${v.grade_level} ${v.name} added. Add another, or select Cancel to finish.` }),
  });
  const removeSection = async (s) => {
    if (!(await ask(`Remove ${s.grade_level} ${s.name}?`, "The section, its subject teachers and its timetable periods are removed. Students and subjects stay. A section with recorded grades cannot be removed.", "Remove section"))) return;
    if (await commit(() => api("DELETE", `/school/academics/sections/${s.id}/`), failToast)) toast("Section removed");
  };

  const subjectForm = (s, added) => openForm({
    title: s ? "Edit subject" : "Add subject", submit: s ? "Save changes" : "Add subject",
    fields: [{ key: "name", label: "Subject name", what: "the subject name, for example Mathematics", placeholder: "Mathematics", value: s?.name, required: true }],
    save: async (v) => { await api(s ? "PATCH" : "POST", `/school/academics/subjects/${s ? s.id + "/" : ""}`, v); toast(s ? "Subject saved" : `${v.name} added`); },
    added, again: s ? null : (v) => subjectForm(null, `${v.name} added. Add another, or select Cancel to finish.`),
  });
  const removeSubject = async (s) => {
    if (!(await ask(`Remove ${s.name}?`, "It is removed from every section that has it. A subject with recorded grades cannot be removed.", "Remove subject"))) return;
    if (await commit(() => api("DELETE", `/school/academics/subjects/${s.id}/`), failToast)) toast(`${s.name} removed`);
  };

  /* ---------- ticking several sections or subjects and removing them together ---------- */
  const picked = { sections: new Set(), subjects: new Set(), links: new Set() };
  const problems = { sections: "", subjects: "", links: "" }; // what the last removal could not remove, and why
  const bars = {}; // redraws a bar's count and "Select all" after a tick

  const tick = (kind, id, name, ...kids) => {
    const box = el("input", { type: "checkbox", value: String(id), "aria-label": `Select ${name}` });
    box.checked = picked[kind].has(id);
    box.addEventListener("change", () => { picked[kind][box.checked ? "add" : "delete"](id); bars[kind](); });
    return el("label", { class: "pick" }, box, ...kids);
  };

  /** items: [{ id, name }] on screen. list: the node holding their tick boxes. path(id): what to DELETE. */
  function pickBar(kind, bar, list, items, { one, warning, path, after }) {
    const set = picked[kind], ids = new Set(items.map((i) => i.id));
    for (const id of set) if (!ids.has(id)) set.delete(id);
    const all = el("input", { type: "checkbox" });
    const go = el("button", { class: "btn btn-danger btn-sm", type: "button" });
    bars[kind] = () => {
      all.checked = set.size > 0 && set.size === items.length;
      all.indeterminate = set.size > 0 && set.size < items.length;
      go.disabled = !set.size;
      go.textContent = set.size ? `Remove selected (${set.size})` : "Remove selected";
    };
    all.addEventListener("change", () => {
      for (const i of items) set[all.checked ? "add" : "delete"](i.id);
      for (const box of list.querySelectorAll(".pick input")) box.checked = all.checked;
      bars[kind]();
    });
    go.addEventListener("click", async () => {
      const chosen = items.filter((i) => set.has(i.id));
      if (!(await ask(`Remove ${plural(chosen.length, one)}?`, `${chosen.map((i) => i.name).join(", ")}. ${warning}`, `Remove ${plural(chosen.length, one)}`))) return;
      go.disabled = true;
      const failed = [];
      problems[kind] = "";
      await commit(async () => {
        for (const i of chosen) {
          try { await api("DELETE", path(i.id)); set.delete(i.id); }
          catch (e) {
            if (!(e instanceof ApiError) || e.status === 401 || e.status === 403) throw e;
            failed.push(`${i.name}: ${e.message}`);
          }
        }
        problems[kind] = failed.join(" ");
      }, failToast);
      if (chosen.length > failed.length) toast(`${plural(chosen.length - failed.length, one)} removed`);
      after?.();
    });
    bar.hidden = !items.length;
    bar.replaceChildren(el("label", { class: "pick" }, all, "Select all"), go, el("p", { class: "form-error", role: "alert" }, problems[kind]));
    bars[kind]();
  }

  /* ---------- the master timetable ---------- */
  const secLabel = (s) => `${s.grade_level} ${s.name}`;
  const yearSections = () => data.sections.filter((s) => s.school_year === yearId);
  const yearSlots = () => { const ids = new Set(yearSections().map((s) => s.id)); return data.slots.filter((p) => ids.has(p.section)); };
  const inFilter = (p) => !ttFilter || (ttFilter[0] === "s" ? p.section === Number(ttFilter.slice(2)) : p.teacher === Number(ttFilter.slice(2)));

  function periodForm(p) {
    const sectionOnly = ttFilter.startsWith("s:") ? Number(ttFilter.slice(2)) : null;
    const links = yearSections().filter((s) => !sectionOnly || s.id === sectionOnly || p?.section === s.id)
      .flatMap((s) => s.subjects.map((l) => [String(l.id), `${secLabel(s)}: ${l.subject_name}${l.teacher_name ? ` (${l.teacher_name})` : ""}`]));
    if (!links.length) return toast("Put a subject in a section first, from the Add subjects button on a section.");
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
      return el("li", {}, tick("links", l.id, l.subject_name, el("strong", {}, l.subject_name)), sel,
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Remove ${l.subject_name}`, onclick: act(() => api("DELETE", `/school/academics/section-subjects/${l.id}/`)) }, "Remove"));
    }) : [el("li", { class: "none" }, "No subjects in this section yet.")]));
    pickBar("links", $("ac-link-bar"), $("ac-sub-list"), s.subjects.map((l) => ({ id: l.id, name: l.subject_name })), {
      one: "subject", warning: `They are removed from ${s.grade_level} ${s.name}, with their timetable periods. The school's subject list keeps them. A subject with recorded grades stays.`,
      path: (id) => `/school/academics/section-subjects/${id}/`, after: () => { if ($("ac-sub-dialog").open) renderSectionSubjects(); },
    });
    const pick = el("select", { "aria-label": "Subject to add" }, ...[["", free.length ? "Choose a subject" : "No subjects left to add"], ...free.map((x) => [String(x.id), x.name])].map(([v, t]) => el("option", { value: v }, t)));
    const teacher = el("select", { "aria-label": "Teacher for the new subject" }, ...teacherOptions("No teacher yet").map(([v, t]) => el("option", { value: v }, t)));
    $("ac-sub-add").replaceChildren(pick, teacher, el("button", { class: "btn", type: "button", disabled: !free.length, onclick: () => {
      if (!pick.value) { $("ac-sub-error").textContent = "Choose a subject to add."; return; }
      $("ac-sub-error").textContent = "";
      act(() => api("POST", "/school/academics/section-subjects/", { section: s.id, subject: Number(pick.value), teacher: toId(teacher.value) }))();
    } }, "Add subject"));
  }
  const manageSubjects = (s) => { openSection = s.id; $("ac-sub-error").textContent = ""; problems.links = ""; picked.links.clear(); renderSectionSubjects(); $("ac-sub-dialog").showModal(); };

  /* ---------- putting several students of the grade into a section ---------- */
  const rosterBoxes = () => [...$("ac-roster-list").querySelectorAll("input")];
  const countRoster = () => {
    const n = rosterBoxes().filter((b) => b.checked).length;
    $("ac-roster-submit").disabled = !n;
    $("ac-roster-submit").textContent = n ? `Add ${plural(n, "student")}` : "Add students";
  };
  async function addStudents(s) {
    let all;
    try { all = await api("GET", "/school/students/"); } catch (e) { return toast(e instanceof ApiError ? e.message : "Could not reach the server. Try again."); }
    const here = all.filter((x) => x.section === s.id).length;
    // Students still waiting for a section come first; ticking one from another section moves them.
    const rows = all.filter((x) => x.grade === s.grade_level && x.section !== s.id && x.status !== "Inactive")
      .sort((a, b) => !!a.section - !!b.section || a.name.localeCompare(b.name));
    const waiting = rows.filter((x) => !x.section).length;
    $("ac-roster-title").textContent = `Add students to ${secLabel(s)}`;
    $("ac-roster-note").textContent = rows.length ? `${plural(here, "student")} in this section now. Tick the ${s.grade_level} students to add.`
      : `${plural(here, "student")} in this section now. There are no other ${s.grade_level} students to add.`;
    $("ac-roster-list").replaceChildren(...rows.map((x) => {
      const box = el("input", { type: "checkbox", value: String(x.id), "data-waiting": x.section ? null : "yes" });
      box.addEventListener("change", countRoster);
      return el("li", {}, el("label", {}, box, el("span", {}, x.name, el("small", {}, x.section ? `Moves from ${x.section_name}` : "No section yet"))));
    }));
    $("ac-roster-list").hidden = !rows.length;
    $("ac-roster-all-row").hidden = !waiting;
    $("ac-roster-all").checked = false;
    $("ac-roster-all-text").textContent = `Select all ${waiting} without a section`;
    $("ac-roster-error").textContent = "";
    countRoster();
    $("ac-roster-form").onsubmit = async (e) => {
      e.preventDefault();
      const students = rosterBoxes().filter((b) => b.checked).map((b) => Number(b.value));
      $("ac-roster-submit").disabled = true;
      let done;
      const ok = await commit(async () => { done = await api("POST", `/school/academics/sections/${s.id}/students/`, { students }); }, (m) => { $("ac-roster-error").textContent = m; });
      if (!ok) return countRoster();
      $("ac-roster-dialog").close();
      toast(`Added ${plural(done.added, "student")} to ${secLabel(s)}`);
    };
    $("ac-roster-dialog").showModal();
  }
  $("ac-roster-all").addEventListener("change", () => {
    rosterBoxes().forEach((b) => { if (b.dataset.waiting) b.checked = $("ac-roster-all").checked; });
    countRoster();
  });

  /* ---------- the screen ---------- */
  const actions = (...btns) => el("td", { class: "cell-actions" }, el("div", { class: "row-actions" }, ...btns));
  const btn = (label, aria, fn) => el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": aria, onclick: fn }, label);

  function render() {
    const y = year();
    $("ac-year").replaceChildren(...(data.years.length ? data.years.map((x) => el("option", { value: x.id }, x.is_current ? `${x.name} (${x.is_closed ? "closed" : "current"})` : x.name)) : [el("option", { value: "" }, "No school year yet")]));
    $("ac-year").value = y ? String(y.id) : "";
    const from = y && copySource(y);
    const current = data.years.find((x) => x.is_current), open = current && !current.is_closed;
    const add = btn("Add school year", "Add school year", addYear);
    add.disabled = !!open;
    $("ac-year-actions").replaceChildren(...(y ? [
      ...(from ? [el("button", { class: "btn btn-sm", type: "button", onclick: () => copyYear(from, y) }, `Copy from ${from.name}`)] : []),
      ...(y === current ? [open ? btn(`Close SY ${y.name}`, `Close SY ${y.name}`, () => closeYear(y)) : btn("Reopen", `Reopen SY ${y.name}`, () => reopenYear(y))] : []),
      btn("Remove", `Remove school year ${y.name}`, () => removeYear(y)),
      add,
      ...(open ? [el("span", { class: "panel-note" }, `Close SY ${current.name} to add the next one.`)] : [])] : []));
    $("ac-empty-year").hidden = !!y;
    $("ac-main").hidden = !y;
    if (!y) return;
    const rows = data.sections.filter((s) => s.school_year === y.id);
    $("ac-sections").replaceChildren(...rows.map((s) => el("tr", {},
      el("td", { "data-label": "Grade level" }, tick("sections", s.id, secLabel(s), s.grade_level)),
      el("td", { "data-label": "Section" }, el("strong", {}, s.name)),
      el("td", { "data-label": "Adviser" }, s.adviser_name ?? el("span", { class: "muted" }, "No adviser yet")),
      el("td", { "data-label": "Subjects" }, s.subjects.length
        ? el("span", { class: "sub-chips" }, ...s.subjects.map((l) => el("span", { class: "sub-chip", title: l.teacher_name ?? "No teacher yet" }, l.subject_name, el("small", {}, l.teacher_name ?? "no teacher"))))
        : el("span", { class: "muted" }, "None yet")),
      actions(btn("Add students", `Add students to ${secLabel(s)}`, () => addStudents(s)),
        el("button", { class: "btn btn-outline btn-sm", type: "button", "aria-label": `Subjects and teachers of ${s.grade_level} ${s.name}`, onclick: () => manageSubjects(s) }, "Add subjects"),
        btn("Edit", `Edit ${s.grade_level} ${s.name}`, () => sectionForm(s)), btn("Remove", `Remove ${s.grade_level} ${s.name}`, () => removeSection(s))))));
    $("ac-sections-empty").hidden = rows.length > 0;
    pickBar("sections", $("ac-sec-bar"), $("ac-sections"), rows.map((s) => ({ id: s.id, name: secLabel(s) })), {
      one: "section", warning: "Their subject teachers and timetable periods are removed too. Students and subjects stay. A section with recorded grades stays.",
      path: (id) => `/school/academics/sections/${id}/`,
    });
    $("ac-sections-note").textContent = plural(rows.length, "section");
    $("ac-subjects-note").textContent = plural(data.subjects.length, "subject");
    const used = new Map();
    data.sections.forEach((s) => s.subjects.forEach((l) => used.set(l.subject, (used.get(l.subject) ?? 0) + 1)));
    $("ac-subjects").replaceChildren(...data.subjects.map((s) => el("tr", {},
      el("td", { "data-label": "Subject" }, tick("subjects", s.id, s.name, el("strong", {}, s.name))),
      el("td", { "data-label": "Taught in" }, plural(used.get(s.id) ?? 0, "section")),
      actions(btn("Edit", `Edit ${s.name}`, () => subjectForm(s)), btn("Remove", `Remove ${s.name}`, () => removeSubject(s))))));
    $("ac-subjects-empty").hidden = data.subjects.length > 0;
    pickBar("subjects", $("ac-subj-bar"), $("ac-subjects"), data.subjects.map((s) => ({ id: s.id, name: s.name })), {
      one: "subject", warning: "They are removed from every section that has them. A subject with recorded grades stays.",
      path: (id) => `/school/academics/subjects/${id}/`,
    });
    renderTimetable();
    if ($("ac-sub-dialog").open) renderSectionSubjects();
  }

  // Hide or show what is under a heading. This device remembers it.
  for (const b of document.querySelectorAll("[data-hides]")) {
    const key = `lets-hidden-${b.dataset.hides}`;
    const draw = () => {
      const off = localStorage.getItem(key) === "1";
      b.closest(".panel").classList.toggle("is-hidden", off);
      b.textContent = `${off ? "Show" : "Hide"} ${b.dataset.hides}`;
    };
    b.addEventListener("click", () => { if (localStorage.getItem(key)) localStorage.removeItem(key); else localStorage.setItem(key, "1"); draw(); });
    draw();
  }

  $("ac-year").addEventListener("change", () => { yearId = Number($("ac-year").value); problems.sections = ""; render(); });
  $("ac-empty-add").addEventListener("click", addYear);
  $("ac-add-period").addEventListener("click", () => periodForm(null));
  $("ac-tt-filter").addEventListener("change", () => { ttFilter = $("ac-tt-filter").value; renderTimetable(); });
  return { load, render, addSection: () => (year() ? sectionForm(null) : toast("Add a school year first.")), addSubject: () => subjectForm(null) };
}
