// The grade levels a student can be placed in.
export const GRADES = ["K-1", "K-2", ...Array.from({ length: 12 }, (_, i) => `Grade ${i + 1}`)];

const LEVELS = [["kinder", "Kindergarten", 0, 2], ["elem", "Elementary", 2, 8], ["junior", "Junior high", 8, 12], ["senior", "Senior high", 12, 14]];

/** Active students counted by grade and grouped by school level, for the rings() chart. */
export function byLevel(students) {
  const count = new Map();
  for (const s of students) if (s.status === "Active") count.set(s.grade || "No grade", (count.get(s.grade || "No grade") ?? 0) + 1);
  const rows = (grades) => grades.filter((g) => count.has(g)).map((g) => ({ label: g, value: count.get(g) }));
  return [...LEVELS.map(([key, label, from, to]) => ({ key, label, rows: rows(GRADES.slice(from, to)) })),
    { key: "other", label: "Not in a grade level", rows: rows([...count.keys()].filter((g) => !GRADES.includes(g))) }].filter((l) => l.rows.length);
}

/** Fill a <select> with the grade list (once), and keep an older free-text grade selectable when editing. */
export function setGrade(select, value = "") {
  if (!select.options.length) {
    select.append(new Option("Select grade", ""), ...GRADES.map((g) => new Option(g, g)));
  }
  [...select.options].filter((o) => o.dataset.legacy).forEach((o) => o.remove());
  if (value && !GRADES.includes(value)) {
    const o = new Option(value, value); o.dataset.legacy = "1"; select.append(o);
  }
  select.value = value;
}

// The name parts to put in the student form. Older records only have the full name, so it is split as a starting guess to check.
export function nameParts(s) {
  if (!s || s.last_name) return [s?.last_name ?? "", s?.first_name ?? "", s?.middle_name ?? ""];
  if (s.name.includes(",")) { // "Last, First Middle" typed by hand: given names cannot be told apart, so they stay together
    const [family, ...given] = s.name.split(",");
    return [family.trim(), given.join(" ").trim(), ""];
  }
  const words = s.name.trim().split(/\s+/);
  const last = words.length > 1 ? words.pop() : "";
  const middle = words.length > 1 && /^\p{L}\.?$/u.test(words.at(-1)) ? words.pop() : "";
  return [last, words.join(" "), middle];
}
