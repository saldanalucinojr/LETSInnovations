import re

from django.utils import timezone
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from schools import selectors as school_selectors
from schools.models import School

from . import selectors, services
from .models import AuditEvent, EmployeeDetails, SignupRequest, TeacherRegistration, User
from .roles import CASHIER, PRODUCT_ADMIN, REGISTRAR, SCHOOL_ADMIN, TEACHER

EMPLOYEE_ROLES = [TEACHER, REGISTRAR, CASHIER]  # the staff a school admin adds
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")


class LoginIdField(serializers.CharField):
    """The log in name: an email address or a username (3 to 40 letters, digits, dot, dash or underscore).
    Stored in User.email, lower-cased."""

    default_error_messages = {"bad": "Enter an email address, or a username of 3 to 40 letters, numbers, dots, dashes or underscores."}

    def __init__(self, **kwargs):
        super().__init__(max_length=254, **kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data).strip().lower()
        if not (_EMAIL.match(value) or _USERNAME.match(value)):
            self.fail("bad")
        return value


class NewPasswordField(serializers.CharField):
    """A password someone types for a log in. Never sent back."""

    def __init__(self, **kwargs):
        super().__init__(max_length=256, trim_whitespace=False, write_only=True, **kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        try:
            validate_password(value)
        except DjangoValidationError as e:
            raise serializers.ValidationError(list(e.messages))
        return value


class PasswordSerializer(serializers.Serializer):
    """The new password an admin typed for someone."""

    password = NewPasswordField()


class PasswordChangeSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)
    current_password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)


def check_not_username(username, password):
    """The other rules cannot see the username, which is not secret."""
    if username and password and password.strip().lower() in (username, username.split("@")[0]):
        raise serializers.ValidationError({"password": "The password cannot be the same as the username."})


class ChosenLoginSerializer(serializers.Serializer):
    """A username and password someone typed. context: user_id is the user they are for, if that user exists already;
    registration is the online registration being approved, if any. Its own username is free to it, and it may have a password."""

    username = LoginIdField()
    password = NewPasswordField()

    def validate_username(self, value):
        if value and selectors.email_taken(value, self.context.get("user_id"), self.context.get("registration")):
            raise serializers.ValidationError("That username is already taken. Choose another.")
        return value

    def validate(self, data):
        data = super().validate(data)
        registration = self.context.get("registration")
        if registration and registration.username and "username" not in data:  # staff did not correct it
            try:
                data["username"] = self.validate_username(registration.username)
            except serializers.ValidationError as e:
                raise serializers.ValidationError({"username": e.detail})
        check_not_username(data.get("username"), data.get("password"))
        return data


class ApprovedLoginSerializer(ChosenLoginSerializer):
    """What staff may correct when they approve. Left out, the person keeps what they chose on the form."""

    username = LoginIdField(required=False)
    password = NewPasswordField(required=False)

    def validate(self, data):
        registration = self.context["registration"]
        if not data.get("username") and not registration.username:
            raise serializers.ValidationError({"username": "Type a username for their log in."})
        if not data.get("password") and not registration.password:
            raise serializers.ValidationError({"password": "Type a password for their log in."})
        return super().validate(data)


def full_name(first, middle, last):
    """"Santos, Maria Dizon": the one name shown everywhere, built from the three parts."""
    name = f"{last}, {' '.join(filter(None, [first, middle]))}"
    if len(name) > 150:  # the size of the name column
        raise serializers.ValidationError({"last_name": "These names are too long together. Shorten them to 148 characters in all."})
    return name


def phone_field(required=False):
    return serializers.RegexField(r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$", max_length=40, required=required, allow_blank=not required,
                                  error_messages={"invalid": "Enter a phone number, like +63 912 345 6789."})


def is_ph_landline(value):
    """Metro Manila is 02 and 8 digits, the first naming the carrier; elsewhere a 3-digit area code and 7 digits. +63 replaces the 0."""
    if not re.fullmatch(r"[0-9 ()+-]+", value):
        return False
    digits = re.sub(r"[ ()-]", "", value)
    return bool(re.fullmatch(r"(0|\+63)(2[0-9]{8}|[3-8][0-9]{8})", digits))


def check_landline(value):
    if not is_ph_landline(value):
        raise serializers.ValidationError("Enter a Philippine telephone number with its area code, like (02) 8123 4567 or (032) 234 5678.")
    return value


def tin_field(**kwargs):
    return serializers.RegexField(r"^[0-9]{3}-?[0-9]{3}-?[0-9]{3}(-?[0-9]{3,5})?$", max_length=20, **kwargs,
                                  error_messages={"invalid": "Enter the TIN, like 123-456-789-000."})


def compose_name(attrs, *, creating):
    """When the name parts are sent, build `name` from them. A new record needs either the parts or a full name."""
    if {"first_name", "middle_name", "last_name"} & attrs.keys():
        missing = {k: "This field is required." for k in ("first_name", "last_name") if not attrs.get(k)}
        if missing:
            raise serializers.ValidationError(missing)
        attrs.setdefault("middle_name", "")
        attrs["name"] = full_name(attrs["first_name"], attrs["middle_name"], attrs["last_name"])
    elif "name" not in attrs and creating:
        raise serializers.ValidationError({k: "This field is required." for k in ("first_name", "last_name")})


class NamePartsFields(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)  # or the three parts below, which build it
    first_name = serializers.CharField(max_length=70, required=False)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=70, required=False)
    contact_number = phone_field()


class SignupSerializer(serializers.Serializer):
    product = serializers.ChoiceField(choices=School.Product.choices, default=School.Product.SIS)
    first_name = serializers.CharField(max_length=70)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=70)
    school_name = serializers.CharField(max_length=150)
    school_email = serializers.EmailField(max_length=254)
    school_phone = serializers.CharField(max_length=30)
    school_tin = tin_field()
    school_address = serializers.CharField(max_length=255)
    school_barangay = serializers.CharField(max_length=100)
    school_city = serializers.CharField(max_length=100)
    school_province = serializers.CharField(max_length=100)
    email = LoginIdField()
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)

    def validate(self, data):
        data["name"] = full_name(data["first_name"], data["middle_name"], data["last_name"])
        check_not_username(data["email"], data["password"])
        if school_selectors.school_name_taken(data["school_name"], data["product"]):
            raise serializers.ValidationError({"school_name": f"This school already has an account. Ask its {PRODUCT_ADMIN[data['product']].lower()} to add you."})
        if selectors.signup_school_taken(data["school_name"], data["product"]):
            raise serializers.ValidationError({"school_name": "An application for this school is already waiting for approval."})
        return data

    def validate_school_phone(self, value):
        return check_landline(value)

    def validate_school_email(self, value):
        return value.strip().lower()

    def validate_email(self, value):
        if selectors.email_taken(value):
            raise serializers.ValidationError("That email or username is already taken. Choose another.")
        return value

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as e:
            raise serializers.ValidationError(list(e.messages))
        return value


class SignupRequestSerializer(serializers.ModelSerializer):
    similar_school = serializers.CharField(read_only=True)

    class Meta:
        model = SignupRequest
        fields = ["id", "product", "name", "first_name", "middle_name", "last_name", "school_name", "school_email", "school_phone", "school_tin", "school_address", "school_barangay", "school_city", "school_province", "similar_school", "email", "created_at"]


class LoginSerializer(serializers.Serializer):
    email = LoginIdField()
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)


class MeSerializer(serializers.ModelSerializer):
    is_super_admin = serializers.BooleanField(source="is_superuser", read_only=True)
    role = serializers.CharField(read_only=True)
    school = serializers.IntegerField(source="school_id", read_only=True)
    school_name = serializers.CharField(source="school.name", read_only=True, default="")
    is_demo = serializers.BooleanField(source="school.is_demo", read_only=True, default=False)

    class Meta:
        model = User
        fields = ["id", "email", "name", "is_super_admin", "role", "school", "school_name", "is_demo"]


class PresenceFields(serializers.Serializer):
    """Online or offline, and when they were last on."""

    online = serializers.SerializerMethodField()
    last_active = serializers.SerializerMethodField()

    def presence_user(self, obj):
        return obj

    def get_online(self, obj) -> bool:
        user = self.presence_user(obj)
        return user is not None and services.is_online(user)

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_last_active(self, obj):
        user = self.presence_user(obj)
        at = user and (user.last_seen or user.last_login)
        return serializers.DateTimeField().to_representation(at) if at else None


class SchoolUserSerializer(PresenceFields, serializers.ModelSerializer):
    school = serializers.IntegerField(source="school_id", read_only=True)
    role = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "name", "first_name", "middle_name", "last_name", "contact_number", "email", "school", "role", "status", "last_active", "online"]


def check_new_password(data, context):
    """Every new user needs a password, unless they chose one on the online form being approved."""
    registration = context.get("registration")
    if context.get("creating") and not data.get("password") and not (registration and registration.password):
        raise serializers.ValidationError({"password": "Type a password for their log in."})
    check_not_username(data.get("email"), data.get("password"))


class SchoolUserWriteSerializer(serializers.Serializer):
    """Input for create (all of name, email, school, role) and PATCH (any of them, plus status)."""

    name = serializers.CharField(max_length=150)
    email = LoginIdField()
    password = NewPasswordField(required=False, help_text="Needed for a new user. A PATCH ignores it.")
    school = serializers.IntegerField()
    role = serializers.CharField()
    status = serializers.ChoiceField(choices=[User.Status.ACTIVE, User.Status.SUSPENDED], required=False)

    def validate_email(self, value):
        if selectors.email_taken(value, exclude_id=self.context.get("user_id")):
            raise serializers.ValidationError("That email or username already belongs to another user. Use a different one.")
        return value

    def validate_school(self, value):
        school = school_selectors.find_school(value)
        if school is None or school.deleted_at:
            raise serializers.ValidationError("Choose a school from the list.")
        user = self.context.get("user")
        if user and user.school_id != school.pk and selectors.has_kept_records(user):
            raise serializers.ValidationError("This user is named on the school's invoices, receipts or payrolls, so they cannot move. Suspend them, and add them to the other school.")
        return school

    def validate(self, data):
        check_new_password(data, self.context)
        # The role must belong to the product of the user's school, also when they are moved to another one.
        user = self.context.get("user")
        if "role" in data or "school" in data:
            product = (data.get("school") or user.school).product
            role = data.get("role") or user.role
            names = selectors.role_names(product)
            if role not in names:
                raise serializers.ValidationError({"role": f"Choose one of: {', '.join(names)}."})
            if self.context.get("creating") and role != PRODUCT_ADMIN[product]:
                raise serializers.ValidationError({"role": f"The super admin adds each {PRODUCT_ADMIN[product].lower()}. They add their own staff."})
        return data


class AuditEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ["id", "text", "created_at"]


def government_number(label, *lengths):
    """Digits, with dashes or spaces as printed on the card."""
    def check(value):
        if value and not (re.fullmatch(r"[0-9 -]+", value) and len(re.sub(r"[ -]", "", value)) in lengths):
            size = " or ".join(filter(None, [", ".join(map(str, lengths[:-1])), str(lengths[-1])]))
            raise serializers.ValidationError(f"The {label} has {size} digits.")
    return serializers.CharField(max_length=20, required=False, allow_blank=True, validators=[check])


class EmployeeSerializer(serializers.ModelSerializer):
    sss_no = government_number("SSS number", 10)
    philhealth_no = government_number("PhilHealth number", 12)
    pagibig_no = government_number("Pag-IBIG number", 12)
    tin = government_number("TIN", 9, 12, 14)
    prc_license_no = government_number("PRC license number", 5, 6, 7)
    # The personal details and the emergency contact cannot be blanked: a new employee must have them.
    birth_date = serializers.DateField(required=False)
    sex = serializers.ChoiceField(choices=EmployeeDetails.Sex.choices, required=False)
    civil_status = serializers.ChoiceField(choices=EmployeeDetails.CivilStatus.choices, required=False)
    address = serializers.CharField(max_length=300, required=False)
    barangay = serializers.CharField(max_length=100, required=False)
    city = serializers.CharField(max_length=100, required=False)
    province = serializers.CharField(max_length=100, required=False)
    emergency_name = serializers.CharField(max_length=150, required=False)
    emergency_relationship = serializers.CharField(max_length=40, required=False)
    emergency_phone = serializers.RegexField(r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$", max_length=40, required=False,
                                             error_messages={"invalid": "Enter a phone number, like +63 912 345 6789."})

    class Meta:
        model = EmployeeDetails
        exclude = ["id", "user"]

    def validate_birth_date(self, value):
        if value and value >= timezone.localdate():
            raise serializers.ValidationError("The birth date must be in the past.")
        return value


def require_personal_details(given):
    """What a new employee must have, whoever types it."""
    if not all(given.get(f) for f in ("birth_date", "sex", "civil_status", "address", "barangay", "city", "province")):
        raise serializers.ValidationError({"employee": "Fill in the personal details: birth date, sex, civil status and home address."})
    if not all(given.get(f) for f in ("emergency_name", "emergency_relationship", "emergency_phone")):
        raise serializers.ValidationError({"employee": "Enter the emergency contact: person, relationship and phone."})


class TeacherSubmitSerializer(NamePartsFields):
    """What the public form sends. It asks for no role: the school admin adds the teacher."""

    name = None
    first_name = serializers.CharField(max_length=70)
    last_name = serializers.CharField(max_length=70)
    email = LoginIdField()
    password = NewPasswordField()
    employee = EmployeeSerializer()
    consent = serializers.BooleanField()

    def validate_email(self, value):
        if selectors.email_taken(value):
            raise serializers.ValidationError("That email or username is already taken. Use a different one.")
        return value

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("Agree to the privacy notice to send the form.")
        return value

    def validate(self, attrs):
        attrs.pop("consent")
        compose_name(attrs, creating=True)
        check_not_username(attrs["email"], attrs["password"])
        require_personal_details(attrs["employee"])
        return attrs


class TeacherRegistrationSerializer(serializers.ModelSerializer):
    """One in the list. It leaves out the employee details: they hold government ID numbers."""

    on_file = serializers.BooleanField(read_only=True, help_text="Someone of the same name already works there.")
    has_password = serializers.BooleanField(read_only=True, help_text="They chose a password on the form. It is never shown.")

    class Meta:
        model = TeacherRegistration
        fields = ["id", "number", "name", "first_name", "middle_name", "last_name", "contact_number", "email", "has_password", "created_at", "on_file"]


class TeacherRegistrationDetailSerializer(TeacherRegistrationSerializer):
    employee = EmployeeSerializer(source="*", read_only=True)

    class Meta(TeacherRegistrationSerializer.Meta):
        fields = [*TeacherRegistrationSerializer.Meta.fields, "employee"]


class OwnSchoolUserWriteSerializer(NamePartsFields):
    """No school field on purpose: a school admin can only ever act inside their own school."""

    email = LoginIdField()
    password = NewPasswordField(required=False, help_text="Needed for a new user, unless they chose one on the online form. A PATCH ignores it.")
    role = serializers.CharField()
    status = serializers.ChoiceField(choices=[User.Status.ACTIVE, User.Status.SUSPENDED], required=False)
    students = serializers.ListField(child=serializers.IntegerField(), required=False, allow_empty=True, max_length=20)  # a Parent's children
    employee = EmployeeSerializer(required=False)  # kept for staff only

    def validate(self, attrs):
        compose_name(attrs, creating=self.context.get("creating"))
        check_new_password(attrs, self.context)
        if self.context.get("creating") and attrs.get("role") in EMPLOYEE_ROLES:
            require_personal_details(attrs.get("employee") or {})
        return attrs

    def validate_email(self, value):
        if selectors.email_taken(value, exclude_id=self.context.get("user_id"), registration=self.context.get("registration")):
            raise serializers.ValidationError("That email or username already belongs to another user. Use a different one.")
        return value

    def validate_role(self, value):
        names = selectors.role_names()
        if value not in names:
            raise serializers.ValidationError(f"Choose one of: {', '.join(names)}.")
        if self.context.get("creating") and value == SCHOOL_ADMIN:
            raise serializers.ValidationError("Only the super admin adds school admins. Choose a staff role.")
        return value


class StaffPresenceSerializer(PresenceFields, serializers.ModelSerializer):
    """Who works here and whether they are online. No contact or log in details."""

    role = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "name", "role", "online", "last_active"]
