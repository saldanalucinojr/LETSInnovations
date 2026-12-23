from accounts import roles

from .models import Message

CHAT_ROLES = (roles.SCHOOL_ADMIN, roles.TEACHER, roles.REGISTRAR, roles.CASHIER)


def post_message(*, actor, text):
    role = actor.groups.filter(name__in=CHAT_ROLES).values_list("name", flat=True).first()
    return Message.objects.create(school_id=actor.school_id, author=actor, author_name=actor.name, author_role=role, text=text)
