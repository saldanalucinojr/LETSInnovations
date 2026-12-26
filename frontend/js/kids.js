// Picking a parent's children by ID number or name, used by the school admin and the registrar.
import { el } from "./portal-kit.js";

// Picked children stay listed; others show only while they match what is typed (every word, any order).
export function childPicker(list, q, note) {
  function find() {
    const words = q.value.toLowerCase().split(/[\s,]+/).filter(Boolean);
    const rows = [...list.children];
    let matches = 0, picked = 0, ticked = 0; // ticked: chosen children that fit what is typed
    for (const row of rows) {
      const checked = row.firstChild.checked;
      const fits = words.length > 0 && words.every((w) => row.dataset.find.includes(w));
      const hit = !checked && fits;
      if (hit) matches++;
      if (checked && fits) ticked++;
      if (checked) picked++;
      row.hidden = !(checked || (hit && matches <= 8));
    }
    note.textContent = !rows.length ? "No students yet. Approve a registration first, or link the parent later."
      : words.length && !matches && !ticked ? "No student matches. Check the ID number or spelling."
      : matches > 8 ? `${matches} students match. Type more to narrow them down.`
      : picked ? `${picked} ${picked === 1 ? "child" : "children"} selected.` : "Tick each child. You can also add the parent without any.";
  }
  q.addEventListener("input", find);
  q.addEventListener("keydown", (e) => { // Enter picks the first match instead of saving the parent
    if (e.key !== "Enter") return;
    e.preventDefault();
    const row = [...list.children].find((r) => !r.hidden && !r.firstChild.checked);
    if (!row) return;
    row.firstChild.checked = true;
    q.value = "";
    find();
  });
  return {
    fill(students) {
      list.replaceChildren(...students.map((s) => {
        const row = el("label", {}, el("input", { type: "checkbox", value: s.id, onchange: find }),
          el("span", {}, s.name, el("small", {}, `ID ${s.student_no}${s.grade ? `, ${s.grade}` : ""}${s.parent ? ". Already has a parent; linking moves them to this one" : ""}`)));
        row.dataset.find = `${s.student_no} ${s.name}`.toLowerCase();
        return row;
      }));
      q.value = "";
      q.disabled = !students.length;
      find();
    },
    ids: () => [...list.querySelectorAll("input:checked")].map((i) => Number(i.value)),
  };
}
