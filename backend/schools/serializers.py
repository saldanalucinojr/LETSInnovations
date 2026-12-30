import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts import selectors as accounts_selectors
from accounts.models import User
from accounts.serializers import LoginIdField, check_landline, full_name, phone_field, tin_field

from . import selectors
from .models import School


class SchoolSerializer(serializers.ModelSerializer):
    class Meta:
        model = School
        fields = ["id", "product", "name", "email", "phone", "tin", "address", "barangay", "city", "province", "plan", "status", "slug", "registration_open", "enrollment_year", "created_at", "trial_ends_on", "upgrade_requested_at", "unseen"]


class OwnSchoolUpdateSerializer(serializers.Serializer):
    """The only things a school admin may change about the school."""

    registration_open = serializers.BooleanField(required=False)
    enrollment_year = serializers.CharField(max_length=9, required=False, allow_blank=True)

    def validate_enrollment_year(self, value):
        if value and not (re.fullmatch(r"20[0-9]{2}-20[0-9]{2}", value) and int(value[5:]) == int(value[:4]) + 1):
            raise serializers.ValidationError("Choose a school year, such as 2027-2028.")
        return value

    def validate(self, data):
        if not data:
            raise serializers.ValidationError("Send registration_open or enrollment_year to change.")
        return data


class SchoolCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    plan = serializers.ChoiceField(choices=School.Plan.choices)
    email = serializers.EmailField(max_length=254)
    phone = phone_field()
    # The school admin, added together with the school. Send all of these or none.
    first_name = serializers.CharField(max_length=70, required=False)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=70, required=False)
    login = LoginIdField(required=False)
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True, required=False)

    def validate_login(self, value):
        if accounts_selectors.email_taken(value) or accounts_selectors.signup_taken(value):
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


class SchoolUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=School.Status.choices, required=False)
    plan = serializers.ChoiceField(choices=School.Plan.choices, required=False)

    def validate(self, data):
        if not data:
            raise serializers.ValidationError("Send a status or a plan to change.")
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


