// The only place the API address lives. Same origin as the site: Django serves both in development,
// and on Vercel vercel.json sends /api to Django on the same domain.
export const API_BASE = "/api/v1";
