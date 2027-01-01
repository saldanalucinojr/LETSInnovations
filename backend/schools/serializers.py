import re
from decimal import Decimal

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts import selectors as accounts_selectors
from accounts.models import User
from accounts.serializers import LoginIdField, check_landline, full_name, phone_field, tin_field

from . import selectors
from .models import PlanPrice, School


class SchoolSerializer(serializers.ModelSerializer):
    erasable_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = School
        fields = ["id", "product", "name", "email", "phone", "tin", "address", "barangay", "city", "province", "plan", "status", "slug", "registration_open", "teacher_registration_open", "enrollment_year", "created_at", "trial_ends_on", "upgrade_requested_at", "unseen", "deleted_at", "erasable_at", "backed_up_at"]


def check_plan(plan, product):
    allowed = School.PLANS[product]
    if plan not in allowed:
        raise serializers.ValidationError({"plan": f"Choose {', '.join(allowed[:-1])} or {allowed[-1]}."})


class PlanPriceSerializer(serializers.ModelSerializer):
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("1"))
    setup_fee = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    features = serializers.ListField(child=serializers.CharField(max_length=120), min_length=1, max_length=20)

    class Meta:
        model = PlanPrice
        fields = ["id", "product", "plan", "title", "price", "period", "features", "setup_fee", "recommended"]
        read_only_fields = ["product", "plan"]


class SchoolProfileFields(serializers.Serializer):
    """What the super admin and the school's own admin may both change. Needs the school in the context."""

    name = serializers.CharField(max_length=150, required=False)
    email = serializers.EmailField(max_length=254, required=False)
    phone = phone_field()
    tin = tin_field(required=False, allow_blank=True)
    address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    barangay = serializers.CharField(max_length=100, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    province = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_name(self, value):
        school = self.context["school"]
        if selectors.school_name_taken(value, school.product, exclude_id=school.pk):
            raise serializers.ValidationError("A school with this name already exists.")
        return value

    def validate_email(self, value):
        return value.strip().lower()


class OwnSchoolUpdateSerializer(SchoolProfileFields):
    """The only things a school admin may change about the school: never the plan, the status or the registration link."""

    registration_open = serializers.BooleanField(required=False)
    teacher_registration_open = serializers.BooleanField(required=False)
    enrollment_year = serializers.CharField(max_length=9, required=False, allow_blank=True)

    def validate_enrollment_year(self, value):
        if value and not (re.fullmatch(r"20[0-9]{2}-20[0-9]{2}", value) and int(value[5:]) == int(value[:4]) + 1):
            raise serializers.ValidationError("Choose a school year, such as 2027-2028.")
        return value

    def validate(self, data):
        if not data:
            raise serializers.ValidationError("Send something to change.")
        return data


class SchoolCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    plan = serializers.ChoiceField(choices=[(p, p) for p in School.PLANS[School.Product.SIS]])
    email = serializers.EmailField(max_length=254)
    phone = phone_field()
    # The school admin, added together with the school. Send all of these or none.
    first_name = serializers.CharField(max_length=70, required=False)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=70, required=False)
    login = LoginIdField(required=False)
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True, required=False)

    def validate_login(self, value):
        if accounts_selectors.login_refused(value):
            raise serializers.ValidationError("That email or username is already taken. Choose another.")
        return value

    def validate(self, data):
        needed = ("first_name", "last_name", "login", "password")
        if not any(data.get(k) for k in (*needed, "middle_name")):
            return data
        missing = {k: "This field is required." for k in needed if not data.get(k)}
        if missing:
            raise serializers.ValidationError(missing)
        data.setdefault("middle_name", "")
        data["admin_name"] = full_name(data["first_name"], data["middle_name"], data["last_name"])
        try:
            validate_password(data["password"], User(email=data["login"], name=data["admin_name"]))
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password": list(e.messages)})
        return data

    def validate_name(self, value):
        if selectors.school_name_taken(value):
            raise serializers.ValidationError("A school with this name already exists.")
        return value


class SchoolUpdateSerializer(SchoolProfileFields):
    status = serializers.ChoiceField(choices=School.Status.choices, required=False)
    plan = serializers.ChoiceField(choices=School.Plan.choices, required=False)
    trial_ends_on = serializers.DateField(required=False)

    def validate(self, data):
        if not data:
            raise serializers.ValidationError("Send something to change.")
        school = self.context["school"]
        if "plan" in data:
            check_plan(data["plan"], school.product)
        if "trial_ends_on" in data and not (school.product == School.Product.ACCOUNTING and data.get("plan", school.plan) == School.Plan.TRIAL):
            raise serializers.ValidationError({"trial_ends_on": "Only a Trial of the Accounting System has a last day."})
        return data


class SchoolDetailsSerializer(serializers.ModelSerializer):
    """What is printed at the top of the school's papers. The name is left out: it identifies the client."""

    tin = tin_field()

    class Meta:
        model = School
        fields = ["tin", "phone", "email", "address", "barangay", "city", "province"]
        extra_kwargs = {f: {"required": True, "allow_blank": False} for f in fields}

    def validate_phone(self, value):
        return check_landline(value)

    def validate_email(self, value):
        return value.strip().lower()


class LogoSerializer(serializers.Serializer):
    file = serializers.FileField()


class OwnPasswordSerializer(serializers.Serializer):
    """The super admin's own password, typed again before something that exposes or destroys a school's data."""

    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)

    def validate_password(self, value):
        if not self.context["user"].check_password(value):
            raise serializers.ValidationError("That is not your password.")
        return value


class EraseSerializer(OwnPasswordSerializer):
    name = serializers.CharField(max_length=150)


class RenamedLoginSerializer(serializers.Serializer):
    name = serializers.CharField()
    old = serializers.CharField()
    new = serializers.CharField()


class RestoredSerializer(serializers.Serializer):
    school = SchoolSerializer()
    admin_login = serializers.CharField(source="admin.email", default=None, allow_null=True)
    temporary_password = serializers.CharField(allow_null=True)
    renamed = RenamedLoginSerializer(many=True)


