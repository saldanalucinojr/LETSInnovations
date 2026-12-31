// The landing page picture menu: tap a topic or an entry and the photo zooms in to show it. Nothing is sent anywhere.
// each topic: what the strip says, and the rows chalked on the board
const TOPICS = {
  Enrollment: ["Parents apply from your school’s link or QR code. You approve, and the student gets a log in.", [["Parents apply"], ["You approve"], ["Student logs in"]]],
  Payments: ["Take tuition, uniform and book payments together. The receipt is numbered and ready to print.", [["Tuition fee", "1,200.00"], ["PE uniform", "85.00"], ["Total", "1,285.00"]]],
  Classes: ["Plan sections, subjects and teachers. Each student sees their own timetable.", [["Mon", "Tue", "Wed"], ["Math", "Science", "Math"], ["English", "Filipino", "Science"]]],
  Grades: ["Teachers enter quarterly grades for their subjects, and students can see their own.", [["Quarter", "1st  2nd"], ["Emma Parker", "91  93"], ["Jack Miller", "88  90"]]],
};
const sisSay = document.getElementById("sis-say"), accSay = document.getElementById("acc-say");
const sisIntro = sisSay.textContent, accIntro = accSay.textContent;
const board = document.querySelector(".board");
const topics = [...document.querySelectorAll(".sis .picks button")];
// The gold badge answers the visitor: it names what they just picked and rings twice.
function offer(badge, pick) {
  badge.querySelector("small").textContent = pick ? `for ${pick}` : "";
  badge.setAttribute("aria-label", `Get yours now! ${pick ? `For ${pick}. ` : ""}Register for the ${badge.closest("li").querySelector("h3").textContent}`);
  badge.classList.remove("called"); void badge.offsetWidth; badge.classList.toggle("called", Boolean(pick));
}
for (const b of topics) b.addEventListener("click", () => {
  const on = b.getAttribute("aria-pressed") !== "true"; // a second tap steps back from the board
  for (const t of topics) t.setAttribute("aria-pressed", String(on && t === b));
  const [text, rows] = on ? TOPICS[b.textContent] : [sisIntro, []];
  sisSay.textContent = text;
  board.replaceChildren(...rows.map((cells, i) => {
    const r = document.createElement("div");
    r.className = "row" + (cells.length === 1 ? " mid" : "") + (cells[0] === "Total" ? " sum" : "");
    r.style.setProperty("--i", i);
    r.append(...cells.map((c) => Object.assign(document.createElement("span"), { textContent: c })));
    return r;
  }));
  board.parentElement.classList.toggle("near", on);
  offer(document.querySelector(".sis .badge"), on && b.textContent);
});

const lcd = document.querySelector(".lcd"), entries = [...document.querySelectorAll("[data-amount]")];
const money = (n) => Math.abs(n).toLocaleString("en-US");
for (const b of entries) b.addEventListener("click", () => {
  b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
  const on = entries.filter((e) => e.getAttribute("aria-pressed") === "true");
  const total = on.reduce((sum, e) => sum + Number(e.dataset.amount), 0);
  lcd.textContent = (total < 0 ? "-" : "") + money(total);
  lcd.classList.remove("tick"); void lcd.offsetWidth; lcd.classList.add("tick");
  lcd.parentElement.classList.toggle("near", on.length > 0);
  offer(document.querySelector(".acc .badge"), (on.includes(b) ? b : on.at(-1))?.textContent);
  accSay.textContent = on.length ? on.map((e) => `${e.textContent} ${money(Number(e.dataset.amount))}`).join(", ") + (total < 0 ? `. You are short by ${money(total)}.` : `. You have ${money(total)} left.`) : accIntro;
});
