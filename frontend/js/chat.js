// Staff chat on the school admin, teacher, registrar and cashier dashboards. The server decides which school's chat this is.
import { api, ApiError } from "./api.js";
import { el, when } from "./portal-kit.js";
import { inOrder } from "./names.js";

const EVERY = 5000; // shortcut: polling, not a socket. Move to WebSockets if one school's traffic outgrows it.

export function staffChat() {
  const list = el("ol", { class: "chat-log", role: "log", "aria-label": "Messages", tabindex: "0" });
  const empty = el("p", { class: "read-note" }, "Loading messages.");
  const error = el("p", { class: "form-error", role: "alert" });
  const input = el("input", { type: "text", maxlength: "500", autocomplete: "off", "aria-label": "Message", placeholder: "Write a message to school staff" });
  const send = el("button", { class: "btn", type: "submit" }, "Send");
  const seen = new Set();
  let busy = false, timer = null;

  function add(messages) {
    const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
    for (const m of messages) {
      if (seen.has(m.id)) continue;
      seen.add(m.id);
      list.append(el("li", { class: m.mine ? "mine" : "" },
        el("small", {}, `${m.mine ? "You" : inOrder(m.author_name)}, ${m.author_role}, ${when(m.created_at)}`), el("p", {}, m.text)));
    }
    if (atEnd) list.scrollTop = list.scrollHeight;
  }
  async function load() {
    if (busy) return;
    busy = true;
    try {
      add(await api("GET", "/chat/messages/"));
      empty.textContent = "No messages yet. Say hello to your colleagues.";
      empty.hidden = seen.size > 0;
      if (error.dataset.from === "load") error.textContent = "";
    } catch (e) {
      error.dataset.from = "load";
      error.textContent = "Could not load the chat. It tries again by itself.";
    }
    busy = false;
  }

  const form = el("form", { class: "chat-form", onsubmit: async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || send.disabled) return;
    send.disabled = true;
    error.textContent = "";
    error.dataset.from = "send";
    try {
      add([await api("POST", "/chat/messages/", { text })]);
      input.value = "";
      empty.hidden = true;
      list.scrollTop = list.scrollHeight;
    } catch (x) {
      error.textContent = x instanceof ApiError ? x.message : "Could not send. Check your connection and try again.";
    }
    send.disabled = false;
    input.focus();
  } }, input, send);

  const panel = el("section", { class: "panel chat" },
    el("div", { class: "panel-head" }, el("h2", {}, "Staff chat"), el("span", { class: "panel-note" }, "Only your school's admins, teachers, registrars and cashiers")),
    list, empty, form, error);

  // Call each time the dashboard is drawn. Asks only while the box is on screen.
  panel.start = () => {
    load().then(() => { list.scrollTop = list.scrollHeight; });
    timer ??= setInterval(() => { if (!document.hidden && panel.getClientRects().length) load(); }, EVERY);
  };
  return panel;
}
