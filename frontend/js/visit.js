// Tells the server that a public page was opened, for the super admin's visitor count. No cookie, and a failure changes nothing.
import { API_BASE } from "./config.js";

const page = location.pathname.split("/").pop().replace(".html", "") || "index";
fetch(`${API_BASE}/visits/`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ page }), keepalive: true }).catch(() => {});
