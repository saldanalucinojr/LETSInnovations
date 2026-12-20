# Roles are Django Groups. The same names are created by migrations accounts.0002_roles and 0008_more_roles.
SCHOOL_ADMIN = "School admin"
ACCOUNTANT = "Accountant"
REGISTRAR = "Registrar"
CASHIER = "Cashier"
TEACHER = "Teacher"
STUDENT = "Student"
PARENT = "Parent"
ROLE_NAMES = [SCHOOL_ADMIN, ACCOUNTANT, REGISTRAR, CASHIER, TEACHER, STUDENT, PARENT]
# Every role except Accountant opens its own dashboard.
DASHBOARD_ROLES = [SCHOOL_ADMIN, REGISTRAR, CASHIER, TEACHER, STUDENT, PARENT]
