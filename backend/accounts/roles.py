# Roles are Django Groups. The same names are created by migrations accounts.0002_roles, 0008_more_roles, 0009_drop_accountant,
# 0017_accounting_roles and 0018_accounting_cashier_and_finance_officer.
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
BUSINESS_OWNER = "Business owner"
ACCOUNTING_CASHIER = "Accounting cashier"  # not "Cashier": that role belongs to a school
FINANCE_OFFICER = "Finance officer"
ACCOUNTING_STAFF = [ACCOUNTING_CASHIER, FINANCE_OFFICER]  # added by the business owner
PRODUCT_ROLES = {"SIS": ROLE_NAMES, "Accounting": [BUSINESS_OWNER, *ACCOUNTING_STAFF]}
PRODUCT_ADMIN = {"SIS": SCHOOL_ADMIN, "Accounting": BUSINESS_OWNER}  # who an approved application becomes
