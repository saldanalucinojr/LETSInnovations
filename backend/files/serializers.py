from rest_framework import serializers

from .models import SchoolFile


class FileSerializer(serializers.ModelSerializer):
    category = serializers.SerializerMethodField(help_text="The folder it is in.")
    mine = serializers.SerializerMethodField()
    changeable = serializers.SerializerMethodField(help_text="This person may move or remove it.")

    class Meta:
        model = SchoolFile
        fields = ["id", "name", "category", "size", "uploader_name", "uploader_role", "created_at", "mine", "changeable"]

    def get_category(self, obj) -> str:
        return SchoolFile.Category.ACADEMIC.value if obj.category in SchoolFile.OLD_CATEGORIES else obj.category

    def get_mine(self, obj) -> bool:
        return obj.uploader_id == self.context["user_id"]

    def get_changeable(self, obj) -> bool:
        return self.context["is_admin"] or obj.uploader_id == self.context["user_id"]


class FolderSerializer(serializers.Serializer):
    name = serializers.CharField()
    open = serializers.BooleanField(help_text="false: this person cannot see what is in it.")


class LibrarySerializer(serializers.Serializer):
    folders = FolderSerializer(many=True)
    year_started = serializers.DateTimeField(allow_null=True)
    files = FileSerializer(many=True)
    used_bytes = serializers.IntegerField()
    max_bytes = serializers.IntegerField()
    max_file_bytes = serializers.IntegerField()


class MoveSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=SchoolFile.Category.choices)


class UploadSerializer(MoveSerializer):
    file = serializers.FileField(allow_empty_file=True)
