// What the school cashier and the Accounting System share on the payment slip.
import { icon } from "./charts.js";

const badge = (letter, name) => Object.assign(document.createElement("b"), { className: `mark ${name}`, textContent: letter });
// Icons only: the name is read out and shown on hover. GCash and Maya get plain colored letter badges, not their logos.
const MARKS = {
  "Cash": () => icon("cash", 30), "Bank transfer": () => icon("bank", 30), "E-Wallet": () => icon("wallet", 30), "Check": () => icon("edit", 30),
  "GCash": () => badge("G", "mark-gcash"), "Maya": () => badge("m", "mark-maya"),
};

/** One tile per method, the first one chosen. options: [value, name]; nameBox shows the name of the chosen one. */
export function methodTiles(box, nameBox, options) {
  box.replaceChildren(...options.map(([value, name], i) => {
    const input = Object.assign(document.createElement("input"), { type: "radio", name: "method", value, defaultChecked: i === 0 });
    input.setAttribute("aria-label", name);
    input.addEventListener("change", () => { nameBox.textContent = name; });
    const face = document.createElement("span"), tile = Object.assign(document.createElement("label"), { className: "chip method" });
    face.append(MARKS[name]());
    tile.dataset.tip = name;
    tile.append(input, face);
    return tile;
  }));
  nameBox.textContent = options[0][1];
}

/** Prints one 80mm slip from #print-root; the print stylesheet hides everything else. */
export function printSlip(slip) {
  const root = document.getElementById("print-root");
  root.replaceChildren(slip);
  root.style.cssText = "display: block; position: absolute; left: -9999px"; // laid out but unseen, to measure it
  const height = Math.max(81, Math.ceil(root.offsetHeight * 25.4 / 96) + 3); // mm, never wider than long or it prints sideways
  root.style.cssText = "";
  const page = document.createElement("style");
  page.textContent = `@page { size: 80mm ${height}mm; margin: 0; }`;
  document.head.append(page);
  window.addEventListener("afterprint", () => { page.remove(); root.replaceChildren(); }, { once: true });
  window.print();
}

/** Prints a report on A4. doc: {title, lines, summary, tables, logo?, landscape?}, the same one the downloads use.
    An array of them prints each on its own page, all the same way up as the first. */
export async function printReport(doc, format) {
  const root = document.getElementById("print-root");
  const make = (tag, className, ...kids) => { const n = document.createElement(tag); n.className = className; n.append(...kids); return n; };
  const cell = (tag, t, v, i) => make(tag, t.right?.includes(i) ? "num" : "", typeof v === "number" ? format(v) : v);
  const docs = [doc].flat();
  root.replaceChildren(...docs.map((doc) => make("article", "report-print", ...(doc.logo ? [doc.logo] : []), make("h1", "", doc.title), ...doc.lines.map((l) => make("p", "", l)), make("p", "report-sum", doc.summary.map(([k, v]) => `${k}: ${v}`).join("   ")),
    ...doc.tables.map((t) => make("table", "", make("caption", "", t.heading), make("thead", "", make("tr", "", ...t.head.map((h, i) => cell("th", t, h, i)))), make("tbody", "", ...t.rows.map((r) => make("tr", "", ...r.map((v, i) => cell("td", t, v, i))))))))));
  await Promise.all(docs.map((d) => d.logo?.decode().catch(() => {}))); // a picture not loaded yet would print blank
  document.body.classList.add("printing-report");
  const page = document.createElement("style");
  page.textContent = `@page { size: A4${docs[0].landscape ? " landscape" : ""}; margin: 12mm; }`; // the receipt's page margin is global, so override it just for this print
  document.head.append(page);
  addEventListener("afterprint", () => { page.remove(); document.body.classList.remove("printing-report"); root.replaceChildren(); }, { once: true });
  window.print();
}
