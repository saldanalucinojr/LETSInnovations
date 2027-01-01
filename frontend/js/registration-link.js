// The "Online registration" panel: the school's link, its QR code and a picture of it to print or send.
// The school admin may also open and close the form; the registrar only shares it.
import { save } from "./export.js";
import { el } from "./portal-kit.js";
import { qrCanvas } from "./qr.js";

/** A picture to print or post: the school, what the code is for, the code, and the address for people who cannot scan. */
async function poster(school, url, title) {
  await document.fonts.ready;
  const W = 1200, M = 90, canvas = el("canvas", { width: W, height: 10 }), g = canvas.getContext("2d");
  const font = (size, weight) => { g.font = `${weight} ${size}px Outfit, sans-serif`; };
  const wrap = (text, size, weight, parts) => {
    font(size, weight);
    const lines = [""];
    for (const p of parts(text)) { if (lines.at(-1) && g.measureText(lines.at(-1) + p.trimEnd()).width > W - 2 * M) lines.push(""); lines[lines.length - 1] += p; }
    return lines.map((text) => ({ text: text.trim(), size, weight }));
  };
  const words = (t) => t.split(/(?<= )/), letters = (t) => [...t];
  const above = [...wrap(school, 76, 600, words), { text: title, size: 52, weight: 400 }];
  const below = [{ text: "Scan with your phone camera to register", size: 44, weight: 500 }, ...wrap(url.replace(/^https?:\/\//, ""), 32, 400, letters)];
  const tall = (lines) => lines.reduce((n, l) => n + l.size * 1.3, 0);
  const code = qrCanvas(url, 1), side = Math.floor((W - 2 * M) / code.width) * code.width;
  canvas.height = Math.ceil(M + tall(above) + side + tall(below) + M);
  g.fillStyle = "#fff";
  g.fillRect(0, 0, W, canvas.height);
  g.fillStyle = "#000";
  g.textAlign = "center";
  g.textBaseline = "middle";
  let y = M;
  const write = (lines) => { for (const l of lines) { font(l.size, l.weight); g.fillText(l.text, W / 2, y + l.size * 0.65); y += l.size * 1.3; } };
  write(above);
  g.imageSmoothingEnabled = false;
  g.drawImage(code, (W - side) / 2, y, side, side);
  y += side;
  write(below);
  return new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error("No picture"))), "image/png"));
}

/** say: shows a short message. onToggle(open) and onYear(year): only for the school admin, who alone may open or close
 * the form and choose the school year it is for. title: when it is not for students. page is the public form; opened and closed say what happens then. */
export function registrationLink({
  say, onToggle = null, onYear = null, page = "enroll.html", title = "",
  opened = "Families scan this code or open the link to register a student. Each registration appears on this page, under Online applications.",
  closed = `The form is closed. People who scan the code or open the link are told to contact your school.${onToggle ? "" : " Your school admin can open it in Enrollment."}`,
}) {
  let now = null;
  const heading = `or-h${title && `-${title.toLowerCase().replaceAll(" ", "-")}`}`; // one page may have two of these
  const state = el("span", { class: "panel-note" }), text = el("p"), code = el("div", { class: "reg-qr" });
  const input = el("input", { readonly: true, "aria-label": "Your school's registration link" });
  const copy = el("button", { class: "btn btn-outline", type: "button", onclick: async () => {
    try { await navigator.clipboard.writeText(input.value); say("Link copied"); }
    catch { input.select(); say("Press Ctrl+C to copy the link"); }
  } }, "Copy link");
  const download = el("button", { class: "btn btn-outline", type: "button", onclick: async () => {
    try { save(await poster(now.school, input.value, title || "Student registration"), `${now.slug}-${title ? `${title.toLowerCase().replaceAll(" ", "-")}` : "registration"}-qr.png`); say("QR code downloaded"); }
    catch { say("The QR code could not be downloaded. Try again."); }
  } }, "Download QR code");
  const toggle = onToggle && el("button", { class: "btn", type: "button", onclick: () => onToggle(!now.open) });
  const thisYear = new Date().getFullYear();
  const year = onYear && el("select", { onchange: () => onYear(year.value) }, el("option", { value: "" }, "The current school year"),
    ...Array.from({ length: 5 }, (_, i) => `${thisYear - 1 + i}-${thisYear + i}`).map((y) => el("option", { value: y }, y)));
  const root = el("section", { class: "panel", "aria-labelledby": heading }, el("div", { class: "panel-head" }, el("h2", { id: heading }, title || "Online registration"), state),
    el("div", { class: "reg-share" }, code, el("div", {}, text, el("div", { class: "reg-link" }, input, copy, download, toggle || ""),
      year ? el("label", { class: "reg-year" }, "Registration is for school year", year) : "",
      year ? el("p", { class: "panel-note" }, "A student approved for this year cannot register again until you change it.") : "")));
  return {
    root,
    /** link: { school, slug, open, year } */
    set(link) {
      const url = new URL(`${page}?school=${link.slug}`, location.href).href;
      if (url !== input.value) {
        const picture = qrCanvas(url);
        picture.setAttribute("role", "img");
        picture.setAttribute("aria-label", `QR code that opens the registration form of ${link.school}`);
        code.replaceChildren(picture);
      }
      now = link;
      if (year) year.value = link.year ?? "";
      input.value = url;
      state.textContent = link.open ? "Open" : "Closed";
      text.textContent = link.open ? opened : closed;
      if (toggle) toggle.textContent = link.open ? "Close registration" : "Open registration";
    },
  };
}
