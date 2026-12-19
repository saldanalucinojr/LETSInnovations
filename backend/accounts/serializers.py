from rest_framework import serializers

from schools import selectors as school_selectors

from . import selectors
from .models import AuditEvent, User


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)


class MeSerializer(serializers.ModelSerializer):
    is_super_admin = serializers.BooleanField(source="is_superuser", read_only=True)
    role = serializers.CharField(read_only=True)
    school = serializers.IntegerField(source="school_id", read_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "name", "is_super_admin", "role", "school"]


class SchoolUserSerializer(serializers.ModelSerializer):
    school = serializers.IntegerField(source="school_id", read_only=True)
    role = serializers.CharField(read_only=True)
    last_active = serializers.DateTimeField(source="last_login", read_only=True)

    class Meta:
        model = User
        fields = ["id", "name", "email", "school", "role", "status", "last_active"]


class SchoolUserWriteSerializer(serializers.Serializer):
    """Input for create (all of name, email, school, role) and PATCH (any of them, plus status)."""

    name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    school = serializers.IntegerField()
    role = serializers.CharField()
    status = serializers.ChoiceField(choices=[User.Status.ACTIVE, User.Status.SUSPENDED], required=False)

    def validate_email(self, value):
        if selectors.email_taken(value, exclude_id=self.context.get("user_id")):
            raise serializers.ValidationError("That email already belongs to another user. Use a different email.")
        return value

    def validate_school(self, value):
        school = school_selectors.find_school(value)
        if school is None:
            raise serializers.ValidationError("Choose a school from the list.")
        return school

    def validate_role(self, value):
        names = selectors.role_names()
        if value not in names:
            raise serializers.ValidationError(f"Choose one of: {', '.join(names)}.")
        return value


class AuditEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ["id", "text", "created_at"]


class OwnSchoolUserWriteSerializer(serializers.Serializer):
    """No school field on purpose: a school admin can only ever act inside their own school."""

    name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    role = serializers.CharField()
    status = serializers.ChoiceField(choices=[User.Status.ACTIVE, User.Status.SUSPENDED], required=False)

    def validate_email(self, value):
        if selectors.email_taken(value, exclude_id=self.context.get("user_id")):
            raise serializers.ValidationError("That email already belongs to another user. Use a different email.")
        return value

    def validate_role(self, value):
        names = selectors.role_names()
        if value not in names:
            raise serializers.ValidationError(f"Choose one of: {', '.join(names)}.")
        return value


class PasswordSetupSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)
