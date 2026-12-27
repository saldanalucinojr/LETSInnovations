from rest_framework import serializers

from .models import SchoolFile


class FileSerializer(serializers.ModelSerializer):
    mine = serializers.SerializerMethodField()
    removable = serializers.SerializerMethodField()

    class Meta:
        model = SchoolFile
        fields = ["id", "name", "category", "size", "uploader_name", "uploader_role", "created_at", "mine", "removable"]

    def get_mine(self, obj) -> bool:
        return obj.uploader_id == self.context["user_id"]

    def get_removable(self, obj) -> bool:
        return self.context["is_admin"] or obj.uploader_id == self.context["user_id"]


class LibrarySerializer(serializers.Serializer):
    files = FileSerializer(many=True)
    used_bytes = serializers.IntegerField()
    max_bytes = serializers.IntegerField()
    max_file_bytes = serializers.IntegerField()


class UploadSerializer(serializers.Serializer):
    file = serializers.FileField(allow_empty_file=True)
    category = serializers.ChoiceField(choices=SchoolFile.Category.choices)
