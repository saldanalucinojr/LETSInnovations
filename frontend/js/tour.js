// Landing page slideshow. The progress bar's CSS animation is the clock, so pausing it pauses the show.
const tour = document.getElementById("tour");
const slides = [...tour.querySelectorAll(".tour-slide")];
const dots = [...tour.querySelectorAll(".tour-dot")];
const play = tour.querySelector(".tour-play");
let at = 0;

function go(n) {
  at = (n + slides.length) % slides.length;
  slides.forEach((s, i) => { s.classList.toggle("on", i === at); s.inert = i !== at; });
  dots.forEach((d, i) => { d.classList.toggle("on", i === at); d.toggleAttribute("aria-current", i === at); });
}
dots.forEach((d, i) => d.addEventListener("click", () => go(i)));
tour.querySelectorAll("[data-tour]").forEach((b) => b.addEventListener("click", () => go(at + Number(b.dataset.tour))));
tour.querySelector(".tour-controls").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft") go(at - 1);
  if (e.key === "ArrowRight") go(at + 1);
});
tour.addEventListener("animationend", (e) => { if (e.animationName === "tour-fill") go(at + 1); });
play.addEventListener("click", () => {
  const paused = tour.classList.toggle("paused");
  play.textContent = paused ? "\u25B6" : "\u275A\u275A";
  play.setAttribute("aria-label", paused ? "Play slideshow" : "Pause slideshow");
});
// Off screen it waits, so a visitor arrives at the start of a slide rather than the middle of the show.
new IntersectionObserver(([e]) => tour.classList.toggle("away", !e.isIntersecting), { threshold: .35 }).observe(tour);
