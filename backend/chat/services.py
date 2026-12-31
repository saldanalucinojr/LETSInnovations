from accounts import roles

from .models import ChatRead, Message

CHAT_ROLES = (roles.SCHOOL_ADMIN, roles.TEACHER, roles.REGISTRAR, roles.CASHIER)


def post_message(*, actor, text):
    role = actor.groups.filter(name__in=CHAT_ROLES).values_list("name", flat=True).first()
    return Message.objects.create(school_id=actor.school_id, author=actor, author_name=actor.name, author_role=role, text=text)


def mark_read(*, actor, up_to):
    """Never moves back, and never past the newest message of the person's own school."""
    newest = Message.objects.filter(school_id=actor.school_id, pk__lte=up_to).order_by("-id").values_list("pk", flat=True).first()
    if newest is None:
        return
    read, created = ChatRead.objects.get_or_create(user=actor, defaults={"up_to": newest})
    if not created:
        ChatRead.objects.filter(pk=read.pk, up_to__lt=newest).update(up_to=newest)
