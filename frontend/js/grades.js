// The grade levels a student can be placed in.
export const GRADES = ["K-1", "K-2", ...Array.from({ length: 12 }, (_, i) => `Grade ${i + 1}`)];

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
