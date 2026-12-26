// Dates and times are Philippine time, counted by the server's clock: a device's own clock or zone can be wrong.
export const ZONE = "Asia/Manila";
let offset = 0;
/** api.js passes each answer's Date header here. */
export function syncClock(header) {
  const at = Date.parse(header ?? "");
  if (at) offset = at - Date.now();
}
export const now = () => Date.now() + offset;
/** Today as YYYY-MM-DD. */
export const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: ZONE }).format(now());
