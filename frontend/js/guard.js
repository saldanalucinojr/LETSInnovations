// A page restored from the Back button skips the log in check. Reload it so the check runs again.
addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });
