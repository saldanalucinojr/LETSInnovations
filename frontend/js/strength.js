// Advice only: the server's password validators still decide what is accepted.
export function strength(pw) {
  if (!pw) return "";
  const kinds = [/[a-z]/i, /\d/, /[^a-z0-9]/i].filter((r) => r.test(pw)).length;
  if (pw.length >= 12 && kinds === 3) return "Best";
  if (pw.length >= 10 && kinds >= 2) return "Good";
  return "Low";
}
