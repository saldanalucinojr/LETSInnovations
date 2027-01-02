// The website visitors on the super admin's Dashboard: who opened the public pages in the last 30 days.
import { today } from "./time.js";
import { api, ApiError } from "./api.js";
import { area } from "./charts.js";
import { el, plural } from "./portal-kit.js";

const $ = (id) => document.getElementById(id);
const short = (date) => new Date(`${date}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

export async function renderVisitors() {
  let report;
  try { report = await api("GET", "/platform-reports/visits/"); $("vis-error").textContent = ""; }
  catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return location.replace("index.html");
    $("vis-error").textContent = e instanceof ApiError ? e.message : "Could not reach the server. Check your connection and try again.";
    return;
  }
  const { days, pages } = report;
  const sum = (rows, key) => rows.reduce((n, r) => n + r[key], 0);
  const figure = (label, rows) => el("div", {}, el("dt", {}, label), el("dd", { title: plural(sum(rows, "views"), "page view") }, String(sum(rows, "visitors"))));
  $("vis-now").replaceChildren(figure("Today", days.filter((d) => d.date === today())), figure("Yesterday", [days.at(-2)]), figure("7 days", days.slice(-7)), figure("30 days", days));
  area($("vis-chart"), days.map((d) => short(d.date)), days.map((d) => d.visitors), (n) => plural(n, "visitor"), { every: 5, floor: 4, peakTip: false }); // floor: a few visitors still give whole numbers on the side
  $("vis-pages").replaceChildren(...(pages.length ? pages.map((p) => el("li", {}, el("span", {}, p.name), el("span", {}, `${plural(p.visitors, "visitor")}, ${plural(p.views, "view")}`)))
    : [el("li", {}, "No visits counted yet. They show here as people open your pages.")]));
}
