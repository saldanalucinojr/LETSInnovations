from django.db.models import Max, Sum

from academics.selectors import years_of
from accounts import roles

from .models import SchoolFile

Folder = SchoolFile.Category
FOLDER_ROLES = {
    Folder.ACADEMIC: roles.STAFF_ROLES,
    Folder.STUDENT_RECORDS: [roles.SCHOOL_ADMIN, roles.REGISTRAR],
    Folder.HR: [roles.SCHOOL_ADMIN, roles.REGISTRAR, roles.CASHIER],
    Folder.ACCOUNTING: [roles.SCHOOL_ADMIN, roles.CASHIER],
}


def open_folders(user):
    """The folders this person may open, and so upload to."""
    held = set(user.groups.values_list("name", flat=True))
    return [folder for folder, allowed in FOLDER_ROLES.items() if held & set(allowed)]


def files_for(user):
    """The files of their school in the folders they may open. Newest first, without the bytes."""
    folders = open_folders(user)
    if Folder.ACADEMIC in folders:
        folders = [*folders, *SchoolFile.OLD_CATEGORIES]
    return SchoolFile.objects.filter(school_id=user.school_id, category__in=folders).defer("data").order_by("-id")


def used_bytes(school_id):
    return SchoolFile.objects.filter(school_id=school_id).aggregate(used=Sum("size"))["used"] or 0


def year_started(school_id):
    """A school year has no start date, so it counts from when the one before it was closed. None: no year was closed yet."""
    return years_of(school_id).aggregate(last=Max("closed_at"))["last"]
