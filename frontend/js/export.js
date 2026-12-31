// Builds real .xlsx, .docx and .pdf files in the browser, with no library.
// A report is { title, lines: ["School", "Period"], summary: [[label, value]], tables: [{ heading, head: [], rows: [[]], right: [colIndex], widest: characters of a PDF column }] }.
// Cells are strings, or numbers in an Excel number column.

const enc = new TextEncoder();
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/* ---------- zip, stored (no compression): .xlsx and .docx are zip files ---------- */
const CRC = (() => { const t = []; for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
const crc32 = (b) => { let c = 0xffffffff; for (const x of b) c = CRC[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function zip(files) {
  const parts = [], central = [];
  let offset = 0;
  const u16 = (n) => [n & 255, (n >> 8) & 255], u32 = (n) => [n & 255, (n >> 8) & 255, (n >> 16) & 255, (n >>> 24) & 255];
  for (const [name, text] of Object.entries(files)) {
    const nm = enc.encode(name), body = enc.encode(text), crc = crc32(body);
    const head = [0x50, 0x4b, 3, 4, ...u16(20), ...u16(0x0800), ...u16(0), ...u16(0), ...u16(0x21), ...u32(crc), ...u32(body.length), ...u32(body.length), ...u16(nm.length), ...u16(0)];
    parts.push(Uint8Array.from(head), nm, body);
    central.push(Uint8Array.from([0x50, 0x4b, 1, 2, ...u16(20), ...u16(20), ...u16(0x0800), ...u16(0), ...u16(0), ...u16(0x21), ...u32(crc), ...u32(body.length), ...u32(body.length), ...u16(nm.length), ...u16(0), ...u16(0), ...u16(0), ...u16(0), ...u32(0), ...u32(offset)]), nm);
    offset += head.length + nm.length + body.length;
  }
  const size = central.reduce((n, p) => n + p.length, 0);
  const n = Object.keys(files).length;
  return new Blob([...parts, ...central, Uint8Array.from([0x50, 0x4b, 5, 6, 0, 0, 0, 0, ...u16(n), ...u16(n), ...u32(size), ...u32(offset), 0, 0])]);
}

export function save(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
const XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';

/* ---------- Excel ---------- */
const workbook = (sheet, styles) => zip({
  "[Content_Types].xml": `${XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>`,
  "_rels/.rels": `${XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
  "xl/workbook.xml": `${XML}<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Report" sheetId="1" r:id="rId1"/></sheets></workbook>`,
  "xl/_rels/workbook.xml.rels": `${XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`,
  "xl/worksheets/sheet1.xml": sheet,
  "xl/styles.xml": styles,
});

/** An empty sheet with these headings. Every column is Text, so Excel does not shorten a 12-digit LRN. */
export function downloadTemplate(head, name) {
  const sheet = `${XML}<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols><col min="1" max="${head.length}" width="22" style="1" customWidth="1"/></cols><sheetData><row r="1">${head.map((h, i) => `<c r="${String.fromCharCode(65 + i)}1" s="1" t="inlineStr"><is><t>${esc(h)}</t></is></c>`).join("")}</row></sheetData></worksheet>`;
  const styles = `${XML}<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>`;
  save(workbook(sheet, styles), `${name}.xlsx`);
}

export function downloadXlsx(report, name) {
  const col = (i) => String.fromCharCode(65 + i);
  const rows = [];
  const add = (cells, style = 0) => rows.push(cells.map((v, i) => {
    const ref = `${col(i)}${rows.length + 1}`;
    if (typeof v === "number") return `<c r="${ref}" s="${style ? style : 2}"><v>${v}</v></c>`;
    return `<c r="${ref}" t="inlineStr"${style ? ` s="${style}"` : ""}><is><t xml:space="preserve">${esc(v)}</t></is></c>`;
  }).join(""));
  add([report.title], 1);
  report.lines.forEach((l) => add([l]));
  if (report.summary.length) { add([]); report.summary.forEach(([k, v]) => add([k, v])); }
  for (const t of report.tables) { add([]); add([t.heading], 1); add(t.head, 1); t.rows.forEach((r) => add(r)); }
  const width = Math.max(...report.tables.map((t) => t.head.length), 2);
  const sheet = `${XML}<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols><col min="1" max="${width}" width="24" customWidth="1"/></cols><sheetData>${rows.map((r, i) => `<row r="${i + 1}">${r}</row>`).join("")}</sheetData></worksheet>`;
  const styles = `${XML}<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>`;
  save(workbook(sheet, styles), `${name}.xlsx`);
}

/* ---------- Word ---------- */
export function downloadDocx(report, name) {
  const fmt = (v) => (typeof v === "number" ? v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : v);
  const p = (text, { bold = false, size = 22, right = false } = {}) =>
    `<w:p><w:pPr><w:spacing w:after="60"/>${right ? '<w:jc w:val="right"/>' : ""}</w:pPr><w:r><w:rPr>${bold ? "<w:b/>" : ""}<w:sz w:val="${size}"/></w:rPr><w:t xml:space="preserve">${esc(fmt(text))}</w:t></w:r></w:p>`;
  const cell = (text, w, o) => `<w:tc><w:tcPr><w:tcW w:w="${w}" w:type="dxa"/></w:tcPr>${p(text, { size: 18, ...o })}</w:tc>`;
  const table = (t) => {
    const w = Math.floor(10300 / t.head.length), right = new Set(t.right || []);
    const row = (cells, bold) => `<w:tr>${cells.map((c, i) => cell(c, w, { bold, right: right.has(i) })).join("")}</w:tr>`;
    return `<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>${["top", "left", "bottom", "right", "insideH", "insideV"].map((s) => `<w:${s} w:val="single" w:sz="4" w:color="999999"/>`).join("")}</w:tblBorders></w:tblPr>${row(t.head, true)}${t.rows.map((r) => row(r, false)).join("")}</w:tbl>`;
  };
  const body = [
    p(report.title, { bold: true, size: 36 }), ...report.lines.map((l) => p(l)),
    ...report.summary.map(([k, v]) => p(`${k}: ${v}`, { bold: true })),
    ...report.tables.flatMap((t) => [p(" "), p(t.heading, { bold: true, size: 26 }), table(t)]),
  ].join("");
  save(zip({
    "[Content_Types].xml": `${XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>`,
    "_rels/.rels": `${XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>`,
    "word/document.xml": `${XML}<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="800" w:bottom="1000" w:left="800" w:header="500" w:footer="500" w:gutter="0"/></w:sectPr></w:body></w:document>`,
  }), `${name}.docx`);
}

/* ---------- PDF: Courier text, so table columns line up ---------- */
export function downloadPdf(report, name) {
  const text = (v) => (typeof v === "number" ? v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : String(v));
  const out = [[report.title.toUpperCase(), 13], ...report.lines.map((l) => [l, 9]), [""], ...report.summary.map(([k, v]) => [`${k}: ${v}`, 9])];
  const widths = (t) => t.head.map((_, i) => Math.min(Math.max(...[t.head, ...t.rows].map((r) => text(r[i]).length)), t.widest ?? 28));
  const wide = report.tables.some((t) => widths(t).reduce((n, w) => n + w + 2, -2) > 96); // 96 characters fill an upright page
  const [COLS, W, H] = wide ? [158, 842, 595] : [96, 595, 842];
  for (const t of report.tables) {
    const rows = [t.head, ...t.rows].map((r) => r.map(text));
    const right = new Set(t.right || []);
    const w = widths(t);
    const line = (r) => r.map((c, i) => { const s = c.slice(0, w[i]); return right.has(i) ? s.padStart(w[i]) : s.padEnd(w[i]); }).join("  ").slice(0, COLS);
    out.push([""], [t.heading, 11], [line(rows[0]), 8.5], ["-".repeat(Math.min(line(rows[0]).length, COLS)), 8.5], ...rows.slice(1).map((r) => [line(r), 8.5]));
  }
  const latin = (s) => [...s].map((ch) => (ch.charCodeAt(0) < 256 ? ch : "?")).join("").replace(/[\\()]/g, "\\$&");
  const pages = []; const top = H - 42; let y = top, cur = [];
  for (const [s, size = 9] of out) {
    if (y < 50) { pages.push(cur); cur = []; y = top; }
    cur.push(`BT /F1 ${size} Tf 40 ${y} Td (${latin(s)}) Tj ET`); y -= size + 4;
  }
  pages.push(cur);
  const objs = ["<< /Type /Catalog /Pages 2 0 R >>", `<< /Type /Pages /Kids [${pages.map((_, i) => `${4 + i * 2} 0 R`).join(" ")}] /Count ${pages.length} >>`, "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"];
  pages.forEach((c, i) => {
    const stream = c.join("\n");
    objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /Font << /F1 3 0 R >> >> /Contents ${5 + i * 2} 0 R >>`, `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
  });
  let pdf = "%PDF-1.4\n"; const at = [];
  objs.forEach((o, i) => { at.push(pdf.length); pdf += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = pdf.length;
  pdf += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${at.map((n) => `${String(n).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  // Each character is one byte (WinAnsi), so Latin-1 letters such as ñ survive.
  save(new Blob([Uint8Array.from(pdf, (c) => c.charCodeAt(0) & 255)], { type: "application/pdf" }), `${name}.pdf`);
}
