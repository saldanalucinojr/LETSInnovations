from rest_framework import serializers

from .models import Message


class MessageSerializer(serializers.ModelSerializer):
    mine = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ["id", "author_name", "author_role", "text", "created_at", "mine"]

    def get_mine(self, obj) -> bool:
        return obj.author_id == self.context["user_id"]


class MessageWriteSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=500)


class UnreadMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Message
        fields = ["id", "author_name", "author_role", "text", "created_at"]


class UnreadSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    latest = UnreadMessageSerializer(many=True)


class ReadSerializer(serializers.Serializer):
    up_to = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
