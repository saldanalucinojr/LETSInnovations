// Reads a student list from a CSV file, for the school's upload and the Accounting one.
import { GRADES } from "./grades.js";

const letters = (s) => s.toLowerCase().replace(/[^a-z]/g, "");

/** The rows of a CSV text: [{line, cells}]. Handles quoted cells, and commas, semicolons or tabs between them. */
export function parseCsv(text) {
  const head = text.slice(0, text.search(/[\r\n]|$/)), comma = [",", ";", "\t"].sort((a, b) => head.split(b).length - head.split(a).length)[0];
  const rows = [];
  let cells = [], cell = "", quoted = false, line = 1, from = 1;
  const endRow = () => { cells.push(cell.trim()); if (cells.some(Boolean)) rows.push({ line: from, cells }); cells = []; cell = ""; };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "\n") line++;
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += c; i++; } else quoted = false; }
    else if (c === '"' && !cell.trim()) { quoted = true; cell = ""; }
    else if (c === comma) { cells.push(cell.trim()); cell = ""; }
    else if (c === "\n") { endRow(); from = line; }
    else if (c !== "\r") cell += c;
  }
  endRow();
  return rows;
}

/** "7", "grade 7" and "G7" are Grade 7; "Kinder 1" is K-1. Anything else is left for the server to refuse. */
export function gradeOf(text) {
  const t = text.toLowerCase().replace(/[^a-z0-9]/g, ""), n = t.match(/^(?:grade|g)?0*(\d+)$/), k = t.match(/^(?:k|kinder|kindergarten)([12])$/);
  const grade = k ? `K-${k[1]}` : n ? `Grade ${n[1]}` : text;
  return GRADES.includes(grade) ? grade : text;
}

/** The students in a file, each with its line. COLUMNS is field: [heading in the template, other headings we understand], compared by their letters only. Throws an Error that says what to do when the file cannot be used. */
export function readRows(bytes, COLUMNS, NEEDED, what) {
  if (bytes[0] === 0x50 && bytes[1] === 0x4b) throw new Error("This is an Excel file. In Excel, choose File, Save As, and the type CSV UTF-8. Then upload that file.");
  let text;
  try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes); } catch { text = new TextDecoder("windows-1252").decode(bytes); } // Excel's plain "CSV" type
  const [head, ...rows] = parseCsv(text);
  const at = {};
  for (const [field, names] of Object.entries(COLUMNS)) at[field] = head ? head.cells.findIndex((h) => names.some((n) => letters(n) === letters(h))) : -1;
  const missing = NEEDED.filter((f) => at[f] < 0).map((f) => COLUMNS[f][0]);
  if (missing.length) throw new Error(`The first line has no column named ${missing.join(", ")}. Use the template so the names match.`);
  if (!rows.length) throw new Error(`The file has no ${what} under its first line.`);
  return rows.map(({ line, cells }) => ({ line, ...Object.fromEntries(Object.keys(COLUMNS).map((f) => [f, cells[at[f]] ?? ""])) }));
}

export function readStudents(bytes, COLUMNS, NEEDED) {
  return readRows(bytes, COLUMNS, NEEDED, "students").map((row) => {
    const { line } = row;
    if (/^\d[.,]\d*e\+?\d+$/i.test(row.lrn)) throw new Error(`Line ${line}: Excel shortened the LRN to ${row.lrn}. Format the LRN column as Text, type the LRN again, then save the file as CSV.`);
    return { ...row, lrn: row.lrn.replace(/[\s-]/g, ""), grade: gradeOf(row.grade) };
  });
}
