import { syncClock } from "./time.js";
import { hold } from "./busy.js";
import { API_BASE } from "./config.js";

// Checked on a timer by the bell and the chat, so no button waits for them.
const BACKGROUND = ["/applications/pending/", "/school/teacher-registrations/", "/notices/", "/school-notices/", "/chat/messages/", "/chat/unread/", "/auth/me/?beat", "/users/?live", "/school/users/?live", "/school/students/?live", "/portal/registrar/students/?live", "/portal/registrar/staff/?live", "/platform-reports/database/health/"];

export class ApiError extends Error {
  constructor(status, body) {
    super(messageFrom(body) || "Something went wrong. Try again.");
    this.status = status;
    this.body = body;
  }
}

// DRF returns {detail} or {field: [messages]}; show the first message either way.
function messageFrom(body) {
  if (!body || typeof body !== "object") return "";
  if (typeof body.detail === "string") return body.detail;
  const first = Object.values(body).flat()[0];
  return typeof first === "string" ? first : messageFrom(first); // a nested group of fields
}

const cookie = (name) => document.cookie.split("; ").find((c) => c.startsWith(name + "="))?.split("=")[1] ?? "";

async function csrfToken() {
  if (!cookie("csrftoken")) await fetch(`${API_BASE}/auth/csrf/`, { credentials: "same-origin" });
  return cookie("csrftoken");
}

async function send(method, path, body) {
  const headers = {};
  const form = body instanceof FormData; // a file upload: the browser writes its own Content-Type
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRFToken"] = await csrfToken();
  return fetch(API_BASE + path, { method, headers, credentials: "same-origin", body: body === undefined || form ? body : JSON.stringify(body) });
}

let refreshing = null;
const refresh = () => (refreshing ??= send("POST", "/auth/refresh/").finally(() => { refreshing = null; }));

// Tokens live in HttpOnly cookies the browser attaches itself. On 401 the access token has expired: refresh once, retry once.
export async function api(method, path, body) {
  const done = (method === "GET" && BACKGROUND.includes(path)) || path === "/chat/read/" ? () => {} : hold();
  try { return await request(method, path, body); }
  finally { done(); }
}

/** A file from the API, as a Blob. */
export async function apiFile(path, method = "GET", body) {
  const done = hold();
  try {
    const res = await authed(method, path, body);
    if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null));
    return await res.blob();
  } finally { done(); }
}

async function authed(method, path, body) {
  let res = await send(method, path, body);
  if (res.status === 401 && !path.startsWith("/auth/")) {
    if ((await refresh()).ok) res = await send(method, path, body);
  }
  syncClock(res.headers.get("Date"));
  return res;
}

async function request(method, path, body) {
  const res = await authed(method, path, body);
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (res.status === 403 && data?.code === "password_change_required" && !location.pathname.endsWith("change-password.html")) {
    location.replace("change-password.html");
    return new Promise(() => {}); // the page is leaving: a caller's own "not signed in" redirect must not replace this one
  }
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}
