from .models import ChatRead, Message


def latest_messages(school_id, limit=50):
    """The school's newest messages, oldest first."""
    return list(Message.objects.filter(school_id=school_id).order_by("-id")[:limit])[::-1]


def unread_for(user, limit=5):
    """How many messages from colleagues this person has not read, and the newest of them, newest first."""
    found = Message.objects.filter(school_id=user.school_id).exclude(author=user)
    up_to = ChatRead.objects.filter(user=user).values_list("up_to", flat=True).first()
    if up_to is not None:
        found = found.filter(pk__gt=up_to)
    elif user.created_at:  # never opened it: what was said before they joined is not news
        found = found.filter(created_at__gte=user.created_at)
    return {"count": found.count(), "latest": list(found.order_by("-id")[:limit])}
