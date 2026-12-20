// The section picker in the student forms. It lists only the sections of the grade level chosen above it.
// sections: [{id, grade_level, name, school_year (name or id), ...}]
import { GRADES } from "./grades.js";

export function setSection(gradeSelect, select, sections, value = null, yearName = (s) => s.school_year_name ?? s.school_year) {
  const years = new Set(sections.map((s) => s.school_year));
  const label = (s) => `${s.name}${years.size > 1 ? ` (${yearName(s)})` : ""}`;
  const draw = (keep) => {
    const grade = gradeSelect.value;
    const own = sections.filter((s) => s.grade_level === grade).sort((a, b) => a.name.localeCompare(b.name));
    select.replaceChildren(new Option(!grade ? "Choose a grade level first" : own.length ? "No section yet" : `No sections for ${grade} yet`, ""), ...own.map((s) => new Option(label(s), String(s.id))));
    select.value = keep && own.some((s) => String(s.id) === String(keep)) ? String(keep) : "";
    select.disabled = !own.length;
  };
  draw(value);
  gradeSelect.onchange = () => draw(select.value); // a section of another grade level drops out when the grade changes
}
