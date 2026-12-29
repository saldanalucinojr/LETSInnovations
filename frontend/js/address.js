// Address suggestions under a text box. Whatever is typed stays valid: picking a suggestion is optional.
import { api } from "./api.js";
import { el } from "./portal-kit.js";

document.head.append(el("link", { rel: "stylesheet", href: "css/address.css" }));
let count = 0;
const credit = (href, name) => el("a", { href, target: "_blank", rel: "noopener" }, name);

/** Put a list of suggestions under the street box. targets: the barangay, city and province boxes a suggestion also fills. */
export function addressSuggestions(input, targets) {
  const list = el("ul", { id: `address-list-${++count}`, role: "listbox", "aria-label": "Address suggestions" });
  const pop = el("div", { class: "ac-pop" }, list,
    el("p", {}, "Powered by ", credit("https://www.geoapify.com/", "Geoapify"), ", © ", credit("https://www.openstreetmap.org/copyright", "OpenStreetMap")));
  const box = input.closest("label") ?? input;
  const wrap = el("div", { class: `ac ${box.className}` });
  box.removeAttribute("class"); // the wrapper takes its place in the form's grid
  box.replaceWith(wrap); // nothing happens when the box is not on the page yet
  wrap.append(box, pop);
  pop.hidden = true;
  for (const [name, value] of [["role", "combobox"], ["aria-expanded", "false"], ["aria-controls", list.id], ["aria-autocomplete", "list"]]) input.setAttribute(name, value);

  let options = [], active = -1, timer, picking = false;
  const close = () => { pop.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); active = -1; };
  const mark = (n) => {
    active = n;
    options.forEach((o, i) => o.setAttribute("aria-selected", String(i === n)));
    input.setAttribute("aria-activedescendant", options[n].id);
    options[n].scrollIntoView({ block: "nearest" });
  };
  const fill = (box, value) => {
    box.value = box.maxLength > 0 ? value.slice(0, box.maxLength) : value;
    box.dispatchEvent(new Event("input", { bubbles: true })); // tell the form the value changed
  };
  const pick = (place) => {
    close();
    picking = true; // do not search again for what was just picked
    fill(input, place.street);
    for (const name of ["barangay", "city", "province"]) fill(targets[name], place[name]); // emptied when unknown, so two places never mix
    picking = false;
    const gap = [input, targets.barangay, targets.city, targets.province].find((box) => !box.value);
    gap?.focus();
  };
  function show(found) {
    options = found.map((place, i) => el("li", { id: `${list.id}-${i}`, role: "option", "aria-selected": "false",
      onmousedown: (e) => e.preventDefault(), onclick: () => pick(place) }, place.label)); // mousedown keeps the cursor in the box
    list.replaceChildren(...options);
    active = -1;
    input.removeAttribute("aria-activedescendant");
    pop.hidden = !options.length;
    input.setAttribute("aria-expanded", String(!pop.hidden));
  }
  input.addEventListener("input", () => {
    clearTimeout(timer);
    if (picking) return;
    const typed = input.value.trim();
    if (typed.length < 3) return close();
    timer = setTimeout(async () => {
      try {
        const found = await api("POST", "/address-suggestions/", { text: typed }); // POST keeps home addresses out of server logs
        // A late answer must not reopen the list after the person moved on or typed more.
        if (document.activeElement === input && input.value.trim() === typed) show(found);
      } catch { close(); }
    }, 350);
  });
  input.addEventListener("keydown", (e) => {
    if (pop.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      mark(active < 0 && step < 0 ? options.length - 1 : (active + step + options.length) % options.length);
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault(); // choose, do not send the form
      options[active].click();
    } else if (e.key === "Escape") {
      e.preventDefault(); // close the list, not the window it is in
      close();
    }
  });
  // Tabbing to the credit links keeps the list open.
  wrap.addEventListener("focusout", (e) => { if (!wrap.contains(e.relatedTarget)) close(); });
  return wrap;
}
