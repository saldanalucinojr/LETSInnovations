// Every button of the signed-in pages is drawn as a coloured icon. Its words stay in the page, so a screen reader still reads them,
// code may still change them, and they are the tooltip. On a touch screen, which has no tooltip, they show under the icon.
// Save keeps its words everywhere. Buttons at the foot of a dialog keep their words beside the icon: there they say what is about to happen.
import { iconUrl } from "./charts.js";

const BUTTONS = ".btn, .row-actions .link, .head-actions .link, .trail .link, .acc-waiting .link";
const WORDS = ".dlg-actions, .note-actions, .pay-actions, .pay-foot, .an-form, .last-actions, .reg-form, .pw-line"; // the words stay here, and on .btn-big
const LEAVE = ".child-tabs, .dl-types, .rail"; // names and file types, which have their own look

// [words, drawing, colour]: the first that fits. Words with no line here keep their plain button.
const RULES = [
  [/^(remove|delete|move to trash)/i, "trash", "bad"],
  [/^void/i, "ban", "bad"],
  [/^(deny|reject)/i, "x", "bad"],
  [/^(cancel|close$|keep|don't|clear filters)/i, "x", "plain"],
  [/^close /i, "lock", "hold"],
  [/^(suspend|end now)/i, "pause", "hold"],
  [/^take out/i, "minus", "hold"],
  [/^(reset|give) password/i, "key", "key"],
  [/^change password/i, "key", "key"],
  [/^change plan/i, "tag", "key"],
  [/^(request standard|get yours)/i, "star", "key"],
  [/^register a walk-in/i, "walk", "go"],
  [/^add parent/i, "users", "add"],
  [/^add (subjects|another subject)/i, "book", "add"],
  [/^add school year/i, "calendar", "add"],
  [/^add school$/i, "school", "add"],
  [/^add period/i, "clock", "add"],
  [/^add (salary|stock)/i, "plus", "add"],
  [/^(add .*(admin|student|employee|payer|user)|give log in)/i, "userplus", "add"],
  [/^(new|post|edit) announcement|^post now/i, "horn", "add"],
  [/^new invoice/i, "receipt", "add"],
  [/^(take a? ?payment|take payment|record|post|pay$|collect)/i, "cash", "add"],
  [/^(add|new)\b/i, "plus", "add"],
  [/^save/i, "disk", "add"],
  [/^(approve|check|done|yes|open registration|finish)/i, "check", "add"],
  [/^(reactivate|make active)/i, "play", "add"],
  [/^(restore|reopen|bring back|try again|look for new)/i, "history", "go"],
  [/^change logo/i, "camera", "edit"],
  [/^change grade/i, "up", "edit"],
  [/^(change|switch)/i, "swap", "edit"],
  [/^move/i, "folder", "edit"],
  [/^filter/i, "filter", "go"],
  [/^(edit|enter grades)/i, "edit", "edit"],
  [/^hide /i, "fold", "plain"],
  [/^show /i, "unfold", "go"],
  [/^copy/i, "copy", "edit"],
  [/^upload/i, "upload", "edit"],
  [/^send/i, "send", "go"],
  [/^excel/i, "grid", "add"],
  [/^pdf/i, "file", "bad"],
  [/^download/i, "download", "file"],
  [/^(view and print|receipt|see payslip|payments$)/i, "receipt", "go"],
  [/^print/i, "print", "file"],
  [/^((view|see) students|manage staff)/i, "users", "go"],
  [/^(details|review)/i, "clipboard", "go"],
  [/^(view|read|open|see)/i, "eye", "go"],
  [/qr code/i, "qr", "file"],
  [/^(back|all payrolls|go to)/i, "back", "go"],
];

function paint(button) {
  const words = button.textContent.trim().replace(/\s+/g, " ");
  const rule = !button.closest(LEAVE) && RULES.find(([fits]) => fits.test(words));
  const keep = rule && (rule[1] === "disk" || button.matches(".btn-big") || button.closest(WORDS));
  button.classList.toggle("ico", Boolean(rule) && !keep);
  button.classList.toggle("ico-words", Boolean(keep));
  if (!rule) return;
  button.dataset.tone = rule[2];
  button.style.setProperty("--draw", iconUrl(button.dataset.draw ?? rule[1]));
  const many = words.match(/\((\d+)\)$/); // "Remove selected (3)"
  if (many && !keep) button.dataset.count = many[1]; else delete button.dataset.count;
}

const scan = (node) => {
  const button = node.closest?.(BUTTONS);
  if (button) paint(button);
  node.querySelectorAll?.(BUTTONS).forEach(paint);
};
scan(document.body);
new MutationObserver((list) => {
  for (const m of list) {
    if (m.type === "characterData") { if (m.target.parentElement) scan(m.target.parentElement); continue; }
    if (m.target.closest(BUTTONS)) scan(m.target);
    else m.addedNodes.forEach((n) => n.nodeType === 1 && scan(n));
  }
  if (shownFor && !shownFor.isConnected) hide();
}).observe(document.body, { childList: true, characterData: true, subtree: true });

// One tooltip for all of them, in the top layer, so no table or dialog cuts it off and it never leaves the screen.
const tip = document.createElement("div");
tip.className = "ico-tip";
tip.popover = "manual";
tip.setAttribute("aria-hidden", "true"); // the button's own words are read already
document.body.append(tip);
const TIPPED = ".ico, :is(.topbar, .acc-tools) :is(.theme-toggle, .bell, .acc-icon), .rail-collapse"; // and the icons at the top of every dashboard
let shownFor = null, held = "";
function hide() { if (held && shownFor) shownFor.title = held; shownFor = null; held = ""; if (tip.matches(":popover-open")) tip.hidePopover(); }
function show(button) {
  if (shownFor === button || button.matches(".bell[aria-expanded=true]")) return; // an open list needs no tooltip over it
  hide();
  shownFor = button;
  tip.textContent = button.title || (button.matches(".ico") ? button.textContent.trim() : button.ariaLabel); // a title says why a button is off
  tip.dataset.tone = button.dataset.tone ?? "go";
  tip.showPopover();
  const at = button.getBoundingClientRect(), box = tip.getBoundingClientRect();
  tip.style.left = `${Math.max(8, Math.min(at.left + at.width / 2 - box.width / 2, document.documentElement.clientWidth - box.width - 8))}px`;
  tip.style.top = `${at.top - box.height - 8 > 4 ? at.top - box.height - 8 : at.bottom + 8}px`;
}
if (matchMedia("(hover: hover)").matches) document.addEventListener("pointerover", (e) => { const b = e.target.closest?.(TIPPED); b ? show(b) : hide(); if (b?.title && shownFor === b) { held = b.title; b.title = ""; } }); // no second tooltip from the browser
document.addEventListener("focusin", (e) => { if (e.target.matches(":focus-visible") && e.target.matches(TIPPED)) show(e.target); });
document.addEventListener("focusout", hide);
document.addEventListener("pointerdown", hide);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
addEventListener("scroll", hide, { capture: true, passive: true });
