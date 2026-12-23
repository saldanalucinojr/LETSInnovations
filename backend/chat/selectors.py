from .models import Message


def latest_messages(school_id, limit=50):
    """The school's newest messages, oldest first."""
    return list(Message.objects.filter(school_id=school_id).order_by("-id")[:limit])[::-1]
