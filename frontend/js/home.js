// Where each kind of user lands after log in. Every role opens only its own page.
const PAGES = { "School admin": "school.html", Cashier: "cashier.html", "Accounting admin": "accounting.html", "Finance officer": "accounting.html", Payer: "my-payments.html", Employee: "my-payslips.html" };
export const homeFor = (me) => (me.is_super_admin ? "admin.html" : PAGES[me.role] ?? "portal.html");
