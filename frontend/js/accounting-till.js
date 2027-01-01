// The Payment Collection page of the Accounting System: the same payment slip as the school cashier (cashier.css), for students and other payers.
import { icon } from "./charts.js";
import { CATEGORIES } from "./fees.js";
import { methodTiles } from "./slip.js";
import { today } from "./time.js";

const METHODS = [["Cash", "Cash"], ["GCash", "GCash"], ["Maya", "Maya"], ["Bank", "Bank transfer"], ["Check", "Check"]];
export const hasLrn = (c) => /^\d{12}$/.test(c.code);
export const idName = (c) => (c.kind !== "Student" ? "Payer ID" : hasLrn(c) ? "LRN" : "Student ID"); // kindergarten may have no LRN yet
export const idOf = (c) => `${idName(c)} ${c.code}`;
export const classOf = (c) => [c.grade, c.section].filter(Boolean).join(", ");

// The slip being filled in, kept while looking at another page.
const held = { who: null, invoice: null, items: [] };
export const startWith = (person) => Object.assign(held, { who: person, invoice: null });

/** kit: the helpers of accounting.js. Returns what a page there returns. */
export async function till({ el, call, money, plain, cents, count, day, sumOf, byMethod, buildSlip, print, openReceipt, addPerson, qrButton, problem, toast }) {
  let people, invoices, mine, supplies;
  const load = async () => { [people, invoices, mine, supplies] = await Promise.all([call("GET", "customers/"), call("GET", "invoices/?owed=1"), call("GET", "receipts/"), call("GET", "supplies/")]); };
  await load();

  let invoice = invoices.find((i) => i.id === held.invoice?.id) ?? null; // the invoice being paid; otherwise the items below are a sale
  // someone on file, or {name} for a walk-in. Read again, as the office may have changed or removed them; a bill of someone removed can still be paid
  let who = held.who?.id ? people.find((c) => c.id === held.who.id) ?? (invoice && held.who) : held.who;
  let items = held.items; // {description, cents}, and for a supply also {supply_id, quantity}

  /* ---------- search boxes that suggest as you type ---------- */
  function combo(id, placeholder, choices) {
    const list = el("ul", { id: `${id}-list`, class: "results", role: "listbox", hidden: true, onmousedown: (e) => e.preventDefault() }); // the box keeps the focus while an option is clicked
    const input = el("input", { id, type: "search", placeholder, maxlength: 100, autocomplete: "off", role: "combobox", "aria-expanded": "false", "aria-controls": `${id}-list`, "aria-autocomplete": "list" });
    let shown = [], active = -1;
    const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); active = -1; };
    const choose = (option) => { close(); option.pick(); };
    const draw = () => {
      const text = input.value.trim();
      const { options, none } = text ? choices(text) : { options: [] }; // nothing is suggested until something is typed
      shown = options;
      if (!options.length && !none) return close();
      list.replaceChildren(...options.map((o, i) => el("li", { role: "option", id: `${id}-${i}`, "aria-selected": String(i === active) },
        el("button", { type: "button", tabindex: "-1", onclick: () => choose(o) }, el("span", {}, o.title), o.small && el("small", {}, o.small)))), ...(none ? [el("li", { class: "none" }, none)] : []));
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      if (active < 0) return input.removeAttribute("aria-activedescendant");
      input.setAttribute("aria-activedescendant", `${id}-${active}`);
      list.children[active].scrollIntoView({ block: "nearest" });
    };
    input.addEventListener("input", () => { active = -1; draw(); });
    input.addEventListener("focus", draw);
    input.addEventListener("blur", close);
    input.addEventListener("keydown", (e) => {
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step) { e.preventDefault(); active = Math.max(0, Math.min(shown.length - 1, active + step)); draw(); }
      else if (e.key === "Enter") { e.preventDefault(); input.dispatchEvent(new CustomEvent("enter", { detail: !list.hidden && (shown[active] ?? shown[0]) })); }
      else if (e.key === "Escape" && !list.hidden) { e.stopPropagation(); close(); }
    });
    return { input, list, choose };
  }

  /* ---------- 1: who is paying ---------- */
  const owedBy = (c) => invoices.filter((i) => i.customer.id === c.id);
  const personBox = combo("till-who", "Type a name, LRN, ID number or invoice no.", (text) => {
    const q = text.toLowerCase();
    const found = people.filter((c) => !q || `${c.name} ${c.code} ${classOf(c)}`.toLowerCase().includes(q)).sort((a, b) => (b.code.toLowerCase() === q) - (a.code.toLowerCase() === q)).slice(0, 8);
    const bills = q ? invoices.filter((i) => i.number.toLowerCase().includes(q)).slice(0, 4) : [];
    const options = [
      ...bills.map((i) => ({ title: `${i.number}: ${i.customer.name}`, small: `${money(i.balance)} still owed`, pick: () => { pickPerson(i.customer); pickInvoice(i); } })),
      ...found.map((c) => { const owes = owedBy(c); return { title: c.name, small: `${[idOf(c), classOf(c)].filter(Boolean).join(", ")}${owes.length ? `. Owes ${money(owes.reduce((t, i) => t + cents(i.balance), 0) / 100)}` : ""}`, pick: () => pickPerson(c) }; }),
    ];
    if (q && !people.some((c) => c.code.toLowerCase() === q)) {
      options.push({ title: `Add "${text}" as a student or other payer`, small: "Saved, so you can find them next time", pick: () => add(text) });
      if (!/\d/.test(q)) options.push({ title: `Use "${text}" on this receipt only`, small: "For a walk-in. Nothing is saved about them", pick: () => pickPerson({ name: text }) });
    }
    return { options };
  });
  personBox.input.addEventListener("enter", (e) => { if (e.detail) personBox.choose(e.detail); else personBox.input.dispatchEvent(new Event("input")); }); // a closed list opens again
  const pickedName = el("strong"), pickedMeta = el("span");
  const change = el("button", { type: "button", class: "btn btn-outline btn-sm", onclick: () => { who = null; dropInvoice(); draw(); personBox.input.focus(); } }, "Change");
  const picked = el("div", { class: "picked" }, el("div", {}, pickedName, pickedMeta), change);
  const search = el("div", {}, personBox.input, personBox.list);
  function pickPerson(c) { who = c; personBox.input.value = ""; dropInvoice(); draw(); if (c.id && !items.length && !what.input.value) what.input.focus(); }
  // A typed LRN or ID goes to its own box of the form; anything else is a name.
  const add = (text = "") => addPerson(/^\d{12}$/.test(text) ? { kind: "Student", code: text } : /\d/.test(text) ? { kind: "Customer", code: text } : { name: text }, (saved) => {
    people = [...people, saved].sort((a, b) => a.name.localeCompare(b.name));
    pickPerson(saved);
    toast(`${saved.name} added`);
  });

  /* ---------- 2: what it is for ---------- */
  /** The supply whose name is typed, picked or not, so its stock is never missed. */
  const supply = () => (invoice ? undefined : supplies.find((s) => s.name.toLowerCase() === what.input.value.trim().toLowerCase()));
  const left = (s) => s.quantity - items.reduce((t, i) => t + (i.supply_id === s.id ? i.quantity : 0), 0);
  const billed = (i) => i.lines.map((l) => l.description).join(", ");
  const what = combo("till-what", "Type to search: Tuition Fee, ID holder, Textbooks", (text) => {
    const q = text.toLowerCase(), bills = who?.id ? owedBy(who) : [];
    const used = [...new Set(mine.filter((r) => !r.invoice_id).flatMap((r) => (r.lines.length ? r.lines : [r]).map((l) => l.description.replace(/ \(.*\)$/, ""))))]; // what was typed before
    const match = (d) => d.toLowerCase().includes(q) && d.toLowerCase() !== q, recent = used.filter(match).slice(0, 6), listed = new Set(recent.map((d) => d.toLowerCase())), sold = new Set(supplies.map((s) => s.name.toLowerCase()));
    return { options: invoice ? [] : [
      ...(items.length ? [] : bills.filter((i) => `${i.number} ${billed(i)}`.toLowerCase().includes(q)).map((i) => ({ title: `${i.number}: ${billed(i)}`, small: `${money(i.balance)} still owed, ${i.status === "Overdue" ? "was due" : "due"} ${day(i.due_date)}`, pick: () => pickInvoice(i) }))),
      ...supplies.filter((s) => match(s.name)).slice(0, q ? 12 : 6).map((s) => ({ title: s.name, small: `${money(s.price)} each, ${left(s) > 0 ? `${left(s).toLocaleString("en-US")} left` : "none left"}`, pick: () => { what.input.value = s.name; drawKind(); pieces.focus(); pieces.select(); } })),
      ...[...recent, ...CATEGORIES.filter((c) => c !== "Other" && match(c) && !listed.has(c.toLowerCase()))].filter((d) => !sold.has(d.toLowerCase())).map((d) => ({ title: d, pick: () => { what.input.value = d; drawKind(); amount.focus(); } })),
    ] };
  });
  // Enter keeps what was typed; a suggestion is taken only when the arrow keys are on it.
  what.input.addEventListener("enter", (e) => { const on = what.input.hasAttribute("aria-activedescendant"); if (e.detail && (on || !what.input.value.trim())) what.choose(e.detail); else (supply() ? pieces : amount).focus(); });
  what.input.addEventListener("input", () => drawKind());
  const billName = el("strong"), billMeta = el("span");
  const bill = el("div", { class: "picked" }, el("div", {}, billName, billMeta), el("button", { type: "button", class: "btn btn-outline btn-sm", onclick: () => { dropInvoice(); draw(); what.input.focus(); } }, "Change"));
  const purpose = el("div", {}, what.input, what.list);
  function pickInvoice(i) { invoice = i; what.input.value = ""; details.value = ""; amount.value = i.balance; draw(); amount.focus(); amount.select(); }
  function dropInvoice() { if (invoice) amount.value = ""; invoice = null; }

  /* ---------- 3 and 4: the amount and the items ---------- */
  const amount = el("input", { id: "till-amount", class: "amount", inputmode: "decimal", autocomplete: "off", placeholder: "0.00", oninput: () => drawTotal() });
  const details = el("input", { id: "till-details", maxlength: 80, autocomplete: "off", placeholder: "For example: first quarter" });
  const pieces = el("input", { id: "till-pieces", type: "number", min: "1", step: "1", value: "1", inputmode: "numeric", autocomplete: "off", oninput: () => drawKind() });
  const piecesHint = el("small", { id: "till-left" });
  pieces.setAttribute("aria-describedby", "till-left");
  let stocked = false;
  /** A supply asks how many, and the amount follows from its price. Anything else asks for the amount. */
  function drawKind() {
    const s = supply();
    piecesField.hidden = !s; detailsField.hidden = !!invoice; detailsField.classList.toggle("whole", !!s); amount.readOnly = !!s;
    if (s) {
      amount.value = Number(pieces.value) > 0 ? ((cents(s.price) * Number(pieces.value)) / 100).toFixed(2) : "";
      piecesHint.textContent = `${money(s.price)} each, ${left(s) > 0 ? `${left(s).toLocaleString("en-US")} left` : "none left"}`;
    } else if (stocked) { pieces.value = "1"; if (!invoice) amount.value = ""; }
    stocked = !!s;
  }
  const error = el("p", { class: "form-error", role: "alert" });
  const fail = (text, box) => { error.textContent = text; box.focus(); return false; };
  function typed() { // the amount in cents, or false after saying what is wrong
    const text = amount.value.trim().replace(/,/g, "");
    if (!/^\d{1,8}(\.\d{1,2})?$/.test(text) || cents(text) <= 0) return fail("Enter an amount above zero, like 1500 or 1500.50.", amount);
    return cents(text);
  }
  function addItem() {
    const name = what.input.value.trim(), extra = details.value.trim();
    if (!name) return fail("Enter what this item is for.", what.input);
    const s = supply(), many = Number(pieces.value);
    if (s && left(s) < 1) return fail(`There is no ${s.name} left. Add stock on the Supplies page.`, what.input);
    if (s && !(Number.isInteger(many) && many > 0)) return fail("Enter how many, like 1 or 2.", pieces);
    if (s && many > left(s)) return fail(`Only ${left(s).toLocaleString("en-US")} ${s.name} left.`, pieces);
    const value = typed();
    if (!value) return false;
    if (items.length >= 20) return fail("A receipt can hold up to 20 items. Post this one, then start another.", amount);
    const after = [s && many > 1 && `${many.toLocaleString("en-US")} pcs`, extra].filter(Boolean).join(", ");
    items.push({ description: `${s ? s.name : name}${after && ` (${after})`}`, cents: value, ...(s && { supply_id: s.id, quantity: many, details: extra }) });
    what.input.value = amount.value = details.value = error.textContent = "";
    draw();
    return true;
  }
  const addButton = el("button", { type: "button", class: "btn btn-big", onclick: () => { if (addItem()) what.input.focus(); } }, "Add to receipt");
  const detailsField = el("div", { class: "field" }, el("label", { for: "till-details" }, "Details (optional)"), details);
  const piecesField = el("div", { class: "field", hidden: true }, el("label", { for: "till-pieces" }, "Quantity"), pieces, piecesHint);
  // Enter adds the item. It never posts the receipt by accident.
  for (const box of [amount, details, pieces]) box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); if (!invoice && addItem()) what.input.focus(); } });

  const rows = el("tbody"), total = el("td", { class: "num" });
  const itemsBox = el("div", { class: "items" }, el("table", { class: "items-table" }, el("caption", { class: "sr" }, "Items on this receipt"),
    el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Item"), el("th", { scope: "col", class: "num" }, "Amount"), el("th", { scope: "col" }, el("span", { class: "sr" }, "Remove")))), rows,
    el("tfoot", {}, el("tr", {}, el("th", { scope: "row" }, "Total"), total, el("td")))), el("p", { class: "items-empty" }, "Items you add appear here, with a total."));
  const itemsStep = el("div", { class: "field step" }, el("span", { class: "step-title" }, "On this receipt"), itemsBox);

  /* ---------- 5: how it was paid, then post ---------- */
  const tiles = el("div", { class: "chips", id: "methods" }), methodName = el("span", { class: "picked-name" });
  const reference = el("input", { id: "till-ref", maxlength: 60, autocomplete: "off", placeholder: "From the payment confirmation or check" });
  const paidBy = el("input", { id: "till-paid-by", maxlength: 60, autocomplete: "off", placeholder: "Name of parent or guardian" });
  for (const box of [reference, paidBy]) box.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
  const referenceField = el("div", { class: "field" }, el("label", { for: "till-ref" }, "Reference no. (optional)"), reference);
  const paidByField = el("div", { class: "field" }, el("label", { for: "till-paid-by" }, "Paid by (optional)"), paidBy);
  methodTiles(tiles, methodName, METHODS);
  const methodNow = () => tiles.querySelector("input:checked").value;
  // Cash asks who paid. The others ask for the reference number. Both are saved as the receipt's reference.
  const drawMethod = () => { paidByField.hidden = methodNow() !== "Cash"; referenceField.hidden = !paidByField.hidden; };
  tiles.addEventListener("change", drawMethod);
  drawMethod();
  const post = el("button", { type: "submit", class: "btn btn-big" });
  function drawTotal() {
    const sum = invoice ? cents(amount.value.replace(/,/g, "")) || 0 : items.reduce((t, i) => t + i.cents, 0);
    total.textContent = plain(sum / 100);
    post.textContent = sum > 0 ? `Post payment of ${plain(sum / 100)}` : "Post payment";
  }

  const slip = el("form", { class: "slip", novalidate: true, onsubmit: async (e) => {
    e.preventDefault();
    if (!who) return fail("Choose who is paying.", personBox.input);
    let sale = {};
    if (invoice) {
      const value = typed();
      if (!value) return;
      if (value > cents(invoice.balance)) return fail(`Only ${money(invoice.balance)} is still owed on this invoice.`, amount);
      sale = { invoice_id: invoice.id, amount: (value / 100).toFixed(2) };
    } else {
      // An item typed but not yet added is added now, so nothing entered is left out.
      if ((what.input.value.trim() || amount.value.trim() || details.value.trim()) && !addItem()) return;
      if (!items.length) return fail("Add at least one item to the receipt.", what.input);
      sale = { customer_id: who.id ?? null, payer: who.name, lines: items.map((i) => ({ description: i.description, amount: (i.cents / 100).toFixed(2), ...(i.supply_id && { supply_id: i.supply_id, quantity: i.quantity, details: i.details }) })) };
    }
    error.textContent = "";
    post.disabled = true;
    try {
      const receipt = await call("POST", "receipts/", { ...sale, method: methodNow(), reference: (methodNow() === "Cash" ? paidBy : reference).value.trim() });
      who = invoice = null; items = [];
      slip.reset();
      methodName.textContent = METHODS[0][1];
      drawMethod();
      mine = [receipt, ...mine];
      draw();
      showLast(receipt);
      toast(`Posted receipt ${receipt.number}`);
      await load(); // what is still owed has changed
      draw();
    } catch (err) {
      error.textContent = problem(err);
      if (err.status === 400) load().then(drawKind).catch(() => {}); // the stock or a price may have changed
    } finally { post.disabled = false; }
  } },
  el("div", { class: "field step" }, el("label", { for: "till-who" }, "Student or other payer"), picked, search),
  el("div", { class: "field step" }, el("label", { for: "till-what" }, "What is the payment for?"), bill, purpose),
  el("div", { class: "field step" }, el("span", { class: "step-title" }, "How much?"),
    el("div", { class: "add-row" }, el("div", { class: "field" }, el("label", { for: "till-amount" }, "Amount"), amount), piecesField, detailsField, addButton)),
  itemsStep,
  el("fieldset", { class: "field step" }, el("legend", {}, "Mode of payment ", methodName), tiles),
  paidByField, referenceField,
  el("div", { class: "postbar" }, error, post));

  /* ---------- beside the slip ---------- */
  const lastSlot = el("div"), printLast = el("button", { type: "button", class: "btn" }, "Print receipt");
  const last = el("section", { class: "last", "aria-label": "Receipt posted", hidden: true }, el("h2", {}, "Receipt posted"), lastSlot,
    el("div", { class: "last-actions" }, printLast, el("button", { type: "button", class: "btn btn-outline", onclick: () => { last.hidden = true; personBox.input.focus(); } }, "Done")));
  function showLast(r) {
    lastSlot.replaceChildren(buildSlip(r));
    printLast.onclick = () => print(r);
    last.hidden = false;
    last.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    printLast.focus({ preventScroll: true });
  }
  const todayBox = el("section", { class: "today" }), dueBox = el("section", { class: "latest" }), latestBox = el("section", { class: "latest" });
  const line = (name, small, value, onclick, label, gone) => el("li", {}, el("button", { type: "button", onclick, "aria-label": label }, el("span", { class: "who" }, el("span", {}, name), el("small", {}, small)), el("span", { class: gone && "void" }, plain(value))));
  function drawSide() {
    const now = mine.filter((r) => new Date(r.created_at).toLocaleDateString("en-CA", { timeZone: "Asia/Manila" }) === today()), live = now.filter((r) => !r.voided);
    todayBox.replaceChildren(el("h2", {}, "Collected today"), el("p", { class: "today-total" }, plain(sumOf(now))), el("p", { class: "today-count" }, live.length ? `${count(live.length, "receipt")} posted` : "No payments yet today."),
      el("ul", { class: "cats" }, byMethod(now).map(([m, v]) => el("li", {}, el("span", {}, m), el("span", {}, plain(v))))));
    dueBox.replaceChildren(el("h2", {}, invoices.length > 5 ? `Unpaid invoices, first 5 of ${invoices.length}` : "Unpaid invoices"), el("ol", {}, invoices.length
      ? invoices.slice(0, 5).map((i) => line(i.customer.name, `${i.number}, ${i.status === "Overdue" ? "was due" : "due"} ${day(i.due_date)}`, i.balance, () => {
        if (items.length) return fail("Post the items on this receipt first, or remove them.", post);
        pickPerson(i.customer); pickInvoice(i); slip.scrollIntoView({ block: "start" });
      }, `Collect payment for ${i.number} from ${i.customer.name}`))
      : el("li", {}, "Every invoice is paid.")));
    latestBox.replaceChildren(el("h2", {}, "Latest receipts"), el("ol", {}, mine.length
      ? mine.slice(0, 5).map((r) => line(r.payer, `${r.number}, ${r.description}`, r.amount, () => openReceipt(r), `Open receipt ${r.number}`, r.voided)) : el("li", {}, "Posted receipts appear here.")));
  }

  function draw() {
    Object.assign(held, { who, invoice, items });
    picked.hidden = !who; search.hidden = !!who;
    if (who) { pickedName.textContent = who.name; pickedMeta.textContent = who.id ? [idOf(who), classOf(who)].filter(Boolean).join(", ") : "Walk-in, on this receipt only"; }
    bill.hidden = !invoice; purpose.hidden = !!invoice;
    addButton.hidden = itemsStep.hidden = !!invoice;
    drawKind();
    if (invoice) { billName.textContent = `${invoice.number}: ${billed(invoice)}`; billMeta.textContent = `${money(invoice.balance)} still owed. Take all of it or a part.`; }
    itemsBox.classList.toggle("has-items", items.length > 0);
    rows.replaceChildren(...items.map((i, n) => el("tr", {}, el("td", { class: "item-name" }, i.description), el("td", { class: "num" }, plain(i.cents / 100)),
      el("td", {}, el("button", { type: "button", class: "rm", "aria-label": `Remove ${i.description}`, onclick: () => { items.splice(n, 1); draw(); } }, "\u00D7")))));
    if (who || items.length) error.textContent = "";
    drawTotal();
    drawSide();
  }
  if (invoice) amount.value = invoice.balance;
  draw();

  return {
    refresh: async () => { await load(); draw(); }, // everything typed on the slip stays
    subtitle: "Choose who is paying, enter what it is for, then post the payment.",
    actions: [qrButton(), el("button", { type: "button", class: "btn btn-coral", onclick: () => add() }, icon("userplus", 20), "Add student or other payer")],
    body: el("div", { class: "pay-grid" }, slip, el("div", { class: "side" }, last, todayBox, dueBox, latestBox)),
  };
}
