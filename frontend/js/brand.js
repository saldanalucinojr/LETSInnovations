// School dashboards show the school's own logo and name where the product logo would be.
import { api, apiFile } from "./api.js";

const CAMERA = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>';

export function setSchoolName(name, canEdit = false) {
  const brand = document.getElementById("school-name");
  const spot = document.createElement(canEdit ? "label" : "span");
  spot.className = "school-logo";
  const label = document.createElement("span");
  label.textContent = name || "Your school";
  const message = document.createElement("small");
  message.className = "logo-message";
  message.setAttribute("role", "status");

  const picture = document.createElement("span");
  picture.className = "school-logo-picture";
  spot.append(picture);

  const show = async () => {
    const blob = await apiFile("/logo/").catch(() => null);
    spot.hidden = !canEdit && !blob?.size;
    spot.classList.toggle("empty", !blob?.size);
    if (!blob?.size) return void (picture.innerHTML = canEdit ? CAMERA : "");
    const img = document.createElement("img");
    img.alt = "";
    img.src = URL.createObjectURL(blob);
    img.onload = () => URL.revokeObjectURL(img.src);
    picture.replaceChildren(img);
  };

  if (canEdit) {
    spot.title = "Upload the school logo (PNG or JPG, up to 1 MB)";
    const input = Object.assign(document.createElement("input"), { type: "file", accept: "image/png,image/jpeg" });
    input.setAttribute("aria-label", "Upload the school logo, PNG or JPG up to 1 MB");
    input.addEventListener("change", async () => {
      const file = input.files[0];
      input.value = "";
      if (!file) return;
      if (file.size > 1024 * 1024) return void (message.textContent = "The logo is larger than 1 MB.");
      const form = new FormData();
      form.append("file", file);
      try {
        await api("POST", "/logo/", form);
        await show();
        message.textContent = "Logo saved.";
        setTimeout(() => (message.textContent = ""), 4000);
      } catch (e) {
        message.textContent = e.message;
      }
    });
    spot.append(input);
  }

  spot.hidden = true;
  brand.replaceChildren(spot, label, message);
  show();
  checkIn();
}

// Says "still here" once a minute while the dashboard is on screen, for the online status.
let checking = false;
function checkIn() {
  if (checking) return;
  checking = true;
  setInterval(() => { if (!document.hidden) api("GET", "/auth/me/?beat").catch(() => {}); }, 60000);
}
