from rest_framework import serializers

from . import selectors
from .models import School


class SchoolSerializer(serializers.ModelSerializer):
    class Meta:
        model = School
        fields = ["id", "name", "email", "plan", "status", "created_at"]


class SchoolCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    plan = serializers.ChoiceField(choices=School.Plan.choices)
    email = serializers.EmailField(max_length=254)

    def validate_name(self, value):
        if selectors.school_name_taken(value):
            raise serializers.ValidationError("A school with this name already exists.")
        return value


class SchoolStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=School.Status.choices)
