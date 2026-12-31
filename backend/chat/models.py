from django.conf import settings
from django.db import models

from schools.models import School


class Message(models.Model):
    """One line in a school's staff chat. Name and role are kept so the line still reads right if the account is removed."""

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="+")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    author_name = models.CharField(max_length=150)
    author_role = models.CharField(max_length=30)
    text = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["school", "-id"])]


class ChatRead(models.Model):
    """How far one person has read their school's chat. Later messages are new to them."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    up_to = models.PositiveBigIntegerField()  # the id of the newest message they have read
