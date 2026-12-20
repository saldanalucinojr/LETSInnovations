// The section picker in the student forms. sections: [{id, grade_level, name, school_year (name or id), ...}]
import { GRADES } from "./grades.js";

export function setSection(select, sections, value = null, yearName = (s) => s.school_year_name ?? s.school_year) {
  const years = new Set(sections.map((s) => s.school_year));
  const label = (s) => `${s.grade_level} ${s.name}${years.size > 1 ? ` (${yearName(s)})` : ""}`;
  const ordered = [...sections].sort((a, b) => GRADES.indexOf(a.grade_level) - GRADES.indexOf(b.grade_level) || a.name.localeCompare(b.name));
  select.replaceChildren(new Option("No section yet", ""), ...ordered.map((s) => new Option(label(s), String(s.id))));
  select.value = value ? String(value) : "";
}
