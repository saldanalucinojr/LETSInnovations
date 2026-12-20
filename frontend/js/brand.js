// School dashboards show the school's own name where the product logo would be.
export function setSchoolName(name) {
  document.getElementById("school-name").textContent = name || "Your school";
}
