// The landing page demo: which scene shows, and the made-up data in the enrollment and files scenes. Nothing is sent anywhere.
const $ = (id) => document.getElementById(id);
const el = (tag, text = "") => { const n = document.createElement(tag); n.textContent = text; return n; };

// ---- Scenes ----
const COPY = [
  ["Try the cashier counter", "Pick a student, tap what they are paying for, then post the payment."],
  ["Try online enrollment", "Approve an application and the student gets a log in."],
  ["Try classes and files", "See a section’s week and grades, and share a file with staff."],
];
const scenes = [...$("deck").children];
const tabs = [...document.querySelectorAll("[data-scene]")];
let current = 0, timer = null;

function show(n) {
  current = n;
  scenes.forEach((s, i) => { s.classList.toggle("on", i === n); s.inert = i !== n; });
  tabs.forEach((t, i) => t.setAttribute("aria-pressed", String(i === n)));
  [$("counter-title").textContent, $("counter-sub").textContent] = COPY[n];
}
function play(on) {
  clearInterval(timer);
  timer = on ? setInterval(() => show((current + 1) % scenes.length), 6000) : null;
  $("scene-play").textContent = on ? "Pause" : "Play";
}
tabs.forEach((t, i) => t.addEventListener("click", () => { play(false); show(i); }));
$("scene-play").addEventListener("click", () => play(!timer));
// Once someone uses the demo it stays where it is.
for (const type of ["pointerdown", "keydown", "focusin"]) $("deck").addEventListener(type, () => { if (timer) play(false); });
play(!matchMedia("(prefers-reduced-motion: reduce)").matches);

// ---- Enrollment ----
const applicants = [
  { last: "Garcia", name: "Ramon Garcia", grade: "Grade 7", lrn: "136728140021", code: "4821" },
  { last: "Mendoza", name: "Bea Mendoza", grade: "Grade 11", lrn: "136728140022", code: "7305" },
  { last: "Villanueva", name: "Liza Villanueva", grade: "Grade 1", lrn: "136728140023", code: "1968" },
];
$("apps").replaceChildren(...applicants.map((a) => {
  const li = el("li"), who = el("span", a.name), button = el("button", "Approve");
  who.append(el("small", a.grade));
  button.type = "button";
  button.setAttribute("aria-label", `Approve ${a.name}`);
  button.addEventListener("click", () => {
    a.approved = true;
    button.textContent = "Approved";
    button.disabled = true;
    $("apps-pending").textContent = applicants.filter((x) => !x.approved).length;
    $("made-name").textContent = a.name;
    $("made-lrn").textContent = a.lrn;
    $("made-pass").textContent = a.last + a.code;
    $("login-none").hidden = true;
    $("login-made").hidden = false;
  });
  li.append(who, button);
  return li;
}));

// ---- Files ----
const files = [["Enrollment form.pdf", "Forms"], ["Staff memo.docx", "Memos"]];
const waiting = [["Class list.xlsx", "Reports"], ["Exam schedule.pdf", "Memos"]];
function drawFiles() {
  $("demo-files").replaceChildren(...files.slice(-3).map(([name, category]) => {
    const li = el("li"), what = el("span", name);
    what.append(el("small", category));
    li.append(what);
    return li;
  }));
}
$("demo-upload").addEventListener("click", () => {
  const next = waiting.shift();
  files.push(next);
  drawFiles();
  $("demo-files-note").textContent = `${next[0]} uploaded. All school staff can download it.`;
  $("demo-upload").disabled = !waiting.length;
});
drawFiles();
