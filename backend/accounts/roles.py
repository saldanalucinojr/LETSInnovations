# Roles are Django Groups. The same names are created by migrations accounts.0002_roles, 0008_more_roles, 0009_drop_accountant,
# 0017_accounting_roles, 0018_accounting_cashier_and_finance_officer, 0019_accounting_admin_role, 0020_merge_accounting_cashier,
# 0021_payer_role and 0022_employee_role.
SCHOOL_ADMIN = "School admin"
REGISTRAR = "Registrar"
CASHIER = "Cashier"
TEACHER = "Teacher"
STUDENT = "Student"
PARENT = "Parent"
ROLE_NAMES = [SCHOOL_ADMIN, REGISTRAR, CASHIER, TEACHER, STUDENT, PARENT]
STAFF_ROLES = [SCHOOL_ADMIN, REGISTRAR, CASHIER, TEACHER]  # employees of the school

# The Accounting System has roles of its own. A client is registered for one product (School.product), and its users
# hold only that product's roles, so no log in ever works in both.
ACCOUNTING_ADMIN = "Accounting admin"  # not "School admin": that role opens the SIS
FINANCE_OFFICER = "Finance officer"  # also takes the payments: there is no accounting cashier
ACCOUNTING_STAFF = [FINANCE_OFFICER]  # added by the accounting admin
PAYER = "Payer"  # a student or other payer, who only reads their own bills and payments
EMPLOYEE = "Employee"  # someone the school pays a salary, who only reads their own payslips
PRODUCT_ROLES = {"SIS": ROLE_NAMES, "Accounting": [ACCOUNTING_ADMIN, *ACCOUNTING_STAFF, PAYER, EMPLOYEE]}
PRODUCT_ADMIN = {"SIS": SCHOOL_ADMIN, "Accounting": ACCOUNTING_ADMIN}  # who an approved application becomes
