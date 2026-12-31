// Table row buttons (Edit, Reset password, Suspend, ...) become icon buttons with a tooltip, to save space.
// The words stay as the tooltip and the aria-label stays as the accessible name, so nothing is lost for keyboard or screen reader users.
import { icon } from "./charts.js";

const ICONS = { "Add admin": "userplus", "Edit": "edit", "Reset password": "key", "Suspend": "pause", "Reactivate": "play", "Remove": "trash", "Void": "ban", "Receipt": "receipt", "View and print": "receipt", "Change plan": "tag", "Details": "clipboard", "Restore": "history", "Add students": "userplus", "Add subjects": "book", "Review": "clipboard", "Approve": "check", "Deny": "x" };

function iconify(btn) {
  const word = btn.textContent.trim();
  if (btn.dataset.ico || !ICONS[word] || !btn.closest(".cell-actions")) return;
  btn.dataset.ico = "1";
  btn.classList.add("ico");
  btn.dataset.tip = word;
  btn.replaceChildren(icon(ICONS[word], 18));
}
const scan = (root) => root.querySelectorAll?.(".cell-actions .btn:not([data-ico])").forEach(iconify);

scan(document);
new MutationObserver((list) => list.forEach((m) => m.addedNodes.forEach((n) => n.nodeType === 1 && (n.matches?.(".cell-actions .btn") ? iconify(n) : scan(n)))))
  .observe(document.body, { childList: true, subtree: true });
