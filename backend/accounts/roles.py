# Roles are Django Groups. The same names are created by migrations accounts.0002_roles, 0008_more_roles and 0009_drop_accountant.
SCHOOL_ADMIN = "School admin"
REGISTRAR = "Registrar"
CASHIER = "Cashier"
TEACHER = "Teacher"
STUDENT = "Student"
PARENT = "Parent"
ROLE_NAMES = [SCHOOL_ADMIN, REGISTRAR, CASHIER, TEACHER, STUDENT, PARENT]
# Every role opens its own dashboard (the super admin has no group).
DASHBOARD_ROLES = ROLE_NAMES
