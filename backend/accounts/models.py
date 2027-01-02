from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from schools.models import School


class UserManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, email):
        return self.get(email__iexact=email)

    def create_user(self, email, password=None, **extra):
        user = self.model(email=email.strip().lower(), **extra)
        user.set_password(password)  # None stores an unusable password
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password, **extra):
        extra.setdefault("is_superuser", True)
        extra.setdefault("status", User.Status.ACTIVE)
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Email login. The role is the user's Django Group; super admins have is_superuser and no school."""

    class Status(models.TextChoices):
        ACTIVE = "Active"
        INVITED = "Invited"
        SUSPENDED = "Suspended"

    email = models.EmailField(max_length=254, unique=True)
    name = models.CharField(max_length=150)  # what is shown everywhere
    first_name = models.CharField(max_length=70, blank=True, default="")
    middle_name = models.CharField(max_length=70, blank=True, default="")
    last_name = models.CharField(max_length=70, blank=True, default="")
    contact_number = models.CharField(max_length=40, blank=True, default="")
    school = models.ForeignKey(School, null=True, blank=True, on_delete=models.PROTECT, related_name="users")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.INVITED)
    must_change_password = models.BooleanField(default=False)  # shortcut: nothing reads it any more, drop it in a later release so that the running version never misses the column
    created_at = models.DateTimeField(null=True, auto_now_add=True)  # empty for accounts made before this was kept
    last_seen = models.DateTimeField(null=True, blank=True, editable=False)  # their latest request; drives the online status

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="unique_user_email_ci"),
            models.CheckConstraint(
                condition=Q(is_superuser=True, school__isnull=True) | Q(is_superuser=False, school__isnull=False),
                name="superuser_has_no_school_others_have_one",
            ),
        ]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()  # emails are stored lower-case so lookups are never ambiguous
        super().save(*args, **kwargs)

    @property
    def is_active(self):
        """A suspended user, or anyone at a school that is suspended or in the Trash, cannot log in."""
        if self.status == self.Status.SUSPENDED:
            return False
        return self.school is None or self.school.usable

    @property
    def is_staff(self):
        return self.is_superuser

    @property
    def role(self):
        return next((g.name for g in self.groups.all()), "")

    def __str__(self):
        return self.email


class StaffInformation(models.Model):
    """What a Philippine employer keeps about a staff member. All optional; only the school admin of the same school reads it."""

    class Sex(models.TextChoices):
        MALE = "Male"
        FEMALE = "Female"

    class CivilStatus(models.TextChoices):
        SINGLE = "Single"
        MARRIED = "Married"
        WIDOWED = "Widowed"
        SEPARATED = "Separated"

    class Employment(models.TextChoices):
        PROBATIONARY = "Probationary"
        REGULAR = "Regular"
        CONTRACTUAL = "Contractual"
        PART_TIME = "Part-time"

    birth_date = models.DateField(null=True, blank=True)
    sex = models.CharField(max_length=10, choices=Sex.choices, blank=True, default="")
    civil_status = models.CharField(max_length=20, choices=CivilStatus.choices, blank=True, default="")
    address = models.CharField(max_length=300, blank=True, default="")  # street
    barangay = models.CharField(max_length=100, blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    province = models.CharField(max_length=100, blank=True, default="")
    position = models.CharField(max_length=80, blank=True, default="")
    employment_status = models.CharField(max_length=20, choices=Employment.choices, blank=True, default="")
    date_hired = models.DateField(null=True, blank=True)
    education = models.CharField(max_length=150, blank=True, default="")
    prc_license_no = models.CharField(max_length=20, blank=True, default="")
    prc_expiry = models.DateField(null=True, blank=True)
    sss_no = models.CharField(max_length=20, blank=True, default="")
    philhealth_no = models.CharField(max_length=20, blank=True, default="")
    pagibig_no = models.CharField(max_length=20, blank=True, default="")
    tin = models.CharField(max_length=20, blank=True, default="")
    emergency_name = models.CharField(max_length=150, blank=True, default="")
    emergency_relationship = models.CharField(max_length=40, blank=True, default="")
    emergency_phone = models.CharField(max_length=40, blank=True, default="")

    class Meta:
        abstract = True


class EmployeeDetails(StaffInformation):
    """It belongs to the school through its user."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="employee")


class ChosenLogin(models.Model):
    """The log in someone chose on an online form. Only the hash of the password is stored. Both are empty on a registration
    sent before the form asked for them."""

    username = models.CharField(max_length=254, blank=True, default="", db_default="")
    password = models.CharField(max_length=128, blank=True, default="", db_default="", editable=False)

    class Meta:
        abstract = True

    @property
    def has_password(self):
        return bool(self.password)


class TeacherRegistration(StaffInformation):
    """What a teacher sent from the school's online form. Not a User, so it cannot log in. The school admin adds the teacher
    from it or removes it; it is then deleted."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=6, editable=False)  # six random digits the teacher tells the school
    name = models.CharField(max_length=150)
    first_name = models.CharField(max_length=70)
    middle_name = models.CharField(max_length=70, blank=True, default="")
    last_name = models.CharField(max_length=70)
    contact_number = models.CharField(max_length=40, blank=True, default="")
    email = models.CharField(max_length=254)  # the log in name they want, lower-case
    # The hash of the password they chose. Empty on a registration sent before the form asked for it.
    password = models.CharField(max_length=128, blank=True, default="", db_default="", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)  # also when they agreed to the privacy notice

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="unique_teacher_registration_number")]

    @property
    def has_password(self):
        return bool(self.password)


class SignupRequest(models.Model):
    """A new school applying to become a client; the applicant becomes its school admin or accounting admin. It is not a User, so it cannot log in.
    The super admin approves it (a User is made) or denies it (the row is deleted). Old requests are deleted too."""

    product = models.CharField(max_length=20, choices=School.Product.choices, default=School.Product.SIS)
    name = models.CharField(max_length=150)
    first_name = models.CharField(max_length=70, blank=True, default="")
    middle_name = models.CharField(max_length=70, blank=True, default="")
    last_name = models.CharField(max_length=70, blank=True, default="")
    school_name = models.CharField(max_length=150)
    school_email = models.EmailField(max_length=254, blank=True, default="")
    school_phone = models.CharField(max_length=30, blank=True, default="")  # the telephone number
    school_tin = models.CharField(max_length=20, blank=True, default="")
    school_address = models.CharField(max_length=255, blank=True, default="")  # street
    school_barangay = models.CharField(max_length=100, blank=True, default="")
    school_city = models.CharField(max_length=100, blank=True, default="")
    school_province = models.CharField(max_length=100, blank=True, default="")
    email = models.CharField(max_length=254)  # the log in name, lower-case
    password = models.CharField(max_length=128)  # already hashed
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(Lower("email"), name="unique_signup_email_ci")]


class EmailCode(models.Model):
    """The code sent to a school email to prove the person signing up can read it. Only a hash is kept."""

    email = models.EmailField(max_length=254)  # lower-case
    product = models.CharField(max_length=20, choices=School.Product.choices)
    code = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    sent_at = models.DateTimeField()
    tries = models.PositiveSmallIntegerField(default=0)  # wrong guesses at this code
    sends = models.PositiveSmallIntegerField(default=0)  # codes sent on the day of sent_at

    class Meta:
        constraints = [models.UniqueConstraint(fields=["email", "product"], name="unique_email_code_per_product")]


class AuditEvent(models.Model):
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    school = models.ForeignKey(School, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    text = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
